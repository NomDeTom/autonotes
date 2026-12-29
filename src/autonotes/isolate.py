"""
isolate.py — run the Docling converter in child processes that stay within the machine's memory.

A converter grows with every part it converts, and one part of a dense datasheet can need over
4 GB. So the parent (`run`) never converts anything itself:

  * one converter at a time on this machine, whichever command asked (a file lock);
  * a child starts only when the memory its first part should need (at most the budget), plus a
    reserve, is available;
  * after each part the child asks `fits()` whether the next one would stay within the budget, and
    exits if not; a fresh child carries on, because finished parts are in the cache;
  * a part whose child was killed (memory cap, OOM killer, a memory guard) is retried in halves,
    down to MIN_PAGES, then left out, so one bad part cannot stop the rest of the document.

Memory is read from /proc. Elsewhere (macOS) the readings are None and only the fixed number of
parts per process applies. Standard library only: this must import without Docling.

Settings, in MB: AUTONOTES_MEMORY_MB, what one converter may use (default: half of the RAM);
AUTONOTES_RESERVE_MB, what must stay available beside it (default: 1000).
"""
import contextlib
import fcntl
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

MIN_PAGES = 5            # a part is never cut smaller than this
FIRST_GUESS_MB = 3500    # a 20-page part, before this document has any measurement of its own
BASE_GUESS_MB = 1500     # the converter with its models loaded, before the first page
WAIT_S = 600             # how long to wait for room before trying a smaller part
POLL_S = 15
_PART = re.compile(r"p(\d{4,})-(\d{4,})\.pages\.json")


# ---------------------------------------------------------------- memory

def _kb_fields(path):
    try:
        with open(path, encoding="ascii", errors="replace") as fh:
            return {k: int(v.split()[0]) for k, _, v in (line.partition(":") for line in fh)
                    if v.strip().endswith("kB")}
    except OSError:
        return {}


def available_mb():
    v = _kb_fields("/proc/meminfo").get("MemAvailable")
    return None if v is None else v // 1024


def budget_mb():
    if os.environ.get("AUTONOTES_MEMORY_MB"):
        return int(os.environ["AUTONOTES_MEMORY_MB"])
    total = _kb_fields("/proc/meminfo").get("MemTotal")
    return None if total is None else total // 2048


def reserve_mb():
    return int(os.environ.get("AUTONOTES_RESERVE_MB") or 1000)


def used_mb():
    """(now, peak since reset_peak) of this process's own memory. Mapped files such as the torch
    libraries are left out: the kernel can drop those, so they do not lower MemAvailable for good.
    The peak is an estimate: what was mapped or swapped at that moment is not recorded."""
    s = _kb_fields("/proc/self/status")
    if "RssAnon" not in s:
        return None, None
    swap = s.get("VmSwap", 0)
    now = s["RssAnon"] + swap
    peak = s.get("VmHWM", 0) - s.get("RssFile", 0) - s.get("RssShmem", 0) + swap
    return now // 1024, max(now, peak) // 1024


def reset_peak():
    with contextlib.suppress(OSError):
        Path("/proc/self/clear_refs").write_text("5")


def give_back():
    """Return freed heap to the system; glibc otherwise keeps it."""
    import ctypes
    import gc
    gc.collect()
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL(None).malloc_trim(0)


def be_killed_first():
    """If memory does run out, the kernel should take the converter, not whatever started it."""
    with contextlib.suppress(OSError):
        Path("/proc/self/oom_score_adj").write_text("500")


def fits(now, growth, available, budget, reserve):
    """May this process convert another part? `growth`: the most any part so far has added."""
    if now is None:
        return True
    return (budget is None or now + growth <= budget) and (available is None or growth + reserve <= available)


# ---------------------------------------------------------------- parts

def name(a, b):
    return f"p{a:04d}-{b:04d}"


def pages_of(part):
    a, b = part[1:].split("-")
    return int(a), int(b)


def mark_part(out_dir, part):
    """The child notes the part it is converting (None: none), so a kill is put down to the right one."""
    path = out_dir / "converting"
    if part is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(name(*part), encoding="ascii")


def marked_part(out_dir):
    try:
        part = pages_of((out_dir / "converting").read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None
    return None if set(range(part[0], part[1] + 1)) <= converted(out_dir) else part


def drop_halves(out_dir):
    """A kill between a part's two files leaves its document without its pages. That part will be
    converted again, perhaps in other sizes, and readers would then see its tables twice."""
    for f in out_dir.glob("p*-*.json"):
        if not f.name.endswith(".pages.json") and not f.with_name(f.stem + ".pages.json").exists():
            f.unlink()


@contextlib.contextmanager
def tidied(out_dir):
    """However a round ends, readers must not find half a part, nor the next round an old mark."""
    try:
        mark_part(out_dir, None)
        yield
    finally:
        mark_part(out_dir, None)
        drop_halves(out_dir)


def converted(out_dir):
    """Page numbers already in the cache, whatever sizes of part they came in."""
    pages = set()
    for f in out_dir.glob("p*.pages.json"):
        if m := _PART.fullmatch(f.name):
            pages.update(range(int(m[1]), int(m[2]) + 1))
    return pages


def grid(first, last, size):
    return [(a, min(a + size - 1, last)) for a in range(first, last + 1, size)]


def todo(first, last, size, done, sizes=None, skip=()):
    """Parts still to convert, in order. `sizes` has a smaller part size for some grid parts, by
    name; `skip` lists (a, b) page ranges to leave out."""
    done = done | {p for a, b in skip for p in range(a, b + 1)}
    out = []
    for a, b in grid(first, last, size):
        step = (sizes or {}).get(name(a, b), size)
        p = a
        while p <= b:
            if p in done:
                p += 1
                continue
            q = p
            while q < b and q - p + 1 < step and q + 1 not in done:
                q += 1
            out.append((p, q))
            p = q + 1
    return out


def load_sizes(out_dir):
    """Part sizes learned from earlier kills: a part that was too big stays small next time."""
    try:
        return json.loads((out_dir / "limits.json").read_text(encoding="utf-8"))["sizes"]
    except (OSError, ValueError, KeyError):
        return {}


def _save_kill(out_dir, sizes, part, sig):
    path = out_dir / "limits.json"
    try:
        kills = json.loads(path.read_text(encoding="utf-8"))["killed"]
    except (OSError, ValueError, KeyError):
        kills = []
    kills.append({"part": name(*part), "signal": sig, "at": round(time.time())})
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("limits.json.tmp")
    tmp.write_text(json.dumps({"sizes": sizes, "killed": kills[-50:]}, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _manifest_parts(out_dir):
    try:
        return json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["chunks"]
    except (OSError, ValueError, KeyError):
        return {}


def need_mb(out_dir, pages):
    """Expected peak of a fresh converter for a part of this many pages, from this document's
    last measured parts."""
    def size(part):
        a, b = pages_of(part)
        return b - a + 1
    measured = [(k, c) for k, c in _manifest_parts(out_dir).items() if c.get("part_peak_mb") and c.get("base_mb")]
    measured.sort(key=lambda kc: kc[1].get("at", 0))
    seen = [(c["base_mb"], c["part_peak_mb"], size(k)) for k, c in measured[-5:]]
    if not seen:
        return BASE_GUESS_MB + (FIRST_GUESS_MB - BASE_GUESS_MB) * pages // 20
    per_page = max((peak - base) / n for base, peak, n in seen)
    return round(max(base for base, _, _ in seen) + per_page * pages)


# ---------------------------------------------------------------- the parent

@contextlib.contextmanager
def converter_lock(path):
    """One converter at a time. The child inherits the descriptor, so the lock outlives a parent
    that is killed for as long as its child still runs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("another conversion is running; waiting for it", flush=True)
            fcntl.flock(fh, fcntl.LOCK_EX)
        yield fh.fileno()


def wait_for_room(mb, seconds):
    """True once `mb` plus the reserve is available, False if that takes longer than `seconds`."""
    end = time.monotonic() + seconds
    told = False
    while (free := available_mb()) is not None and free < mb + reserve_mb():
        if time.monotonic() >= end:
            return False
        if not told:
            print(f"  waiting for memory: {free} MB available, {mb} + {reserve_mb()} wanted", flush=True)
            told = True
        time.sleep(POLL_S)
    return True


def run(label, out_dir, first, last, size, command, lock_path, env=None):
    """Convert pages first..last of one document. `command(sizes, skip, lock_fd)` gives the child's
    argument list. Returns True when every page is in the cache."""
    sizes = load_sizes(out_dir)          # learned from kills, kept on disk
    now_sizes = dict(sizes)              # plus smaller ones for lack of room, this run only
    skip, ended_once, early, waited = [], set(), 0, False

    def left():
        return todo(first, last, size, converted(out_dir), now_sizes, skip)

    def smaller(part):
        """Halve the part size where this part lies; None at the minimum."""
        pages = part[1] - part[0] + 1
        if pages <= MIN_PAGES:
            return None
        where = next(name(a, b) for a, b in grid(first, last, size) if a <= part[0] <= b)
        return where, max(MIN_PAGES, (pages + 1) // 2)

    while left():
        with converter_lock(lock_path) as fd, tidied(out_dir):
            # another process may have converted or shrunk some while this one waited for the lock
            for where, pages in load_sizes(out_dir).items():
                sizes[where] = pages
                now_sizes[where] = min(pages, now_sizes.get(where, pages))
            parts = left()
            if not parts:
                break
            part, budget = parts[0], budget_mb()
            need = need_mb(out_dir, part[1] - part[0] + 1)
            if not wait_for_room(need if budget is None else min(need, budget), 0 if waited else WAIT_S):
                waited = True                # once is enough: now see whether a smaller part fits
                cut = smaller(part)
                if cut is None:
                    print(f"!! {label}: not enough memory for even {MIN_PAGES} pages; "
                          "left for the next run", flush=True)
                    return False
                now_sizes[cut[0]] = cut[1]
                continue
            waited = False
            before, started = len(converted(out_dir)), time.time()
            rc = subprocess.run(command(now_sizes, skip, fd), env=env, pass_fds=(fd,)).returncode
            progress = len(converted(out_dir)) > before
            for k, c in _manifest_parts(out_dir).items():
                if c.get("at", 0) >= started and str(c.get("status")).startswith("error"):
                    skip.append(pages_of(k))                 # tried and failed: not again this run
                    progress = True
            early = 0 if progress else early
            sig = -rc if rc < 0 else rc - 128 if rc in (128 + signal.SIGKILL, 128 + signal.SIGTERM) else 0
            if sig not in (signal.SIGKILL, signal.SIGTERM):
                if not progress:
                    print(f"!! {label}: no progress in a fresh process (exit {rc}) — see its manifest", flush=True)
                    return False
                continue
            part = marked_part(out_dir)
            if part is None:                 # between parts, or before the first: no part to blame
                early += not progress
                if early > 1:
                    print(f"!! {label}: converter killed twice before its first part; "
                          "left for the next run", flush=True)
                    return False
                continue
            early = 0
            if sig == signal.SIGTERM and part not in ended_once:
                # asked to go, perhaps because something else needed the memory: once more as it is
                ended_once.add(part)
                print(f"  {name(*part)}  converter was ended; trying again when there is room", flush=True)
                continue
            cut = smaller(part)
            if cut is None:
                print(f"!! {label}: {name(*part)} killed at the smallest size; left out", flush=True)
                skip.append(part)
            else:
                now_sizes[cut[0]] = sizes[cut[0]] = cut[1]
                print(f"  {name(*part)}  killed; trying again {cut[1]} pages at a time", flush=True)
            _save_kill(out_dir, sizes, part, int(sig))
    return not skip
