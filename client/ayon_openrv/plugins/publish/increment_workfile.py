import os

import pyblish.api

from ayon_core.host.interfaces import SaveWorkfileOptionalData
from ayon_core.pipeline import registered_host
from ayon_core.pipeline.publish import get_errored_plugins_from_context
from ayon_core.pipeline.workfile import save_next_version


class IncrementWorkfile(pyblish.api.InstancePlugin):
    """Increment the current workfile.

    Saves the current scene with an increased version number.
    """

    label = "Increment Workfile"
    order = pyblish.api.IntegratorOrder + 9.0
    hosts = ["openrv"]
    families = ["workfile"]
    optional = True

    def process(self, instance):
        errored_plugins = get_errored_plugins_from_context(instance.context)
        if errored_plugins:
            raise RuntimeError(
                "Skipping incrementing current file because publishing failed."
            )

        context = instance.context
        current_filepath = instance.context.data["currentFile"]
        current_filename = os.path.basename(current_filepath)
        save_next_version(
            description=f"Incremented by publishing from {current_filename}",
            # Optimize the save by reducing needed queries for context
            prepared_data=SaveWorkfileOptionalData(
                project_entity=context.data["projectEntity"],
                project_settings=context.data["project_settings"],
                anatomy=context.data["anatomy"],
            )
        )
        new_filepath = registered_host().get_current_workfile()
        self.log.info(f"Incremented workfile to: {new_filepath}")
