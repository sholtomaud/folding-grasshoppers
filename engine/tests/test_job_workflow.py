"""Project workflows with manual steps, gates and a status (#33).

A job workflow covers the whole job, Lead to Paid. Each stage is reached when
its steps are done: Claude steps (done when one of their tools has run),
manual steps (a person ticks them, with who and when) and gates (checks that
must pass, such as every brief check). The last stage reached is the
project's status, saved in the project and listed with it.
"""

import json
import os

import pytest

from cardboard_engine import jobflow as jf
from cardboard_engine.design import DesignSession

STAGES = ["Lead", "Brief", "Concepts", "Pitched", "Approved", "Production files", "Cut", "Assembled",
          "Delivered", "Invoiced", "Paid"]


@pytest.fixture
def session(tmp_path):
    s = DesignSession(home=str(tmp_path))
    for key, value in (("sheet_price", 12.5), ("machine_rate", 60), ("labour_rate", 50),
                       ("assembly_minutes_per_part", 2), ("client_name", "Acme Events")):
        s.settings.set(key, value, scope="project", set_by="test")
    return s


def run(session, tool_name, **args):
    r = session.run_tool(tool_name, args)
    assert not r.is_error, r.text
    return r.text


def box(session, height=300):
    run(session, "create_shape", shape="box", width_mm=300, depth_mm=300, height_mm=height)
    run(session, "waffle_slice", x_ribs=3, y_ribs=3)
    run(session, "nest_sheets", sheet_width_mm=1200, sheet_height_mm=800)
    run(session, "estimate_cost")


def pitched(session, height=300):
    run(session, "set_brief", values={"max_height_mm": 1000})
    box(session, height)
    run(session, "freeze_concept")
    run(session, "export_pitch", descriptions={"A": "A box."})
    session.tick_step("pitch sent to the client", by="Tobias")


def test_the_standard_job_runs_lead_to_paid():
    assert [s["name"] for s in jf.STANDARD_JOB["stages"]] == STAGES
    assert jf.validate(jf.STANDARD_JOB, tools=None)["name"] == jf.STANDARD_JOB["name"]


def test_a_new_project_is_a_lead(session):
    st = session.job_status()
    assert st["status"] == "Lead" and st["next"] == "Brief"


def test_claude_steps_are_done_when_their_tools_run(session):
    run(session, "set_brief", values={"max_height_mm": 1000})
    assert session.job_status()["status"] == "Brief"
    box(session)
    run(session, "freeze_concept")
    assert session.job_status()["status"] == "Concepts"


def test_ticking_client_approved_moves_a_pitched_project_to_approved(session):
    pitched(session)
    st = session.job_status()
    assert st["status"] == "Pitched"
    session.tick_step("Client approved", by="Tobias")
    st = session.job_status()
    assert st["status"] == "Approved"
    step = next(s for stage in st["stages"] for s in stage["steps"] if s["label"] == "Client approved")
    assert step["done"] and step["by"] == "Tobias" and step["at"]


def test_the_production_files_gate_says_which_brief_check_fails(session):
    pitched(session, height=1100)  # taller than the 1000 mm limit
    session.tick_step("Client approved", by="Tobias")
    run(session, "issue_quote")
    run(session, "export_cut_files")
    st = session.job_status()
    assert st["status"] == "Approved"
    stage = next(s for s in st["stages"] if s["name"] == "Production files")
    gate = next(s for s in stage["steps"] if s["kind"] == "gate" and s["check"] == "brief_passes")
    assert not gate["done"] and "height" in gate["message"].lower()
    with pytest.raises(ValueError) as e:
        session.tick_step(gate["id"], by="Tobias")
    assert "height" in str(e.value).lower()
    # Fix the design: the gate passes and the project moves on.
    box(session, height=300)
    run(session, "issue_quote")
    assert session.job_status()["status"] == "Production files"


def test_unticking_and_unknown_steps(session):
    pitched(session)
    session.tick_step("Client approved", by="Tobias")
    session.tick_step("client approved", by="Tobias", done=False)
    assert session.job_status()["status"] == "Pitched"
    with pytest.raises(ValueError) as e:
        session.tick_step("Board delivered by drone", by="Tobias")
    assert "Board ordered" in str(e.value)


def test_the_tools_show_the_status_and_tick(session):
    pitched(session)
    text = run(session, "job_status")
    assert "Pitched" in text and "Client approved" in text
    text = run(session, "tick_step", step="Client approved")
    assert "Approved" in text
    st = session.job_status()
    step = next(s for stage in st["stages"] for s in stage["steps"] if s["label"] == "Client approved")
    assert "Claude" in step["by"]


def test_the_status_is_saved_and_reopened(session, tmp_path):
    pitched(session)
    session.tick_step("Client approved", by="Tobias")
    folder = session.save_project(name="Acme Expo")["folder"]
    with open(os.path.join(folder, "project.json"), encoding="utf-8") as fh:
        assert json.load(fh)["status"] == "Approved"
    assert os.path.isfile(os.path.join(folder, jf.JOB_FILE))
    fresh = DesignSession(home=str(tmp_path))
    fresh.open_project(folder)
    assert fresh.job_status()["status"] == "Approved"


def test_the_project_list_filters_by_status(session, tmp_path):
    box(session)
    session.save_project(name="Early")
    pitched(session)
    session.tick_step("Client approved", by="Tobias")
    session.save_project(name="Won")
    every = {p["name"]: p["status"] for p in session.list_projects()}
    assert every["Won"] == "Approved" and every["Early"] in ("Lead", "Brief")
    assert [p["name"] for p in session.list_projects(status="Approved")] == ["Won"]
    assert session.list_projects(status="Paid") == []


def test_a_job_workflow_is_checked(session):
    with pytest.raises(jf.JobError):
        jf.validate({"name": "X", "stages": [{"name": "A", "steps": [{"kind": "gate", "label": "G",
                                                                      "check": "always_true"}]}]}, tools=None)
    with pytest.raises(jf.JobError):
        jf.validate({"name": "X", "stages": [{"name": "A", "steps": [{"kind": "claude", "label": "C",
                                                                      "tools": ["rm_rf"]}]}]},
                    tools={"create_shape"})
    with pytest.raises(jf.JobError):
        jf.validate({"name": "X", "stages": [{"name": "A", "steps": []}, {"name": "a", "steps": []}]}, tools=None)


def test_a_job_workflow_can_be_proposed_and_used(session):
    short = {"name": "Quick job", "stages": [
        {"name": "Lead", "steps": []},
        {"name": "Made", "steps": [{"kind": "manual", "label": "Built"}]},
        {"name": "Paid", "steps": [{"kind": "manual", "label": "Paid"}]}]}
    r = session.run_tool("propose", {"kind": "job_workflow", "change": short, "why": "Small jobs skip the pitch."})
    assert not r.is_error and r.proposal["check"]["ok"], r.text
    session.accept_proposal(r.proposal["id"], accepted_by="Tobias")
    run(session, "use_job_workflow", name="Quick job")
    session.tick_step("Built", by="Tobias")
    assert session.job_status()["status"] == "Made"
    assert session.config_history("job-workflows/Quick job.json")[-1]["set_by"] == "Tobias"


def test_the_app_reads_and_ticks(client, app, tmp_path):
    s = app.config["DESIGN"]
    r = client.get("/api/job")
    assert r.status_code == 200 and r.get_json()["status"] == "Lead"
    r = client.post("/api/job/tick", json={"step": "Client approved", "by": "Sam"})
    assert r.status_code == 200, r.get_json()
    step = next(x for st in r.get_json()["stages"] for x in st["steps"] if x["label"] == "Client approved")
    assert step["by"] == "Sam" and step["done"]
    assert client.post("/api/job/tick", json={"step": "nope", "by": "Sam"}).status_code == 422
    assert client.get("/api/projects", query_string={"status": "Paid"}).get_json()["projects"] == []
    assert s.job_status()["status"] == "Lead"
