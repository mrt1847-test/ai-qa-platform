"""Fail closed on missing, skipped, or failing cases in sanitized pytest inventories."""
import argparse
import json
from pathlib import Path

from tools.regression_inventory import baseline, compare, key as inventory_key

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'docs/validation/tasks/REGRESSION_BASELINE_2026-12-25.md'
POSTGRES = ROOT / 'tests/fixtures/quality/postgres.txt'
SMOKE = ROOT / 'tests/fixtures/quality/smoke.txt'


def violations(data, old, database, mode):
    errors = []
    if data['exitstatus'] != 0 or data['collected'] <= 0:
        errors.append('pytest failed or collected no tests')
    phases = {}
    reports = []
    for key, phase, status, _ in data['reports']:
        reports.append(((key, phase), status))
        if phase == 'collect':
            errors.append(f'collection {status}: {key}')
            continue
        if phase in phases.setdefault(key, {}):
            errors.append(f'duplicate {key} {phase}')
        phases[key][phase] = status
    if len(phases) != data['collected']:
        errors.append('collected and reported counts differ')
    if mode == 'required':
        for (key, phase), state in compare(old, reports).items():
            if state != 'passed':
                errors.append(f'{state} {key} {phase}')
    elif set(phases) != database:
        errors.append(f'{mode} selection differs from manifest')
    for key in sorted(database - phases.keys()):
        errors.append(f'missing {key}')
    for key, observed in sorted(phases.items()):
        required = dict(setup='passed', call='passed', teardown='passed')
        if mode == 'required' and key in database and observed.get('setup') == 'skipped':
            required = dict(setup='skipped', teardown='passed')
        if observed != required:
            errors.append(f'{key} {observed}')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('required', 'postgres', 'smoke'))
    parser.add_argument('inventory', type=Path)
    args = parser.parse_args()
    old = baseline(REFERENCE.read_text(encoding='utf-8')) if args.mode == "required" else set()
    manifest = SMOKE if args.mode == "smoke" else POSTGRES
    names = manifest.read_text(encoding='utf-8').splitlines()
    database = {inventory_key(node, 'call')[0] for node in names}
    if (args.mode == "required" and not old) or not database or len(database) != len(names) or "" in database:
        raise SystemExit('empty reference')
    data = json.loads(args.inventory.read_text(encoding='utf-8'))
    errors = violations(data, old, database, args.mode)
    print(f"{args.mode}: collected={data['collected']} errors={len(errors)}")
    for error in errors:
        print(error)
    raise SystemExit(int(bool(errors)))


if __name__ == '__main__':
    main()
