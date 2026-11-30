"""The locked core's contract with the configurable layer (#31).

Views, formulas, settings, workflows and part operations are data that change
in the app. They are checked against what this module lists: the schema
versions, the registered actions, the view blocks, the formula functions, the
setting types and the geometry primitives. A change to any of these is a core
change: ``tests/test_core_lock.py`` pins them, and that test is sealed by the
proof lock, so changing the core needs a reviewed PR with the allow-test-change
label.
"""

from typing import Any, Dict

from . import brief, formulas, operations, settings, views, workflow
from .server import BIND_HOST

# Where the engine listens and the only host the app sends data to.
ENGINE_HOST = BIND_HOST
NETWORK_HOSTS = ("api.anthropic.com",)


def describe() -> Dict[str, Any]:
    """Everything the configurable layer may name, as plain JSON."""
    return {
        "schemas": {
            "view": views.VIEW_SCHEMA,
            "formulas": formulas.FORMULAS_SCHEMA,
            "settings": settings.SETTINGS_SCHEMA,
            "workflow": workflow.WORKFLOW_SCHEMA,
            "operation": operations.OPERATION_SCHEMA,
            "operations": operations.OPERATIONS_SCHEMA,
            "brief": brief.BRIEF_SCHEMA,
        },
        "actions": sorted(views.ACTIONS),
        "view_blocks": {t: sorted(allowed) for t, (allowed, _, _) in sorted(views.BLOCK_TYPES.items())},
        "formula_functions": sorted(formulas.FUNCTIONS),
        "formula_roles": list(formulas.ROLES),
        "setting_types": list(settings.TYPES),
        "setting_layers": list(settings.LAYERS),
        "operation_targets": list(operations.TARGETS),
        "operation_combines": list(operations.COMBINES),
        "operation_profiles": {k: list(v) for k, v in sorted(operations.PROFILES.items())},
        "operation_placement": {"edge": list(operations.EDGE_PLACE), "part": list(operations.PART_PLACE)},
        "operation_fields": list(operations.BOARD) + list(operations.TARGET_FIELDS),
        "engine_host": ENGINE_HOST,
        "network_hosts": list(NETWORK_HOSTS),
    }
