"""The Concepts tab (#46, part 2): a JSON view comparing the concepts side by side.

Every number in it comes from the engine: each concept's footprint, sheets,
build hours, price and brief checks, and its frozen versions. Its Freeze
button freezes the active concept, and the totals are numbers Claude may
repeat.
"""

import pytest

from cardboard_engine.design import DesignSession
from cardboard_engine.views import ACTIONS
from tests.test_concepts import run, three_concepts


@pytest.fixture
def session(tmp_path):
    s = DesignSession(home=str(tmp_path))
    for key, value in (("sheet_price", 12.5), ("machine_rate", 60), ("labour_rate", 50),
                       ("assembly_minutes_per_part", 2)):
        s.settings.set(key, value, scope="project", set_by="test")
    return s


def test_the_concepts_view_compares_from_the_engine(session):
    three_concepts(session)
    run(session, "freeze_concept", name="A")
    assert "freeze_concept" in ACTIONS
    assert "concepts" in [v["id"] for v in session.views.listing()]
    out = session.views.render("concepts")
    rows = out["data"]["concepts.compare"]
    want = session.compare_concepts()
    assert [r["name"] for r in rows] == ["Concept A", "Concept B", "Concept C"]
    for row, w in zip(rows, want):
        assert row["total"] == w["total"] and row["sheets"] == w["sheets"]
        assert row["footprint"].endswith(" mm")
        assert row["brief"].endswith("fail")
    assert rows[0]["versions"] == "v1" and rows[2]["active"] is True
    versions = out["data"]["concepts.versions"]
    assert versions == [{"concept": "Concept A", "version": 1, "frozen_at": versions[0]["frozen_at"],
                         "total": want[0]["total"], "currency": "AUD", "folder": "concepts/Concept-A/v1"}]


def test_an_empty_project_shows_no_rows(session):
    out = session.views.render("concepts")
    assert out["data"]["concepts.compare"] == [] and out["data"]["concepts.versions"] == []


def test_concept_totals_are_numbers_claude_may_repeat(session):
    three_concepts(session)
    totals = [r["total"] for r in session.compare_concepts()]
    shown = session.numbers()
    for t in totals:
        assert any(abs(float(n.replace(",", "")) - t) < 1e-9 for n in shown if n.replace(",", "").replace(".", "").isdigit())


# ---- the concept strip in the preview ------------------------------------------------


def test_the_preview_has_a_concept_strip_that_switches(client, app, tmp_path):
    s = app.config["DESIGN"]
    s.home = str(tmp_path)
    for key, value in (("sheet_price", 12.5), ("machine_rate", 60)):
        s.settings.set(key, value, scope="project", set_by="test")
    run(s, "create_shape", shape="box", width_mm=200, depth_mm=200, height_mm=200)
    run(s, "new_concept", blank=True)
    run(s, "create_shape", shape="cylinder", width_mm=200, depth_mm=200, height_mm=300)
    items = client.get("/api/design/state").get_json()["concepts"]["items"]
    assert [i["letter"] for i in items] == ["A", "B"]
    r = client.get(items[0]["thumbnail"])
    assert r.status_code == 200 and r.mimetype == "image/svg+xml" and "<svg" in r.get_data(as_text=True)
    assert client.get("/api/design/concepts/Q/thumbnail.svg").status_code == 404
    html = client.get("/preview").get_data(as_text=True)
    assert "concepts" in html and "switch_concept" in html and "thumbnail" in html
    # What the strip's click does:
    r = client.post("/api/design/tool", json={"name": "switch_concept", "input": {"name": "A"}})
    assert not r.get_json()["is_error"]
    assert s.model_name == "box"
