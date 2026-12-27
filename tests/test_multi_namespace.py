"""Ledgers with several project keys (KEY-TYPE-N) and the migration preview."""
from __future__ import annotations

import json
import subprocess

import pytest

from repo_ledger.cli import main
from repo_ledger.config import LedgerConfig
from repo_ledger.errors import LedgerError
from repo_ledger.registry import EntityRegistry


BASE = '[ledger]\nschema_version = "1.0"\nallow_gaps = true\n'
TYPES = '''
[types.TASK]
allowed_statuses = ["BACKLOG", "DONE"]

[types.DECISION]
allowed_statuses = ["DRAFT", "ACTIVE", "RETIRED"]
aliases = ["DEC"]
'''
MULTI = '''
[namespaces]
external = ["FRX"]

[namespaces.keys.ECP]
name = "Finite temperature potential"
former = ["EXPC"]

[namespaces.keys.LCB]
name = "Local cavity Boltzmann generator"
'''
HEADER = ("<!-- schema: 1.0 -->\n# Entity Registry\n\n"
          "| id | name | status | parent | order | anchor | supersedes | date | legacy | note |\n"
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")


def row(entity_id, name, status="BACKLOG", parent="", legacy="", supersedes=""):
    order = entity_id.rsplit("-", 1)[1]
    return f"| {entity_id} | {name} | {status} | {parent} | {order} | proposal.md | {supersedes} | 2026-12-27 | {legacy} |  |\n"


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


MULTI_ROWS = [row("ECP-TASK-11", "Crystal set", legacy="TASK-11"),
              row("ECP-TASK-16", "Gradient check", parent="ECP-TASK-11", legacy="TASK-16"),
              row("LCB-TASK-17", "Solvent cavity", legacy="TASK-17"),
              row("LCB-DECISION-11", "Pick sampler", status="ACTIVE", legacy="DECISION-11")]


def test_several_project_keys_check(repo, capsys):
    setup(repo, TYPES + MULTI, MULTI_ROWS)
    (repo / "notes.md").write_text(
        "ECP-TASK-16 and EXPC-TASK-11 and LCB-DEC-11 and FRX-TASK-200.\n"
        "Old TASK-16. Bare TASK-99. Missing LCB-TASK-99. Unknown ZZZ-TASK-1.\n", encoding="utf-8")
    code, report = run(capsys, "check")
    assert code == 1
    found = sorted((i["code"], i["entity"]) for i in report["issues"])
    assert found == [("ERR_AMBIGUOUS_BARE_ID", "TASK-99"), ("ERR_RETIRED_CODE", "ECP-TASK-16"),
                     ("ERR_UNKNOWN_NAMESPACE", "ZZZ-TASK-1"), ("ERR_UNREGISTERED_ENTITY", "LCB-TASK-99")]
    ns = report["scope"]["namespaces"]
    assert ns["keys"] == ["ECP", "LCB"] and ns["default"] == "" and ns["former"] == ["EXPC"]
    assert ns["foreign_count"] == 1


def test_each_key_counts_on_its_own(repo, capsys):
    setup(repo, TYPES + MULTI, MULTI_ROWS)
    code, created = run(capsys, "allocate", "TASK", "Next ECP", "--anchor", "proposal.md", "--namespace", "ECP")
    assert code == 0 and created["id"] == "ECP-TASK-17"
    code, created = run(capsys, "allocate", "TASK", "Next LCB", "--anchor", "proposal.md", "--namespace", "LCB")
    assert code == 0 and created["id"] == "LCB-TASK-18"
    code, created = run(capsys, "allocate", "DEC", "ECP choice", "--anchor", "proposal.md", "--namespace", "ECP")
    assert code == 0 and created["id"] == "ECP-DECISION-1"
    code, _ = run(capsys, "allocate", "TASK", "No key", "--anchor", "proposal.md")
    assert code == 2
    code, _ = run(capsys, "allocate", "TASK", "Former key", "--anchor", "proposal.md", "--namespace", "EXPC")
    assert code == 2
    code, report = run(capsys, "check")
    assert code == 0, report


def test_lookup_decodes_old_and_former_spellings(repo, capsys):
    setup(repo, TYPES + MULTI, MULTI_ROWS)
    for spelling, expected in (("TASK-16", "ECP-TASK-16"), ("EXPC-TASK-16", "ECP-TASK-16"),
                               ("LCB-DEC-11", "LCB-DECISION-11"), ("DECISION-11", "LCB-DECISION-11")):
        code, found = run(capsys, "lookup", spelling)
        assert code == 0 and found["id"] == expected, spelling
    code, found = run(capsys, "lookup", "ECP-TASK-16", "--ref")
    assert found["ref"] == "ECP-TASK-16 Gradient check（↳ ECP-TASK-11 Crystal set）"


def test_tree_and_index_render_keyed_ids(repo, capsys):
    setup(repo, TYPES + MULTI, MULTI_ROWS)
    capsys.readouterr()
    assert main(["tree"]) == 0
    text = capsys.readouterr().out
    assert "ECP-TASK-16" in text and "LCB-DECISION-11" in text
    assert main(["index", "--out", "pages"]) == 0
    page = (repo / "pages/TASK.md").read_text(encoding="utf-8")
    assert "ECP-TASK-11 Crystal set" in page and "LCB-TASK-17 Solvent cavity" in page


@pytest.mark.parametrize("config, rows, message", [
    (TYPES + MULTI, [row("TASK-1", "Bare")], "carries its project key"),
    (TYPES, [row("ECP-TASK-1", "Keyed")], "several-project ledger"),
    (TYPES + MULTI, [row("XYZ-TASK-1", "Unknown key")], "several-project ledger"),
    (TYPES + MULTI, [row("EXPC-TASK-1", "Former key")], "several-project ledger"),
])
def test_registry_enforces_the_key_rule(repo, config, rows, message):
    setup(repo, config, rows)
    cfg = LedgerConfig.load(repo / "ledger.toml")
    with pytest.raises(LedgerError) as caught:
        EntityRegistry.load_configured(repo, cfg)
    assert caught.value.issue.code == "ERR_INVALID_ID_FORMAT" and message in caught.value.issue.reason


def test_split_project_keeps_numbers_and_continues_after_them(repo, capsys):
    single = '\n[namespaces]\ndefault = "ECP"\n[namespaces.keys.ECP]\n'
    setup(repo, TYPES + single, [row("TASK-11", "Crystal set"), row("TASK-16", "Gradient check")])
    code, created = run(capsys, "allocate", "TASK", "First in new repo", "--anchor", "proposal.md")
    assert code == 0 and created["id"] == "TASK-17"
    code, found = run(capsys, "lookup", "ECP-TASK-16")
    assert found["id"] == "TASK-16"


# --- migration preview ------------------------------------------------------------------------

SHARED_ROWS = [row("TASK-11", "Crystal set"), row("TASK-16", "Gradient check", parent="TASK-11"),
               row("TASK-17", "Solvent cavity"), row("TASK-20", "Acceptance test", supersedes="TASK-17"),
               row("DECISION-11", "Pick sampler", status="ACTIVE")]


def test_preview_lists_the_move_and_writes_nothing(repo, capsys):
    setup(repo, TYPES, SHARED_ROWS)
    (repo / "notes.md").write_text("Gradient TASK-16 and DEC-11 and DECISION-11.\n", encoding="utf-8")
    before = (repo / ".ledger/ENTITY_REGISTRY.md").read_bytes()
    code, result = run(capsys, "migrate-namespace", "--map", "TASK-11..16=ECP", "--map", "TASK-17..20=LCB",
                       "--map", "DECISION-11=LCB")
    assert code == 0 and result["status"] == "READY" and result["writes"] == "none (preview only)"
    assert [(r["old"], r["new"], r["legacy"]) for r in result["rows"]] == [
        ("TASK-11", "ECP-TASK-11", "TASK-11"), ("TASK-16", "ECP-TASK-16", "TASK-16"),
        ("TASK-17", "LCB-TASK-17", "TASK-17"), ("TASK-20", "LCB-TASK-20", "TASK-20"),
        ("DECISION-11", "LCB-DECISION-11", "DECISION-11")]
    assert result["relations"] == [{"id": "ECP-TASK-16", "parent": "ECP-TASK-11", "supersedes": ""},
                                   {"id": "LCB-TASK-20", "parent": "", "supersedes": "LCB-TASK-17"}]
    assert result["next_ids"] == {"ECP-TASK": "ECP-TASK-17", "LCB-DECISION": "LCB-DECISION-12",
                                  "LCB-TASK": "LCB-TASK-21"}
    assert result["references_total"] == 2
    assert [r["old"] for r in result["references"]] == ["TASK-16", "DECISION-11"]
    assert "[namespaces.keys.ECP]" in result["config"] and "[namespaces.keys.LCB]" in result["config"]
    assert (repo / ".ledger/ENTITY_REGISTRY.md").read_bytes() == before


def test_preview_blocks_on_unmapped_rows_and_conflicts(repo, capsys):
    rows = list(SHARED_ROWS)
    rows[0] = row("TASK-11", "Crystal set", legacy="G0b")
    setup(repo, TYPES, rows)
    code, result = run(capsys, "migrate-namespace", "--map", "TASK-11..16=ECP", "--map", "TASK-16..20=LCB")
    assert code == 1 and result["status"] == "BLOCKED"
    assert result["unmapped"] == ["DECISION-11"]
    reasons = {c["id"]: c["reason"] for c in result["conflicts"]}
    assert "legacy column already holds" in reasons["TASK-11"]
    assert "several keys" in reasons["TASK-16"]


@pytest.mark.parametrize("spec", ["TASK-1..x=ECP", "WIDGET=ECP", "TASK=DEC", "TASK=123", "TASK=A", "TASK-5..3=ECP"])
def test_preview_rejects_bad_maps(repo, capsys, spec):
    setup(repo, TYPES, SHARED_ROWS)
    code, result = run(capsys, "migrate-namespace", "--map", spec)
    assert code == 2 and result["issues"][0]["code"] == "ERR_MIGRATE_MAP"


def test_preview_refuses_an_already_keyed_ledger(repo, capsys):
    setup(repo, TYPES + MULTI, MULTI_ROWS)
    code, result = run(capsys, "migrate-namespace", "--map", "TASK=ECP")
    assert code == 2
