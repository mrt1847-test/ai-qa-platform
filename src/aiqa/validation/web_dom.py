"""Read approved ID selectors from a captured DOM without evaluating page code."""
from html.parser import HTMLParser
import re

from aiqa.validation.paths import compare, result, unknown

_SELECTOR = re.compile(r"(?:#([A-Za-z][\w-]*) )?#([A-Za-z][\w-]*)")
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
_EXCLUDED = frozenset("script style template noscript iframe object".split())


def scoped_selector(subject):
    match = _SELECTOR.fullmatch(subject)
    return bool(match and match[1])


class _Selection(HTMLParser):
    """Keep only the selected leaf text. A partial or ambiguous tree is not evidence."""

    def __init__(self, scope, target):
        super().__init__()
        self.scope, self.target = scope, target
        self.stack = []
        self.containers = 0
        self.hits = 0
        self.blocked = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if len(fields) != len(attrs) or len(self.stack) >= 256:
            raise ValueError
        _, inside, blocked, selected = self.stack[-1] if self.stack else ("", not self.scope, False, False)
        if selected:
            self.blocked = True  # nested text requires a rendered-text observation
        blocked = (blocked or tag in _EXCLUDED or 'hidden' in fields or 'inert' in fields
                   or fields.get('aria-hidden') == 'true' or fields.get('aria-busy') == 'true'
                   or fields.get('type') == 'password')
        identifier = fields.get('id')
        selected = inside and identifier == self.target
        if selected:
            self.hits += 1
            self.blocked |= blocked
        if self.scope and identifier == self.scope:
            self.containers += 1
            inside = True
        if self.scope and inside and blocked:
            self.blocked = True
        if tag not in _VOID:
            self.stack.append((tag, inside, blocked, selected))

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop()[0] != tag:
            raise ValueError

    def handle_data(self, data):
        if self.stack and self.stack[-1][3]:
            self.text.append(data)


def evaluate_dom(check, observation):
    stamp = observation.captured_at
    match = _SELECTOR.fullmatch(check.subject)
    if not match or len(observation.dom) > 2_000_000:
        return unknown(check, "unsupported locator or capture", stamp)
    tree = _Selection(*match.groups())
    try:
        tree.feed(observation.dom)
        tree.close()
    except (ValueError, AssertionError, RecursionError):
        return unknown(check, "incomplete DOM", stamp)
    if tree.stack or tree.blocked or tree.hits > 1 or (tree.scope and tree.containers != 1):
        return unknown(check, "ambiguous or incomplete DOM", stamp)
    if not tree.hits:
        if tree.scope and check.required and observation.stable_dom and check.kind in {"text", "locator"}:
            return result(check, "violated", "", "required element absent in stable scope", stamp)
        return unknown(check, "observation is missing", stamp)
    return compare(check, {"text": "".join(tree.text), "locator": check.subject}, stamp)
