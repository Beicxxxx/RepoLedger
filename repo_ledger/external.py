"""Cross-project IDs: this ledger's export, committed snapshots of other projects' exports,
and the federated ID table.

``repo-ledger export`` writes a deterministic JSON list of this ledger's entities under their
canonical ``KEY-TYPE-N`` IDs. Another project copies that file into its own repository with
``repo-ledger external sync`` (declared as ``[[external]]``) and commits it. ``check`` then
verifies keyed references against the copy without reading any other repository and without
network access. A copy that is older than its source is reported by ``external status`` only;
it never turns ``check`` red, so one project's new entities do not break every other project.
"""
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path

from .config import LedgerConfig, NAMESPACE_KEY_RE, find_config_file
from .errors import Issue, LedgerError
from .git import safe_file
from .ids import canonical_id

SCHEMA = "repo-ledger-export/1"
EXPORT_FIELDS = ("id", "name", "status", "parent", "supersedes", "legacy")


def _canonical(cfg, entity_id):
    return canonical_id(cfg, entity_id) if entity_id else ""


def export_document(registry):
    cfg = registry.config
    if not cfg.namespaces.configured:
        raise LedgerError("ERR_EXPORT_NO_NAMESPACE", "An export needs [namespaces]: other projects "
                          "find these IDs by their project key", category="configuration")
    keys = [{"key": spec.key, "name": spec.name, "role": spec.role, "former": list(spec.former)}
            for spec in cfg.namespaces.keys.values()]
    types = {name: {"aliases": list(spec.aliases), "statuses": list(spec.allowed_statuses),
                    "description": spec.description} for name, spec in cfg.types.items()}
    entities = []
    for row in registry.rows:
        entities.append({
            "id": _canonical(cfg, row.id), "name": row.name, "status": row.status,
            "parent": _canonical(cfg, row.parent),
            "supersedes": ",".join(_canonical(cfg, t.strip()) for t in row.supersedes.split(","))
            if row.supersedes else "",
            "legacy": row.legacy})
    return {"schema": SCHEMA, "keys": keys, "types": types, "entities": entities}


def render_export(registry):
    """UTF-8, LF, one trailing newline; the same registry always gives the same bytes."""
    return json.dumps(export_document(registry), ensure_ascii=False, indent=2) + "\n"


def check_export(root, registry):
    """ERR_EXPORT_STALE when [export] check = true and the committed export differs."""
    cfg = registry.config
    if not (cfg.export.path and cfg.export.check):
        return [], None
    expected = render_export(registry)
    audit = {"path": cfg.export.path, "state": "fresh"}
    try:
        actual = safe_file(root, cfg.export.path).read_text(encoding="utf-8")
    except (OSError, UnicodeError, LedgerError):
        actual = None
    if actual != expected:
        audit["state"] = "missing" if actual is None else "stale"
        return [Issue("ERR_EXPORT_STALE", f"{cfg.export.path}:1:1", "",
                      f"The export is {audit['state']}; it must match the registry byte for byte",
                      "Run repo-ledger export and commit the file with the registry change.")], audit
    return [], audit


@dataclass
class Snapshot:
    path: str
    keys: dict = field(default_factory=dict)        # key or former key -> current key
    names: dict = field(default_factory=dict)       # current key -> project name
    aliases: dict = field(default_factory=dict)     # type spelling -> declared type
    entities: dict = field(default_factory=dict)    # canonical id -> entity dict
    digest: str = ""

    def find(self, namespace, spelling, number):
        key = self.keys.get(namespace)
        type_name = self.aliases.get(spelling)
        if key is None or type_name is None:
            return None
        return self.entities.get(f"{key}-{type_name}-{number}")


def parse_snapshot(text, path):
    def bad(reason):
        raise LedgerError("ERR_EXTERNAL_SNAPSHOT", reason, f"{path}:1:1", category="incomplete")
    try:
        data = json.loads(text)
    except ValueError as exc:
        bad(f"Not JSON: {exc}")
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        bad(f"Expected an export with schema {SCHEMA}")
    snap = Snapshot(path, digest=hashlib.sha256(text.encode("utf-8")).hexdigest()[:12])
    keys, types, entities = data.get("keys"), data.get("types"), data.get("entities")
    if not isinstance(keys, list) or not keys or not isinstance(types, dict) or not isinstance(entities, list):
        bad("An export needs keys, types and entities")
    for item in keys:
        if not isinstance(item, dict) or not NAMESPACE_KEY_RE.fullmatch(str(item.get("key", ""))):
            bad("Every export key needs a valid key")
        snap.names[item["key"]] = str(item.get("name", ""))
        for spelling in [item["key"], *item.get("former", [])]:
            if not isinstance(spelling, str) or spelling in snap.keys:
                bad(f"Key {spelling!r} appears twice in the export")
            snap.keys[spelling] = item["key"]
    for name, spec in types.items():
        snap.aliases[name] = name
        for alias in (spec or {}).get("aliases", []):
            snap.aliases[alias] = name
    for entity in entities:
        if not isinstance(entity, dict) or not isinstance(entity.get("id"), str):
            bad("Every entity needs an id")
        snap.entities[entity["id"]] = entity
    return snap


def load_snapshots(root, cfg):
    """(snapshots, issues). A declared snapshot that cannot be read leaves the check incomplete."""
    snapshots, issues = [], []
    for entry in cfg.externals:
        try:
            text = safe_file(root, entry.snapshot).read_text(encoding="utf-8")
            snapshots.append(parse_snapshot(text, entry.snapshot))
        except (OSError, UnicodeError) as exc:
            issues.append(Issue("ERR_EXTERNAL_SNAPSHOT", f"{entry.snapshot}:1:1", "", str(exc),
                                "Run repo-ledger external sync, or remove the [[external]] entry.",
                                "incomplete"))
        except LedgerError as exc:
            issues.append(exc.issue)
    return snapshots, issues


def key_reuse_issues(cfg, snapshots):
    """A key, current or former, belongs to one project only."""
    owners = {}
    for spec in cfg.namespaces.keys.values():
        for spelling in (spec.key, *spec.former):
            owners.setdefault(spelling, []).append("this ledger")
    for snap in snapshots:
        for spelling in snap.keys:
            owners.setdefault(spelling, []).append(snap.path)
    issues = []
    for spelling, places in sorted(owners.items()):
        if len(places) > 1:
            issues.append(Issue("ERR_NAMESPACE_REUSED", f"{places[-1]}:1:1", spelling,
                                f"Project key {spelling} is used by " + " and ".join(places),
                                "A key, current or former, is never given to a second project; "
                                "rename one of them."))
    return issues


def _source_export(source, base):
    """Path of the export file a [[external]] source names (a .json file or a repository)."""
    path = (base / source).resolve() if not Path(source).is_absolute() else Path(source)
    if path.suffix == ".json":
        return path
    config = find_config_file(path)
    if config is None:
        raise LedgerError("ERR_EXTERNAL_SOURCE", f"No ledger.toml under {source}", category="configuration")
    cfg = LedgerConfig.load(config)
    return config.parent / (cfg.export.path or ".ledger/export.json")


def sync(root, cfg):
    """Copy each source export into its snapshot path after validating it. Returns a report."""
    report = []
    for entry in cfg.externals:
        item = {"snapshot": entry.snapshot, "source": entry.source}
        if not entry.source:
            item["state"] = "no source declared"
            report.append(item)
            continue
        source = _source_export(entry.source, root)
        text = source.read_text(encoding="utf-8")
        snap = parse_snapshot(text, str(source))
        target = safe_file(root, entry.snapshot)
        target.parent.mkdir(parents=True, exist_ok=True)
        old = target.read_text(encoding="utf-8") if target.exists() else None
        if old != text:
            target.write_text(text, encoding="utf-8", newline="\n")
        item.update({"state": "unchanged" if old == text else ("created" if old is None else "updated"),
                     "keys": sorted(snap.names), "entities": len(snap.entities), "sha256": snap.digest})
        report.append(item)
    return report


def status(root, cfg):
    report = []
    for entry in cfg.externals:
        item = {"snapshot": entry.snapshot, "source": entry.source}
        try:
            text = safe_file(root, entry.snapshot).read_text(encoding="utf-8")
            snap = parse_snapshot(text, entry.snapshot)
            item.update({"keys": sorted(snap.names), "entities": len(snap.entities), "sha256": snap.digest})
        except (OSError, UnicodeError, LedgerError) as exc:
            item["state"] = f"unreadable: {exc}"
            report.append(item)
            continue
        if not entry.source:
            item["state"] = "no source declared"
        else:
            try:
                source_text = _source_export(entry.source, root).read_text(encoding="utf-8")
                item["state"] = "current" if source_text == text else "stale: run repo-ledger external sync"
            except (OSError, UnicodeError, LedgerError) as exc:
                item["state"] = f"source unavailable: {exc}"
        report.append(item)
    return report


def render_total(registry, snapshots):
    """One Markdown page: every project this ledger knows, with every ID and its full name."""
    cfg = registry.config
    projects = []
    if cfg.namespaces.configured:
        local = parse_snapshot(render_export(registry), cfg.registry_path)
        projects.append(("this ledger", local))
    projects += [(snap.path, snap) for snap in snapshots]
    digest = hashlib.sha256("".join(s.digest for _, s in projects).encode()).hexdigest()[:12]
    lines = [f"<!-- sources-sha256: {digest}; generated by repo-ledger total; do not edit by hand -->",
             "# 各项目编号总表", ""]
    lines.append("| 代号 | 项目 | 编号数 |")
    lines.append("| --- | --- | --- |")
    rows = []
    for source, snap in projects:
        for key, name in snap.names.items():
            former = [k for k, current in snap.keys.items() if current == key and k != key]
            label = key + (f"（曾用 {'、'.join(former)}）" if former else "")
            count = sum(1 for eid in snap.entities if eid.startswith(f"{key}-"))
            rows.append((key, label, name or source, count))
    for _, label, name, count in sorted(rows):
        lines.append(f"| {label} | {_cell(name)} | {count} |")
    for key, label, name, _ in sorted(rows):
        snap = next(s for _, s in projects if key in s.names)
        lines += ["", f"## {key} {name}".rstrip(), ""]
        lines.append("| 编号 | 全名 | 状态 |")
        lines.append("| --- | --- | --- |")
        for eid, entity in snap.entities.items():
            if eid.startswith(f"{key}-"):
                lines.append(f"| {eid} | {_cell(entity.get('name', ''))} | {_cell(entity.get('status', ''))} |")
    return "\n".join(lines) + "\n"


def _cell(text):
    return str(text).replace("\\", "\\\\").replace("|", "\\|")
