"""
config.py — machine settings and vault settings.

Two files, because a vault syncs between machines and a cache path does not:

  machine   $XDG_CONFIG_HOME/autonotes/config.toml (~/.config/… by default)
              vault = "/path/to/AutoNotes"
              cache_dir = "/path/to/cache"          Docling and parse caches (GBs)
              docling_python = "/path/to/venv/bin/python"
  vault     <vault>/autonotes.toml            travels with the vault; see VAULT_DEFAULTS

Environment variables override the machine file: AUTONOTES_VAULT,
AUTONOTES_CACHE_DIR, DOCLING_PYTHON. A vault without autonotes.toml keeps the settings it
had before the file existed: `.filing-rules.json` for filing rules, INGEST_* for ingest limits.
"""
import copy
import json
import os
import sys
import tomllib
from functools import lru_cache
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
# a source checkout (src/autonotes/ inside the repo); None when installed from a wheel
CHECKOUT = PACKAGE_DIR.parent.parent if PACKAGE_DIR.parent.name == "src" else None
VAULT_FILE = "autonotes.toml"
LEGACY_RULES_FILE = ".filing-rules.json"

VAULT_DEFAULTS = {
    "filing": {
        # first hit wins; `match` tests the file name, `text` tests page 1:
        #   [[filing.rules]]  match = "(?i)^SX1\\d"  folder = "RF/LoRa"
        "rules": [],
    },
    "ingest": {
        "max_pages": 250,          # longer documents are queued for the nightly Docling run
        "settle_seconds": 20,      # a file must stop changing this long before it is filed
        "ocr": True,               # OCR image-only PDFs (needs the [ocr] extra)
    },
    "readers": {
        # readers the pipeline may use, in preference order; see `autonotes doctor`
        "enabled": ["docling", "rapidocr", "pdfplumber", "pypdf", "pdftotext"],
    },
    "enrichment": {
        # folders under the vault holding vendor tables (TI parametric exports, …)
        "folders": ["Parametrics", "Reference Material/TI Parametrics"],
    },
    # key values of the vault's own, beside vin, vout, iout, fsw and vstart; see keyvalues.py:
    #   [[params]]  key = "iq"  unit = "µA"  rows = ["quiescent current"]
    "params": [],
}


def _xdg(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default)


def machine_config_path() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "autonotes" / "config.toml"


@lru_cache(maxsize=1)
def machine() -> dict:
    f = machine_config_path()
    if not f.exists():
        return {}
    try:
        return tomllib.loads(f.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        sys.exit(f"{f}: {e}")


def cache_dir() -> Path:
    """Where Docling and parser caches live: env, machine file, a source checkout's output/,
    else $XDG_CACHE_HOME/autonotes."""
    p = os.environ.get("AUTONOTES_CACHE_DIR") or machine().get("cache_dir")
    if p:
        return Path(p).expanduser()
    if CHECKOUT and (CHECKOUT / "output").is_dir():
        return CHECKOUT / "output"
    return _xdg("XDG_CACHE_HOME", ".cache") / "autonotes"


def docling_python() -> str | None:
    return os.environ.get("DOCLING_PYTHON") or machine().get("docling_python")


def vault_hint() -> str | None:
    return (os.environ.get("AUTONOTES_VAULT")
            or machine().get("vault"))


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def vault(root: Path) -> dict:
    """Settings for the vault at `root` (the folder holding Library/), defaults filled in."""
    f = root / VAULT_FILE
    if f.exists():
        try:
            cfg = _merge(VAULT_DEFAULTS, tomllib.loads(f.read_text(encoding="utf-8")))
        except tomllib.TOMLDecodeError as e:
            sys.exit(f"{f}: {e}")
        cfg["_source"] = str(f)
        return cfg
    cfg = copy.deepcopy(VAULT_DEFAULTS)
    legacy = root / LEGACY_RULES_FILE
    if legacy.exists():
        cfg["filing"]["rules"] = json.loads(legacy.read_text(encoding="utf-8")).get("rules", [])
    ing = cfg["ingest"]
    ing["max_pages"] = int(os.environ.get("INGEST_MAX_PAGES", ing["max_pages"]))
    ing["settle_seconds"] = float(os.environ.get("INGEST_SETTLE_SECONDS", ing["settle_seconds"]))
    ing["ocr"] = os.environ.get("INGEST_OCR", "1" if ing["ocr"] else "0") == "1"
    cfg["_source"] = None
    return cfg


def reader_enabled(cfg: dict, name: str) -> bool:
    return name in cfg["readers"]["enabled"]


def render_vault_toml(cfg: dict) -> str:
    """A autonotes.toml for `cfg` (used by `autonotes init` and `autonotes config migrate`)."""
    q = json.dumps                                        # TOML basic strings are JSON strings
    ing, rd, en = cfg["ingest"], cfg["readers"], cfg["enrichment"]
    lines = [
        "# autonotes settings for this vault; they sync with it. Machine paths (cache,",
        f"# Docling's python) belong in {machine_config_path()} instead.",
        "",
        "[ingest]",
        f"max_pages = {ing['max_pages']}         # longer documents wait for the nightly Docling run",
        f"settle_seconds = {ing['settle_seconds']:g}      # a file must stop changing this long first",
        f"ocr = {'true' if ing['ocr'] else 'false'}               # OCR image-only PDFs (needs the [ocr] extra)",
        "",
        "[readers]",
        "# readers the pipeline may use; `autonotes doctor` shows which are installed",
        f"enabled = [{', '.join(q(r) for r in rd['enabled'])}]",
        "",
        "[enrichment]",
        f"folders = [{', '.join(q(f) for f in en['folders'])}]",
        "",
        "# Filing rules, first hit wins: `match` tests the file name, `text` tests page 1.",
    ]
    for r in cfg["filing"]["rules"]:
        lines += ["", "[[filing.rules]]"] + [f"{k} = {q(v)}" for k, v in r.items()]
    if cfg.get("params"):
        lines += ["", "# Key values of your own, read from every datasheet; see `autonotes values --help`."]
    for p in cfg.get("params") or []:
        lines += ["", "[[params]]"] + [f"{k} = {q(v, ensure_ascii=False)}" for k, v in p.items()]
    return "\n".join(lines) + "\n"
