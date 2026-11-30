"""The locked core (#31): what configurable content may name is pinned here.

Views, formulas, settings, workflows and part operations change in the app and
are checked against the core's schemas, actions, blocks, functions and
primitives (``cardboard_engine.core``). This test pins all of them. It is a
locked test, so a schema change, a new action or a new host fails the proof
gate unless a maintainer labels the PR: a change to the core is a reviewed
change.
"""

from cardboard_engine import core

CORE = {
    "schemas": {
        "view": "cardboardcad.view/1",
        "formulas": "cardboardcad.formulas/1",
        "settings": "cardboardcad.settings/1",
        "workflow": "cardboardcad.workflow/1",
        "operation": "foldtheory.operation/1",
        "operations": "foldtheory.operations/1",
        "brief": "foldtheory.brief/1",
    },
    "actions": ["check_brief", "estimate_cost", "export_cut_files", "freeze_concept", "issue_quote", "nest_sheets",
                "open_diagnostics", "save_project"],
    "view_blocks": {
        "button": ["action", "label"],
        "checklist": ["bind", "title"],
        "cut_sheets": ["height"],
        "field": ["bind", "editable", "label"],
        "image": ["bind", "caption"],
        "model3d": ["height"],
        "section": ["blocks", "collapsed", "title"],
        "settings": ["bind", "editable", "group"],
        "table": ["bind", "columns", "title"],
        "tabs": ["tabs"],
        "text": ["style", "text"],
        "total": ["bind", "label"],
    },
    "formula_functions": ["abs", "avg", "ceil", "count", "floor", "if", "max", "min", "round", "sum"],
    "formula_roles": ["line", "total", "subtotal", "working"],
    "setting_types": ["number", "integer", "currency", "percent", "text", "boolean"],
    "setting_layers": ["default", "workflow", "project", "concept"],
    "operation_targets": ["edge", "part"],
    "operation_combines": ["add", "cut", "score", "etch"],
    "operation_profiles": {
        "arc": ["radius"],
        "barb": ["neck", "neck_length", "head", "head_length"],
        "circle": ["diameter"],
        "polyline": [],
        "rectangle": ["width", "height"],
        "slot": ["length", "width"],
        "tooth": ["neck", "head", "depth"],
    },
    "operation_placement": {"edge": ["at", "every", "count", "margin", "offset", "side"], "part": ["x", "y"]},
    "operation_fields": ["thickness", "clearance", "kerf", "edge_length", "part_width", "part_height"],
    "engine_host": "127.0.0.1",
    "network_hosts": ["api.anthropic.com"],
}


def test_the_core_contract_is_pinned():
    found = core.describe()
    for key in CORE:
        assert found.get(key) == CORE[key], f"the core's {key} changed: that is a core change, see AGENTS.md"
    assert set(found) == set(CORE)


def test_every_registered_action_is_a_tool_the_engine_has():
    from cardboard_engine.design import TOOLS

    names = {t["name"] for t in TOOLS}
    assert set(CORE["actions"]) - {"open_diagnostics"} <= names
