"""Minimal Android tap selectors. Never persist XML, labels or editable text."""
from dataclasses import asdict
from hashlib import sha256
import json
import re

from aiqa.environments.android_hierarchy_xml import read_hierarchy_xml
from aiqa.replay.android_plan import PlanRejected

# Movement is opt-in for a small set of read-only controls. Other IDs stay fixed.
_MOVABLE = {'details', 'product_details', 'search', 'expand', 'show_more', 'view_details'}
_ROLE = {'android.widget.Button', 'android.widget.ImageButton', 'android.widget.TextView',
         'android.view.View', 'android.widget.ImageView'}
_SENSITIVE = re.compile('password|secret|token|otp|pin_code|credential|payment|checkout|delete|order|purchase|permission|confirm|pay_now|결제|주문|삭제|구매|권한', re.I)
_NAME = re.compile(r'[a-zA-Z_][a-zA-Z_0-9]{0,79}')
_PACKAGE = re.compile(r'[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+')
_HASH = re.compile(r'sha256:[0-9a-f]{64}')
_FIELDS = {'schema','package','resource','role','mode','bounds','geometry','context','image','seal'}


def digest(data):
    return 'sha256:' + sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def box(node):
    match = re.fullmatch(r'\[(\d{1,6}),(\d{1,6})\]\[(\d{1,6}),(\d{1,6})\]', node.get('bounds', ''))
    return list(map(int, match.groups())) if match else None


def contains(bounds, x, y):
    return bounds and bounds[0] <= x < bounds[2] and bounds[1] <= y < bounds[3]


def _name_valid(name):
    return bool(_NAME.fullmatch(name) and not re.search(r'\d{5}', name) and not _SENSITIVE.search(name))


def geometry(frame):
    geo = frame.geometry
    return [geo.model_width, geo.model_height, geo.transform, *geo.content_bounds]


def inspect_tap(frame, package, *, action=None, resource=None):
    """Match exactly one clickable node, then bind its local semantic context."""
    if not frame.dom or not frame.dom.lstrip().startswith('<') or not _PACKAGE.fullmatch(package):
        return None
    root = read_hierarchy_xml(frame.dom.encode(), rotation=frame.geometry.rotation)
    nodes = list(root.iter('node'))
    parents = {child: node for node in root.iter() for child in node}
    prefix = package + ':id/'
    hits = [n for n in nodes if (n.get('resource-id') == prefix + resource if resource is not None
            else n.get('clickable') == 'true' and contains(box(n), action.x, action.y))]
    if len(hits) != 1:
        return None
    target = hits[0]
    key = target.get('resource-id','')
    name = key.removeprefix(prefix)
    role = target.get('class')
    bounds = box(target)
    if (not key.startswith(prefix) or not _name_valid(name) or role not in _ROLE
            or sum(n.get('resource-id') == key for n in nodes) != 1
            or target.get('package') != package or target.get('clickable') != 'true'
            or target.get('enabled') != 'true' or not bounds):
        return None
    left, top, right, bottom = frame.geometry.content_bounds
    if not (left <= bounds[0] < bounds[2] <= right and top <= bounds[1] < bounds[3] <= bottom):
        return None
    path = []
    parent = target
    while parent is not root:
        if (parent.get('visible-to-user') == 'false' or parent.get('enabled') == 'false'
                or parent.get('password') == 'true' or parent.get('package') != package):
            return None
        path.append((parent.get('class'), parent.get('resource-id')))
        parent = parents[parent]
    container = parents[target]
    # Do not select an anonymous row just because its button looks the same.
    if container is root or not container.get('resource-id','').startswith(prefix):
        return None
    semantic = []
    for n in container.iter('node'):
        if n.get('password') == 'true' or 'EditText' in n.get('class',''):
            return None
        if n.get('visible-to-user') == 'false':
            continue
        semantic.append([n.get(k,'') for k in ('resource-id','class','text','content-desc','checked','selected')])
    dangerous = _SENSITIVE.search(' '.join(target.attrib.values()))
    mode = 'element' if name in _MOVABLE and not dangerous else 'fixed'
    return dict(package=package, resource=name, role=role, mode=mode, bounds=bounds,
                geometry=geometry(frame), context=digest([path, semantic]))


def seal(binding, action, width, height, rotation):
    return digest([{k:v for k,v in binding.items() if k != 'seal'}, asdict(action), width, height, rotation])


def validate_binding(raw, action, width, height, rotation):
    try:
        if (type(raw) is not dict or set(raw) != _FIELDS or raw['schema'] != 'android-tap-v1'
                or action.kind != 'tap' or not _PACKAGE.fullmatch(raw['package']) or len(raw['package']) > 255
                or not _name_valid(raw['resource']) or raw['role'] not in _ROLE
                or raw['mode'] not in ('fixed', 'element')
                or raw['mode'] == 'element' and raw['resource'] not in _MOVABLE
                or not _HASH.fullmatch(raw['image']) or not _HASH.fullmatch(raw['context'])):
            raise ValueError
        b, g = raw['bounds'], raw['geometry']
        if (type(b) is not list or len(b) != 4 or type(g) is not list or len(g) != 7
                or any(type(v) is not int for v in b+g[:2]+g[3:]) or g[2] not in ('identity', 'scale')
                or min(g[:2]) < 1 or not contains(b, action.x, action.y)
                or not 0 <= g[3] <= b[0] < b[2] <= g[5] <= width
                or not 0 <= g[4] <= b[1] < b[3] <= g[6] <= height
                or raw['seal'] != seal(raw, action, width, height, rotation)):
            raise ValueError
    except (ValueError, TypeError, KeyError) as exc:
        raise PlanRejected('recorded tap binding invalid') from exc
    return raw


def screen_state(frame, package, *, closing=None):
    """Read-only safety checks. A system dialog cannot be dismissed by the worker."""
    nodes = read_hierarchy_xml(frame.dom.encode(), rotation=frame.geometry.rotation)
    visible = [n for n in nodes.iter('node') if n.get('visible-to-user') != 'false']
    if not any(n.get('package') == package for n in visible):
        return 'target_app_changed'
    for n in visible:
        name = n.get('resource-id','').split(':id/')[-1].lower()
        kind = n.get('class','').lower()
        if n.get('package','').endswith(('permissioncontroller','packageinstaller')):
            return 'system_confirmation'
        if n.get('package') != package and n.get('clickable') == 'true':
            return 'target_occluded'
        if ('dialog' in kind or 'popupwindow' in kind or re.search(
                r'(^|_)(popup|modal|dialog|overlay|update_prompt|permission_prompt)(_|$)', name)):
            if not closing or closing not in ('close', 'dismiss', 'close_popup') or not any(
                    child.get('resource-id') == package+':id/'+closing for child in n.iter('node')):
                return 'unexpected_popup'
        if (kind.endswith('progressbar') or re.search(r'(^|_)(skeleton|shimmer|loading)(_|$)',name)):
            return 'loading'
    return 'ready'
