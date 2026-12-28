"""Preview of moving a ledger to several project keys (KEY-TYPE-N). It writes nothing.

``--map`` entries assign rows to project keys, for example ``TASK-11..16=ECP``,
``DECISION-11=LCB`` or ``TASK=ECP`` (every row of a type). The preview lists, for each
mapped row, the new ID (the number never changes) and the legacy alias that would keep the
old spelling resolvable; the parent and supersedes values that would be rewritten; rows
left unmapped; conflicts that block the move; the next ID per key and type; the scanned
files that mention an old ID; and the [namespaces] table to add.
"""
import fnmatch
import re
from pathlib import Path

from .config import NAMESPACE_KEY_RE, reserved_names
from .errors import LedgerError
from .git import inventory, safe_file

MAP_RE = re.compile(r"(?P<type>[A-Z][A-Z_]*)(?:-(?P<lo>[1-9][0-9]*)(?:\.\.(?P<hi>[1-9][0-9]*))?)?=(?P<key>[A-Z0-9]{1,5})")
MAX_REFERENCES = 200


def parse_maps(cfg, specs):
    """[(type, lo, hi, key)] with lo/hi None for a whole type."""
    if not specs:
        raise LedgerError("ERR_MIGRATE_MAP", "Give at least one --map such as TASK-11..16=ECP",
                          category="configuration")
    reserved = reserved_names(cfg)
    maps = []
    for spec in specs:
        match = MAP_RE.fullmatch(spec or "")
        if not match:
            raise LedgerError("ERR_MIGRATE_MAP", f"Cannot read --map {spec!r}; use TYPE-A..B=KEY, "
                              "TYPE-N=KEY or TYPE=KEY", category="configuration")
        type_name = cfg.canonical_type(match["type"])
        if type_name is None:
            raise LedgerError("ERR_MIGRATE_MAP", f"Unknown type in --map {spec!r}", category="configuration")
        key = match["key"]
        if not NAMESPACE_KEY_RE.fullmatch(key) or key in reserved:
            raise LedgerError("ERR_MIGRATE_MAP", f"Project key {key} must be 1-5 uppercase letters or digits "
                              "with at least one letter, and not a type name or alias",
                              category="configuration")
        if len(key) == 1:
            raise LedgerError("ERR_MIGRATE_MAP", f"One-character key {key} is reserved for a domain hub; "
                              "declare it by hand with role = \"hub\"", category="configuration")
        lo = int(match["lo"]) if match["lo"] else None
        hi = int(match["hi"]) if match["hi"] else lo
        if lo is not None and hi < lo:
            raise LedgerError("ERR_MIGRATE_MAP", f"Empty range in --map {spec!r}", category="configuration")
        maps.append((type_name, lo, hi, key))
    return maps


def _key_for(maps, type_name, number):
    hits = [key for t, lo, hi, key in maps if t == type_name and (lo is None or lo <= number <= hi)]
    return hits


def _scan_files(root, cfg):
    tracked, new, _ = inventory(root)
    files = []
    for rel in sorted(tracked | new):
        if rel in [cfg.registry_path, *cfg.archive_registry_paths]:
            continue
        if any(fnmatch.fnmatchcase(rel, p) for p in cfg.ignore_globs):
            continue
        if Path(rel).suffix not in set(cfg.code_extensions) | {".md"}:
            continue
        files.append(rel)
    return files


def _in_legacy_guard(cfg, rel):
    guard = cfg.legacy_guard
    return (guard.enabled and any(fnmatch.fnmatchcase(rel, p) for p in guard.scope_globs)
            and not any(fnmatch.fnmatchcase(rel, p) for p in guard.exclude_globs)
            and not any(fnmatch.fnmatchcase(rel, p) for p in guard.file_exemptions))


def preview(root, registry, specs):
    cfg = registry.config
    if cfg.namespaces.qualified:
        raise LedgerError("ERR_MIGRATE_MAP", "This ledger already stores KEY-TYPE-N IDs",
                          category="configuration")
    maps = parse_maps(cfg, specs)
    rows, unmapped, conflicts = [], [], []
    renames = {}
    for row in registry.rows:
        type_name, number = row.id.rsplit("-", 1)
        keys = _key_for(maps, type_name, int(number))
        if not keys:
            unmapped.append(row.id)
            continue
        if len(set(keys)) > 1:
            conflicts.append({"id": row.id, "reason": "mapped to several keys: " + ", ".join(sorted(set(keys)))})
            continue
        new_id = f"{keys[0]}-{row.id}"
        renames[row.id] = new_id
        entry = {"old": row.id, "new": new_id, "legacy": row.id, "name": row.name}
        if row.legacy:
            entry["legacy"] = ""
            conflicts.append({"id": row.id, "reason": f"legacy column already holds {row.legacy!r}; "
                              "only one alias fits, so the old ID would stop resolving"})
        rows.append(entry)
    legacy_values = {r.legacy for r in registry.rows if r.legacy}
    for old, new_id in renames.items():
        if new_id in legacy_values:
            conflicts.append({"id": old, "reason": f"{new_id} is already a legacy alias of another row"})
    for type_name, lo, hi, key in maps:
        if lo is not None:
            missing = [f"{type_name}-{n}" for n in range(lo, hi + 1)
                       if f"{type_name}-{n}" not in {r.id for r in registry.rows}]
            if missing and len(missing) == hi - lo + 1:
                conflicts.append({"id": f"{type_name}-{lo}..{hi}", "reason": "range matches no row"})
    relations = []
    for row in registry.rows:
        parent = renames.get(row.parent, row.parent)
        supersedes = ",".join(renames.get(t.strip(), t.strip()) for t in row.supersedes.split(",")) \
            if row.supersedes else ""
        if parent != row.parent or supersedes != row.supersedes:
            relations.append({"id": renames.get(row.id, row.id), "parent": parent, "supersedes": supersedes})
    counters = {}
    for new_id in renames.values():
        scope, number = new_id.rsplit("-", 1)
        counters[scope] = max(counters.get(scope, 0), int(number))
    next_ids = {scope: f"{scope}-{number + 1}" for scope, number in sorted(counters.items())}
    references, total, legacy_hits = [], 0, 0
    if renames:
        pattern = re.compile(r"(?<![A-Za-z0-9_-])(" + "|".join(re.escape(o) for o in renames) + r")(?![A-Za-z0-9_-])")
        for rel in _scan_files(root, cfg):
            try:
                text = safe_file(root, rel).read_text(encoding="utf-8")
            except (OSError, UnicodeError, LedgerError):
                continue
            guarded = _in_legacy_guard(cfg, rel)
            for number, line in enumerate(text.splitlines(), 1):
                for match in pattern.finditer(line):
                    total += 1
                    legacy_hits += guarded
                    if len(references) < MAX_REFERENCES:
                        references.append({"file": rel, "line": number, "column": match.start() + 1,
                                           "old": match[1], "new": renames[match[1]],
                                           "legacy_guard": guarded})
    keys = sorted({key for _, _, _, key in maps})
    config_text = "[namespaces]\n" + "".join(f"[namespaces.keys.{key}]\nname = \"\"\n" for key in keys)
    return {"status": "BLOCKED" if conflicts or unmapped else "READY", "writes": "none (preview only)",
            "rows": rows, "relations": relations, "unmapped": unmapped, "conflicts": conflicts,
            "next_ids": next_ids, "references": references, "references_total": total,
            "references_in_legacy_guard": legacy_hits, "config": config_text}


def _state_path(root):
    return root / ".git" / "repo-ledger-serials.json"


def _read_state(root):
    import json
    path = _state_path(root)
    if not path.exists():
        return {}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise LedgerError("ERR_ALLOCATION_STATE", str(exc), f"{path}:1:1")
    if not isinstance(state, dict):
        raise LedgerError("ERR_ALLOCATION_STATE", "Invalid allocation high-water marks", f"{path}:1:1")
    return state


def _write_state(root, state):
    import json
    from .registry import atomic_write
    atomic_write(_state_path(root), json.dumps(state, indent=2) + "\n")


def _namespaces_block(keys, names):
    lines = ["", "[namespaces]"]
    for key in keys:
        lines += ["", f"[namespaces.keys.{key}]", f'name = "{names.get(key, "")}"']
    return "\n".join(lines) + "\n"


def apply(root, registry, specs, names=None, rewrite_globs=()):
    """Carry out a READY preview: registry rows, ledger.toml, high-water marks, chosen prose files.

    Runs under the allocation lock in the main worktree. Nothing is written unless the
    preview is READY, the ledger has no archive registries and no [namespaces] table yet.
    """
    import tomllib
    from .config import LedgerConfig
    from .registry import EntityRegistry, FileLock, atomic_write
    names = names or {}
    root = registry._main_worktree_root()
    with FileLock(root / ".git" / "repo-ledger-allocate.lock"):
        config_path = root / "ledger.toml"
        fresh = EntityRegistry.load_configured(root, LedgerConfig.load(config_path))
        cfg = fresh.config
        result = preview(root, fresh, specs)
        if result["status"] != "READY":
            raise LedgerError("ERR_MIGRATE_BLOCKED", "The preview is BLOCKED; resolve its conflicts and "
                              "unmapped rows first", category="violation")
        if cfg.archive_registry_paths:
            raise LedgerError("ERR_MIGRATE_BLOCKED", "Ledgers with archive registries are not migrated "
                              "automatically yet", category="configuration")
        config_text = config_path.read_text(encoding="utf-8")
        if "namespaces" in tomllib.loads(config_text):
            raise LedgerError("ERR_MIGRATE_BLOCKED", "ledger.toml already has [namespaces]; remove it or "
                              "migrate by hand", category="configuration")
        keys = sorted({key for _, _, _, key in parse_maps(cfg, specs)})
        unknown = set(names) - set(keys)
        if unknown:
            raise LedgerError("ERR_MIGRATE_MAP", "--name for a key that no --map uses: "
                              + ", ".join(sorted(unknown)), category="configuration")
        if any('"' in value or "\\" in value or "\n" in value for value in names.values()):
            raise LedgerError("ERR_MIGRATE_MAP", "Project names may not contain quotes, backslashes or "
                              "line breaks", category="configuration")
        renames = {row["old"]: row["new"] for row in result["rows"]}
        new_config_text = config_text.rstrip("\n") + "\n" + _namespaces_block(keys, names)
        # Validate the result in memory before any write.
        for row in fresh.main_rows:
            row.parent = renames.get(row.parent, row.parent)
            if row.supersedes:
                row.supersedes = ",".join(renames.get(t.strip(), t.strip()) for t in row.supersedes.split(","))
            if row.id in renames:
                row.legacy = row.id
                row.id = renames[row.id]
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "ledger.toml"
            probe.write_text(new_config_text, encoding="utf-8")
            new_cfg = LedgerConfig.load(probe)
        fresh.config = new_cfg
        rewritten = []
        for rel in _scan_files(root, cfg):
            if not any(fnmatch.fnmatchcase(rel, g) for g in rewrite_globs):
                continue
            path = safe_file(root, rel)
            text = path.read_text(encoding="utf-8")
            pattern = re.compile(r"(?<![A-Za-z0-9_-])(" + "|".join(re.escape(o) for o in renames) + r")(?![A-Za-z0-9_-])")
            new_text, count = pattern.subn(lambda m: renames[m[1]], text)
            if count:
                rewritten.append((path, new_text, rel, count))
        state = _read_state(root)
        for new_id in renames.values():
            scope, number = new_id.rsplit("-", 1)
            state[scope] = max(state.get(scope, 0), int(number))
        # Durable writes: high-water first (as allocate does), then registry, config, prose.
        _write_state(root, state)
        fresh.rows = fresh.main_rows
        fresh.save()
        atomic_write(config_path, new_config_text)
        for path, new_text, _, _ in rewritten:
            atomic_write(path, new_text)
        EntityRegistry.load_configured(root, LedgerConfig.load(config_path))
    result["writes"] = "registry, ledger.toml, high-water marks" + (", prose files" if rewritten else "")
    result["rewritten"] = [{"file": rel, "replacements": count} for _, _, rel, count in rewritten]
    result["status"] = "APPLIED"
    return result
