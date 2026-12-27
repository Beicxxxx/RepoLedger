"""Project keys (namespaces), type aliases, the shared type catalog and the public-output guard."""
from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from repo_ledger.cli import main
from repo_ledger.config import LedgerConfig, load_preset
from repo_ledger.errors import LedgerError
from repo_ledger.ids import canonical_id, resolve


BASE = '[ledger]\nschema_version = "1.0"\nallow_gaps = true\n'
TYPES = '''
[types.TASK]
allowed_statuses = ["BACKLOG", "DONE"]

[types.DECISION]
allowed_statuses = ["DRAFT", "ACTIVE", "RETIRED"]
aliases = ["DEC"]
'''
NAMESPACES = '''
[namespaces]
default = "FRX"
external = ["ECP"]

[namespaces.keys.FRX]
name = "Font Repertoire Expansion"
former = ["FONT"]
'''


@pytest.fixture
def repo(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    (tmp_path / "proposal.md").write_text("# Proposal\n", encoding="utf-8")
    subprocess.run(["git", "add", "proposal.md"], check=True, capture_output=True)
    return tmp_path


def configure(root, text):
    (root / "ledger.toml").write_text(BASE + text, encoding="utf-8")


def run(capsys, *argv):
    capsys.readouterr()
    code = main([*argv, "--json"])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else None


def allocate(capsys, type_name, name):
    code, row = run(capsys, "allocate", type_name, name, "--anchor", "proposal.md")
    assert code == 0, row
    return row


def load(root, text):
    path = root / "cfg.toml"
    path.write_text(BASE + text, encoding="utf-8")
    return LedgerConfig.load(path)


def codes(report):
    return sorted((i["code"], i["entity"]) for i in report["issues"])


# --- project keys -----------------------------------------------------------------------------

def test_without_namespaces_prefixed_ids_are_scanned_exactly_as_before(repo, capsys):
    configure(repo, TYPES)
    allocate(capsys, "TASK", "First")
    (repo / "notes.md").write_text("See ECP-TASK-999 and TASK-1.\n", encoding="utf-8")
    code, report = run(capsys, "check")
    assert code == 0 and report["status"] == "PASS"
    assert "namespaces" not in report["scope"]


def test_project_key_prefixed_ids_are_checked(repo, capsys):
    configure(repo, TYPES + NAMESPACES)
    allocate(capsys, "TASK", "First")
    (repo / "notes.md").write_text(
        "Local FRX-TASK-1, former FONT-TASK-1, short TASK-1.\n"
        "Missing FRX-TASK-999. Foreign ECP-TASK-16. Unknown ZZZ-TASK-2.\n", encoding="utf-8")
    code, report = run(capsys, "check")
    assert code == 1
    assert codes(report) == [("ERR_UNKNOWN_NAMESPACE", "ZZZ-TASK-2"),
                             ("ERR_UNREGISTERED_ENTITY", "FRX-TASK-999")]
    ns = report["scope"]["namespaces"]
    assert ns["default"] == "FRX" and ns["former"] == ["FONT"] and ns["external"] == ["ECP"]
    assert ns["foreign_count"] == 1
    assert ns["foreign_references"] == [{"file": "notes.md", "line": 2, "column": 31, "token": "ECP-TASK-16"}]


def test_key_with_digits_does_not_collide_with_longer_numbers(repo, capsys):
    configure(repo, TYPES + NAMESPACES.replace('"FRX"', '"FRX2"').replace("keys.FRX", "keys.FRX2"))
    for name in ("one", "two"):
        allocate(capsys, "TASK", name)
    (repo / "notes.md").write_text("FRX2-TASK-2 is local; FRX-TASK-22 is unknown.\n", encoding="utf-8")
    code, report = run(capsys, "check")
    assert codes(report) == [("ERR_UNKNOWN_NAMESPACE", "FRX-TASK-22")]


def test_lookup_and_search_accept_equivalent_spellings(repo, capsys):
    configure(repo, TYPES + NAMESPACES)
    allocate(capsys, "TASK", "First task")
    allocate(capsys, "DECISION", "First decision")
    for spelling, expected in (("FRX-TASK-1", "TASK-1"), ("FONT-TASK-1", "TASK-1"),
                               ("DEC-1", "DECISION-1"), ("FRX-DEC-1", "DECISION-1"),
                               ("DECISION-1", "DECISION-1")):
        code, row = run(capsys, "lookup", spelling)
        assert code == 0 and row["id"] == expected, spelling
    code, result = run(capsys, "search", "FRX-DEC-1")
    assert code == 0 and [r["id"] for r in result["results"]][0] == "DECISION-1"
    code, _ = run(capsys, "lookup", "ECP-TASK-1")
    assert code == 1


def test_resolve_and_canonical_id(tmp_path):
    cfg = load(tmp_path, TYPES + NAMESPACES)
    assert resolve(cfg, "FRX-DEC-298").local_id == "DECISION-298"
    assert resolve(cfg, "ECP-TASK-16").kind == "foreign"
    assert resolve(cfg, "QQ-TASK-1").kind == "unknown_namespace"
    assert resolve(cfg, "WIDGET-3").kind == "invalid"
    assert canonical_id(cfg, "DECISION-298") == "FRX-DECISION-298"


@pytest.mark.parametrize("block, message", [
    ('[namespaces]\ndefault = "frx"\n[namespaces.keys.frx]\n', "Namespace key"),
    ('[namespaces]\ndefault = "ABCDEF"\n[namespaces.keys.ABCDEF]\n', "Namespace key"),
    ('[namespaces]\ndefault = "123"\n[namespaces.keys.123]\n', "Namespace key"),
    ('[namespaces]\ndefault = "DEC"\n[namespaces.keys.DEC]\n', "Namespace key"),
    ('[namespaces]\ndefault = "HYP"\n[namespaces.keys.HYP]\n', "Namespace key"),
    ('[namespaces]\ndefault = "A"\n[namespaces.keys.A]\nname = "hub"\n', "one-character"),
    ('[namespaces]\ndefault = "AB"\n[namespaces.keys.AB]\nrole = "hub"\n', "one-character"),
    ('[namespaces]\ndefault = "FRX"\n[namespaces.keys.FRX]\nformer = ["FRX"]\n', "used twice"),
    ('[namespaces]\ndefault = "FRX"\nexternal = ["FONT"]\n[namespaces.keys.FRX]\nformer = ["FONT"]\n',
     "external"),
    ('[namespaces]\ndefault = "FRX"\n[namespaces.keys.FRX]\n[namespaces.keys.CFA]\n', "single key"),
    ('[namespaces]\ndefault = "CFA"\n[namespaces.keys.FRX]\n', "single key"),
])
def test_invalid_namespace_configuration(tmp_path, block, message):
    with pytest.raises(LedgerError) as caught:
        load(tmp_path, TYPES + block)
    assert caught.value.issue.code == "ERR_CONFIG" and message in caught.value.issue.reason


@pytest.mark.parametrize("key", ["A", "3DP", "F2X", "FRX2", "MLIP", "LCB"])
def test_valid_namespace_keys(tmp_path, key):
    role = 'role = "hub"\n' if len(key) == 1 else ""
    cfg = load(tmp_path, TYPES + f'[namespaces]\ndefault = "{key}"\n[namespaces.keys.{key}]\n{role}')
    assert cfg.namespaces.default == key


# --- type aliases and the shared catalog ------------------------------------------------------

def test_alias_reference_resolves_and_allocates_in_one_counter(repo, capsys):
    configure(repo, TYPES)
    allocate(capsys, "DECISION", "Old spelling")
    row = allocate(capsys, "DEC", "New spelling")
    assert row["id"] == "DECISION-2"
    (repo / "notes.md").write_text("DEC-1 and DECISION-2; DEC-9 is missing.\n", encoding="utf-8")
    code, report = run(capsys, "check")
    assert codes(report) == [("ERR_UNREGISTERED_ENTITY", "DEC-9")]


def test_alias_may_not_collide(tmp_path):
    with pytest.raises(LedgerError):
        load(tmp_path, TYPES + '\n[types.DEC]\nallowed_statuses = ["DRAFT"]\n')
    with pytest.raises(LedgerError):
        load(tmp_path, '[types.TASK]\nallowed_statuses = ["DONE"]\naliases = ["TASK"]\n')


def test_research_catalog_is_consistent():
    catalog = load_preset("research")
    assert list(catalog) == ["TASK", "ISSUE", "DEC", "RULE", "GATE", "EXP", "ANLY", "DATA", "MODEL",
                             "DOC", "HYP", "CLAIM", "CAND", "PUB"]
    assert catalog["DEC"].aliases == ["DECISION"]
    assert catalog["HYP"].allowed_statuses == ["PROPOSED", "SUPPORTED", "REFUTED", "SUPERSEDED", "DROPPED"]
    assert all(spec.description for spec in catalog.values())
    assert all(not any(ch.isdigit() for ch in name) for name in catalog)


def test_extends_inherits_catalog_fields(tmp_path):
    cfg = load(tmp_path, 'extends = "research"\n\n[types.TASK]\n\n[types.DECISION]\n\n'
                         '[types.HYP]\nallowed_statuses = ["PROPOSED", "IN_FORCE"]\n')
    assert list(cfg.types) == ["TASK", "DECISION", "HYP"]
    assert cfg.types["DECISION"].allowed_statuses == ["DRAFT", "ACTIVE", "DORMANT", "RETIRED"]
    assert cfg.types["DECISION"].aliases == ["DEC"]
    assert cfg.types["HYP"].aliases == ["HYPOTHESIS"]
    assert cfg.types["HYP"].allowed_statuses == ["PROPOSED", "IN_FORCE"]
    assert cfg.canonical_type("DEC") == "DECISION" and cfg.canonical_type("HYPOTHESIS") == "HYP"


def test_extends_without_types_uses_whole_catalog(tmp_path):
    cfg = load(tmp_path, 'extends = "research"\n')
    assert "PUB" in cfg.types and cfg.canonical_type("PUBLICATION") == "PUB"


def test_unknown_catalog_is_a_configuration_error(tmp_path):
    with pytest.raises(LedgerError):
        load(tmp_path, 'extends = "nope"\n')
    with pytest.raises(LedgerError):
        load(tmp_path, 'extends = "../research"\n')


def test_decision_activation_follows_the_catalog_name(repo, capsys):
    configure(repo, 'extends = "research"\n\n[types.TASK]\n\n[types.DEC]\n')
    code, _ = run(capsys, "allocate", "DEC", "Kept", "--anchor", "proposal.md", "--status", "ACTIVE")
    assert code == 0
    code, _ = run(capsys, "allocate", "DECISION", "Retired", "--anchor", "proposal.md", "--status", "RETIRED")
    assert code == 0
    capsys.readouterr()
    assert main(["tree"]) == 0
    text = capsys.readouterr().out
    assert "DEC-1" in text and "DEC-2" not in text


# --- public-output guard ----------------------------------------------------------------------

PUBLIC = '''
[full_name_guard]
display_prefixes = { "任务" = "TASK" }

[public_guard]
enabled = true
scope_globs = ["paper/**"]
exclude_globs = ["paper/internal/**"]
exemptions = { "paper/main.tex" = ["TASK-2"] }
'''


def published(repo, rel, text):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_public_guard_flags_every_spelling(repo, capsys):
    configure(repo, TYPES + NAMESPACES + PUBLIC)
    allocate(capsys, "TASK", "First")
    capsys.readouterr()
    assert main(["allocate", "DECISION", "Choice", "--anchor", "proposal.md", "--legacy", "H1@ctx"]) == 0
    published(repo, "paper/main.tex",
              "We follow FRX-TASK-1. % internal: DEC-1\n"
              "\\texttt{GATE_9} and DECISION_1 and 任务-1 and H1@ctx.\n"
              "TASK-2 is the benchmark name; section 2.3 stays.\n")
    published(repo, "paper/internal/notes.md", "TASK-1\n")
    published(repo, "paper/fig.pdf", "TASK-1\n")
    published(repo, "paper/readme.md", "```\nTASK-77\n```\n")
    code, report = run(capsys, "check-public")
    assert code == 1
    flagged = sorted(i["entity"] for i in report["issues"])
    assert flagged == ["DEC-1", "DECISION_1", "FRX-TASK-1", "H1@ctx", "TASK-77", "任务-1"]
    audit = report["scope"]["public_guard"]
    assert audit["scanned"] == ["paper/main.tex", "paper/readme.md"]
    assert {e["file"] for e in audit["excluded"]} == {"paper/internal/notes.md", "paper/fig.pdf"}
    assert audit["suppressed"] == [{"file": "paper/main.tex", "line": 3, "column": 1, "token": "TASK-2"}]


def test_public_guard_runs_inside_check_and_can_flag_keys(repo, capsys):
    configure(repo, TYPES + NAMESPACES + PUBLIC.replace("enabled = true", "enabled = true\nflag_namespace_keys = true"))
    allocate(capsys, "TASK", "First")
    published(repo, "paper/abstract.md", "The FRX project and the ECP study.\n")
    code, report = run(capsys, "check")
    assert code == 1
    assert codes(report) == [("ERR_INTERNAL_ID_IN_PUBLIC", "ECP"), ("ERR_INTERNAL_ID_IN_PUBLIC", "FRX")]
    assert "public_guard" in report["scope"]


def test_public_guard_off_leaves_check_unchanged(repo, capsys):
    configure(repo, TYPES)
    allocate(capsys, "TASK", "First")
    published(repo, "paper/main.md", "TASK-1\n")
    code, report = run(capsys, "check")
    assert code == 0 and "public_guard" not in report["scope"]


def test_check_public_reads_stdin(repo, capsys, monkeypatch):
    configure(repo, TYPES + NAMESPACES + PUBLIC)
    allocate(capsys, "TASK", "First")
    monkeypatch.setattr(sys, "stdin", io.StringIO("Dear Prof, see FRX-DEC-3.\nThanks\n"))
    code, report = run(capsys, "check-public", "--stdin")
    assert code == 1
    assert report["issues"][0]["location"] == "<stdin>:1:16"


def test_public_guard_requires_scope_when_enabled(tmp_path):
    with pytest.raises(LedgerError):
        load(tmp_path, TYPES + "[public_guard]\nenabled = true\n")
