"""Create a fresh, separate workspace without running experiments or downloading weights."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__', '.pytest_cache', '.DS_Store'))
    else:
        shutil.copy2(source, target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('part', choices=('theory', 'application'))
    parser.add_argument('destination', type=Path)
    parser.add_argument('--model-path', type=Path, help='Existing pinned checkpoint; link it without copying or downloading.')
    args = parser.parse_args()
    target = args.destination.resolve()
    if target.exists() or target.is_relative_to(ROOT):
        parser.error('Choose a new directory outside this repository; existing workspaces are never overwritten.')
    if args.model_path and args.part != 'application':
        parser.error('--model-path is only used for application workspaces.')
    model = args.model_path.resolve(strict=True) if args.model_path else None
    if model and not model.is_dir():
        parser.error('--model-path must point to a checkpoint directory.')
    if args.part == 'theory':
        paths = ['connected', 'empirical', 'tests', 'data', 'PROTOCOL.md',
                 'PROTOCOL_AMENDMENTS.md', 'REFERENCE_MANIFEST.json', 'requirements.txt']
        pairs = [(ROOT / 'theory' / p, target / p) for p in paths]
    else:
        paths = ['application', 'data', 'models', 'scripts', 'docs', 'tests',
                 'theory/results/rq1/rules.csv', 'runtime/model_expected_files.json',
                 'runtime/model_identity.json', 'runtime/requirements-lock.txt']
        pairs = [(ROOT / p, target / p) for p in paths]
        if not (ROOT / 'campaign.json').is_file():
            parser.error('The source campaign specification is missing.')
    missing = [str(src) for src, _ in pairs if not src.exists()]
    if missing:
        parser.error('Missing source files: ' + ', '.join(missing))
    target.mkdir(parents=True, exist_ok=False)
    for src, dest in pairs:
        copy(src, dest)
    if args.part == 'theory':
        (target / 'results').mkdir()
    else:
        campaign = json.loads((ROOT / 'campaign.json').read_text())
        campaign['status'] = 'registered_independent_reproduction'
        campaign['reproduction_registration'] = {
            'registered_at_utc': datetime.now(timezone.utc).isoformat(),
            'source_repository': 'inori0cc/cww-research',
            'scope': 'New collection on the published fixed AP2 inputs; original observations remain in the release.',
            'local_compute_wall_seconds_max': campaign['campaign_allowance']['local_compute_wall_seconds_max'],
        }
        (target / 'campaign.json').write_text(json.dumps(campaign, ensure_ascii=False, indent=2) + '\n')
        (target / 'runtime/execution_ledger.jsonl').write_text('')
        if model:
            (target / 'runtime/model').symlink_to(model, target_is_directory=True)
    print(json.dumps({'workspace': str(target), 'part': args.part,
                      'existing_checkpoint_linked': bool(model),
                      'experiments_run': 0, 'model_downloads': 0}))


if __name__ == '__main__':
    main()
