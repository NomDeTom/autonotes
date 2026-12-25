"""
cli.py — the `autonotes` command.

    autonotes init PATH            start a vault: Library/, Import files/, Parametrics/, views, config
    autonotes doctor               what's installed, what each missing reader would add
    autonotes config show|migrate  the vault's effective settings; write autonotes.toml
    autonotes ingest               one pass over Import files/ (what the systemd units run)
    autonotes rebuild              sidecars, cards, database and checks for the whole vault
    autonotes <step> …             one pipeline step, same options as before (see `autonotes help`)
"""
import argparse
import importlib
import shutil
import sys
from pathlib import Path

from autonotes import __version__, config, readers, vaultpath

# pipeline steps: command -> (module, what it does). Each keeps its own options.
STEPS = {
    "ingest":  ("ingest", "one pass over Import files/: file, extract, build, report"),
    "file":    ("file_pdfs", "filing: plan / apply / undo / check"),
    "extract": ("docling_extract", "Docling conversion into the cache (chunked, resumable)"),
    "sidecars": ("sidecars", "write .text.txt and .data.json"),
    "link":    ("relations", "link app notes, manuals, errata and papers to the parts they concern"),
    "values":  ("keyvalues", "apply the key values defined in autonotes.toml (--dry-run to try them)"),
    "cards":   ("cards", "write the Obsidian cards"),
    "db":      ("build_db", "build <vault>/autonotes.sqlite"),
    "verify":  ("verify_library", "check the library"),
    "migrate": ("migrate_layout", "folder-per-category vault -> Library layout"),
    "papers":  ("papers", "research papers: text and metadata"),
    "trm":     ("trm", "search a long reference manual: index, toc, find, regs, pins"),
    "parse":   ("parse", "pdfplumber fallback reader for one PDF"),
    "textspec": ("textspec", "claims made in a datasheet's prose (pdftotext)"),
    "classify": ("classify", "product type, topology, manufacturer"),
}
CLICK = {"parse": "main", "trm": "cli"}
VAULT_DIRS = ("Library", "Import files", "Parametrics", "Views")


def run_step(name, argv):
    module = importlib.import_module(f"autonotes.{STEPS[name][0]}")
    prog = f"autonotes {name}"
    if name in CLICK:
        return getattr(module, CLICK[name])(args=argv, prog_name=prog)
    sys.argv = [prog, *argv]
    return module.main()


def cmd_init(argv):
    ap = argparse.ArgumentParser(prog="autonotes init", description="Start a vault in PATH.")
    ap.add_argument("path", type=Path)
    ap.add_argument("--set-default", action="store_true",
                    help=f"also record it as this machine's vault in {config.machine_config_path()}")
    a = ap.parse_args(argv)
    root = a.path.expanduser().resolve()
    for d in VAULT_DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    for base in (config.PACKAGE_DIR / "views").glob("*.base"):
        dest = root / "Views" / base.name
        if not dest.exists():
            shutil.copy2(base, dest)
    toml = root / config.VAULT_FILE
    if not toml.exists():
        vaultpath.write_text(toml, config.render_vault_toml(config.VAULT_DEFAULTS))
    print(f"vault ready at {root}")
    print(f"  drop PDFs into '{root / 'Import files'}' and run `autonotes ingest --vault {root}`")
    if a.set_default:
        _set_machine("vault", str(root))
    elif not config.vault_hint():
        print(f"  (`autonotes init {root} --set-default` saves you the --vault)")


def _set_machine(key, value):
    f = config.machine_config_path()
    lines = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
    lines = [ln for ln in lines if not ln.split("=")[0].strip() == key]
    lines.insert(0, f'{key} = "{value}"')
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  {key} saved in {f}")


def _find_root(explicit, required=True):
    v = vaultpath.find_vault(explicit, required=required)
    return vaultpath.root_of(v) if v else None


def cmd_doctor(argv):
    ap = argparse.ArgumentParser(prog="autonotes doctor",
                                 description="Show what's installed and what's missing.")
    ap.add_argument("--vault")
    a = ap.parse_args(argv)
    mc = config.machine_config_path()
    print(f"autonotes {__version__}, Python {sys.version.split()[0]} ({sys.executable})")
    print(f"machine config  {mc}{'' if mc.exists() else '  (none)'}")
    cache = config.cache_dir()
    print(f"cache           {cache}{'' if cache.exists() else '  (not created yet)'}")
    root = _find_root(a.vault, required=False)
    cfg = None
    if root:
        cfg = config.vault(root)
        src = cfg["_source"] or "defaults (no autonotes.toml; older settings honoured)"
        layout = "Library layout" if (root / "Library").is_dir() else "older layout: run `autonotes migrate`"
        print(f"vault           {root}  ({layout})\nvault settings  {src}")
        from autonotes import keyvalues
        defs, problems = keyvalues.definitions(cfg)
        if defs or problems:
            print(f"key values      {', '.join(d['key'] for d in defs) or 'none usable'}")
        for p in problems:
            print(f"                not used: {p}")
    else:
        print("vault           not found — `autonotes init PATH`, or set AUTONOTES_VAULT")
    print("\nreaders")
    rows = readers.report(cfg)
    for r in rows:
        rd = r["reader"]
        state = ("ok" if r["available"] else "missing") + ("" if r["enabled"] else ", disabled")
        print(f"  {rd.name:<11} {state:<18} {r['detail']}")
        print(f"  {'':<11} {rd.role}: {', '.join(rd.produces)}; {rd.cost}")
        print(f"  {'':<11} measured: {rd.precision}")
        if not r["available"]:
            print(f"  {'':<11} install: {rd.install}")
    effects = readers.missing_effects(rows)
    if effects:
        print("\nwithout them")
        for e in effects:
            print(f"  - {e}")
    return 1 if any("no table reader" in e for e in effects) else 0


def cmd_config(argv):
    ap = argparse.ArgumentParser(prog="autonotes config", description="Vault settings.")
    ap.add_argument("action", choices=("show", "migrate"),
                    help="show: effective settings; migrate: write autonotes.toml from the "
                         "older .filing-rules.json and INGEST_* settings")
    ap.add_argument("--vault")
    a = ap.parse_args(argv)
    root = _find_root(a.vault)
    cfg = config.vault(root)
    if a.action == "show":
        print(f"# from {cfg['_source'] or 'defaults and older settings'}")
        print(config.render_vault_toml(cfg), end="")
        return 0
    dest = root / config.VAULT_FILE
    if dest.exists():
        sys.exit(f"{dest} already exists; edit it instead")
    vaultpath.write_text(dest, config.render_vault_toml(cfg))
    print(f"wrote {dest} ({len(cfg['filing']['rules'])} filing rule(s)).")
    if (root / config.LEGACY_RULES_FILE).exists():
        print(f"{config.LEGACY_RULES_FILE} is no longer read for this vault; delete it when ready.")
    return 0


def cmd_rebuild(argv):
    ap = argparse.ArgumentParser(prog="autonotes rebuild",
                                 description="Sidecars, cards, database and checks for the vault.")
    ap.add_argument("--vault")
    ap.add_argument("--only", default="", help="substring filter on the file name")
    a = ap.parse_args(argv)
    root = str(_find_root(a.vault))
    only = ["--only", a.only] if a.only else []
    for step, extra in (("sidecars", only), ("link", []), ("cards", only), ("db", []), ("verify", [])):
        print(f"== {step}", flush=True)
        rc = run_step(step, ["--vault", root, *extra])
        if rc:
            return rc
    return 0


def cmd_enrich(argv):
    ap = argparse.ArgumentParser(prog="autonotes enrich",
                                 description="Store vendor tables in the vault and apply them to the "
                                             "documents they list (what ingest does for tables in the inbox).")
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--vault")
    ap.add_argument("--list", action="store_true", help="list the enrichment adapters installed")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from autonotes import enrichment, ingest
    if a.list or not a.files:
        for ad in enrichment.ADAPTERS:
            doc = (ad.__doc__ or "").strip().splitlines()
            print(f"{ad.name:<14} {ad.__module__}.{ad.__name__}  {doc[0] if doc else ''}")
        return 0
    root = _find_root(a.vault)
    ingest.SETTINGS = config.vault(root)
    ingest.STATE.mkdir(parents=True, exist_ok=True)
    with open(ingest.STATE / f"enrich-{__import__('time').strftime('%Y%m%d-%H%M%S')}.log", "w",
              encoding="utf-8") as log:
        lines = ingest.absorb_tables(root, [f.resolve() for f in a.files], log, a.dry_run,
                                     move_unknown=False)
    print("\n".join(lines))
    if lines and not a.dry_run:
        ingest.write_report(root, lines)
    return 0


BUILTIN = {"init": (cmd_init, "start a vault"), "doctor": (cmd_doctor, "check the installation"),
           "config": (cmd_config, "show or migrate the vault settings"),
           "rebuild": (cmd_rebuild, "sidecars + cards + database + checks, whole vault"),
           "enrich": (cmd_enrich, "store vendor tables and apply them (--list: adapters)")}


def usage():
    print(f"autonotes {__version__} — datasheets into an Obsidian vault\n\nusage: autonotes <command> [options]"
          "   (autonotes <command> --help for its options)\n")
    for name, (_, what) in BUILTIN.items():
        print(f"  {name:<9} {what}")
    print()
    for name, (_, what) in STEPS.items():
        print(f"  {name:<9} {what}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        usage()
        return 0
    if argv[0] == "--version":
        print(__version__)
        return 0
    name, rest = argv[0], argv[1:]
    if name in BUILTIN:
        rc = BUILTIN[name][0](rest)
    elif name in STEPS:
        rc = run_step(name, rest)
    else:
        usage()
        sys.exit(f"\nunknown command: {name}")
    sys.exit(rc if isinstance(rc, int) else 0)
