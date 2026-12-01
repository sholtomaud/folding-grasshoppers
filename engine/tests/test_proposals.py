"""Proposals (#32): Claude proposes, the designer accepts, edits or rejects.

One propose tool covers every change to the configurable layer (a formula, a
view, a setting, a workflow, a part operation) and design changes such as
"7 ribs instead of 5". The engine checks a proposal when it is made, so the
card shows what changes, why, and whether its worked example passes. Nothing
changes until the designer accepts. Accepted and rejected proposals are kept
in the project's proposals/ folder.
"""

import json
import os

import pytest

from cardboard_engine.design import DesignSession
from cardboard_engine.views import VIEW_SCHEMA

GLUE = {"key": "glue", "label": "Glue", "expr": "joints.count * 0.15", "unit": "AUD",
        "example": {"inputs": {"joints.count": 40}, "expected": 6.0}}


@pytest.fixture
def session(tmp_path):
    return DesignSession(home=str(tmp_path))


def run(session, tool_name, **args):
    r = session.run_tool(tool_name, args)
    assert not r.is_error, r.text
    return r


def keys(session):
    return {f["key"] for f in session.formulas.all()}


def test_a_proposed_formula_shows_its_example_passing_and_accept_adds_it(session):
    r = run(session, "propose", kind="formula", change=GLUE,
            why="You added glue by hand on three projects.")
    p = r.proposal
    assert p["id"] == "P-0001" and p["status"] == "open"
    assert p["check"]["ok"] and "6" in p["check"]["message"]
    assert p["before"] is None and p["after"]["expr"] == "joints.count * 0.15"
    assert "glue" not in keys(session), "nothing changes before acceptance"
    assert "P-0001" in r.text
    out = session.accept_proposal("P-0001", accepted_by="Tobias")
    assert out["status"] == "accepted" and out["decided_by"] == "Tobias" and out["decided_at"]
    assert "glue" in keys(session)
    glue = next(f for f in session.formulas.all() if f["key"] == "glue")
    assert glue["set_by"] == "Tobias"


def test_a_proposed_formula_whose_example_fails_cannot_be_accepted(session):
    bad = {**GLUE, "example": {"inputs": {"joints.count": 40}, "expected": 7.0}}
    p = run(session, "propose", kind="formula", change=bad, why="Glue costs.").proposal
    assert not p["check"]["ok"] and "6" in p["check"]["message"]
    with pytest.raises(ValueError) as e:
        session.accept_proposal(p["id"], accepted_by="Tobias")
    assert "6" in str(e.value)
    assert "glue" not in keys(session)
    assert session.proposal(p["id"])["status"] == "open"


def test_reject_leaves_everything_unchanged_and_records_the_reason(session):
    p = run(session, "propose", kind="formula", change=GLUE, why="Glue costs.").proposal
    before = json.dumps(session.formulas.all(), sort_keys=True)
    out = session.reject_proposal(p["id"], reason="We buy glue per job", rejected_by="Tobias")
    assert out["status"] == "rejected" and out["reason"] == "We buy glue per job"
    assert json.dumps(session.formulas.all(), sort_keys=True) == before
    with pytest.raises(ValueError):
        session.accept_proposal(p["id"], accepted_by="Tobias")


def test_edit_then_accept_applies_the_edited_change(session):
    p = run(session, "propose", kind="formula", change=GLUE, why="Glue costs.").proposal
    edited = {**GLUE, "expr": "joints.count * 0.2", "example": {"inputs": {"joints.count": 40}, "expected": 8.0}}
    out = session.accept_proposal(p["id"], accepted_by="Tobias", change=edited)
    assert out["edited"] and out["status"] == "accepted"
    glue = next(f for f in session.formulas.all() if f["key"] == "glue")
    assert glue["expr"] == "joints.count * 0.2"


def test_a_design_change_runs_its_tool_on_accept(session):
    run(session, "create_shape", shape="box", width_mm=300, depth_mm=300, height_mm=300)
    run(session, "waffle_slice", x_ribs=5, y_ribs=5)
    p = run(session, "propose", kind="design", why="7 ribs hold the top better.",
            change={"tool": "waffle_slice", "input": {"x_ribs": 7, "y_ribs": 7}}).proposal
    assert p["check"]["ok"]
    assert session.recipe["method"]["input"]["x_ribs"] == 5
    session.accept_proposal(p["id"], accepted_by="Tobias")
    assert session.recipe["method"]["input"]["x_ribs"] == 7


def test_a_design_change_must_name_a_design_tool(session):
    for change in ({"tool": "propose", "input": {}}, {"tool": "rm", "input": {}},
                   {"tool": "waffle_slice", "input": {"x_ribs": "lots"}}):
        p = run(session, "propose", kind="design", change=change, why="x").proposal
        assert not p["check"]["ok"]


def test_views_settings_and_workflows_can_be_proposed(session):
    view = {"schema": VIEW_SCHEMA, "id": "glue", "title": "Glue", "blocks": [{"type": "text", "text": "Hi"}]}
    p1 = run(session, "propose", kind="view", change=view, scope="all", why="A tab for glue.").proposal
    p2 = run(session, "propose", kind="setting", change={"key": "sheet_price", "value": 38.5},
             why="The new rate card.").proposal
    steps = [{"title": "Shape", "tools": ["create_shape"], "instructions": "Make it."}]
    p3 = run(session, "propose", kind="workflow", change={"name": "Quick", "steps": steps},
             why="A faster start.").proposal
    assert all(p["check"]["ok"] for p in (p1, p2, p3)), [p1["check"], p2["check"], p3["check"]]
    assert session.views.get("glue") is None and session.workflows.get("Quick") is None
    for p in (p1, p2, p3):
        session.accept_proposal(p["id"], accepted_by="Sam")
    assert session.views.get("glue")["title"] == "Glue"
    assert session.settings.resolve("sheet_price")["value"] == 38.5
    assert session.workflows.get("Quick") is not None
    assert session.config_history("views/glue.json", scope="all")[-1]["set_by"] == "Sam"


def test_a_setting_change_shows_before_and_after(session):
    session.settings.set("sheet_price", 30, scope="project", set_by="Sam")
    p = run(session, "propose", kind="setting", change={"key": "sheet_price", "value": 38.5},
            why="New rate card.").proposal
    assert p["before"]["value"] == 30 and p["after"]["value"] == 38.5


def test_an_unknown_kind_is_refused(session):
    r = session.run_tool("propose", {"kind": "shell", "change": {}, "why": "x"})
    assert r.is_error and "formula" in r.text


def test_proposals_are_kept_in_the_project_folder_and_reopen(session, tmp_path):
    run(session, "create_shape", shape="box", width_mm=100, depth_mm=100, height_mm=100)
    a = run(session, "propose", kind="formula", change=GLUE, why="Glue costs.").proposal
    b = run(session, "propose", kind="setting", change={"key": "sheet_price", "value": 12}, why="x").proposal
    folder = session.save_project(name="Props")["folder"]
    session.accept_proposal(a["id"], accepted_by="Tobias")
    session.reject_proposal(b["id"], reason="Too cheap", rejected_by="Tobias")
    for p, status in ((a, "accepted"), (b, "rejected")):
        with open(os.path.join(folder, "proposals", p["id"] + ".json"), encoding="utf-8") as fh:
            assert json.load(fh)["status"] == status
    session.save_project(name="Props")
    fresh = DesignSession(home=str(tmp_path))
    fresh.open_project(folder)
    assert [(p["id"], p["status"]) for p in fresh.proposals] == [(a["id"], "accepted"), (b["id"], "rejected")]
    c = run(fresh, "propose", kind="formula", change={**GLUE, "key": "tape"}, why="x").proposal
    assert c["id"] == "P-0003"


def test_the_app_lists_accepts_and_rejects(client, app, tmp_path):
    s = app.config["DESIGN"]
    r = client.post("/api/design/tool", json={"name": "propose", "input": {
        "kind": "formula", "change": GLUE, "why": "Glue costs."}})
    body = r.get_json()
    assert not body["is_error"] and body["proposal"]["id"] == "P-0001"
    assert client.get("/api/proposals").get_json()["proposals"][0]["status"] == "open"
    r = client.post("/api/proposals/P-0001/accept", json={"by": "Tobias"})
    assert r.status_code == 200 and r.get_json()["status"] == "accepted"
    assert "glue" in keys(s)
    run(s, "propose", kind="formula", change={**GLUE, "key": "tape"}, why="x")
    r = client.post("/api/proposals/P-0002/reject", json={"by": "Tobias", "reason": "No"})
    assert r.get_json()["status"] == "rejected"
    r = client.post("/api/proposals/P-0002/accept", json={"by": "Tobias"})
    assert r.status_code == 422
    assert client.post("/api/proposals/P-0099/accept", json={}).status_code == 404
