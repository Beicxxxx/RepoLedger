"""Rename a project key: the new key takes over, the old key stays as a former key for good.

``repo-ledger namespace rename OLD NEW`` previews; ``--apply`` writes. The old key is kept
in ``former`` so every old spelling still resolves, and it can never be given to another
project. A single-project ledger stores short IDs, so its registry does not change; a
several-project ledger rewrites the ``OLD-`` prefix of id, parent and supersedes. The
numbers never change.
"""
import re
import tempfile
from pathlib import Path

from .config import LedgerConfig, NAMESPACE_KEY_RE, reserved_names
from .errors import LedgerError


def _fail(reason, category="configuration"):
    raise LedgerError("ERR_NAMESPACE_RENAME", reason, category=category)


def _edit_config(text, old, new):
    header = re.compile(rf"^\[namespaces\.keys\.{re.escape(old)}\][ \t]*$", re.M)
    if len(header.findall(text)) != 1:
        _fail(f"ledger.toml must declare the key as its own table [namespaces.keys.{old}]")
    text = header.sub(f"[namespaces.keys.{new}]", text)
    default = re.compile(rf'^(default[ \t]*=[ \t]*)"{re.escape(old)}"', re.M)
    text = default.sub(rf'\g<1>"{new}"', text)
    start = text.index(f"[namespaces.keys.{new}]")
    end_match = re.compile(r"^\[", re.M).search(text, start + 1)
    end = end_match.start() if end_match else len(text)
    body = text[start:end]
    former = re.compile(r"^former[ \t]*=[ \t]*\[(.*?)\][ \t]*$", re.M)
    found = former.search(body)
    if found:
        items = found.group(1).strip()
        merged = f'former = [{items}, "{old}"]' if items else f'former = ["{old}"]'
        body = body[:found.start()] + merged + body[found.end():]
    else:
        first_line_end = body.index("\n") + 1 if "\n" in body else len(body)
        body = body[:first_line_end] + f'former = ["{old}"]\n' + body[first_line_end:]
    return text[:start] + body + text[end:]


def plan(root, registry, old, new):
    cfg = registry.config
    ns = cfg.namespaces
    if not ns.configured or old not in ns.keys:
        _fail(f"{old} is not a current key of this ledger")
    if not NAMESPACE_KEY_RE.fullmatch(new) or new in reserved_names(cfg):
        _fail(f"New key {new} must be 1-5 uppercase letters or digits with at least one letter, "
              "and not a type name or alias")
    if new in ns.local_keys() or new in ns.external:
        _fail(f"Key {new} is already used here, as a key, a former key or an external key")
    if cfg.externals:
        from .external import load_snapshots
        snapshots, _ = load_snapshots(root, cfg)
        for snap in snapshots:
            if new in snap.keys:
                _fail(f"Key {new} belongs to the project in {snap.path}")
    config_path = root / "ledger.toml"
    new_text = _edit_config(config_path.read_text(encoding="utf-8"), old, new)
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "ledger.toml"
        probe.write_text(new_text, encoding="utf-8")
        new_cfg = LedgerConfig.load(probe)
    if new not in new_cfg.namespaces.keys or old not in new_cfg.namespaces.keys[new].former:
        _fail("The edited ledger.toml did not keep the old key as a former key", "incomplete")
    renames = {}
    if ns.qualified:
        for row in registry.main_rows:
            if row.id.startswith(f"{old}-"):
                renames[row.id] = f"{new}-{row.id[len(old) + 1:]}"
    return {"status": "READY", "old": old, "new": new, "config": new_text, "renames": renames,
            "registry_changes": len(renames),
            "follow_up": ["Run repo-ledger export and commit it, if [export] is declared.",
                          "Regenerate index pages and the total table, if you use them.",
                          "Other projects keep resolving the old key once they sync the new export."]}


def apply(root, registry, old, new):
    from .registry import EntityRegistry, FileLock, atomic_write
    from .migrate import _read_state, _write_state
    root = registry._main_worktree_root()
    with FileLock(root / ".git" / "repo-ledger-allocate.lock"):
        fresh = EntityRegistry.load_configured(root, LedgerConfig.load(root / "ledger.toml"))
        result = plan(root, fresh, old, new)
        renames = result["renames"]
        if renames and fresh.config.archive_registry_paths:
            _fail("Several-project ledgers with archive registries are not renamed automatically yet")
        state = _read_state(root)
        for scope in [s for s in state if s.startswith(f"{old}-")]:
            state[f"{new}-{scope[len(old) + 1:]}"] = max(state.get(f"{new}-{scope[len(old) + 1:]}", 0),
                                                        state.pop(scope))
        for row in fresh.main_rows:
            row.parent = renames.get(row.parent, row.parent)
            if row.supersedes:
                row.supersedes = ",".join(renames.get(t.strip(), t.strip()) for t in row.supersedes.split(","))
            row.id = renames.get(row.id, row.id)
        _write_state(root, state)
        if renames:
            fresh.rows = fresh.main_rows
            fresh.save()
        atomic_write(root / "ledger.toml", result["config"])
        EntityRegistry.load_configured(root, LedgerConfig.load(root / "ledger.toml"))
    result["status"] = "APPLIED"
    return result
