"""Public-output guard: files published outside the project must not show internal IDs.

Unlike the reference scan, this guard reads every character of a published file, including
code blocks, inline code and LaTeX comments, because platforms such as arXiv publish the
source. It matches every spelling of an internal ID that this configuration knows:
``TYPE-N`` and ``TYPE_N`` for declared types and their aliases, with or without a project-key
prefix, display prefixes such as ``任务-N``, registered legacy aliases that contain a letter
and a digit, and (optionally) the bare project keys. Exemptions are exact file-and-token
pairs, recorded in the audit, never shapes.
"""
import fnmatch
import re
from pathlib import Path

from .config import PUBLIC_TEXT_EXTENSIONS
from .errors import Issue, LedgerError
from .git import inventory, safe_file

CODE = "ERR_INTERNAL_ID_IN_PUBLIC"
_LEGACY_SHAPE = re.compile(r"(?=.*[A-Za-z])(?=.*[0-9])")


def _matches(rel, patterns):
    return any(fnmatch.fnmatchcase(rel, p) for p in patterns)


def _patterns(registry):
    cfg = registry.config
    spellings = "|".join(re.escape(t) for t in cfg.type_spellings())
    parts = [rf"(?<![A-Za-z0-9-])(?:[A-Z0-9]{{1,5}}-)?(?:{spellings})[-_][0-9]+(?![A-Za-z0-9])"]
    prefixes = cfg.full_name_guard.display_prefixes
    if prefixes:
        names = "|".join(re.escape(p) for p in sorted(prefixes, key=len, reverse=True))
        parts.append(rf"(?<![A-Za-z0-9-])(?:{names})-[0-9]+(?![A-Za-z0-9])")
    legacy = sorted({row.legacy for row in registry.rows if row.legacy and _LEGACY_SHAPE.match(row.legacy)},
                    key=len, reverse=True)
    if legacy:
        parts.append(r"(?<![A-Za-z0-9_-])(?:" + "|".join(re.escape(t) for t in legacy)
                     + r")(?![A-Za-z0-9_-])")
    if cfg.public_guard.flag_namespace_keys and cfg.namespaces.configured:
        keys = sorted(cfg.namespaces.local_keys() | set(cfg.namespaces.external), key=len, reverse=True)
        parts.append(r"(?<![A-Za-z0-9_-])(?:" + "|".join(re.escape(k) for k in keys)
                     + r")(?![A-Za-z0-9_-])")
    return re.compile("|".join(f"(?:{p})" for p in parts))


def scan_text(registry, rel, text, audit, exemptions=()):
    """Issues for one published text; ``exemptions`` are the literal tokens allowed in it."""
    pattern = _patterns(registry)
    issues = []
    for number, line in enumerate(text.splitlines(), 1):
        for match in pattern.finditer(line):
            token, column = match[0], match.start() + 1
            if token in exemptions:
                if len(audit["suppressed"]) < 50:
                    audit["suppressed"].append({"file": rel, "line": number, "column": column, "token": token})
                continue
            issues.append(Issue(CODE, f"{rel}:{number}:{column}", token,
                                "Internal ID in a file published outside the project",
                                "Replace it with a descriptive name; if it is not an internal ID (for "
                                "example an external benchmark name), add a [public_guard.exemptions] "
                                "entry for this file and token."))
    return issues


def scan_public(root, registry):
    """Scan the files that [public_guard] scope_globs declare as published."""
    cfg = registry.config.public_guard
    audit = {"scope_globs": list(cfg.scope_globs), "exclude_globs": list(cfg.exclude_globs),
             "exemptions": {path: list(tokens) for path, tokens in cfg.exemptions.items()},
             "scanned": [], "excluded": [], "suppressed": []}
    issues = []
    if not cfg.scope_globs:
        return issues, audit
    tracked, new, _ = inventory(root)
    for rel in sorted(tracked | new):
        if not _matches(rel, cfg.scope_globs):
            continue
        if _matches(rel, cfg.exclude_globs):
            audit["excluded"].append({"file": rel, "reason": "public_guard exclude_globs"})
            continue
        if Path(rel).suffix.lower() not in PUBLIC_TEXT_EXTENSIONS:
            audit["excluded"].append({"file": rel, "reason": "not a text source; check the file it is built from"})
            continue
        try:
            text = safe_file(root, rel).read_text(encoding="utf-8")
        except (OSError, UnicodeError, LedgerError) as exc:
            issues.append(Issue("ERR_SCAN_INCOMPLETE", f"{rel}:1:1", "", str(exc),
                                "Restore a readable UTF-8 regular file in the repository.", "incomplete"))
            continue
        audit["scanned"].append(rel)
        allowed = set()
        for path, tokens in cfg.exemptions.items():
            if fnmatch.fnmatchcase(rel, path):
                allowed |= set(tokens)
        issues += scan_text(registry, rel, text, audit, allowed)
    return issues, audit
