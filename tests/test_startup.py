"""Start-up voltage: wordings seen on real datasheets, and the look-alikes that are not one."""
import pytest

from autonotes import corrections, startup


def row(parameter, lo=None, typ=None, hi=None, conditions="", unit="V"):
    return {"parameter": parameter, "conditions": conditions, "min": lo, "typ": typ, "max": hi,
            "unit": unit, "page": 5, "extractor": "docling"}


@pytest.mark.parametrize("r, typ, top", [
    (row("Minimuminputvoltageatstartup", hi=0.7), None, 0.7),                       # TLV61220
    (row("Minimum Start-Up Voltage", typ=0.65, hi=0.8), 0.65, 0.8),                 # MCP1640
    (row("Minimum input voltage for startup", lo=5.3), None, 5.3),                  # TPS55160-Q1
    (row("Input voltage range", lo=3.0, hi=16, conditions="for start-up; Vout < 3.0 V"), None, 3.0),
    (row("Regulator input voltage range, cold start", lo=0.8, hi=3.4), None, 0.8),  # nPM2100
])
def test_table_rows(r, typ, top):
    got = startup.from_rows([r])
    assert (got["typ"], got["max"]) == (typ, top)


@pytest.mark.parametrize("r", [
    row("Minimum Input Voltage After Start-Up", typ=0.35),
    row("Supply voltage range (once device has started)", lo=0.9, hi=5),
    row("IN voltage to start charging", typ=3.0, hi=3.15),
    row("Soft startup time", typ=700, unit="us"),
    row("VIN Output voltage pre biased > 0.7V before start-up", lo=0.5, hi=5.5),
])
def test_rows_that_are_not_start_up(r):
    assert startup.from_rows([r]) is None


def test_highest_row_wins():
    name = "Minimum input voltage for start-up"
    assert startup.from_rows([row(name, hi=1.9), row(name, hi=2.0)])["max"] == 2.0


@pytest.mark.parametrize("text, volts", [
    ("1.8-V minimum input voltage for start-up", 1.8),
    ("Minimum input voltage for start-up: 3.0V", 3.0),
    ("Low Start-Up Voltage: 0.65V, typical", 0.65),
    ("1.0V Low Start-up Input Voltage", 1.0),
    ("StartupIntoLoadat0.7VInputVoltage", 0.7),
])
def test_feature_list(text, volts):
    assert startup.from_prose({1: text}) == {"max": volts, "page": 1}


def test_param_only_for_step_up_parts():
    rows = [row("Start-up voltage", hi=1.5)]
    assert startup.param("buck", rows, {}) is None
    assert startup.param("boost", rows, {})["confidence"] == "medium"
    assert startup.param("boost", rows, {1: "Startup Voltage 1.5V at 20mA"})["confidence"] == "high"


def test_card_value_wins():
    fixes, problems = corrections.read({"fix": ["vstart = 0.9 V"]})
    assert (fixes, problems) == ({"vstart": 0.9}, [])
    assert startup.param("boost", [row("Start-up voltage", hi=1.5)], {}, fixes)["max"] == 0.9
    assert corrections.read({"fix": ["vstart = low"]})[1]
