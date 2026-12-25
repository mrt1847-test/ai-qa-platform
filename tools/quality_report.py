"""Offline checks for synthetic assertion samples. No model or browser is called."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path

LABELS = ('PASS', 'FAIL', 'INCONCLUSIVE')


def load_manifest(path):
    samples = json.loads(path.read_text(encoding='utf-8'))
    validate(samples, path.parent)
    return samples


def validate(samples, root):
    groups, frames, ids = {}, {}, set()
    if not isinstance(samples, list) or not samples:
        raise ValueError('empty manifest')
    for row in samples:
        if not all(isinstance(row.get(k), str) and row[k].strip()
                   for k in ('sample_id', 'group_id', 'case_version', 'frame_hash', 'subject',
                             'expected', 'label', 'source', 'split')):
            raise ValueError('invalid sample metadata')
        group, split = row['group_id'], row['split']
        if (row['sample_id'] in ids or row['label'] not in LABELS or split not in ('tune', 'eval')
                or groups.setdefault(group, split) != split):
            raise ValueError('duplicate sample or invalid split')
        ids.add(row['sample_id'])
        box = row.get('region')
        if not (isinstance(box, list) and len(box) == 4 and all(type(x) is int for x in box)
                and 0 <= box[0] < box[2] <= 360 and 0 <= box[1] < box[3] <= 240):
            raise ValueError('invalid synthetic viewport region')
        observations = row.get('observations')
        if not observations or observations[0]['frame_hash'] != row['frame_hash']:
            raise ValueError('missing first frame')
        for index, obs in enumerate(observations):
            path = (root / obs['frame']).resolve()
            if path.parent != root.resolve() or path.suffix != '.html':
                raise ValueError('invalid local frame')
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            decision = row['label'] if index == len(observations) - 1 else 'WAIT'
            if (obs['frame_hash'] != digest or obs['decision'] != decision
                    or frames.setdefault(digest, group) != group):
                raise ValueError('invalid frame hash, order or group')


def ratio(num, den):
    return num / den if den else None


def wilson(count, n):
    """Two-sided 95% Wilson interval for independent Bernoulli observations."""
    if not n:
        return None
    z = 1.959963984540054
    p = count / n
    center = p + z*z/(2*n)
    delta = z * math.sqrt((p*(1-p) + z*z/(4*n))/n)
    return [max(0., (center-delta)/(1+z*z/n)), min(1., (center+delta)/(1+z*z/n))]


def report(samples, results):
    """Input is one fixed policy/model run. Only repeat 1 contributes to accuracy."""
    groups = defaultdict(list)
    versions = {}
    for sample in samples:
        if sample['split'] == 'eval':
            groups[sample['case_version']].append(sample)
            versions[sample['sample_id']] = sample['case_version']
    trials = defaultdict(dict)
    for result in results:
        sid, repeat = result['sample_id'], result['repeat']
        if (sid not in versions or result['case_version'] != versions[sid]
                or result['status'] not in LABELS or type(repeat) is not int or repeat < 1
                or repeat in trials[sid]):
            raise ValueError('invalid, mismatched or duplicate trial')
        trials[sid][repeat] = result
    return {version: summarize(rows, trials) for version, rows in groups.items()}


def summarize(rows, trials):
    reasons = Counter()
    missing = []
    matrix = {label: dict.fromkeys(LABELS, 0) for label in LABELS}
    repeated = consistent = all_unknown = 0
    for sample in rows:
        sid, expected = sample['sample_id'], sample['label']
        attempts = trials[sid]
        if len(attempts) >= 2:
            outcomes = {a['status'] for a in attempts.values()}
            repeated += 1
            consistent += len(outcomes) == 1
            all_unknown += outcomes == {'INCONCLUSIVE'}
        first = attempts.get(1)
        if not first:
            missing.append(sid)
            continue
        matrix[expected][first['status']] += 1
        if first['status'] == 'INCONCLUSIVE':
            reason = first.get('reason')
            if reason not in ('loading', 'obscured', 'ambiguous', 'provider_response_invalid',
                              'ai_visual_insufficient_evidence', 'ai_visual_unknown', 'timeout'):
                reason = 'other'
            reasons[reason] += 1
    for label, cell in matrix.items():
        subset = [r for r in rows if r['label'] == label]
        independent = len({r['group_id'] for r in subset})
        total, executed = len(subset), sum(cell.values())
        decided = cell['PASS'] + cell['FAIL']
        cell.update(total=total, missing=total-executed, independent_groups=independent,
                    unknown=ratio(cell['INCONCLUSIVE'], executed), coverage=ratio(decided, executed),
                    coverage_ci95=wilson(decided, executed) if independent == total else None)

    def rate(expected, actual):
        cell = matrix[expected]
        return ratio(cell[actual], cell['total']-cell['missing'])

    return dict(matrix, reasons=dict(reasons), missing_ids=missing,
                false_pass=rate('FAIL', 'PASS'), false_fail=rate('PASS', 'FAIL'),
                detection=rate('FAIL', 'FAIL'), repeated=repeated, all_unknown=all_unknown,
                consistency=ratio(consistent, repeated))


def markdown(stats):
    def pct(x):
        return '—' if x is None else f'{x:.2%}'

    lines = ['# 판정 비교', '', '첫 관찰 결과로 오판율을 계산하며 미실행은 분모에서 제외한다. '
             '같은 그룹의 변형이 있으면 독립 표본 신뢰구간은 생략한다. 자동 합격 판정은 하지 않는다.']
    for version, data in stats.items():
        lines.extend(['', f'## {version}', '', '| 정답 | PASS | FAIL | 미확정 | 미실행 | 그룹 | 판정 가능 | 95% 구간 |',
                      '|---|---|---|---|---|---|---|---|'])
        for label in LABELS:
            cell = data[label]
            ci = ' – '.join(map(pct, cell['coverage_ci95'] or [])) or '—'
            lines.append(f"| {label} | {cell['PASS']} | {cell['FAIL']} | {cell['INCONCLUSIVE']} | "
                         f"{cell['missing']} | {cell['independent_groups']} | {pct(cell['coverage'])} | {ci} |")
        lines.extend(['', f"False PASS {pct(data['false_pass'])} · False FAIL {pct(data['false_fail'])} · "
                      f"결함 검출 {pct(data['detection'])} · 결함 미확정 {pct(data['FAIL']['unknown'])}",
                      '', f"반복 {data['repeated']}건 · 일관성 {pct(data['consistency'])} · 전부 미확정 {data['all_unknown']}건",
                      '', '미확정 사유  ' + (', '.join(f'{k} {v}건' for k, v in data['reasons'].items()) or '없음'),
                      '', '미실행  ' + (', '.join(data['missing_ids']) or '없음')])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('results', type=Path)
    parser.add_argument('--format', choices=['json', 'md'], default='json')
    args = parser.parse_args()
    stats = report(load_manifest(args.manifest), json.loads(args.results.read_text(encoding='utf-8')))
    print(markdown(stats) if args.format == 'md' else json.dumps(stats, ensure_ascii=False, indent=2))
