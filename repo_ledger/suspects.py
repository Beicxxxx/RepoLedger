"""Report-only list of spellings that look like internal IDs but are not registered forms.

The tool cannot tell a temporary code from ordinary text by shape alone, so this never fails a
check. It lists candidates for a person to confirm; a confirmed code goes into
``legacy_guard.forbidden_tokens`` (or becomes a legacy alias), after which ``check`` blocks it.

Kinds:
- ``case_or_separator``: a configured type spelling in another case or without the hyphen,
  such as ``task16``, ``Task-16``, ``TASK16`` or ``task_16`` (``TYPE_N`` in capitals is the
  sanctioned machine spelling and is not listed).
- ``letter_suffix``: one or two capitals, digits and a lower-case letter, such as ``G0b``.
- ``date_like``: a type spelling followed by a four-digit year, such as ``DEC-2026``.
"""
import fnmatch
import re
from pathlib import Path

from .errors import LedgerError
from .git import inventory, safe_file

LIMIT = 200


def _files(root, cfg):
    tracked, new, _ = inventory(root)
    skip = {cfg.registry_path, *cfg.archive_registry_paths, *cfg.data_files()}
    for rel in sorted(tracked | new):
        if rel in skip or any(fnmatch.fnmatchcase(rel, p) for p in cfg.ignore_globs):
            continue
        if Path(rel).suffix not in set(cfg.code_extensions) | {".md"}:
            continue
        yield rel


def scan_suspects(root, registry):
    cfg = registry.config
    spellings = sorted(cfg.type_spellings(), key=len, reverse=True)
    words = "|".join(re.escape(s) for s in spellings)
    case_re = re.compile(rf"(?<![A-Za-z0-9_-])(?i:{words})(?:[-_]?)[0-9]+(?![A-Za-z0-9])")
    sanctioned = re.compile(rf"(?:{words})[-_][0-9]+")
    suffix_re = re.compile(r"(?<![A-Za-z0-9_-])[A-Z]{1,2}[0-9]{1,3}[a-z](?![A-Za-z0-9])")
    date_re = re.compile(rf"(?<![A-Za-z0-9_-])(?:{words})-(?:19|20)[0-9]{{2}}(?![0-9])")
    known = set(cfg.legacy_guard.forbidden_tokens) | {r.legacy for r in registry.rows if r.legacy}
    hits, counts, scanned, where = [], {}, [], {}
    for rel in _files(root, cfg):
        try:
            text = safe_file(root, rel).read_text(encoding="utf-8")
        except (OSError, UnicodeError, LedgerError):
            continue
        scanned.append(rel)
        for number, line in enumerate(text.splitlines(), 1):
            found = []
            for match in case_re.finditer(line):
                if not sanctioned.fullmatch(match[0]):
                    found.append((match, "case_or_separator"))
            found += [(m, "letter_suffix") for m in suffix_re.finditer(line)]
            found += [(m, "date_like") for m in date_re.finditer(line)]
            for match, kind in found:
                token = match[0]
                if token in known:
                    continue
                counts[(token, kind)] = counts.get((token, kind), 0) + 1
                per_file = where.setdefault((token, kind), {})
                per_file[rel] = per_file.get(rel, 0) + 1
                if len(hits) < LIMIT:
                    hits.append({"file": rel, "line": number, "column": match.start() + 1,
                                 "token": token, "kind": kind})
    def top_files(key):
        ranked = sorted(where[key].items(), key=lambda item: (-item[1], item[0]))
        return [{"file": f, "count": c} for f, c in ranked[:3]]

    tokens = [{"token": t, "kind": k, "count": c, "files": len(where[(t, k)]),
               "top_files": top_files((t, k))}
              for (t, k), c in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]
    return {"status": "REPORT", "fails_check": False, "scanned": scanned, "tokens": tokens,
            "hits": hits, "hits_total": sum(counts.values()),
            "next_step": "Confirm which tokens are temporary codes; add those to "
                         "legacy_guard.forbidden_tokens or register them as legacy aliases."}
