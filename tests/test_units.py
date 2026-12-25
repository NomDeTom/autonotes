"""Pure functions: names, versions, document types, card corrections, the test PDFs themselves."""
from pathlib import Path

import pytest

import pdfgen
from autonotes import corrections, doctypes
from autonotes.file_pdfs import clean_name, family_key, filed_folder, version_of


@pytest.mark.parametrize("stem, clean", [
    ("2410121637_XySemi-XB3306D_C2759992", "XySemi-XB3306D"),   # LCSC timestamp and part code
    ("CH334DS1 (3)", "CH334DS1"),                               # browser duplicate suffix
    ("LR2021_V1.1_DS", "LR2021_DS_V1.1"),                       # type before version
    ("61979758LR2021 datasheet", "LR2021_DS"),                  # download ID, "datasheet"
    ("tps55287 Rev2.1", "tps55287_V2.1"),
])
def test_clean_name(stem, clean):
    assert clean_name(stem) == clean


def test_versions_and_families():
    assert version_of("LR2021_DS_V1.1") == (1, 1)
    assert version_of("LR2021_DS") is None
    assert family_key("LR2021_DS_V1.1") == family_key("LR2021_V2.2_DS")


def test_filed_folder_ignores_case(tmp_path):
    (tmp_path / "Library" / "ina219").mkdir(parents=True)
    assert filed_folder(tmp_path, "INA219").name == "ina219"
    assert filed_folder(tmp_path, "INA226") is None


@pytest.mark.parametrize("name, page1, kind", [
    ("TSTB1234_UM_V1.0.pdf", "", "user_manual"),
    ("AN1200_22.pdf", "", "app_note"),
    ("whatever.pdf", "Application Note\nChoosing an inductor", "app_note"),
    ("TSTB1234.pdf", "TSTB1234\n3-A buck converter", "datasheet"),
])
def test_doc_type(name, page1, kind):
    assert doctypes.detect(Path(name), page1)[0] == kind


def test_doc_type_override_wins():
    assert doctypes.detect(Path("TSTB1234_UM.pdf"), "", "errata") == ("errata", "set by a person")


def test_frontmatter_and_fix_list():
    card = ("---\npart: \"TSTB1234\"\npages: 2\nfix:\n  - product_type = converter\n"
            "  - parts = TSTB1234, TSTB1234A\n  - colour = red\n---\n# body\n")
    props = corrections.parse_frontmatter(card)
    assert props["pages"] == 2 and props["part"] == "TSTB1234"
    fixes, problems = corrections.read(props)
    assert fixes == {"product_type": "converter", "parts": ["TSTB1234", "TSTB1234A"]}
    assert len(problems) == 1 and "colour" in problems[0]


def test_fix_rejects_unknown_doc_type():
    fixes, problems = corrections.read({"fix": ["doc_type = brochure"]})
    assert fixes == {} and problems


def test_generated_pdf_reads(tmp_path):
    import pdfplumber
    import pypdf
    pdf = pdfgen.write_pdf(tmp_path / "t.pdf", pdfgen.buck_datasheet(), "t")
    assert "Synchronous Buck Converter" in pypdf.PdfReader(str(pdf)).pages[0].extract_text()
    with pdfplumber.open(pdf) as doc:
        table = doc.pages[1].extract_tables()[0]
    assert table[0][:2] == ["PARAMETER", "SYMBOL"] and table[3][:2] == ["Feedback voltage", "VFB"]


@pytest.mark.parametrize("comment", ["<!-- image hidden -->", "<!-- image\nhidden -->", "<!-- image hidden --!>"])
def test_comments_are_not_compared(comment):
    from autonotes import sidecars
    assert sidecars._tokens(f"Input voltage {comment} range") == {"input", "voltage", "range"}
