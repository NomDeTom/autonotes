"""Key values a vault defines in autonotes.toml, and a person's card properties in the database."""
import json
import os
import sqlite3
import time

import pdfgen
import pytest
from conftest import run_cli

from autonotes import cards, config, corrections, keyvalues

IQ = {"key": "iq", "unit": "µA", "rows": ["quiescent current"], "not": ["shutdown"],
      "text": ["{value} quiescent current"]}
DOC = {"doc_type": "datasheet", "product_type": "converter", "topology_class": "boost"}


def row(parameter, lo=None, typ=None, hi=None, unit="µA", conditions="", confidence="medium"):
    return {"parameter": parameter, "conditions": conditions, "min": lo, "typ": typ, "max": hi,
            "unit": unit, "page": 5, "extractor": "docling", "confidence": confidence}


@pytest.mark.parametrize("value, unit, to, out", [
    (900, "nA", "µA", 0.9), (0.76, "mA", "uA", 760), (5, "uA", "μA", 5), (1.2, "MHz", "kHz", 1200),
    (250, "mΩ", "Ω", 0.25), (90, "%", "%", 90), (5, "V", "µA", None), (5, "", "µA", None),
    (3, "ms", "µs", 3000), (None, "V", "V", None),
])
def test_convert(value, unit, to, out):
    assert keyvalues.convert(value, unit, to) == out


@pytest.mark.parametrize("bad, why", [
    ({"key": "vin"}, "built-in"), ({"key": "Iq"}, "lower-case"), ({"unit": ""}, "unit"),
    ({"rows": [], "text": []}, "needs"), ({"rows": "quiescent"}, "list"), ({"colour": "red"}, "unknown"),
    ({"pick": "middle"}, "pick"), ({"text": ["no number"]}, "{value}"), ({"rows": ["-"]}, "words"),
    ({"key": "title"}, "already use"),
])
def test_bad_definitions_are_reported_not_used(bad, why):
    good, problems = keyvalues.definitions({"params": [{**IQ, **bad}, {**IQ, "key": "ok"}]})
    assert [g["key"] for g in good] == ["ok"] and why in problems[0]


def test_defined_twice():
    good, problems = keyvalues.definitions({"params": [IQ, IQ]})
    assert len(good) == 1 and "twice" in problems[0]


def test_read_converts_and_filters():
    got = keyvalues.read(IQ, DOC, [row("Quiescentcurrent into VIN", typ=900, hi=1200, unit="nA"),
                                   row("Quiescent current, shutdown", typ=5),
                                   row("Quiescent current", typ=5, unit="V")], {})
    assert (got["min"], got["typ"], got["max"], got["confidence"]) == (None, 0.9, 1.2, "medium")


def test_several_rows_are_flagged_and_picked():
    rows = [row("Quiescent current VIN", typ=0.5), row("Quiescent current VOUT", typ=5)]
    got = keyvalues.read(IQ, DOC, rows, {})
    assert (got["typ"], got["confidence"], got["flags"]) == (5, "low", ["iq_several_rows"])
    assert len(got["readings"]) == 2
    assert keyvalues.read({**IQ, "pick": "min"}, DOC, rows, {})["typ"] == 0.5


@pytest.mark.parametrize("text, value", [
    ("Ultra-low 800-nA quiescent current", 0.8), ("5 µA quiescent current", 5), ("5 V quiescent current", None)])
def test_text(text, value):
    got = keyvalues.read(IQ, DOC, [], {1: text})
    assert (got and got["typ"]) == value


def test_table_and_text_agree():
    assert keyvalues.read(IQ, DOC, [row("Quiescent current", typ=5)], {1: "5 µA quiescent current"})["confidence"] == "high"


def test_limited_to_a_topology():
    rows = [row("Quiescent current", typ=5)]
    assert keyvalues.read({**IQ, "topology": ["buck"]}, DOC, rows, {}) is None
    assert keyvalues.read({**IQ, "product_type": ["converter"]}, DOC, rows, {})
    assert keyvalues.read(IQ, {**DOC, "doc_type": "app_note"}, rows, {}) is None


def test_settings_round_trip():
    import tomllib
    text = config.render_vault_toml({**config.VAULT_DEFAULTS, "params": [IQ]})
    assert tomllib.loads(text)["params"] == [IQ]


def test_fix_takes_a_defined_value():
    assert corrections.read({"fix": ["iq = 5"]}, ["iq"]) == ({"iq": 5.0}, [])
    assert "leave out the unit" in corrections.read({"fix": ["iq = 5 µA"]}, ["iq"])[1][0]
    assert corrections.read({"fix": ["iq = 5"]})[1], "unknown when the vault does not define it"
    got = keyvalues.read(IQ, {**DOC, "corrections": {"iq": 5.0}}, [row("Quiescent current", typ=9)], {})
    assert (got["typ"], got["max"], got["confidence"]) == (None, 5.0, "high"), "a typ above the max goes"


def test_fix_one_figure_at_a_time():
    fixes, problems = corrections.read({"fix": ["iq_typ = 5", "iq_max = 7.5", "iq_note = VOUT side"]}, ["iq"])
    assert not problems
    got = keyvalues.read(IQ, {**DOC, "corrections": fixes}, [], {})
    assert (got["min"], got["typ"], got["max"], got["note"], got["confidence"]) == (None, 5, 7.5, "VOUT side", "high")
    got = keyvalues.read(IQ, {**DOC, "corrections": {"iq_typ": 4.0}}, [row("Quiescent current", typ=9, hi=12)], {})
    assert (got["typ"], got["max"], got["confidence"]) == (4, 12, "medium"), "the datasheet's max stays"
    assert keyvalues.read(IQ, {**DOC, "corrections": {"iq_note": "x"}}, [], {}) is None
    assert corrections.apply({}, fixes) == {"corrections": fixes}, "not written as document fields"


def test_names_that_would_clash():
    good, problems = keyvalues.definitions({"params": [IQ, {**IQ, "key": "iq_max"}]})
    assert len(good) == 1 and "clashes" in problems[0]


@pytest.mark.parametrize("ref, page, note", [
    ("Note 3", "- 3: Measured at VOUT, no load.", "Measured at VOUT, no load."),
    ("Note1", "- 1: 3.3 k\u2126 resistive load.", "3.3 k\u2126 resistive load."),
    ("Note7", "7. Guaranteed by design.", "Guaranteed by design."),
    ("(1)", "(1) This is the static limit. It can be higher (see\nthe application section).",
     "This is the static limit. It can be higher (see the application section)."),
    ("Note 2", "## 2.5V to 22V Input Converter\n2 2.5 3 3.5", None),
])
def test_footnotes(ref, page, note):
    r = row("Quiescent current", typ=5, conditions=f"IOUT = 0 mA {ref}")
    got = keyvalues.read(IQ, DOC, [r], {5: page})
    assert (got["conditions"], got["note"]) == (f"IOUT = 0 mA {ref}", note)


def test_conditions_that_only_repeat_the_parameter():
    assert keyvalues.read(IQ, DOC, [row("Quiescent current", typ=5, conditions="Quiescentcurrent")], {})["conditions"] is None


def _ingest(env, vault):
    return run_cli(env, "ingest", "--vault", vault, "--settle", "0")


def _params(vault):
    db = sqlite3.connect(vault / "autonotes.sqlite")
    return {k: v for k, *v in db.execute("SELECT key, typ, max, unit FROM params")}


def test_whole_life_of_a_definition(env, vault):
    """Added after the document was imported, corrected on the card, then removed."""
    pdfgen.write_pdf(vault / "Import files" / "TSTB1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    folder, toml = vault / "Library" / "TSTB1234", vault / "autonotes.toml"
    card, before = folder / "TSTB1234.md", toml.read_text(encoding="utf-8")
    assert "iq" not in _params(vault)
    # rows as Docling would give them: the light readers find none in the synthetic PDF
    f = folder / "TSTB1234.data.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["spec_rows"] = [row("Quiescent current", typ=0.05, unit="mA", conditions="no load")]
    f.write_text(json.dumps(data), encoding="utf-8")

    toml.write_text(before + '\n[[params]]\nkey = "iq"\nunit = "µA"\nrows = ["quiescent current"]\n', encoding="utf-8")
    dry = run_cli(env, "values", "--vault", vault, "--dry-run").stdout
    assert "TSTB1234" in dry and "iq" not in _params(vault)
    _ingest(env, vault)
    assert _params(vault)["iq"] == [50, None, "µA"]
    assert "iq_typ: 50.0" in card.read_text(encoding="utf-8")
    assert "key values applied" in (vault / "Import log.md").read_text(encoding="utf-8")

    assert "- **iq**: no load" in card.read_text(encoding="utf-8")
    got = sqlite3.connect(vault / "autonotes.sqlite").execute("SELECT conditions FROM params WHERE key = 'iq'")
    assert got.fetchall() == [("no load",)]

    toml.write_text(before, encoding="utf-8")
    _ingest(env, vault)
    assert "iq" not in _params(vault) and "iq_typ" not in card.read_text(encoding="utf-8")


def test_a_persons_property_is_kept_and_searchable(env, vault):
    pdfgen.write_pdf(vault / "Import files" / "TSTB1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    card = vault / "Library" / "TSTB1234" / "TSTB1234.md"
    card.write_text(card.read_text(encoding="utf-8").replace(
        "---\n", "---\nshelf: B4\ntags:\n  - solar\n  - spare\niq_typ: mine\n", 1), encoding="utf-8")
    later = time.time() + 5
    os.utime(card, (later, later))
    _ingest(env, vault)
    db = sqlite3.connect(vault / "autonotes.sqlite")
    got = set(db.execute("SELECT property, value FROM card_properties"))
    assert {("shelf", "B4"), ("tags", "solar"), ("tags", "spare")} <= got
    assert not {p for p, _ in got} & {"vin_min", "topology"}, "only what the person added"

    data = {"document": {"file": "x.pdf"}, "params": [{"key": "iq", "min": None, "typ": 5, "max": 7,
            "unit": "µA", "confidence": "medium", "defined": "vault", "readings": []}]}
    text = cards.render(card, data, card.with_suffix(".pdf"))
    assert "iq_typ: mine" in text and "iq_typ: 5" not in text and "iq_max: 7" in text
