import contextlib

import qtawesome
import rv
from qtpy.QtGui import QFontDatabase


@contextlib.contextmanager
def maintained_view():
    """Reset to original view node after context"""
    original = rv.commands.viewNode()
    try:
        yield
    finally:
        rv.commands.setViewNode(original)


@contextlib.contextmanager
def active_view(node):
    """Set active view during context"""
    with maintained_view():
        rv.commands.setViewNode(node)
        yield


def group_member_of_type(group_node, member_type):
    """Return first member of group that is of the given node type.

    This is similar to `rv.extra_commands.nodesInGroupOfType` but only
    returns the first entry directly if it has any match.

    Args:
        group_node (str): The group node to search in.
        member_type (str): The node type to search for.

    Returns:
        str or None: The first member found of given type or None
    """
    for node in rv.commands.nodesInGroup(group_node):
        if rv.commands.nodeType(node) == member_type:
            return node


def remove_rv_fontawesome_font():
    """Remove RV's FontAwesome font so qtawesome's 'fa' icons render.

    RV registers FontAwesome 4.1 under the same family name as the
    FontAwesome 4.7 font of qtawesome. Qt resolves that family to RV's
    older font, so every 'fa.' icon added after FontAwesome 4.1 is blank.
    FontAwesome 4.7 contains all glyphs of 4.1, so RV keeps working with
    qtawesome's font.
    """
    family = qtawesome.font("fa", 1).family()

    # Application font ids are indices in the order the fonts were added,
    # qtawesome's font is the last match.
    font_ids = []
    font_id = 0
    while families := QFontDatabase.applicationFontFamilies(font_id):
        if family in families:
            font_ids.append(font_id)
        font_id += 1

    for font_id in font_ids[:-1]:
        QFontDatabase.removeApplicationFont(font_id)
