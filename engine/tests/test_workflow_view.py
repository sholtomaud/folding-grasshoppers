"""The Workflow tab (#35): the job's steps with done, current and next.

A built-in JSON view shows the project's status and every step of its job
workflow: who did it (Claude or a person) and when, manual steps that can be
ticked in place, and gates with why they do or don't pass, in plain words.
"""

import pytest

from cardboard_engine.design import DesignSession
from tests.test_job_workflow import pitched, run


@pytest.fixture
def session(tmp_path):
    s = DesignSession(home=str(tmp_path))
    for key, value in (("sheet_price", 12.5), ("machine_rate", 60), ("labour_rate", 50),
                       ("assembly_minutes_per_part", 2), ("client_name", "Acme Events")):
        s.settings.set(key, value, scope="project", set_by="test")
    return s


def steps(session):
    return session.views.render("workflow")["data"]["job.steps"]


def test_the_workflow_view_is_built_in_and_binds_the_job(session):
    assert any(v["id"] == "workflow" for v in session.views.listing())
    data = session.views.render("workflow")["data"]
    assert data["job.status"] == "Lead" and data["job.next"] == "Brief"
    rows = data["job.steps"]
    assert {"stage", "id", "title", "kind", "done", "by", "at", "message", "state", "tickable"} <= set(rows[0])


def test_each_step_says_who_did_it_and_when(session):
    pitched(session)
    rows = {r["title"]: r for r in steps(session)}
    assert rows["Write the brief"]["by"] == "Claude" and rows["Write the brief"]["at"]
    assert rows["Pitch sent to the client"]["by"] == "Tobias"
    assert rows["Client approved"]["state"] == "next" and rows["Client approved"]["tickable"]
    assert rows["Write the brief"]["state"] == "done"
    assert not rows["Every brief check passes"]["tickable"], "a gate is never ticked"
    assert rows["Board ordered"]["state"] == "later"


def test_ticking_board_ordered_records_the_person_and_moves_on(session):
    pitched(session)
    session.tick_step("Client approved", by="Tobias")
    run(session, "issue_quote")
    run(session, "export_cut_files")
    assert session.job_status()["status"] == "Production files"
    session.tick_step("board_ordered", by="Sam")
    session.tick_step("Parts cut", by="Sam")
    rows = {r["title"]: r for r in steps(session)}
    assert rows["Board ordered"]["by"] == "Sam" and rows["Board ordered"]["at"]
    assert session.views.render("workflow")["data"]["job.status"] == "Cut"


def test_a_blocked_gate_says_why_in_plain_words(session):
    pitched(session, height=1100)
    session.tick_step("Client approved", by="Tobias")
    rows = {r["title"]: r for r in steps(session)}
    gate = rows["Every brief check passes"]
    assert gate["state"] == "blocked"
    assert gate["message"].startswith("Brief check failed") and "Height" in gate["message"]
    assert rows["A quote has been issued"]["message"] == "No quote has been issued yet (issue_quote)"
