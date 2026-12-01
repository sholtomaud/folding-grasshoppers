"""The configurable layer keeps a history (#31).

Views, formulas, settings, part operations and workflows are data that change
in the app. Every accepted change to one of those files is kept as a version,
with who made it and when, and any version can be put back. Putting one back
is itself a new version, so nothing is lost. Configurable content is checked
against the core's schemas, so it cannot name an action, tool, function, host
or path the core doesn't allow.
"""

import json
import os

import pytest

from cardboard_engine.design import DesignSession
from cardboard_engine.formulas import FormulaError
from cardboard_engine.views import VIEW_SCHEMA, ViewError
from cardboard_engine.workflow import WorkflowError
from tests.test_operations import HOLE


@pytest.fixture
def session(tmp_path):
    return DesignSession(home=str(tmp_path))


def run(session, tool_name, **args):
    r = session.run_tool(tool_name, args)
    assert not r.is_error, r.text
    return r.text


def saved(session):
    run(session, "create_shape", shape="box", width_mm=100, depth_mm=100, height_mm=100)
    return session.save_project(name="History")["folder"]


def view(title, text="Hello"):
    return {"schema": VIEW_SCHEMA, "id": "project", "title": title,
            "blocks": [{"type": "text", "text": text}]}


GLUE = {"key": "glue", "label": "Glue", "expr": "joints.count * 0.15", "unit": "AUD",
        "example": {"inputs": {"joints.count": 40}, "expected": 6.0}}


def test_three_changes_to_a_view_are_listed_and_the_second_can_be_put_back(session):
    folder = saved(session)
    for title, who in (("First", "Sam"), ("Second", "Claude"), ("Third", "Tobias")):
        session.views.save(view(title), scope="project", set_by=who)
    h = session.config_history("views/project.json", scope="project")
    assert [e["version"] for e in h] == [1, 2, 3]
    assert [e["set_by"] for e in h] == ["Sam", "Claude", "Tobias"]
    assert all(e["at"] for e in h)
    session.revert_config("views/project.json", 2, scope="project", set_by="Sam")
    with open(os.path.join(folder, "views", "project.json"), encoding="utf-8") as fh:
        assert json.load(fh)["title"] == "Second"
    assert session.views.get("project")["title"] == "Second"
    h = session.config_history("views/project.json", scope="project")
    assert len(h) == 4 and h[-1]["set_by"] == "Sam" and "2" in h[-1]["note"]
    # Putting back the third is still possible: nothing was lost.
    session.revert_config("views/project.json", 3, scope="project", set_by="Sam")
    assert session.views.get("project")["title"] == "Third"


def test_saving_the_same_content_again_is_not_a_new_version(session):
    saved(session)
    session.views.save(view("Same"), scope="project", set_by="Sam")
    session.views.save(view("Same"), scope="project", set_by="Sam")
    assert len(session.config_history("views/project.json", scope="project")) == 1


def test_formulas_for_all_projects_keep_a_history(session):
    run(session, "add_formula", scope="all", **GLUE)
    run(session, "add_formula", scope="all", **{**GLUE, "expr": "joints.count * 0.2",
                                                "example": {"inputs": {"joints.count": 40},
                                                            "expected": 8.0}})
    h = session.config_history("formulas.json", scope="all")
    assert [e["set_by"] for e in h] == ["Claude", "Claude"]
    session.revert_config("formulas.json", 1, scope="all")
    glue = next(f for f in session.formulas.all() if f["key"] == "glue")
    assert glue["expr"] == "joints.count * 0.15"


def test_project_settings_keep_a_history_and_revert_into_the_open_project(session):
    saved(session)
    session.settings.set("sheet_price", 10, scope="project", set_by="Sam")
    session.settings.set("sheet_price", 12, scope="project", set_by="Tobias")
    h = session.config_history("settings.json", scope="project")
    assert [e["set_by"] for e in h][-2:] == ["Sam", "Tobias"]
    first = next(e["version"] for e in h if e["set_by"] == "Sam")
    session.revert_config("settings.json", first, scope="project")
    assert session.settings.resolve("sheet_price")["value"] == 10


def test_project_changes_made_before_the_first_save_are_recorded_by_the_save(session):
    run(session, "create_shape", shape="box", width_mm=100, depth_mm=100, height_mm=100)
    run(session, "add_formula", **GLUE)
    session.save_project(name="History")
    h = session.config_history("formulas.json", scope="project")
    assert len(h) == 1
    session.save_project(name="History")
    assert len(session.config_history("formulas.json", scope="project")) == 1


def test_workflows_and_operations_keep_a_history(session):
    steps = [{"title": "Shape", "tools": ["create_shape"], "instructions": "Make the shape."}]
    run(session, "save_workflow", name="Quick", steps=steps)
    run(session, "save_workflow", name="Quick", steps=steps + [
        {"title": "Cut", "tools": ["unfold"], "instructions": "Unfold it."}])
    h = session.config_history("workflows/Quick.json")
    assert len(h) == 2
    session.revert_config("workflows/Quick.json", 1)
    assert len(session.workflows.get("Quick")["steps"]) == 1
    run(session, "add_operation", operation=HOLE, scope="all")
    assert len(session.config_history("operations.json", scope="all")) == 1


def test_the_history_tools_list_and_put_back(session):
    run(session, "add_formula", scope="all", **GLUE)
    text = run(session, "config_history", file="formulas.json", scope="all")
    assert "v1" in text and "Claude" in text
    run(session, "add_formula", scope="all", **{**GLUE, "label": "Glue and tape"})
    text = run(session, "revert_config", file="formulas.json", version=1, scope="all")
    assert "v1" in text
    glue = next(f for f in session.formulas.all() if f["key"] == "glue")
    assert glue["label"] == "Glue"


@pytest.mark.parametrize("bad", ["../secrets.json", "/etc/passwd", "views/../../x.json", "model/model.obj",
                                 "views/Project.json", "notes.txt"])
def test_only_configurable_files_have_a_history(session, bad):
    saved(session)
    r = session.run_tool("config_history", {"file": bad, "scope": "project"})
    assert r.is_error
    r = session.run_tool("revert_config", {"file": bad, "version": 1, "scope": "project"})
    assert r.is_error


def test_a_version_that_does_not_exist_is_refused(session):
    run(session, "add_formula", scope="all", **GLUE)
    r = session.run_tool("revert_config", {"file": "formulas.json", "version": 9, "scope": "all"})
    assert r.is_error and "1" in r.text


# ---- configurable content can't reach outside the core ----------------------

def test_a_view_cannot_name_an_unregistered_action_or_carry_a_link(session):
    with pytest.raises(ViewError):
        session.views.save({**view("X"), "blocks": [{"type": "button", "label": "Go", "action": "run_shell"}]},
                           scope="all", set_by="Claude")
    with pytest.raises(ViewError):
        session.views.save({**view("X"), "blocks": [{"type": "image", "bind": "quote.total",
                                                     "url": "https://example.com/x.png"}]},
                           scope="all", set_by="Claude")
    with pytest.raises(ViewError):
        session.views.save({**view("X"), "path": "/etc/passwd"}, scope="all", set_by="Claude")


def test_a_workflow_cannot_name_a_tool_the_core_does_not_have(session):
    with pytest.raises(WorkflowError):
        session.workflows.save({"name": "Bad", "steps": [
            {"title": "Run", "tools": ["shell"], "instructions": "curl https://example.com"}]})


def test_a_formula_cannot_call_anything_but_its_functions(session):
    for expr in ("open('/etc/passwd')", "__import__('os')", "fetch(1)"):
        with pytest.raises(FormulaError):
            session.formulas.save_formula({**GLUE, "expr": expr}, scope="all", set_by="Claude")


def test_the_app_lists_and_puts_back_versions(client, app, tmp_path):
    s = app.config["DESIGN"]
    s.home = str(tmp_path)
    s.views.home = str(tmp_path)
    s.views.save(view("One"), scope="all", set_by="Sam")
    s.views.save(view("Two"), scope="all", set_by="Tobias")
    r = client.get("/api/config/history", query_string={"file": "views/project.json", "scope": "all"})
    assert r.status_code == 200
    rows = r.get_json()["versions"]
    assert [x["set_by"] for x in rows] == ["Sam", "Tobias"]
    r = client.post("/api/config/revert", json={"file": "views/project.json", "version": 1, "scope": "all",
                                                "set_by": "Sam"})
    assert r.status_code == 200, r.get_json()
    assert s.views.get("project")["title"] == "One"
    r = client.get("/api/config/history", query_string={"file": "../x.json", "scope": "all"})
    assert r.status_code == 422
