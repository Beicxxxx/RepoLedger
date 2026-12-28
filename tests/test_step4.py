"""Migration apply, project-key rename and the report of suspicious spellings."""
from __future__ import annotations

import json
import subprocess

import pytest

from repo_ledger.cli import main


BASE = '[ledger]\nschema_version = "1.0"\nallow_gaps = true\n'
TYPES = '''
[types.TASK]
allowed_statuses = ["BACKLOG", "DONE"]

[types.DECISION]
allowed_statuses = ["DRAFT", "ACTIVE", "RETIRED"]
aliases = ["DEC"]
'''
HEADER = ("<!-- schema: 1.0 -->\n# Entity Registry\n\n"
          "| id | name | status | parent | order | anchor | supersedes | date | legacy | note |\n"
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")


def row(entity_id, name, status="BACKLOG", parent="", legacy="", supersedes=""):
    order = entity_id.rsplit("-", 1)[1]
    return f"| {entity_id} | {name} | {status} | {parent} | {order} | proposal.md | {supersedes} | 2026-12-27 | {legacy} |  |\n"


SHARED = [row("TASK-11", "Crystal set"), row("TASK-16", "Gradient check", parent="TASK-11"),
          row("TASK-17", "Solvent cavity"), row("TASK-20", "Acceptance test", supersedes="TASK-17"),
          row("DECISION-11", "Pick sampler", status="ACTIVE")]
MAPS = ["--map", "TASK-11..16=ECP", "--map", "TASK-17..20=LCB", "--map", "DECISION-11=LCB"]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "proposal.md").write_text("# Proposal\n", encoding="utf-8")
    subprocess.run(["git", "add", "proposal.md"], check=True, capture_output=True)
    (tmp_path / ".ledger").mkdir()
    return tmp_path


def setup(root, config, rows):
    (root / "ledger.toml").write_text(BASE + config, encoding="utf-8")
    (root / ".ledger/ENTITY_REGISTRY.md").write_text(HEADER + "".join(rows), encoding="utf-8")


def run(capsys, *argv):
    capsys.readouterr()
    code = main([*argv, "--json"])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else None


# --- migration apply --------------------------------------------------------------------------

def test_apply_moves_a_shared_ledger_to_several_keys(repo, capsys):
    setup(repo, TYPES, SHARED)
    (repo / "notes.md").write_text("Frozen note: TASK-16.\n", encoding="utf-8")
    (repo / "docs").mkdir()
    (repo / "docs/live.md").write_text("Live plan: TASK-16 then DECISION-11.\n", encoding="utf-8")
    code, result = run(capsys, "migrate-namespace", *MAPS, "--apply", "--name", "ECP=Finite temperature",
                       "--rewrite", "docs/**")
    assert code == 0 and result["status"] == "APPLIED"
    assert result["rewritten"] == [{"file": "docs/live.md", "replacements": 2}]
    registry = (repo / ".ledger/ENTITY_REGISTRY.md").read_text(encoding="utf-8")
    assert "| ECP-TASK-16 | Gradient check | BACKLOG | ECP-TASK-11 |" in registry
    assert "| LCB-TASK-20 | Acceptance test | BACKLOG |  | 20 | proposal.md | LCB-TASK-17 |" in registry
    assert "| TASK-16 |  |" in registry
    config = (repo / "ledger.toml").read_text(encoding="utf-8")
    assert '[namespaces.keys.ECP]\nname = "Finite temperature"' in config and "[namespaces.keys.LCB]" in config
    assert (repo / "docs/live.md").read_text(encoding="utf-8") == "Live plan: ECP-TASK-16 then LCB-DECISION-11.\n"
    code, found = run(capsys, "lookup", "TASK-16")
    assert found["id"] == "ECP-TASK-16"
    code, created = run(capsys, "allocate", "TASK", "Next", "--anchor", "proposal.md", "--namespace", "ECP")
    assert created["id"] == "ECP-TASK-17"
    code, created = run(capsys, "allocate", "TASK", "Next", "--anchor", "proposal.md", "--namespace", "LCB")
    assert created["id"] == "LCB-TASK-21"
    code, report = run(capsys, "check")
    assert [(i["code"], i["entity"]) for i in report["issues"]] == [("ERR_RETIRED_CODE", "ECP-TASK-16")]


def test_apply_refuses_a_blocked_preview_and_writes_nothing(repo, capsys):
    setup(repo, TYPES, SHARED)
    before = (repo / ".ledger/ENTITY_REGISTRY.md").read_bytes(), (repo / "ledger.toml").read_bytes()
    code, result = run(capsys, "migrate-namespace", "--map", "TASK=ECP", "--apply")
    assert code == 1 and result["issues"][0]["code"] == "ERR_MIGRATE_BLOCKED"
    assert ((repo / ".ledger/ENTITY_REGISTRY.md").read_bytes(), (repo / "ledger.toml").read_bytes()) == before


def test_apply_refuses_when_namespaces_exist(repo, capsys):
    setup(repo, TYPES + '\n[namespaces]\ndefault = "ECP"\n[namespaces.keys.ECP]\n', SHARED)
    code, result = run(capsys, "migrate-namespace", *MAPS, "--apply")
    assert code == 2 and "already has [namespaces]" in result["issues"][0]["reason"]


# --- rename -----------------------------------------------------------------------------------

SINGLE = TYPES + '\n[namespaces]\ndefault = "FRX"\n\n[namespaces.keys.FRX]\nname = "Fonts"\n'


def test_rename_preview_then_apply_in_a_single_project_ledger(repo, capsys):
    setup(repo, SINGLE, [row("TASK-1", "First")])
    registry_before = (repo / ".ledger/ENTITY_REGISTRY.md").read_bytes()
    config_before = (repo / "ledger.toml").read_bytes()
    code, result = run(capsys, "namespace", "rename", "FRX", "FRX2")
    assert code == 0 and result["writes"] == "none (preview only)" and result["registry_changes"] == 0
    assert (repo / "ledger.toml").read_bytes() == config_before
    code, result = run(capsys, "namespace", "rename", "FRX", "FRX2", "--apply")
    assert code == 0 and result["status"] == "APPLIED"
    config = (repo / "ledger.toml").read_text(encoding="utf-8")
    assert 'default = "FRX2"' in config and '[namespaces.keys.FRX2]\nformer = ["FRX"]\nname = "Fonts"' in config
    assert (repo / ".ledger/ENTITY_REGISTRY.md").read_bytes() == registry_before
    for spelling in ("FRX-TASK-1", "FRX2-TASK-1", "TASK-1"):
        code, found = run(capsys, "lookup", spelling)
        assert found["id"] == "TASK-1", spelling


def test_rename_in_a_several_project_ledger_rewrites_ids_and_counters(repo, capsys):
    multi = TYPES + ('\n[namespaces]\n\n[namespaces.keys.ECP]\nname = "E"\nformer = ["EXPC"]\n'
                     '\n[namespaces.keys.LCB]\nname = "L"\n')
    setup(repo, multi, [row("ECP-TASK-11", "Crystal set", legacy="TASK-11"),
                        row("ECP-TASK-16", "Gradient", parent="ECP-TASK-11", legacy="TASK-16"),
                        row("LCB-TASK-17", "Cavity", legacy="TASK-17")])
    code, created = run(capsys, "allocate", "TASK", "Next", "--anchor", "proposal.md", "--namespace", "ECP")
    assert created["id"] == "ECP-TASK-17"
    code, result = run(capsys, "namespace", "rename", "ECP", "ECPX", "--apply")
    assert code == 0 and result["registry_changes"] == 3
    registry = (repo / ".ledger/ENTITY_REGISTRY.md").read_text(encoding="utf-8")
    assert "| ECPX-TASK-16 | Gradient | BACKLOG | ECPX-TASK-11 |" in registry and "TASK-16 |  |" in registry
    assert 'former = ["EXPC", "ECP"]' in (repo / "ledger.toml").read_text(encoding="utf-8")
    code, created = run(capsys, "allocate", "TASK", "After rename", "--anchor", "proposal.md", "--namespace", "ECPX")
    assert created["id"] == "ECPX-TASK-18"
    for spelling in ("ECP-TASK-16", "EXPC-TASK-16", "TASK-16"):
        code, found = run(capsys, "lookup", spelling)
        assert found["id"] == "ECPX-TASK-16", spelling


@pytest.mark.parametrize("old, new", [("FRX", "DEC"), ("FRX", "frx2"), ("NOPE", "NEW"), ("FRX", "Z"),
                                      ("FRX", "FRX")])
def test_rename_rejects_bad_keys(repo, capsys, old, new):
    setup(repo, SINGLE, [row("TASK-1", "First")])
    code, result = run(capsys, "namespace", "rename", old, new, "--apply")
    assert code in (2, 3) and result["issues"][0]["code"] in ("ERR_NAMESPACE_RENAME", "ERR_CONFIG")
    assert 'default = "FRX"' in (repo / "ledger.toml").read_text(encoding="utf-8")


# --- suspects ---------------------------------------------------------------------------------

def test_suspects_report_lists_candidates_and_never_fails(repo, capsys):
    setup(repo, TYPES, [row("TASK-1", "First", legacy="G1a")])
    (repo / "notes.md").write_text(
        "task16 Task-16 TASK16 task_16 G0b DEC-2026\n"
        "Fine: TASK-1 TASK_1 G1a ECP-TASK-1 2a\n", encoding="utf-8")
    code, report = run(capsys, "suspects")
    assert code == 0 and report["fails_check"] is False
    assert sorted((t["token"], t["kind"]) for t in report["tokens"]) == [
        ("DEC-2026", "date_like"), ("G0b", "letter_suffix"), ("TASK16", "case_or_separator"),
        ("Task-16", "case_or_separator"), ("task16", "case_or_separator"), ("task_16", "case_or_separator")]
    assert report["hits"][0] == {"file": "notes.md", "line": 1, "column": 1, "token": "task16",
                                 "kind": "case_or_separator"}
