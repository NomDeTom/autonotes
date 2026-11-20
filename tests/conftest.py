"""Shared fixtures. Every test runs against a throwaway vault, config, cache and state directory,
with only the light readers (pdfplumber, pypdf): no Docling, no OCR, nothing from the machine
running the tests."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import pdfgen  # noqa: E402

LIGHT_READERS = '[readers]\nenabled = ["pdfplumber", "pypdf"]\n'


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated environment for in-process calls and subprocesses alike."""
    for var in ("AUTONOTES_VAULT", "DOCLING_PYTHON", "INGEST_MAX_PAGES", "INGEST_OCR"):
        monkeypatch.delenv(var, raising=False)
    values = {
        "XDG_CONFIG_HOME": tmp_path / "config",
        "XDG_CACHE_HOME": tmp_path / "cache",
        "XDG_STATE_HOME": tmp_path / "state",
        "AUTONOTES_CACHE_DIR": tmp_path / "cache" / "autonotes",
        "INGEST_SETTLE_SECONDS": "0",
        "HF_HUB_OFFLINE": "1",
    }
    for k, v in values.items():
        monkeypatch.setenv(k, str(v))
    from autonotes import config
    config.machine.cache_clear()
    yield dict(os.environ)
    config.machine.cache_clear()


def run_cli(env, *args, check=True):
    """Run `autonotes <args>` in a fresh interpreter, as a user would."""
    r = subprocess.run([sys.executable, "-m", "autonotes", *map(str, args)], env=env,
                       capture_output=True, text=True, timeout=600)
    if check and r.returncode != 0:
        raise AssertionError(f"autonotes {' '.join(map(str, args))} exited {r.returncode}\n"
                             f"--- stdout\n{r.stdout}\n--- stderr\n{r.stderr}")
    return r


@pytest.fixture
def vault(env, tmp_path):
    """A new vault made by `autonotes init`, restricted to the light readers."""
    root = tmp_path / "AutoNotes"
    run_cli(env, "init", root)
    toml = root / "autonotes.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.split("[readers]")[0] + LIGHT_READERS
                    + ("[enrichment]" + text.split("[enrichment]", 1)[1] if "[enrichment]" in text else ""),
                    encoding="utf-8")
    return root


@pytest.fixture
def make_pdf():
    return pdfgen.write_pdf
