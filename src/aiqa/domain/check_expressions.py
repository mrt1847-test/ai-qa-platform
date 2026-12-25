"""Versioned, bounded three-valued logic over immutable check IDs."""
import re

from aiqa.contracts.checks import EXPRESSION_ARITY, EXPRESSION_VERSION


def check_tree(tree, registered):
    if (type(tree) is not dict or set(tree) != {'version', 'root', 'operands'}
            or type(tree['version']) is not int or tree['version'] != EXPRESSION_VERSION):
        raise ValueError('invalid check expression')
    ids = set(registered)
    operands = tree['operands']
    if (type(operands) is not list or not 1 <= len(operands) <= 64
            or any(type(key) is not str or not key or key not in ids for key in operands)
            or len(set(operands)) != len(operands)):
        raise ValueError('invalid check operands')
    used = set()
    count = 0

    def visit(node, depth):
        nonlocal count
        count += 1
        if depth > 12 or count > 128:
            raise ValueError('expression too complex')
        if type(node) is str and depth and node in operands:
            used.add(node)
            return
        if (type(node) is not dict or set(node) != {'op', 'args'}
                or type(node['op']) is not str or node['op'] not in EXPRESSION_ARITY
                or type(node['args']) is not list):
            raise ValueError('invalid check operation')
        low, high = EXPRESSION_ARITY[node['op']]
        if not low <= len(node['args']) <= high:
            raise ValueError('invalid check arity')
        if node['op'] == 'CART_KRW' and (depth or not all(type(v) is str for v in node['args'])
                                            or len(set(node['args'])) != 4):
            raise ValueError('cart needs four distinct fields at the root')
        for child in node['args']:
            visit(child, depth + 1)

    visit(tree['root'], 0)
    if used != set(operands):
        raise ValueError('unused check operand')


def expression_fields(definition):
    if definition.check_expression is None:
        return {}
    ids = [c.id for step in definition.steps for c in step.expected]
    ids.extend(c.id for c in definition.final_expected)
    check_tree(definition.check_expression, ids)
    return {'check_expression': definition.check_expression}


def cart_facts(binding, checks, reasons):
    """An exact structural match proves the displayed text without retaining new data."""
    scopes = dict(getattr(binding, 'product_scopes', ()))
    targets = dict(getattr(binding, 'targets', ()))
    facts = {}
    for key, (check, phase, step) in checks.items():
        scope = scopes.get(targets.get(key))
        if scope and check['kind'] == 'text' and reasons.get(key) == 'exact_text_match':
            facts[key] = (scope.identity, scope.field, (phase, step), check['expected'])
    return facts


def _cart(keys, truth, facts):
    # Same SKU and same pre-coupon selling-price basis, whole KRW only.
    if any(truth[k] < 0 for k in keys):
        return -1
    if not all(truth[k] and k in facts for k in keys):
        return 0
    rows = [facts[k] for k in keys]
    if (len({r[0] for r in rows}) != 1
            or [r[1] for r in rows] != ['price','price','quantity','price']
            or rows[0][2] == rows[1][2] or len({r[2] for r in rows[1:]}) != 1):
        return 0
    amounts = []
    for i in (0,1,3):
        raw = rows[i][3].strip()
        if not (raw.startswith('₩') or raw.endswith('원')):
            return 0
        digits = (raw[1:] if raw.startswith('₩') else raw[:-1]).strip()
        if len(digits) > 20 or not re.fullmatch(r'[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+', digits):
            return -1
        amounts.append(int(digits.replace(',', '')))
    detail, unit, total = amounts
    return 1 if detail == unit and rows[2][3].strip() == '2' and total == 2 * unit else -1


def verdict(tree, statuses, facts=None, *, reasons=None):
    # -1/0/1 form the strong Kleene ordering. Missing evidence is never true.
    truth = {key: {'satisfied': 1, 'violated': -1}.get(status, 0)
             for key, status in statuses.items()}

    def evaluate(node, negated=False):
        if type(node) is str:
            # A negative AI opinion or a missing required field is not positive
            # evidence for NOT. Only a concrete structural mismatch can prove it.
            if (negated and truth[node] < 0 and reasons is not None and
                    reasons.get(node) not in {'text_mismatch', 'state_mismatch'}):
                return 0
            return truth[node]
        if node['op'] == 'CART_KRW':
            return _cart(node['args'], truth, facts or {})
        if node['op'] == 'NOT':
            return -evaluate(node['args'][0], not negated)
        values = [evaluate(child, negated) for child in node['args']]
        return (min if node['op'] == 'AND' else max)(values)

    if tree is None:
        result = min(truth.values(), default=0)
    else:
        check_tree(tree, truth)
        required = [v for k, v in truth.items() if k not in tree['operands']]
        result = min([evaluate(tree['root']), *required])
    return {-1: 'FAIL', 0: 'INCONCLUSIVE', 1: 'PASS'}[result]


def coverage_verdict(context, coverage, binding=None):
    document = context.to_document()
    statuses = {c.id: 'not_run' for step in context.steps for c in step.expected}
    statuses.update({c.id: 'not_run' for c in context.final_expected})
    for row in coverage:
        statuses[row.result.check_id] = row.result.status
    checks = {c['id']: (c, 'step', s['id']) for s in document['steps'] for c in s['expected']}
    checks.update({c['id']: (c, 'final', None) for c in document['final_expected']})
    reasons = {row.result.check_id: row.result.reason for row in coverage}
    return verdict(document['check_expression'], statuses, cart_facts(binding, checks, reasons),
                   reasons=reasons)
