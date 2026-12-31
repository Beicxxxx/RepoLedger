"""Declared domain allow-lists for chemistry and materials-science prose.

Orbitals (3d, 4f), Wyckoff sites (8b, 24d), lattice axes ((c)) and stereodescriptors ((E))
look like letter ordinals; formulas (H2) and method names (Grimme D3) look like retired
aliases.  Each case first goes red without the allow-list, then green with it, and every
allowed hit stays visible in the JSON audit.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from repo_ledger.cli import main


GIT_ID = ["-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid"]
BASE = '[ledger]\nschema_version = "1.0"\nallow_gaps = true\n'

CHEMISTRY = """# Ln-MOF benchmark

- 3d metals such as Fe are a control set
- 4f electrons are frozen in the core
- (c) is a real list ordinal and stays red

| site | atom |
| --- | --- |
| 8b | Ln |
| 24d | O |

The lattice parameter (c) grows with the ionic radius; the (E) isomer is stable.
"""

LABELS = """
[letter_label_guard]
enabled = true
scope_globs = ["*.md", "**/*.md"]
"""

ALLOWED = LABELS + """
[letter_label_guard.allowed_tokens]
list = ["3d", "4f"]
table = ["8b", "24d"]
inline = ["(c)", "(E)"]
"""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *GIT_ID, *args], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def run_json(capsys, argv):
    capsys.readouterr()
    rc = main(argv)
    return rc, json.loads(capsys.readouterr().out)


def locations(report):
    return sorted(loc for issue in report["issues"] for loc in issue["locations"])


@pytest.fixture
def repo(tmp_path, monkeypatch, capsys):
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    git(tmp_path, "config", "core.autocrlf", "false")
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    write(tmp_path, "proposal.md", "# Proposal\n")
    git(tmp_path, "add", "proposal.md")
    capsys.readouterr()
    return tmp_path


def configure(root, extra):
    write(root, "ledger.toml", BASE + extra)


# --------------------------------------------------------------------------- letter labels

def test_chemistry_terms_are_letter_labels_without_an_allow_list(repo, capsys):
    configure(repo, LABELS)
    write(repo, "bench.md", CHEMISTRY)
    rc, report = run_json(capsys, ["check-naming", "--json"])
    assert rc == 1
    assert locations(report) == ["bench.md:10:3", "bench.md:12:23", "bench.md:12:60",
                                 "bench.md:3:3", "bench.md:4:3", "bench.md:5:3", "bench.md:9:3"]
    guard = report["scope"]["naming_guard"]["letter_label_guard"]
    assert "allowed_tokens" not in guard and "allowed" not in guard
    assert all("allowed_tokens" in issue["suggestion"] for issue in report["issues"])


def test_declared_tokens_are_allowed_per_kind_and_audited(repo, capsys):
    configure(repo, ALLOWED)
    write(repo, "bench.md", CHEMISTRY)
    rc, report = run_json(capsys, ["check-naming", "--json"])
    # "(c)" is allowed inline only, so the list item "(c)" at line 5 is still a label.
    assert rc == 1
    assert locations(report) == ["bench.md:5:3"]
    guard = report["scope"]["naming_guard"]["letter_label_guard"]
    assert guard["allowed_tokens"] == {"list": ["3d", "4f"], "table": ["8b", "24d"],
                                       "inline": ["(c)", "(E)"]}
    assert guard["allowed"] == 6 and guard["hits"] == 1 and guard["reported"] == 1
    assert {(h["line"], h["token"], h["kind"]) for h in guard["allowed_hits"]} == {
        (3, "3d", "list"), (4, "4f", "list"), (9, "8b", "table"), (10, "24d", "table"),
        (12, "(c)", "inline"), (12, "(E)", "inline")}
    write(repo, "bench.md", CHEMISTRY.replace("- (c) is a real list ordinal and stays red\n", ""))
    rc, report = run_json(capsys, ["check", "--json"])
    assert rc == 0, report["issues"]


def test_allow_list_does_not_widen_to_other_tokens_or_kinds(repo, capsys):
    configure(repo, ALLOWED)
    write(repo, "bench.md", "- 3e is not declared\n## 4f only list is declared\n| 3d | heading-free |\n"
                            "见 §3d\n")
    rc, report = run_json(capsys, ["check-naming", "--json"])
    assert rc == 1
    assert locations(report) == ["bench.md:1:3", "bench.md:2:4", "bench.md:3:3", "bench.md:4:3"]
    assert report["scope"]["naming_guard"]["letter_label_guard"]["allowed"] == 0


def test_allowed_hits_are_not_baselined(repo, capsys):
    configure(repo, ALLOWED + '\n[naming_baseline]\npath = "B.tsv"\nhistory_globs = ["log/**"]\n')
    write(repo, "log/2025.md", "- 3d metals\n- 2a. old ordinal\n")
    capsys.readouterr()
    assert main(["check-naming", "--emit-baseline"]) == 0
    rows = capsys.readouterr().out.splitlines()[2:]
    assert len(rows) == 1 and rows[0].startswith("letter_label\tlog/2025.md\t")


@pytest.mark.parametrize("table", [
    'allowed_tokens = ["3d"]',                        # not keyed by kind
    'allowed_tokens = { section = ["§2a"] }',          # section pointers are always labels
    'allowed_tokens = { step = ["step 2a"] }',         # so are step numbers
    'allowed_tokens = { list = [] }',                  # empty
    'allowed_tokens = { list = ["3d", "3d"] }',        # duplicate
    'allowed_tokens = { list = ["3D"] }',              # a dimension the guard never reports
    'allowed_tokens = { list = ["[0-9][a-g]"] }',      # a shape, not a literal token
    'allowed_tokens = { inline = ["3d"] }',            # not an inline label
    'allowed_tokens = { table = [" 8b"] }',            # padded
    'allowed_tokens = { list = [3] }',                 # not a string
])
def test_invalid_allow_lists_are_rejected(repo, capsys, table):
    configure(repo, LABELS + table + "\n")
    rc, report = run_json(capsys, ["check", "--json"])
    assert rc == 2
    assert report["issues"][0]["code"] == "ERR_CONFIG"


# --------------------------------------------------------------------------- retired aliases

LEGACY = """
[legacy_guard]
forbidden_tokens = ["H2", "D3"]
scope_globs = ["*.md", "**/*.md"]
"""

AMBIGUOUS = LEGACY + """
[legacy_guard.ambiguous_tokens]
"H2" = ["tasks/**"]
"D3" = ["tasks/**"]
"""


def chemistry_and_tasks(root):
    write(root, "results/uptake.md", "H2 uptake at 77 K\nGrimme D3 dispersion, C3 H3 N3 cell\n")
    write(root, "tasks/plan.md", "Old alias H2 stays retired here\n")


def test_formula_and_method_names_hit_short_aliases_by_default(repo, capsys):
    configure(repo, LEGACY)
    chemistry_and_tasks(repo)
    rc, report = run_json(capsys, ["check-legacy", "--json"])
    assert rc == 1
    assert locations(report) == ["results/uptake.md:1:1", "results/uptake.md:2:8", "tasks/plan.md:1:11"]
    assert "ambiguous_tokens" not in report["scope"]["legacy_guard"]


def test_ambiguous_alias_is_reported_only_in_its_declared_scope(repo, capsys):
    configure(repo, AMBIGUOUS)
    chemistry_and_tasks(repo)
    rc, report = run_json(capsys, ["check-legacy", "--json"])
    assert rc == 1
    assert locations(report) == ["tasks/plan.md:1:11"]
    audit = report["scope"]["legacy_guard"]
    assert audit["ambiguous_tokens"] == {"D3": ["tasks/**"], "H2": ["tasks/**"]}
    assert audit["ambiguous_suppressed_count"] == 2
    assert audit["ambiguous_suppressed"] == [
        {"file": "results/uptake.md", "line": 1, "column": 1, "token": "H2"},
        {"file": "results/uptake.md", "line": 2, "column": 8, "token": "D3"}]
    write(repo, "tasks/plan.md", "Old alias decoded to its current ID\n")
    rc, report = run_json(capsys, ["check", "--json"])
    assert rc == 0, report["issues"]
    assert report["scope"]["legacy_guard"]["ambiguous_suppressed_count"] == 2


def test_registry_legacy_value_can_be_declared_ambiguous(repo, capsys):
    assert main(["allocate", "TASK", "Hydrogen uptake", "--anchor", "proposal.md", "--legacy", "H2"]) == 0
    configure(repo, '\n[legacy_guard]\nscope_globs = ["*.md", "**/*.md"]\n'
                    '[legacy_guard.ambiguous_tokens]\n"H2" = ["tasks/**"]\n')
    chemistry_and_tasks(repo)
    rc, report = run_json(capsys, ["check-legacy", "--json"])
    assert rc == 1
    assert locations(report) == ["tasks/plan.md:1:11"]
    assert report["issues"][0]["entity"] == "TASK-1"


def test_ambiguous_token_must_be_a_guarded_token(repo, capsys):
    configure(repo, LEGACY + '[legacy_guard.ambiguous_tokens]\n"N2" = ["tasks/**"]\n')
    rc, report = run_json(capsys, ["check", "--json"])
    assert rc == 2
    issue = report["issues"][0]
    assert issue["code"] == "ERR_CONFIG" and "N2" in issue["reason"]


@pytest.mark.parametrize("table", [
    'ambiguous_tokens = ["H2"]',                  # not a table
    'ambiguous_tokens = { "H2" = [] }',           # empty scope would retire the token
    'ambiguous_tokens = { "H2" = "tasks/**" }',   # not an array
    'ambiguous_tokens = { "H2" = ["../x/**"] }',  # unsafe glob
    'ambiguous_tokens = { "H2" = ["a", "a"] }',   # duplicate glob
    'ambiguous_tokens = { " H2" = ["a"] }',       # padded token
])
def test_invalid_ambiguous_tokens_are_rejected(repo, capsys, table):
    configure(repo, LEGACY + table + "\n")
    rc, report = run_json(capsys, ["check", "--json"])
    assert rc == 2
    assert report["issues"][0]["code"] == "ERR_CONFIG"
