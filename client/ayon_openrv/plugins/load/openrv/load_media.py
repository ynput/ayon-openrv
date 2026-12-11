"""Loader for image sequences and single frames in OpenRV."""

from __future__ import annotations

import os
from typing import ClassVar

import clique
from ayon_core.lib.transcoding import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from ayon_core.pipeline import load
from ayon_openrv.api.ocio import set_group_ocio_colorspace
from ayon_openrv.api.pipeline import (
    AYON_ATTR_PREFIX,
    imprint,
    imprint_container,
)

import rv
import rv.extra_commands

# Frame number at the end of a file name, e.g. `name.1001.exr` or
# `name_1001.exr`. Same as `ayon_core` uses to collect frames of files.
FRAME_PATTERN = r"[_.](?P<index>(?P<padding>0*)\d+)\.\D+\d?$"


class BaseMediaLoader(load.LoaderPlugin):
    """Base class for the media loaders."""
    skip_discovery = True  # mark as base class

    product_base_types: ClassVar[set] = {"*"}
    product_types = product_base_types
    representations: ClassVar[set] = {"*"}

    order = 0

    def load(
        self,
        context: dict,
        name: str | None = None,
        namespace: str | None = None,
        options: dict | None = None,
    ) -> None:
        """Load frames or video into OpenRV."""
        filepath = self.filepath_from_context(context)

        rep_name = os.path.basename(filepath)

        # change path
        namespace = namespace or context["folder"]["name"]
        loaded_node = rv.commands.addSourceVerbose([filepath])

        node = self._finalize_loaded_node(
            loaded_node,
            rep_name,
            filepath,
            context
        )

        # update colorspace
        self.set_representation_colorspace(node, context["representation"])

        imprint_container(
            node,
            name=name,
            namespace=namespace,
            context=context,
            loader=self.__class__.__name__,
        )

        # Show the loaded source, otherwise the user has to switch to it
        self._set_view_to_node(node)

        rv.commands.sendInternalEvent(
            "ayon-source-loaded", str(node), self.__class__.__name__
        )

    def _set_view_to_node(self, node: str) -> None:
        """Bring the source of the node into the view.

        The view is set to the switch node of the source, because that node
        resolves to the active media representation of the source. Setting
        the view to the media representation node itself keeps showing that
        version, so switching to another version would not change what the
        player shows.

        Args:
            node (str): Node of the source that should be shown in the view.

        """
        try:
            switch_node = rv.commands.sourceMediaRepSwitchNode(node)
            rv.commands.setViewNode(switch_node or node)
            rv.commands.redraw()
        except Exception:
            self.log.warning(
                "Failed to switch the view to the loaded source",
                exc_info=True,
            )

    def _finalize_loaded_node(self, loaded_node, rep_name, filepath, context):
        """Finalize the loaded node in OpenRV.

        We are organizing all loaded sources under a switch group so we can
        let user switch between versions later on. Every new updated version is
        added as new media representation under the switch group.

        We are removing firstly added source since it does not have a name.

        Args:
            loaded_node (str): The node that was loaded.
            rep_name (str): The name of the representation.
            filepath (str): The path of the representation.
            context (dict[str, dict[str, Any]]): The context of the loaded
                representation.

        Returns:
            str: The node that was loaded.

        """
        node = loaded_node

        self._add_source_media_rep(node, rep_name, filepath)

        rv.commands.setActiveSourceMediaRep(
            loaded_node,
            rep_name,
        )
        switch_node = rv.commands.sourceMediaRepSwitchNode(loaded_node)

        for (
            source_node_name,
            source_node,
        ) in rv.commands.sourceMediaRepsAndNodes(switch_node):
            node_type = rv.commands.nodeType(source_node)
            node_group = rv.commands.nodeGroup(source_node)

            # We are removing the first added source since it does not have
            # a name, and we don't want to confuse the user with multiple
            # versions of the same source but one of them without a name
            if node_type == "RVFileSource" and source_node_name == "":
                rv.commands.deleteNode(node_group)
            else:
                node = source_node
                break

        # Rename the switch node and group as well for better debugging
        folder = context["folder"]
        product = context["product"]
        label = f"{folder['path']} > {product['name']}"
        rv.extra_commands.setUIName(
            switch_node,
            f"{label} Switch"
        )
        rv.extra_commands.setUIName(
            rv.commands.nodeGroup(switch_node),
            f"{label} Switch Group"
        )

        rv.commands.reload()
        return node

    def _add_source_media_rep(self, node, rep_name, filepath):
        """Add source media representation to the node."""
        # Add source to the media rep to add it to the `switch node`
        added_source = rv.commands.addSourceMediaRep(
            node,
            rep_name,
            [filepath],
        )

        # Avoid long names on the added source media rep
        rv.extra_commands.setUIName(
            rv.commands.nodeGroup(added_source),
            rep_name
        )

    def update(self, container, context):
        node = container["node"]

        filepath = self.filepath_from_context(context)

        repre_entity = context["representation"]

        new_rep_name = os.path.basename(filepath)
        source_reps = rv.commands.sourceMediaReps(node)
        self.log.debug(f"Source media reps: {source_reps}")

        if new_rep_name not in source_reps:
            # add version to the switch group if it's not there yet
            self._add_source_media_rep(node, new_rep_name, filepath)
        else:
            self.log.warning(
                f"New rep name already in source_reps: {new_rep_name}"
            )

        # Each version is its own source node in the switch group. Tag the
        # version's source with its representation, because tools like the
        # review desktop activity feed read it from the source in view.
        # Do this before activating it so the view change sees the data.
        rep_node = self._get_source_media_rep_node(node, new_rep_name)
        if rep_node:
            imprint(
                rep_node,
                {
                    "representation": str(repre_entity["id"]),
                    "project_name": str(context["project"]["name"]),
                },
                prefix=AYON_ATTR_PREFIX,
            )
        else:
            self.log.warning(
                f"Unable to find the source of version '{new_rep_name}'"
            )

        # activate the new version in the switch group
        rv.commands.setActiveSourceMediaRep(
            node,
            new_rep_name,
        )
        source_rep_name = rv.commands.sourceMediaRep(node)
        self.log.debug(f"New source_rep_name: {source_rep_name}")

        # update colorspace on the source of the version
        representation = context["representation"]
        self.set_representation_colorspace(rep_node or node, representation)

        # add data for inventory manager
        rv.commands.setStringProperty(
            f"{node}.ayon.representation",
            [repre_entity["id"]],
            True,
        )
        rv.commands.reload()

        # Show the version that was switched to
        self._set_view_to_node(node)

        rv.commands.sendInternalEvent(
            "ayon-source-loaded",
            str(rep_node or node),
            self.__class__.__name__,
        )

    @staticmethod
    def _get_source_media_rep_node(node, rep_name):
        """Return the source node of a media representation of the source.

        Args:
            node (str): A source node of the switch group.
            rep_name (str): Name of the media representation.

        Returns:
            Optional[str]: The source node of the media representation.

        """
        switch_node = rv.commands.sourceMediaRepSwitchNode(node)
        if not switch_node:
            return None
        for name, source_node in rv.commands.sourceMediaRepsAndNodes(
            switch_node
        ):
            if name == rep_name:
                return source_node
        return None

    def remove(self, container: dict) -> None:  # noqa: PLR6301
        """Remove loaded container."""
        node = container["node"]
        # since we are organizing all loaded sources under a switch group
        # we need to remove all the source nodes organized under it
        switch_node = rv.commands.sourceMediaRepSwitchNode(node)
        if not switch_node:
            # just in case someone removed it maunally
            return

        for (
            source_node_name,
            source_node
        ) in rv.commands.sourceMediaRepsAndNodes(switch_node):
            node_type = rv.commands.nodeType(source_node)
            node_group = rv.commands.nodeGroup(source_node)

            if node_type == "RVFileSource":
                self.log.info(f"Removing: {source_node_name}")
                rv.commands.deleteNode(node_group)

        # switch node is child of some other node. find its parent node
        parent_node = rv.commands.nodeGroup(switch_node)
        if parent_node:
            self.log.info(f"Removing: {parent_node}")
            rv.commands.deleteNode(parent_node)

        rv.commands.reload()

    def switch(self, container, context):
        self.update(container, context)

    def set_representation_colorspace(self, node, representation):
        colorspace_data = representation.get("data", {}).get("colorspaceData")
        if colorspace_data:
            colorspace = colorspace_data["colorspace"]
            self.log.info(f"Setting colorspace: {colorspace}")
            group = rv.commands.nodeGroup(node)

            # Enable OCIO for the node and set the colorspace. A failure here
            # must not stop the load, otherwise the source is never imprinted
            # as a container.
            try:
                set_group_ocio_colorspace(group, colorspace)
            except Exception:
                self.log.error(
                    f"Failed to set colorspace '{colorspace}' for {node}."
                    " The media is loaded without the colorspace applied.",
                    exc_info=True,
                )


class FramesLoader(BaseMediaLoader):
    """Load frames into OpenRV."""

    label = "Load Frames"
    extensions: ClassVar[set] = {ext.lstrip(".") for ext in IMAGE_EXTENSIONS}

    icon = "code-fork"
    color = "orange"

    @classmethod
    def filepath_from_context(cls, context):
        """Return the representation's frames as an OpenRV file pattern.

        The sequence is assembled from the representation's files instead of
        `rv.commands.sequenceOfFile`, because the latter only detects
        sequences of at least five files (`TWK_MIN_SEQUENCE_SIZE`).

        """
        filepath = super().filepath_from_context(context)
        filenames = [
            os.path.basename(repre_file["path"])
            for repre_file in context["representation"]["files"]
        ]
        collections, _ = clique.assemble(
            filenames,
            patterns=[FRAME_PATTERN],
            assume_padded_when_ambiguous=True,
        )
        filename = os.path.basename(filepath)
        for collection in collections:
            if filename in collection:
                # e.g. `name.1001-1010%04d.exr`
                return os.path.join(
                    os.path.dirname(filepath),
                    collection.format("{head}{range}{padding}{tail}"),
                )

        # Single frame or frame number not at the end of the file name
        return rv.commands.sequenceOfFile(filepath)[0]


class MovLoader(BaseMediaLoader):
    """Load mov into OpenRV"""

    label = "Load MOV"
    extensions: ClassVar[set] = {ext.lstrip(".") for ext in VIDEO_EXTENSIONS}

    icon = "code-fork"
    color = "orange"
