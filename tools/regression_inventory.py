"""pytest -p tools.regression_inventory --inventory=run.json, then compare with the baseline."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def key(node, phase):
    name, bracket, param = node.partition('[')
    if bracket:
        name += '[' + hashlib.sha256(param.encode('utf-8')).hexdigest()[:16] + ']'
    return name, phase


def baseline(markdown):
    events = set()
    for kind, node in re.findall(r'^- (FAILED|ERROR) `([^`]+)`', markdown, re.M):
        phase = 'call'
        if kind == 'ERROR':
            node, phase = node.rsplit(' ', 1)
            if phase not in ('setup', 'teardown', 'collect'):
                raise ValueError('missing error phase')
        if node.startswith('tests/unit/test_android_hierarchy.py::test_invalid_or_excessive_xml'):
            node = node.replace('[긴 입력 1048577자, 7dc988e5]', '[over-byte-limit]')
        events.add(key(node, phase))
    return events


def compare(old, reports):
    outcomes = {}
    seen = set()
    for event, outcome in reports:
        seen.add(event[0])
        if outcomes.get(event) != 'failed':
            outcomes[event] = outcome
    failures = {event for event, value in outcomes.items() if value == 'failed'}
    result = {}
    for event in sorted(old | failures):
        if event in failures:
            result[event] = 'persistent' if event in old else 'new'
        elif event[0] not in seen:
            result[event] = 'missing'
        elif outcomes.get((event[0], 'setup')) == 'skipped':
            result[event] = 'skipped'
        else:
            result[event] = outcomes.get(event, 'not_run')
    return result


def pytest_addoption(parser):
    parser.addoption('--inventory', help='Write sanitized phase outcomes to a new JSON file')


def pytest_configure(config):
    path = config.getoption('inventory')
    if path and not hasattr(config, 'workerinput'):
        config.pluginmanager.register(Inventory(Path(path)))


class Inventory:
    def __init__(self, path):
        self.path = path
        self.rows = []

    def pytest_runtest_logreport(self, report):
        site = ''
        if report.failed:
            crash = getattr(report.longrepr, 'reprcrash', None)
            if crash and re.fullmatch(r'[\w.-]+\.py', Path(crash.path).name):
                site = f'{Path(crash.path).name}:{crash.lineno}'
        self.rows.append((*key(report.nodeid, report.when), report.outcome, site))

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.rows.append((*key(report.nodeid, 'collect'), report.outcome, ''))

    def pytest_sessionfinish(self, session, exitstatus):
        with self.path.open('x', encoding='utf-8') as stream:
            json.dump(dict(collected=session.testscollected, exitstatus=int(exitstatus),
                           reports=self.rows), stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    old = baseline(args.baseline.read_text(encoding='utf-8'))
    data = json.loads(args.run.read_text(encoding='utf-8'))
    events = compare(old, [((n, p), value) for n, p, value, _ in data['reports']])
    for (node, phase), state in events.items():
        print(state, node, phase, sep='\t')


if __name__ == '__main__':
    main()
