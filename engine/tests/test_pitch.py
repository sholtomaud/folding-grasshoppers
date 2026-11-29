"""Pitch PDF (#48): one page per concept, plus a cover.

export_pitch writes pitch/<client> pitch <date>.pdf: a cover, then for each
concept a picture of its model, the description Claude wrote, its key sizes,
the brief checks and the engine's price. Exporting freezes the versions it
shows (a concept that has not changed since its last frozen version keeps
it), and exporting again after a change makes new versions and a new PDF,
leaving the earlier one in place.
"""

import datetime
import json
import os
import re

import pytest

from cardboard_engine.design import DesignSession
from cardboard_engine.pdf import pdf_text
from tests.test_concepts import run, three_concepts

DESCRIPTIONS = {"A": "Interlocking ribs, light and quick to build.",
                "B": "Solid stacked layers, very faithful to the form.",
                "C": "A folded shell that packs flat."}


@pytest.fixture
def session(tmp_path):
    s = DesignSession(home=str(tmp_path))
    for key, value in (("sheet_price", 12.5), ("machine_rate", 60), ("labour_rate", 50),
                       ("assembly_minutes_per_part", 2), ("client_name", "Acme Events")):
        s.settings.set(key, value, scope="project", set_by="test")
    return s


def pdfs(folder):
    d = os.path.join(folder, "pitch")
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def test_a_pitch_has_a_cover_and_a_page_per_concept_with_frozen_prices(session):
    three_concepts(session)
    run(session, "set_brief", values={"max_height_mm": 1000})
    folder = session.save_project(name="Acme Expo")["folder"]
    text = run(session, "export_pitch", descriptions=DESCRIPTIONS)
    today = datetime.date.today().isoformat()
    name = f"Acme Events pitch {today}.pdf"
    assert name in text
    assert pdfs(folder) == [name]
    with open(os.path.join(folder, "pitch", name), "rb") as fh:
        data = fh.read()
    assert data.startswith(b"%PDF-1.4")
    assert data.count(b"/Type /Page ") == 4, "a cover and three concept pages"
    words = pdf_text(data)
    assert "Acme Events" in words
    for c in session.concepts:
        assert len(c["versions"]) == 1, "exporting froze the version it shows"
        v = c["versions"][0]
        quote = json.loads(v["files"]["estimate/quote.json"])
        assert f"{quote['total']:,.2f}" in words
        assert f"{c['name']} v1" in words
    for d in DESCRIPTIONS.values():
        assert d in words
    assert "Height" in words, "the brief checks are on the pages"
    assert re.search(r"350 x 350 x 300 mm", words), "key sizes"


def test_exporting_again_after_a_change_makes_new_versions_and_keeps_the_old_pdf(session):
    three_concepts(session)
    folder = session.save_project(name="Acme Expo")["folder"]
    run(session, "export_pitch", descriptions=DESCRIPTIONS)
    first = pdfs(folder)
    with open(os.path.join(folder, "pitch", first[0]), "rb") as fh:
        before = fh.read()
    run(session, "switch_concept", name="A")
    run(session, "waffle_slice", x_ribs=6, y_ribs=6, thickness_mm=6)
    run(session, "nest_sheets", sheet_width_mm=1200, sheet_height_mm=800)
    run(session, "estimate_cost")
    text = run(session, "export_pitch", descriptions=DESCRIPTIONS)
    now = pdfs(folder)
    assert len(now) == 2 and first[0] in now
    with open(os.path.join(folder, "pitch", first[0]), "rb") as fh:
        assert fh.read() == before
    assert [len(c["versions"]) for c in session.concepts] == [2, 1, 1], "only the changed concept got a new version"
    assert "Concept A v2" in text


def test_pitches_are_kept_with_the_project(session, tmp_path):
    three_concepts(session)
    run(session, "export_pitch", descriptions=DESCRIPTIONS)
    folder = session.save_project(name="Acme Expo")["folder"]
    assert len(pdfs(folder)) == 1
    fresh = DesignSession(home=str(tmp_path))
    fresh.open_project(folder)
    assert [p["path"] for p in fresh.pitches] == [p["path"] for p in session.pitches]
    fresh.save_project(name="Acme Expo")
    assert len(pdfs(folder)) == 1, "saving again keeps the pitch"


def test_a_pitch_needs_a_model_and_takes_known_concepts(session):
    r = session.run_tool("export_pitch", {})
    assert r.is_error and "model" in r.text
    three_concepts(session)
    r = session.run_tool("export_pitch", {"descriptions": {"Z": "nope"}})
    assert r.is_error and "Z" in r.text


def test_a_design_without_concepts_pitches_as_concept_a(session):
    run(session, "create_shape", shape="box", width_mm=200, depth_mm=200, height_mm=200)
    run(session, "waffle_slice", x_ribs=3, y_ribs=3)
    run(session, "export_pitch", descriptions={"A": "A simple box."})
    assert [c["name"] for c in session.concepts] == ["Concept A"]
    assert session.pitches and session.pitches[0]["data"].count(b"/Type /Page ") == 2
