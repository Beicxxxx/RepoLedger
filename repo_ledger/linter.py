"""Read-only working tree validation with an auditable scan inventory."""
import bisect
import fnmatch
import itertools
from pathlib import Path
import re
from .errors import Issue, LedgerError
from .ids import classify, reference_pattern
from .git import inventory, safe_file

# Pages written by repo-ledger index are registry content; with [index] check = true a page that
# matches its regeneration byte for byte is verified instead of being rescanned as prose.
GENERATED_PAGE_REASON = "generated index page verified by the index check"
# A bare full object ID (SHA-1 or SHA-256) is a commit-shaped anchor, which is not supported;
# any shorter or longer hex-looking value is an ordinary path. index uses the same rule.
COMMIT_ANCHOR_RE = re.compile(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}")


def _emitter(registry, issues):
    def emit(code, row, reason):
        source = registry.sources.get(row.id, registry.path)
        issues.append(Issue(code, f"{source}:{registry.lines.get(row.id, 1)}:1",
                            row.id, reason, "Inspect the entity and its evidence; correct the cause explicitly."))
    return emit


def check_registry_invariants(registry, root):
    tracked, _, _ = inventory(root)
    issues = []
    emit = _emitter(registry, issues)
    for row in registry.rows:
        cfg = registry.config.types[row.id.rsplit("-", 1)[0].rsplit("-", 1)[-1]]
        anchor = row.anchor
        if not anchor and cfg.require_anchor:
            emit("ERR_MISSING_ANCHOR", row, "A tracked evidence file is required")
        elif anchor:
            if ":" in anchor or COMMIT_ANCHOR_RE.fullmatch(anchor):
                emit("ERR_UNSUPPORTED_ANCHOR", row, "Historical anchors are not supported; no object validity is inferred")
            else:
                try:
                    path = safe_file(root, anchor)
                    if anchor not in tracked or not path.is_file():
                        emit("ERR_ANCHOR_NOT_FOUND", row, f"Anchor must be an existing tracked regular file: {anchor}")
                except LedgerError as exc:
                    emit(exc.issue.code, row, exc.issue.reason)
    return issues + relation_issues(registry)


def relation_issues(registry):
    """Relation existence, self-reference and cycle checks; they need no Git inventory."""
    issues = []
    emit = _emitter(registry, issues)
    rows = {r.id: r for r in registry.rows}
    for relation in ("parent", "supersedes"):
        graph = {}
        for row in registry.rows:
            targets = ([row.parent] if row.parent else []) if relation == "parent" else (
                [t.strip() for t in row.supersedes.split(",")] if row.supersedes else [])
            graph[row.id] = targets
            for target in targets:
                if target == row.id:
                    emit("ERR_SELF_REFERENCE", row, f"{relation} references itself")
                elif target not in rows:
                    emit("ERR_RELATION_NOT_FOUND", row, f"{relation} target does not exist: {target}")
        # Iterative DFS avoids recursion depth failures on long task histories.
        colors = {}
        for start in graph:
            if colors.get(start):
                continue
            stack = [(start, False)]
            while stack:
                node, leaving = stack.pop()
                if leaving:
                    colors[node] = 2
                    continue
                if colors.get(node) == 2:
                    continue
                colors[node] = 1
                stack.append((node, True))
                for target in graph[node]:
                    if target not in graph or target == node:
                        continue
                    if colors.get(target) == 1:
                        emit("ERR_RELATION_CYCLE", rows[node], f"Cycle in {relation} through {target}")
                    elif not colors.get(target):
                        stack.append((target, False))
    return issues

_LEFT_JOINED = re.compile(r"[\w-]")
DATA_FILE_REASON = "export or external snapshot parsed separately"


def scan(root, registry, generated=frozenset()):
    tracked, new, git_ignored = inventory(root)
    cfg = registry.config
    audit = {"view": "worktree", "scope": "full configured text scope",
             "tracked": sorted(tracked), "untracked": sorted(new),
             "git_ignored": git_ignored, "ignore_globs": cfg.ignore_globs,
             "reference_exemptions": {path: list(tokens)
                                      for path, tokens in cfg.reference_exemptions.items()},
             "suppressed": [], "scanned": [], "excluded": []}
    issues = []
    # The left boundary is tested in Python: a leading look-behind stops the regex engine from
    # skipping ahead on the first letters, which made this scan several times slower.
    snapshots, snapshot_owner = [], {}
    if cfg.externals:
        from .external import key_reuse_issues, load_snapshots
        snapshots, snapshot_issues = load_snapshots(root, cfg)
        issues += snapshot_issues + key_reuse_issues(cfg, snapshots)
        for snap in snapshots:
            for spelling in snap.keys:
                snapshot_owner.setdefault(spelling, snap)
        audit["external"] = [{"snapshot": snap.path, "keys": sorted(snap.names),
                              "entities": len(snap.entities), "sha256": snap.digest} for snap in snapshots]
    pattern = reference_pattern(cfg, extra_spellings={a for snap in snapshots for a in snap.aliases})
    known = {r.id for r in registry.rows}
    data_files = set(cfg.data_files())
    namespaced = cfg.namespaces.configured
    aliased = bool(cfg.type_aliases())
    if namespaced:
        # Added only with [namespaces]; every existing field is unchanged otherwise.
        audit["namespaces"] = {"default": cfg.namespaces.default,
                               "keys": list(cfg.namespaces.keys),
                               "former": [f for spec in cfg.namespaces.keys.values() for f in spec.former],
                               "external": list(cfg.namespaces.external),
                               "foreign_references": [], "foreign_count": 0}
    legacy_aliases = {r.legacy for r in registry.rows if r.legacy}
    exemptions = [(path, set(tokens)) for path, tokens in cfg.reference_exemptions.items()
                  if cfg.reference_exemptions]
    for rel in sorted(tracked | new):
        reason = None
        if rel in [cfg.registry_path, *cfg.archive_registry_paths]:
            reason = "authoritative registry parsed separately"
        elif rel in generated:
            reason = GENERATED_PAGE_REASON
        elif rel in data_files:
            reason = DATA_FILE_REASON
        elif any(fnmatch.fnmatchcase(rel, p) for p in cfg.ignore_globs):
            reason = "configured ignore"
        elif Path(rel).suffix not in set(cfg.code_extensions) | {".md"}:
            reason = "extension outside scope"
        if reason:
            audit["excluded"].append({"file": rel, "reason": reason})
            continue
        try:
            content = safe_file(root, rel).read_text(encoding="utf-8")
            audit["scanned"].append(rel)
        except (OSError, UnicodeError, LedgerError) as exc:
            issues.append(Issue("ERR_SCAN_INCOMPLETE", f"{rel}:1:1", "", str(exc),
                                "Restore a readable UTF-8 regular file in the repository.", "incomplete"))
            continue
        # One pass over the whole file; line numbers are worked out only for unknown tokens.
        # Every splitlines() separator is outside [\w-], so whole-text matches equal per-line ones.
        starts = None
        for match in pattern.finditer(content):
            token = match[0]
            if token in known or (match.start() and _LEFT_JOINED.match(content, match.start() - 1)):
                continue
            resolved = None
            owner = snapshot_owner.get(match["ns"]) if namespaced and match["ns"] else None
            if owner is not None:
                if starts is None:
                    starts = list(itertools.accumulate(
                        (len(part) for part in content.splitlines(keepends=True)), initial=0))
                number = bisect.bisect_right(starts, match.start())
                column = match.start() - starts[number - 1] + 1
                if owner.find(match["ns"], match["type"], match["num"]) is not None:
                    ns_audit = audit["namespaces"]
                    ns_audit["foreign_count"] += 1
                    if len(ns_audit["foreign_references"]) < 50:
                        ns_audit["foreign_references"].append(
                            {"file": rel, "line": number, "column": column, "token": token,
                             "verified": owner.path})
                else:
                    issues.append(Issue("ERR_UNREGISTERED_ENTITY", f"{rel}:{number}:{column}", token,
                                        f"Not in the snapshot {owner.path} of project {owner.keys[match['ns']]}",
                                        "Check the ID with lookup; if the other project added it recently, "
                                        "run repo-ledger external sync."))
                continue
            if namespaced or aliased:
                resolved = classify(cfg, match["ns"] if namespaced else "", match["type"], match["num"])
                if resolved.kind == "local" and resolved.local_id in known:
                    continue
                if resolved.kind == "invalid":
                    # A type spelling only another project's snapshot declares, without its key.
                    continue
            if starts is None:
                starts = list(itertools.accumulate(
                    (len(part) for part in content.splitlines(keepends=True)), initial=0))
            number = bisect.bisect_right(starts, match.start())
            column = match.start() - starts[number - 1] + 1
            if resolved is not None and resolved.kind == "foreign":
                # Another project's ID: recorded for audit; snapshots that verify it come later.
                ns_audit = audit["namespaces"]
                ns_audit["foreign_count"] += 1
                if len(ns_audit["foreign_references"]) < 50:
                    ns_audit["foreign_references"].append(
                        {"file": rel, "line": number, "column": column, "token": token})
                continue
            if resolved is not None and resolved.kind == "bare":
                if token in legacy_aliases:
                    # A pre-migration spelling: lookup decodes it and the legacy guard reports it.
                    continue
                issues.append(Issue("ERR_AMBIGUOUS_BARE_ID", f"{rel}:{number}:{column}", token,
                                    "A short TYPE-N names no entity in a ledger with several project keys",
                                    "Write the project key, for example "
                                    f"{next(iter(cfg.namespaces.keys))}-{token}, after checking with lookup."))
                continue
            if resolved is not None and resolved.kind == "unknown_namespace":
                issues.append(Issue("ERR_UNKNOWN_NAMESPACE", f"{rel}:{number}:{column}", token,
                                    f"Project key {resolved.namespace} is neither this ledger's key "
                                    "nor a declared external key",
                                    "Fix the project key, or add it to [namespaces] external if it is "
                                    "another project's key."))
                continue
            exemption = next((tokens for path, tokens in exemptions
                              if _matches_glob(rel, path) and token in tokens), None)
            if exemption is not None:
                # Narrow, declared suppression: recorded, never silent.
                if len(audit["suppressed"]) < 50:
                    audit["suppressed"].append(
                        {"file": rel, "line": number, "column": column, "token": token})
                continue
            issues.append(Issue("ERR_UNREGISTERED_ENTITY", f"{rel}:{number}:{column}",
                                token, "Reference has no registered entity",
                                "Lookup existing entities; fix a typo, allocate a genuinely "
                                "new entity, or declare a narrow reference_exemptions token."))
    return issues, audit


def _matches_glob(rel, pattern):
    """Make the common ``**/name`` spelling include repository-root files."""
    return fnmatch.fnmatchcase(rel, pattern) or (
        pattern.startswith("**/") and fnmatch.fnmatchcase(rel, pattern[3:]))


def _matches_any(rel, patterns):
    return any(_matches_glob(rel, pattern) for pattern in patterns)


def _masked_by_columns(line, start, end, rel, masks):
    selected = {number for pattern, numbers in masks.items()
                if _matches_glob(rel, pattern) for number in numbers}
    if not selected:
        return False
    delimiter = "|" if "|" in line else "\t" if "\t" in line else "," if "," in line else None
    if delimiter is None:
        return False
    spans = []
    cursor = 0
    for match in re.finditer(re.escape(delimiter), line):
        spans.append((cursor, match.start()))
        cursor = match.end()
    spans.append((cursor, len(line)))
    if delimiter == "|" and line.startswith("|"):
        spans = spans[1:]
    if delimiter == "|" and line.endswith("|"):
        spans = spans[:-1]
    return any(index in selected and start >= left and end <= right
               for index, (left, right) in enumerate(spans, 1))


def _fence_start(line):
    match = re.match(r"^\s*(`{3,}|~{3,})\s*([^\s`~]*)", line)
    return (match.group(1)[0], match.group(2)) if match else None


def scan_legacy(root, registry, generated=frozenset()):
    """Reject explicitly enumerated retired aliases in a declared text scope.

    The regular expression is generated only from escaped, configured literal
    tokens and registry legacy values.  Users cannot supply a shape regex.
    """
    tracked, new, git_ignored = inventory(root)
    cfg = registry.config
    guard = cfg.legacy_guard
    effective_scope = guard.scope_globs or [
        pattern
        for extension in sorted(set(cfg.code_extensions) | {".md"})
        for pattern in (f"*{extension}", f"**/*{extension}")
    ]
    audit = {
        "enabled": guard.enabled,
        "scope_globs": effective_scope,
        "exclude_globs": list(guard.exclude_globs),
        "file_exemptions": list(guard.file_exemptions),
        "column_masks": dict(guard.column_masks),
        "fence_exemptions": list(guard.fence_exemptions),
        "string_line_exemptions": dict(guard.string_line_exemptions),
        "tracked": sorted(tracked),
        "untracked": sorted(new),
        "git_ignored": git_ignored,
        "scanned": [],
        "excluded": [],
        "blind_spots": [
            "JSON object keys are not structurally audited; this is a line-oriented guard, "
            "not proof that generated or escaped key names are covered."
        ],
    }
    if not guard.enabled:
        audit["excluded"].append({"file": "<guard>", "reason": "legacy guard disabled by configuration"})
        return [], audit

    legacy_to_id = {row.legacy: row.id for row in registry.rows if row.legacy}
    tokens = sorted(set(guard.forbidden_tokens) | set(legacy_to_id), key=lambda value: (-len(value), value))
    audit["tokens"] = tokens
    ambiguous = guard.ambiguous_tokens
    if ambiguous:
        unknown = sorted(set(ambiguous) - set(tokens))
        if unknown:
            raise LedgerError(
                "ERR_CONFIG", "legacy_guard.ambiguous_tokens names tokens that are neither "
                f"forbidden_tokens nor registry legacy values: {', '.join(unknown)}",
                category="configuration")
        # Present only when declared, so configurations without it keep their output.
        audit["ambiguous_tokens"] = {token: list(scope) for token, scope in sorted(ambiguous.items())}
        audit["ambiguous_suppressed"] = []
        audit["ambiguous_suppressed_count"] = 0
    if not tokens:
        return [], audit
    pattern = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(token) for token in tokens) + r")(?![\w-])")
    issues = []
    for rel in sorted(tracked | new):
        reason = None
        if rel in [cfg.registry_path, *cfg.archive_registry_paths]:
            reason = "authoritative registry parsed separately"
        elif rel in generated:
            reason = GENERATED_PAGE_REASON
        elif rel in cfg.data_files():
            reason = DATA_FILE_REASON
        elif any(fnmatch.fnmatchcase(rel, pattern) for pattern in cfg.ignore_globs):
            reason = "configured ledger ignore"
        elif _matches_any(rel, guard.exclude_globs):
            reason = "legacy guard range exclusion"
        elif not _matches_any(rel, effective_scope):
            reason = "outside declared legacy guard scope"
        elif _matches_any(rel, guard.file_exemptions):
            reason = "legacy guard whole-file exemption"
        if reason:
            audit["excluded"].append({"file": rel, "reason": reason})
            continue
        try:
            content = safe_file(root, rel).read_text(encoding="utf-8")
            audit["scanned"].append(rel)
        except (OSError, UnicodeError, LedgerError) as exc:
            issues.append(Issue("ERR_SCAN_INCOMPLETE", f"{rel}:1:1", "", str(exc),
                                "Restore a readable UTF-8 regular file in the repository.", "incomplete"))
            continue

        fence = None
        line_patterns = [(pattern, numbers) for pattern, numbers in guard.string_line_exemptions.items()
                         if _matches_glob(rel, pattern)]
        for number, line in enumerate(content.splitlines(), 1):
            marker = _fence_start(line)
            if fence:
                if marker and marker[0] == fence[0]:
                    fence = None
                elif fence[1] in guard.fence_exemptions:
                    continue
            elif marker:
                if marker[1] in guard.fence_exemptions:
                    fence = marker
                    continue
            if any(number in numbers for _, numbers in line_patterns):
                continue
            for match in pattern.finditer(line):
                if _masked_by_columns(line, match.start(), match.end(), rel, guard.column_masks):
                    continue
                token = match[0]
                if token in ambiguous and not _matches_any(rel, ambiguous[token]):
                    # Outside the token's declared scope it is ordinary text (H2, D3): counted
                    # and listed in the audit, not reported.
                    audit["ambiguous_suppressed_count"] += 1
                    if len(audit["ambiguous_suppressed"]) < 50:
                        audit["ambiguous_suppressed"].append(
                            {"file": rel, "line": number, "column": match.start() + 1, "token": token})
                    continue
                entity = legacy_to_id.get(token, token)
                issues.append(Issue(
                    "ERR_RETIRED_CODE", f"{rel}:{number}:{match.start() + 1}", entity,
                    f"Retired alias appears in the declared scan scope: {token}",
                    "Decode the alias with repo-ledger lookup and write the current ID; add only a narrow, documented exemption if this is teaching data."
                ))
    return issues, audit


def lint_all(root, registry):
    """Library form of check: invariants, reference scan, retired-code guard, index check, naming guards."""
    from .naming import scan_naming
    index_issues, generated = [], frozenset()
    if registry.config.index.check:
        from .index import verify_configured_index
        index_issues, _, generated = verify_configured_index(root, registry.config)
    from .external import check_export
    public_issues = check_export(root, registry)[0]
    if registry.config.public_guard.enabled:
        from .public import scan_public
        public_issues += scan_public(root, registry)[0]
    return (check_registry_invariants(registry, root) + scan(root, registry, generated)[0]
            + scan_legacy(root, registry, generated)[0] + index_issues + scan_naming(root, registry)[0]
            + public_issues)

def aggregate(issues):
    groups = {}
    for issue in issues:
        key = (issue.code, issue.entity, issue.reason, issue.category)
        if key not in groups:
            groups[key] = {**issue.to_dict(), "count": 0, "locations": []}
        group = groups[key]
        group["count"] += 1
        if len(group["locations"]) < 10:
            group["locations"].append(issue.location)
    return list(groups.values())
