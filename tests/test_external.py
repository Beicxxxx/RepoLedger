"""Exports, committed snapshots of other projects, cross-project checks and the ID total table."""
from __future__ import annotations

import json
import subprocess

import pytest

from repo_ledger.cli import main
from repo_ledger.config import LedgerConfig
from repo_ledger.errors import LedgerError


BASE = '[ledger]\nschema_version = "1.0"\nallow_gaps = true\n'
PRODUCER = BASE + '''
[types.TASK]
allowed_statuses = ["BACKLOG", "DONE"]

[types.DECISION]
allowed_statuses = ["DRAFT", "ACTIVE"]
aliases = ["DEC"]

[types.PUB]
allowed_statuses = ["DRAFT", "SUBMITTED"]

[namespaces]
default = "FRX"

[namespaces.keys.FRX]
name = "Font Repertoire Expansion"
former = ["FONT"]

[export]
path = ".ledger/export.json"
check = true
'''
CONSUMER = BASE + '''
code_extensions = [".md", ".json"]

[types.TASK]
allowed_statuses = ["BACKLOG", "DONE"]

[namespaces]
default = "CFA"

[namespaces.keys.CFA]
name = "Cross Family Adaptation"

[[external]]
snapshot = ".ledger/external/FRX.json"
source = "../producer"
'''


def make(root, config):
    root.mkdir()
    subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
    (root / "proposal.md").write_text("# Proposal\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "proposal.md"], check=True, capture_output=True)
    (root / ".ledger").mkdir()
    (root / ".ledger/ENTITY_REGISTRY.md").write_text(
        "<!-- schema: 1.0 -->\n# Entity Registry\n\n"
        "| id | name | status | parent | order | anchor | supersedes | date | legacy | note |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n", encoding="utf-8")
    (root / "ledger.toml").write_text(config, encoding="utf-8")
    return root


def run(capsys, root, *argv):
    capsys.readouterr()
    code = main([*argv, "--root", str(root), "--json"])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else None


@pytest.fixture
def pair(tmp_path, capsys):
    producer = make(tmp_path / "producer", PRODUCER)
    consumer = make(tmp_path / "consumer", CONSUMER)
    for type_name, name in (("TASK", "Retrain fonts"), ("DECISION", "Use Modal"), ("PUB", "SSRN preprint")):
        code, _ = run(capsys, producer, "allocate", type_name, name, "--anchor", "proposal.md")
        assert code == 0
    code, report = run(capsys, producer, "export")
    assert code == 0 and report["state"] == "written"
    code, _ = run(capsys, consumer, "allocate", "TASK", "Local task", "--anchor", "proposal.md")
    assert code == 0
    return producer, consumer


def test_export_is_deterministic_and_checked(pair, capsys):
    producer, _ = pair
    data = json.loads((producer / ".ledger/export.json").read_text(encoding="utf-8"))
    assert data["schema"] == "repo-ledger-export/1"
    assert [e["id"] for e in data["entities"]] == ["FRX-TASK-1", "FRX-DECISION-1", "FRX-PUB-1"]
    assert data["keys"] == [{"key": "FRX", "name": "Font Repertoire Expansion", "role": "", "former": ["FONT"]}]
    code, report = run(capsys, producer, "export")
    assert report["state"] == "unchanged"
    code, report = run(capsys, producer, "check")
    assert code == 0 and report["scope"]["export"]["state"] == "fresh"
    run(capsys, producer, "allocate", "TASK", "Another", "--anchor", "proposal.md")
    code, report = run(capsys, producer, "check")
    assert code == 1 and [i["code"] for i in report["issues"]] == ["ERR_EXPORT_STALE"]
    code, report = run(capsys, producer, "export", "--check")
    assert code == 1 and report["state"] == "stale"


def test_sync_then_check_verifies_keyed_references(pair, capsys):
    _, consumer = pair
    code, report = run(capsys, consumer, "external", "sync")
    assert code == 0 and report["externals"][0]["state"] == "created"
    assert report["externals"][0]["keys"] == ["FRX"] and report["externals"][0]["entities"] == 3
    (consumer / "notes.md").write_text(
        "FRX-TASK-1, FONT-TASK-1, FRX-DEC-1, FRX-PUB-1, local CFA-TASK-1, bare PUB-1.\n"
        "Missing FRX-TASK-9.\n", encoding="utf-8")
    code, report = run(capsys, consumer, "check")
    assert code == 1
    assert [(i["code"], i["entity"]) for i in report["issues"]] == [("ERR_UNREGISTERED_ENTITY", "FRX-TASK-9")]
    assert "snapshot .ledger/external/FRX.json" in report["issues"][0]["reason"]
    refs = report["scope"]["namespaces"]["foreign_references"]
    assert [r["token"] for r in refs] == ["FRX-TASK-1", "FONT-TASK-1", "FRX-DEC-1", "FRX-PUB-1"]
    assert all(r["verified"] == ".ledger/external/FRX.json" for r in refs)
    assert report["scope"]["external"][0]["keys"] == ["FRX"]
    excluded = {e["file"]: e["reason"] for e in report["scope"]["excluded"]}
    assert excluded[".ledger/external/FRX.json"] == "export or external snapshot parsed separately"


def test_stale_snapshot_is_reported_by_status_not_by_check(pair, capsys):
    producer, consumer = pair
    run(capsys, consumer, "external", "sync")
    code, report = run(capsys, consumer, "external", "status")
    assert report["externals"][0]["state"] == "current"
    run(capsys, producer, "allocate", "TASK", "Newer", "--anchor", "proposal.md")
    run(capsys, producer, "export")
    code, report = run(capsys, consumer, "external", "status")
    assert report["externals"][0]["state"].startswith("stale")
    code, report = run(capsys, consumer, "check")
    assert code == 0


def test_lookup_answers_from_the_snapshot(pair, capsys):
    _, consumer = pair
    run(capsys, consumer, "external", "sync")
    code, found = run(capsys, consumer, "lookup", "FRX-DEC-1")
    assert code == 0 and found["id"] == "FRX-DECISION-1" and found["name"] == "Use Modal"
    assert found["project"] == "FRX"
    code, _ = run(capsys, consumer, "lookup", "FRX-TASK-9")
    assert code == 1


def test_missing_snapshot_leaves_check_incomplete(pair, capsys):
    _, consumer = pair
    code, report = run(capsys, consumer, "check")
    assert code == 3 and report["issues"][0]["code"] == "ERR_EXTERNAL_SNAPSHOT"


def test_a_key_is_never_shared_between_projects(pair, capsys):
    _, consumer = pair
    run(capsys, consumer, "external", "sync")
    text = (consumer / "ledger.toml").read_text(encoding="utf-8")
    (consumer / "ledger.toml").write_text(text.replace('name = "Cross Family Adaptation"',
                                                      'name = "Cross Family Adaptation"\nformer = ["FONT"]'),
                                          encoding="utf-8")
    code, report = run(capsys, consumer, "check")
    assert ("ERR_NAMESPACE_REUSED", "FONT") in [(i["code"], i["entity"]) for i in report["issues"]]


def test_total_table_lists_every_project(pair, capsys):
    _, consumer = pair
    run(capsys, consumer, "external", "sync")
    code, report = run(capsys, consumer, "total", "--out", "docs/ID_TOTAL.md")
    assert code == 0 and report["state"] == "written"
    page = (consumer / "docs/ID_TOTAL.md").read_text(encoding="utf-8")
    assert page.startswith("<!-- sources-sha256:")
    assert "| CFA | Cross Family Adaptation | 1 |" in page
    assert "| FRX（曾用 FONT） | Font Repertoire Expansion | 3 |" in page
    assert "| FRX-PUB-1 | SSRN preprint | DRAFT |" in page and "| CFA-TASK-1 | Local task | BACKLOG |" in page
    code, report = run(capsys, consumer, "total", "--out", "docs/ID_TOTAL.md", "--check")
    assert code == 0 and report["state"] == "fresh"
    (consumer / "docs/HAND.md").write_text("handwritten\n", encoding="utf-8")
    code, _ = run(capsys, consumer, "total", "--out", "docs/HAND.md")
    assert code == 2


@pytest.mark.parametrize("block", [
    '[types.TASK]\nallowed_statuses = ["DONE"]\n[export]\npath = "x.json"\n',
    '[types.TASK]\nallowed_statuses = ["DONE"]\n[[external]]\nsnapshot = "x.json"\n',
    '[types.TASK]\nallowed_statuses = ["DONE"]\n[namespaces]\ndefault = "CFA"\n[namespaces.keys.CFA]\n'
    '[[external]]\nsnapshot = "../x.json"\n',
    '[types.TASK]\nallowed_statuses = ["DONE"]\n[namespaces]\ndefault = "CFA"\n[namespaces.keys.CFA]\n'
    '[export]\npath = "export.txt"\n',
])
def test_federation_configuration_is_strict(tmp_path, block):
    path = tmp_path / "ledger.toml"
    path.write_text(BASE + block, encoding="utf-8")
    with pytest.raises(LedgerError):
        LedgerConfig.load(path)
