"""Reexportación temporal de utilidades COM hacia core.* (se elimina en Step 4)."""

from .core.connection import (
    AUTOSTART,
    CALL_TIMEOUT_S,
    INTEROP_GLOB,
    READ_ONLY,
    STARTUP_GRACE_S,
    _connect,
    _kill_spawned,
    _load_om,
    _run,
    create_application,
    interop_path,
    on_robot,
    robot_pids,
    robot_process_count,
    robot_starting,
)
from .core.errors import STARTING_MESSAGE, _translate
from .core.formatting import enum_name, num, page, window
from .core.geometry import GEO_TOL, bar_ends, bar_local_z, is_column
from .core.interactive import _INTERACTIVE_MARKER, _busy_owner, _repair_interactive, non_interactive
from .core.labels import generated_records, project_labels, section_item
from .core.session import MAX_EXPLICIT_NUMBERS, _RANGE_IN_TEXT, Session, bar_selection, canonical_selection, parse_selection

__all__ = [
    "AUTOSTART",
    "CALL_TIMEOUT_S",
    "GEO_TOL",
    "INTEROP_GLOB",
    "MAX_EXPLICIT_NUMBERS",
    "READ_ONLY",
    "STARTING_MESSAGE",
    "STARTUP_GRACE_S",
    "Session",
    "bar_ends",
    "bar_local_z",
    "bar_selection",
    "canonical_selection",
    "create_application",
    "enum_name",
    "generated_records",
    "interop_path",
    "is_column",
    "non_interactive",
    "num",
    "on_robot",
    "page",
    "parse_selection",
    "project_labels",
    "robot_pids",
    "robot_process_count",
    "robot_starting",
    "section_item",
    "window",
]
