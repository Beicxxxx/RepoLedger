"""Archive issuance records remain resolvable and can never be written into the live table."""
import json
import subprocess

import pytest

from repo_ledger.cli import main
from repo_ledger.config import LedgerConfig
from repo_ledger.registry import EntityRegistry, EntityRow, format_row

HEADER = '<!-- schema: 1.0 -->\n# Registry\n\n| id | name | status | parent | order | anchor | supersedes | date | legacy | note |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n'


@pytest.fixture
def project(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / 'ledger.toml').write_text('[ledger]\nregistry_path="main.md"\narchive_registry_paths=["archive.md"]\n[types.DECISION]\nallowed_statuses=["ACTIVE","DORMANT","RETIRED","DRAFT"]\n[legacy_guard]\nenabled=false\n[index]\nout_dir="index"\n', encoding='utf-8')
    (tmp_path / 'main.md').write_text(HEADER + '| DECISION-1 | Current | ACTIVE | | 1 | evidence.md | DECISION-9 | 2026-10-10 | | |\n', encoding='utf-8')
    (tmp_path / 'archive.md').write_text(HEADER + '| DECISION-9 | Old | RETIRED | | 9 | evidence.md | | 2026-10-10 | OLD | |\n', encoding='utf-8')
    (tmp_path / 'evidence.md').write_text('DECISION-9 Old\n', encoding='utf-8')
    subprocess.run(['git', '-C', str(tmp_path), 'add', '.'], check=True)
    return tmp_path


def test_archived_lookup_reference_and_index(project, capsys):
    for token in ('DECISION-9', 'OLD'):
        assert main(['lookup', token, '--root', str(project), '--json']) == 0
        assert json.loads(capsys.readouterr().out)['id'] == 'DECISION-9'
    assert main(['check', '--root', str(project), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'PASS'
    assert main(['index', '--root', str(project)]) == 0
    assert all('DECISION-9' not in p.read_text(encoding='utf-8') for p in (project / 'index').glob('*.md'))


def test_mutations_keep_archived_bytes_and_highwater(project):
    cfg = LedgerConfig.load(project / 'ledger.toml')
    registry = EntityRegistry.load_configured(project, cfg)
    before = (project / 'archive.md').read_bytes()
    registry.update('DECISION-1', note='live change')
    assert registry.lookup('DECISION-9').name == 'Old'
    for expected in ('DECISION-10', 'DECISION-11'):
        assert registry.allocate('DECISION', 'New', status='ACTIVE', anchor='evidence.md').id == expected
        assert registry.sources[expected] == project / 'main.md'
    assert (project / 'archive.md').read_bytes() == before
    assert 'DECISION-9 | Old' not in (project / 'main.md').read_text(encoding='utf-8')


def test_archived_update_is_rejected(project, capsys):
    assert main(['update', 'DECISION-9', '--status', 'ACTIVE', '--root', str(project), '--json']) != 0
    assert 'ERR_ARCHIVE_READONLY' in capsys.readouterr().out


@pytest.mark.parametrize('replacement', [
    '| DECISION-1 | Duplicate | RETIRED | | 1 | evidence.md | | 2026-10-10 | | |\n',
    '| DECISION-9 | Old | RETIRED | | 9 | evidence.md | | 2026-10-10 | DECISION-1 | |\n',
    'corrupt registry\n',
])
def test_corrupt_or_collision_fails_closed(project, capsys, replacement):
    (project / 'archive.md').write_text(HEADER + replacement, encoding='utf-8')
    assert main(['lookup', 'DECISION-1', '--root', str(project), '--json']) != 0


def test_missing_archive_fails_closed(project):
    (project / 'archive.md').unlink()
    assert main(['lookup', 'DECISION-1', '--root', str(project), '--json']) != 0


def test_archive_anchor_failure_names_archive(project, capsys):
    (project / 'archive.md').write_text((project / 'archive.md').read_text(encoding='utf-8').replace('evidence.md', 'missing.md'), encoding='utf-8')
    assert main(['check', '--root', str(project), '--json']) != 0
    result = json.loads(capsys.readouterr().out)
    assert any('archive.md:6:1' in item['location'] for item in result['issues'])


def test_dormant_index_is_name_only_and_hidden_prose_fails(project, capsys):
    with (project / 'main.md').open('a', encoding='utf-8') as stream:
        stream.write('| DECISION-2 | Pause | DORMANT | | 2 | evidence.md | | 2026-10-10 | | secret note |\n')
    assert main(['index', '--root', str(project)]) == 0
    page = (project / 'index/DECISION.md').read_text(encoding='utf-8')
    assert '## DORMANT\n\n- DECISION-2 Pause' in page
    assert 'secret note' not in page
    (project / 'main.md').write_text((project / 'main.md').read_text(encoding='utf-8').replace('| | |\n', '| | see DECISION-9 |\n'), encoding='utf-8')
    assert main(['index', '--root', str(project), '--json']) != 0


@pytest.mark.parametrize('hidden_location', ['archive', 'primary'])
@pytest.mark.parametrize(('note', 'rendered'), [
    ('see docs/DECISION-9.md', 'see docs/DECISION-9.md'),
    ('see data/DECISION-9/raw', 'see data/DECISION-9/raw'),
    ('see https://example.com/DECISION-9', 'see <https://example.com/DECISION-9>'),
    ('use `DECISION-9`', r'use \`DECISION-9\`'),
    ('use ``DECISION-9 x``', r'use \`\`DECISION-9 x\`\`'),
])
def test_hidden_ids_in_machine_positions_remain_literal(project, capsys, hidden_location,
                                                        note, rendered):
    if hidden_location == 'primary':
        archived = (project / 'archive.md').read_text(encoding='utf-8')
        with (project / 'main.md').open('a', encoding='utf-8') as stream:
            stream.write(archived[len(HEADER):].replace('| RETIRED |', '| DORMANT |'))
        (project / 'archive.md').write_text(HEADER, encoding='utf-8')
    registry = EntityRegistry.load_configured(project, LedgerConfig.load(project / 'ledger.toml'))
    registry.update('DECISION-1', note=note)

    assert main(['index', '--root', str(project), '--json']) == 0
    capsys.readouterr()
    page = (project / 'index/DECISION.md').read_text(encoding='utf-8')
    assert f'note: {rendered}\n' in page
    assert main(['index', '--check', '--root', str(project), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'PASS'


@pytest.mark.parametrize('note', [
    'see DECISION-9',
    'see DECISION-9 Old',
    'use `DECISION-9` then see DECISION-9 Old',
    'see DECISION-1/DECISION-9',
])
def test_hidden_prose_still_fails_after_machine_position_exemptions(project, capsys, note):
    registry = EntityRegistry.load_configured(project, LedgerConfig.load(project / 'ledger.toml'))
    registry.update('DECISION-1', note=note)

    assert main(['index', '--root', str(project), '--json']) == 1
    issue = json.loads(capsys.readouterr().out)['issues'][0]
    assert issue['code'] == 'ERR_INDEX_HIDDEN_REFERENCE'
    assert issue['entity'] == 'DECISION-9'
    assert not (project / 'index').exists()


@pytest.mark.parametrize(('primary_serials', 'archive_serials', 'expected_rc'), [
    ([3], [1, 2], 0),
    ([1, 3], [2], 0),
    ([1], [3], 1),
    ([2], [3], 1),
    ([1], [10**20], 1),
])
def test_combined_gap_check_returns_structured_diagnostics(project, capsys, primary_serials,
                                                          archive_serials, expected_rc):
    config_path = project / 'ledger.toml'
    config_path.write_text(config_path.read_text(encoding='utf-8').replace(
        '[ledger]\n', '[ledger]\nallow_gaps=false\n'), encoding='utf-8')
    for filename, serials, status in [('main.md', primary_serials, 'ACTIVE'),
                                      ('archive.md', archive_serials, 'RETIRED')]:
        rows = [EntityRow(f'DECISION-{serial}', 'Entry', status, order=str(serial),
                          anchor='evidence.md', date='2026-10-10') for serial in serials]
        (project / filename).write_text(
            HEADER + ''.join(format_row(row) + '\n' for row in rows), encoding='utf-8')
    sources = [config_path, project / 'main.md', project / 'archive.md']
    before = [path.read_bytes() for path in sources]
    entity_id = f'DECISION-{primary_serials[0]}'

    assert main(['lookup', entity_id, '--root', str(project), '--json']) == expected_rc
    result = json.loads(capsys.readouterr().out)
    if expected_rc:
        assert result['status'] == 'FAIL'
        assert result['issues'][0]['code'] == 'ERR_SERIAL_GAP'
    else:
        assert result['id'] == entity_id
    assert [path.read_bytes() for path in sources] == before
