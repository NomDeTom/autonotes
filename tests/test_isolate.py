"""The converter's process and memory limits, with a stand-in for Docling."""
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from autonotes import isolate

# Converts by writing the cache files. `rules`: {"kill": [pages, signal], ...}
WORKER = textwrap.dedent("""
    import json, os, sys, time
    from pathlib import Path
    from autonotes import isolate
    out, first, last, size, most, rules, sizes, skip = json.loads(sys.argv[1])
    out = Path(out)
    with open(out / "runs.log", "a") as fh: fh.write("start\\n")
    if rules.get("crash"): sys.exit(3)
    starts = (out / "runs.log").read_text().split().count("start")
    if rules.get("loading") is True or starts in (rules.get("loading") or []): os.kill(os.getpid(), 9)
    man = out / "manifest.json"
    chunks = json.loads(man.read_text())["chunks"] if man.exists() else {}
    for a, b in isolate.todo(first, last, size, isolate.converted(out), sizes, skip)[:most]:
        n = b - a + 1
        isolate.mark_part(out, (a, b))
        with open(out / "runs.log", "a") as fh: fh.write(isolate.name(a, b) + "\\n")
        time.sleep(rules.get("sleep", 0))
        for page, above, sig in rules.get("kill", []):
            if a <= page <= b and n > above: os.kill(os.getpid(), sig)
        once = out / "once"
        if rules.get("term_once") and not once.exists():
            once.touch(); os.kill(os.getpid(), 15)
        if rules.get("half") == a:
            (out / (isolate.name(a, b) + ".json")).write_text("{}"); os.kill(os.getpid(), 9)
        if a <= rules.get("error", 0) <= b: status = "error: bad page"
        else:
            status = "success"
            (out / (isolate.name(a, b) + ".pages.json")).write_text(json.dumps({p: "x" for p in range(a, b + 1)}))
        chunks[isolate.name(a, b)] = {"status": status, "at": time.time()}
        man.write_text(json.dumps({"chunks": chunks}))
        isolate.mark_part(out, None)
        if rules.get("after") == a: os.kill(os.getpid(), 9)
""")


@pytest.fixture
def convert(tmp_path, monkeypatch):
    out = tmp_path / "doc"
    out.mkdir()
    (tmp_path / "worker.py").write_text(WORKER)
    monkeypatch.setattr(isolate, "POLL_S", 0.01)
    monkeypatch.setattr(isolate, "WAIT_S", 0.05)
    monkeypatch.setattr(isolate, "available_mb", lambda: 100_000)

    def go(last, most=10, **rules):
        def command(sizes, skip, fd):
            return [sys.executable, str(tmp_path / "worker.py"),
                    json.dumps([str(out), 1, last, 20, most, rules, sizes, skip])]
        ok = isolate.run("doc", out, 1, last, 20, command, tmp_path / "lock")
        log = out / "runs.log"
        return ok, isolate.converted(out), log.read_text().split() if log.exists() else []
    go.out = out
    return go


def test_todo_fills_gaps_in_mixed_sizes():
    assert isolate.todo(1, 45, 20, set()) == [(1, 20), (21, 40), (41, 45)]
    assert isolate.todo(1, 45, 20, set(range(1, 31))) == [(31, 40), (41, 45)]
    assert isolate.todo(1, 40, 20, set(), {"p0021-0040": 10}) == [(1, 20), (21, 30), (31, 40)]
    assert isolate.todo(1, 40, 20, set(range(21, 31)), {"p0021-0040": 5}, [(1, 20)]) == [(31, 35), (36, 40)]
    assert isolate.todo(1, 20, 20, {10}) == [(1, 9), (11, 20)]


def test_fits():
    assert isolate.fits(2000, 1000, 5000, 4500, 1000)
    assert not isolate.fits(4000, 1000, 5000, 4500, 1000)      # over its own budget
    assert not isolate.fits(2000, 1000, 1500, 4500, 1000)      # would eat the reserve
    assert isolate.fits(None, 0, None, None, 1000)             # no /proc: no limit


def test_need_follows_this_documents_parts(tmp_path):
    assert isolate.need_mb(tmp_path, 20) == 3500
    assert isolate.need_mb(tmp_path, 10) == 2500
    (tmp_path / "manifest.json").write_text(json.dumps({"chunks": {
        "p0001-0020": {"base_mb": 1000, "part_peak_mb": 4000}, "p0021-0030": {"base_mb": 1000, "part_peak_mb": 1500}}}))
    assert isolate.need_mb(tmp_path, 20) == 4000
    assert isolate.need_mb(tmp_path, 5) == 1750


def test_plain_run_uses_several_processes(convert):
    ok, pages, log = convert(100, most=2)
    assert ok and len(pages) == 100 and log.count("start") == 3


def test_killed_part_is_halved_and_remembered(convert):
    ok, pages, log = convert(60, kill=[[25, 5, 9]])
    assert ok and len(pages) == 60
    assert [x for x in log if x.startswith("p002")] == ["p0021-0040", "p0021-0030", "p0021-0025", "p0026-0030"]
    limits = json.loads((convert.out / "limits.json").read_text())
    assert limits["sizes"] == {"p0021-0040": 5} and len(limits["killed"]) == 2


def test_part_that_always_dies_does_not_stop_the_rest(convert):
    ok, pages, _ = convert(60, kill=[[25, 0, 9]])
    assert not ok and set(range(1, 61)) - pages == set(range(21, 26))


def test_ended_once_is_retried_at_the_same_size(convert):
    ok, pages, log = convert(20, term_once=True)
    assert ok and log == ["start", "p0001-0020", "start", "p0001-0020"]
    assert not (convert.out / "limits.json").exists()


def test_error_is_tried_once_and_the_rest_converted(convert):
    ok, pages, log = convert(60, most=1, error=5)
    assert not ok and pages == set(range(21, 61)) and log.count("p0001-0020") == 1


def test_crash_ends_the_loop(convert):
    ok, pages, log = convert(60, crash=True)
    assert not ok and log == ["start"]


def test_no_room_tries_smaller_then_gives_up(convert, monkeypatch):
    monkeypatch.setattr(isolate, "available_mb", lambda: 3600)      # room for 10 pages (2500 + 1000), not 20
    monkeypatch.setattr(isolate, "budget_mb", lambda: 4500)
    ok, _, log = convert(20)
    assert ok and "p0001-0010" in log and "p0001-0020" not in log
    assert not (convert.out / "limits.json").exists()
    monkeypatch.setattr(isolate, "available_mb", lambda: 1200)
    ok, _, log = convert(60)
    assert not ok and log.count("start") == 1


def test_one_converter_at_a_time(convert, tmp_path):
    held = []

    def second():
        with isolate.converter_lock(tmp_path / "lock"):
            held.append(time.monotonic())
    with isolate.converter_lock(tmp_path / "lock"):
        t = threading.Thread(target=second)
        t.start()
        time.sleep(0.3)
        assert not held
    t.join(5)
    assert held


def test_lock_outlives_a_killed_parent(tmp_path):
    code = ("import subprocess,sys,time,os\nfrom pathlib import Path\nfrom autonotes import isolate\n"
            "with isolate.converter_lock(Path(sys.argv[1])) as fd:\n"
            "    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(1.5)'], pass_fds=(fd,))\n"
            "    print('up', flush=True); time.sleep(30)\n")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    p = subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "lock")], stdout=subprocess.PIPE, env=env)
    p.stdout.readline()
    p.send_signal(signal.SIGKILL)
    p.wait()
    t = time.monotonic()
    with isolate.converter_lock(tmp_path / "lock"):
        assert time.monotonic() - t > 0.5


@pytest.mark.skipif(not os.path.exists("/proc/self/clear_refs"), reason="needs Linux /proc")
def test_memory_readings():
    code = ("from autonotes import isolate as i\n"
            "x = bytearray(200 << 20); del x\n"
            "i.give_back(); i.reset_peak(); a = i.used_mb()\n"
            "x = bytearray(100 << 20); b = i.used_mb(); del x; i.give_back(); c = i.used_mb()\n"
            "print(a[1] - a[0], b[0] - a[0], c[1] - c[0])")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
    stale, now, peak = map(int, r.stdout.split())
    assert stale < 20 and 90 <= now <= 115 and 80 <= peak <= 120


def test_kill_while_loading_blames_no_part(convert):
    ok, pages, log = convert(60, loading=True)
    assert not ok and not pages and log == ["start", "start"]
    assert not (convert.out / "limits.json").exists()


def test_kills_while_loading_count_only_in_a_row(convert):
    ok, pages, log = convert(40, most=1, loading=[1, 3])
    assert ok and len(pages) == 40 and log.count("start") == 4


def test_nothing_left_behind_by_a_part_left_out(convert):
    ok, _, _ = convert(20, kill=[[20, 0, 9]])
    assert not ok and not (convert.out / "converting").exists()


def test_kill_between_parts_blames_no_part(convert):
    ok, pages, log = convert(60, after=1)
    assert ok and len(pages) == 60 and "p0021-0040" in log
    assert not (convert.out / "limits.json").exists()


def test_half_written_part_is_dropped(tmp_path):
    for n in ("p0001-0020.json", "p0021-0040.json", "p0021-0040.pages.json", "limits.json", "manifest.json"):
        (tmp_path / n).write_text("{}")
    isolate.drop_halves(tmp_path)
    assert not (tmp_path / "p0001-0020.json").exists() and len(list(tmp_path.iterdir())) == 4


# ---- the real command, with a stand-in for the docling package

FAKE = {
    "docling/__init__.py": "", "docling/datamodel/__init__.py": "", "docling_core/__init__.py": "",
    "docling_core/types/__init__.py": "",
    "docling/datamodel/base_models.py": "class InputFormat: PDF = 'pdf'\n",
    "docling/datamodel/pipeline_options.py":
        "from types import SimpleNamespace as N\nclass PdfPipelineOptions(N):\n"
        "    def __init__(self, **k): super().__init__(table_structure_options=N(), **k)\n"
        "class TableFormerMode: ACCURATE = 'accurate'; FAST = 'fast'\n",
    "docling_core/types/doc.py": "class ImageRefMode: PLACEHOLDER = 'p'\n",
    "docling/document_converter.py": textwrap.dedent("""
        import os
        from types import SimpleNamespace as N
        KEPT = []
        class PdfFormatOption(N): pass
        class Doc:
            def export_to_markdown(self, page_no, **k): return f"page {page_no}"
            def export_to_dict(self): return {"texts": [], "tables": []}
        class DocumentConverter:
            def __init__(self, **k): pass
            def initialize_pipeline(self, fmt): self.models = bytearray(50 << 20)
            def convert(self, path, page_range, raises_on_error):
                pages = page_range[1] - page_range[0] + 1
                work = bytearray(int(os.environ["FAKE_PAGE_MB"]) * pages << 20)
                KEPT.append(bytearray(int(os.environ.get("FAKE_KEEP_MB", 0)) << 20))
                return N(document=Doc(), status="success", errors=[])
        """)}


@pytest.fixture
def cli(tmp_path):
    fake = tmp_path / "fake"
    for f, text in FAKE.items():
        (fake / f).parent.mkdir(parents=True, exist_ok=True)
        (fake / f).write_text(text)
    for d in ("docling", "docling-core", "docling-parse"):
        info = fake / f"{d.replace('-', '_')}-0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {d}\nVersion: 0\n")
    pypdf = pytest.importorskip("pypdf")
    pytest.importorskip("pypdfium2")
    w = pypdf.PdfWriter()
    for _ in range(60):
        w.add_blank_page(100, 100)
    w.write(tmp_path / "x.pdf")

    def go(*options, **settings):
        env = dict(os.environ, AUTONOTES_CACHE_DIR=str(tmp_path / "cache"), XDG_CONFIG_HOME=str(tmp_path),
                   PYTHONPATH=os.pathsep.join([str(fake), *sys.path]), AUTONOTES_RESERVE_MB="1",
                   **{k: str(v) for k, v in settings.items()})
        env.pop("DOCLING_PYTHON", None)
        r = subprocess.run([sys.executable, "-m", "autonotes.docling_extract", str(tmp_path / "x.pdf"), *options],
                           env=env, capture_output=True, text=True, timeout=100)
        out = next((tmp_path / "cache" / "docling").iterdir())
        return r, out
    return go


@pytest.mark.skipif(not os.path.exists("/proc/self/clear_refs"), reason="needs Linux /proc")
def test_cli_leaves_the_rest_to_a_fresh_process(cli):
    r, out = cli(FAKE_PAGE_MB=10, FAKE_KEEP_MB=150, AUTONOTES_MEMORY_MB=400)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(isolate.converted(out)) == 60 and "to a fresh process" in r.stdout
    part = json.loads((out / "manifest.json").read_text())["chunks"]["p0001-0010"]
    assert part["base_mb"] < part["after_mb"] < part["part_peak_mb"]
    assert not (out / "converting").exists()


def test_cli_small_parts_share_a_process(cli):
    r, out = cli(FAKE_PAGE_MB=1, AUTONOTES_MEMORY_MB=2000)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("chunk(s) to do") == 1 and len(isolate.converted(out)) == 60


def test_cli_without_a_parent_converts_everything(cli):
    r, out = cli("--chunks-per-process", "0", FAKE_PAGE_MB=5, FAKE_KEEP_MB=150, AUTONOTES_MEMORY_MB=400)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(isolate.converted(out)) == 60 and "to a fresh process" not in r.stdout


def test_half_a_part_is_gone_however_the_run_ends(convert, monkeypatch):
    free = iter([100_000] + [0] * 1000)          # room for the first child, then none
    monkeypatch.setattr(isolate, "available_mb", lambda: next(free))
    ok, pages, _ = convert(20, half=1)
    assert not ok and not pages
    assert not list(convert.out.glob("p*.json")) and not (convert.out / "converting").exists()


def test_waits_once_not_for_every_size(convert, monkeypatch):
    waits = []
    monkeypatch.setattr(isolate, "wait_for_room", lambda mb, seconds: waits.append(seconds))
    assert not convert(20)[0]
    assert waits == [isolate.WAIT_S, 0, 0]


def test_a_paper_is_done_only_with_every_page(tmp_path, monkeypatch):
    import hashlib

    import pypdf

    from autonotes import config
    from autonotes.extractor import paper_source
    w = pypdf.PdfWriter()
    for _ in range(30):
        w.add_blank_page(100, 100)
    pdf = tmp_path / "x.pdf"
    w.write(pdf)
    monkeypatch.setattr(config, "cache_dir", lambda: tmp_path)
    assert not paper_source.docling_done(pdf)
    cache = tmp_path / "docling" / hashlib.sha256(pdf.read_bytes()).hexdigest()[:16]
    cache.mkdir(parents=True)
    (cache / "p0001-0020.pages.json").write_text("{}")
    assert not paper_source.docling_done(pdf)
    (cache / "p0021-0030.pages.json").write_text("{}")
    assert paper_source.docling_done(pdf)


def test_failed_conversion_is_queued_for_the_night(tmp_path, monkeypatch):
    from autonotes import ingest
    monkeypatch.setattr(ingest, "page_count", lambda pdf: 3)
    monkeypatch.setattr(ingest, "has_text_layer", lambda pdf: True)
    monkeypatch.setattr(ingest.readers, "usable", lambda reader, settings: reader == "docling")
    pdf, queue = tmp_path / "x.pdf", tmp_path / "queue"
    monkeypatch.setattr(ingest, "run", lambda *a, **k: 0)
    ingest._extract_one(pdf, None, 250, queue, False, None)
    assert not queue.exists()
    monkeypatch.setattr(ingest, "run", lambda *a, **k: 1)
    ingest._extract_one(pdf, None, 250, queue, False, None)
    assert queue.read_text().split() == [str(pdf)]
