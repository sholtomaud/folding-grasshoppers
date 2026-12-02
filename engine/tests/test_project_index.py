"""Storage (#36): the project files are the truth; the project list is an index of them.

The index lists each saved project's name, status, client and quote total. It
is only a cache: it is built from the files in the projects location, picks
up a file edited by hand (or by a sync) the next time the list is read, can
be deleted at any time and comes back the same, and nothing writes to it but
the indexer.
"""

import json
import os
import time

import pytest

from cardboard_engine import project_index as pi
from cardboard_engine.design import DesignSession
from tests.test_job_workflow import box, pitched


@pytest.fixture
def session(tmp_path):
    s = DesignSession(home=str(tmp_path))
    for key, value in (("sheet_price", 12.5), ("machine_rate", 60), ("labour_rate", 50),
                       ("assembly_minutes_per_part", 2), ("client_name", "Acme Events")):
        s.settings.set(key, value, scope="project", set_by="test")
    return s


def two_projects(session):
    box(session)
    early = session.save_project(name="Early")["folder"]
    pitched(session)
    session.tick_step("Client approved", by="Tobias")
    won = session.save_project(name="Won")["folder"]
    return early, won


def rows(session, **kw):
    return {p["name"]: p for p in session.list_projects(**kw)}


def test_the_list_carries_status_client_and_total(session):
    two_projects(session)
    every = rows(session)
    assert every["Won"]["status"] == "Approved" and every["Won"]["client"] == "Acme Events"
    assert every["Won"]["total"] is not None and every["Won"]["currency"]
    assert [p["name"] for p in session.list_projects(status="approved")] == ["Won"]


def test_editing_settings_json_by_hand_shows_in_the_list(session):
    early, _ = two_projects(session)
    assert rows(session)["Early"]["client"] == "Acme Events"
    path = os.path.join(early, "settings.json")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data["values"]["client_name"]["value"] = "Globex"
    time.sleep(0.01)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    start = time.monotonic()
    assert rows(session)["Early"]["client"] == "Globex"
    assert time.monotonic() - start < 1.0


def test_deleting_the_index_rebuilds_the_same_list(session):
    two_projects(session)
    before = session.list_projects()
    path = session.project_index.path
    assert os.path.isfile(path)
    os.remove(path)
    assert session.list_projects() == before
    assert os.path.isfile(path)


def test_a_broken_index_is_rebuilt(session):
    two_projects(session)
    before = session.list_projects()
    with open(session.project_index.path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    assert session.list_projects() == before


def test_the_index_reads_only_unchanged_files_from_the_cache(session, monkeypatch):
    two_projects(session)
    session.list_projects()
    reads = []
    real = pi._read_project
    monkeypatch.setattr(pi, "_read_project", lambda folder: reads.append(folder) or real(folder))
    session.list_projects()
    assert reads == [], "nothing changed, so nothing was read again"


def test_a_removed_project_leaves_the_list(session):
    import shutil

    early, _ = two_projects(session)
    shutil.rmtree(early)
    assert set(rows(session)) == {"Won"}


def test_the_index_is_not_in_any_project_folder(session):
    early, won = two_projects(session)
    session.list_projects()
    for folder in (early, won):
        assert not any(n.startswith("project-index") for n in os.listdir(folder))
    assert not session.project_index.path.startswith(os.path.dirname(early))


def test_the_app_lists_projects(client, app, tmp_path):
    s = app.config["DESIGN"]
    r = client.get("/api/projects")
    assert r.status_code == 200 and r.get_json()["projects"] == []
    assert s.project_index is not None
