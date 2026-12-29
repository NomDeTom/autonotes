"""The whole pipeline on a new vault, as a user runs it: init, drop PDFs in, ingest, check.
Light readers only, so it runs anywhere the package installs."""
import json
import sqlite3

import pdfgen
from conftest import run_cli


def _ingest(env, vault):
    r = run_cli(env, "ingest", "--vault", vault, "--settle", "0")
    return r.stdout + r.stderr


def test_init_makes_a_vault(vault):
    for d in ("Library", "Import files"):
        assert (vault / d).is_dir()
    assert (vault / "autonotes.toml").exists()


def test_ingest_files_and_reads_documents(env, vault):
    inbox = vault / "Import files"
    pdfgen.write_pdf(inbox / "2410121637_TestSemi-TSTB1234_C1234567.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    pdfgen.write_pdf(inbox / "TSTB1234_UM_V1.0.pdf", pdfgen.user_manual(), "UM")
    pdfgen.write_pdf(inbox / "AN-TST-001.pdf", pdfgen.app_note(), "AN")
    _ingest(env, vault)

    assert not list(inbox.glob("*.pdf")), "everything should have been filed"
    ds = vault / "Library" / "TestSemi-TSTB1234"          # distributor prefix and code dropped
    for suffix in (".pdf", ".text.txt", ".data.json", ".md"):
        assert (ds / ("TestSemi-TSTB1234" + suffix)).exists(), suffix

    text = (ds / "TestSemi-TSTB1234.text.txt").read_text(encoding="utf-8")
    assert "=== PAGE 1 ===" in text and "=== PAGE 2 ===" in text
    assert "Feedback voltage" in text

    data = json.loads((ds / "TestSemi-TSTB1234.data.json").read_text(encoding="utf-8"))
    assert data["schema"].startswith("autonotes.data/")
    assert data["document"]["doc_type"] == "datasheet"
    assert data["document"]["pages"] == 2

    um = json.loads((vault / "Library" / "TSTB1234_UM_V1.0" / "TSTB1234_UM_V1.0.data.json")
                    .read_text(encoding="utf-8"))
    assert um["document"]["doc_type"] == "user_manual"
    an = next((vault / "Library").glob("AN*/*.data.json"))
    assert json.loads(an.read_text(encoding="utf-8"))["document"]["doc_type"] == "app_note"

    card = (ds / "TestSemi-TSTB1234.md").read_text(encoding="utf-8")
    assert card.startswith("---\n") and "## Notes" in card

    db = sqlite3.connect(vault / "autonotes.sqlite")
    hits = db.execute("SELECT doc FROM pages WHERE pages MATCH 'quiescent'").fetchall()
    assert ("TestSemi-TSTB1234",) in hits

    run_cli(env, "verify", "--vault", vault)
    assert "Import log.md" in {p.name for p in vault.iterdir()}


def test_duplicates_are_marked_not_filed(env, vault):
    inbox = vault / "Import files"
    pdfgen.write_pdf(inbox / "TSTB1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    same = (vault / "Library" / "TSTB1234" / "TSTB1234.pdf").read_bytes()
    (inbox / "TSTB1234 (1).pdf").write_bytes(same)
    _ingest(env, vault)
    assert (inbox / "DUPLICATE - TSTB1234 (1).pdf").exists()
    assert [p.name for p in (vault / "Library").iterdir()] == ["TSTB1234"]


def test_name_differing_only_in_case_is_held(env, vault):
    """A vault synced to Windows cannot hold Library/ina219 and Library/INA219 side by side."""
    inbox = vault / "Import files"
    pdfgen.write_pdf(inbox / "tstb1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    pdfgen.write_pdf(inbox / "TSTB1234.pdf",
                     pdfgen.buck_datasheet(extra="A different printing with an extra sentence."), "TSTB1234")
    _ingest(env, vault)
    assert sorted(p.name for p in (vault / "Library").iterdir()) == ["tstb1234"]
    assert list(inbox.glob("*TSTB1234.pdf")), "the clashing file stays in the inbox for a person"


def test_card_fix_overrides_extraction(env, vault):
    inbox = vault / "Import files"
    pdfgen.write_pdf(inbox / "TSTB1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    card = vault / "Library" / "TSTB1234" / "TSTB1234.md"
    text = card.read_text(encoding="utf-8")
    card.write_text(text.replace("---\n", "---\nfix:\n  - manufacturer = Test Semiconductor\n", 1),
                    encoding="utf-8")
    _ingest(env, vault)
    data = json.loads((vault / "Library" / "TSTB1234" / "TSTB1234.data.json").read_text(encoding="utf-8"))
    assert data["document"]["manufacturer"] == "Test Semiconductor"
    assert data["document"]["manufacturer_by"] == "card"


def _old(inbox, name, note="An earlier printing with an extra sentence."):
    pdfgen.write_pdf(inbox / name, pdfgen.buck_datasheet(extra=note), "TSTB1234")


def test_review_renamed_superseded_is_filed_as_an_old_version(env, vault):
    inbox, lib = vault / "Import files", vault / "Library"
    pdfgen.write_pdf(inbox / "TSTB1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    current = (lib / "TSTB1234" / "TSTB1234.pdf").read_bytes()
    _old(inbox, "TSTB1234.pdf")
    _ingest(env, vault)
    held = inbox / "REVIEW - TSTB1234.pdf"
    assert held.exists()

    held.rename(inbox / "SUPERSEDED - TSTB1234.pdf")
    _ingest(env, vault)
    assert not list(inbox.glob("*.pdf"))
    old = lib / "SUPERSEDED - TSTB1234"
    assert sorted(p.name for p in old.iterdir()) == ["SUPERSEDED - TSTB1234.md", "SUPERSEDED - TSTB1234.pdf"]
    assert 'superseded_by: "[[TSTB1234]]"' in (old / "SUPERSEDED - TSTB1234.md").read_text(encoding="utf-8")
    assert (lib / "TSTB1234" / "TSTB1234.pdf").read_bytes() == current
    db = sqlite3.connect(vault / "autonotes.sqlite")
    assert not db.execute("SELECT doc FROM pages WHERE doc LIKE 'SUPERSEDED%'").fetchall()
    run_cli(env, "verify", "--vault", vault)

    _old(inbox, "SUPERSEDED - TSTB1234.pdf", "A third printing.")      # the name is taken by now
    _ingest(env, vault)
    assert len(list(lib.glob("SUPERSEDED - TSTB1234_*"))) == 1 and not list(inbox.glob("*.pdf"))


def test_superseded_by_the_newest_of_the_family(env, vault):
    inbox, lib = vault / "Import files", vault / "Library"
    pdfgen.write_pdf(inbox / "TSTB1234_DS_V2.1.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    _old(inbox, "SUPERSEDED - TSTB1234_DS_V1.0.pdf")
    _ingest(env, vault)
    card = lib / "SUPERSEDED - TSTB1234_DS_V1.0" / "SUPERSEDED - TSTB1234_DS_V1.0.md"
    assert "[[TSTB1234_DS_V2.1]]" in card.read_text(encoding="utf-8")


def test_superseded_without_a_current_version_or_identical_to_it(env, vault):
    inbox, lib = vault / "Import files", vault / "Library"
    _old(inbox, "SUPERSEDED - TSTB1234.pdf")
    _ingest(env, vault)
    assert [p.name for p in inbox.glob("*.pdf")] == ["REVIEW - TSTB1234.pdf"] and not list(lib.iterdir())

    pdfgen.write_pdf(inbox / "TSTB1234.pdf", pdfgen.buck_datasheet(), "TSTB1234")
    _ingest(env, vault)
    (inbox / "SUPERSEDED - TSTB1234.pdf").write_bytes((lib / "TSTB1234" / "TSTB1234.pdf").read_bytes())
    _ingest(env, vault)
    assert (inbox / "DUPLICATE - TSTB1234.pdf").exists()
