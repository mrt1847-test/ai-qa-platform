"""Pure selected-target facts from native XML. Raw values remain local, never QA or sanitized evidence."""
from dataclasses import dataclass,field
import re
from aiqa.environments.android_hierarchy_xml import (AndroidHierarchyRejected,read_hierarchy_xml,MAX_XML_BYTES,MAX_NODES,MAX_DEPTH)

MAX_TEXT_BYTES=4096
MAX_TARGETS=256


@dataclass(frozen=True,slots=True)
class AndroidHierarchyTarget:
    resource_id:str
    status:str
    text:str|None=field(default=None,repr=False)
    enabled:bool|None=None
    checked:bool|None=None
    selected:bool|None=None
    focused:bool|None=None
    visible:bool|None=None
    bounds:tuple[int,int,int,int]|None=None


@dataclass(frozen=True,slots=True)
class AndroidHierarchy:
    rotation:int
    targets:tuple[AndroidHierarchyTarget,...]
    product_scopes:tuple=()


def _target(resource,attrs):
    if attrs.get('password')=='true':return AndroidHierarchyTarget(resource,'redacted')
    if attrs.get('password')!='false':return AndroidHierarchyTarget(resource,'unavailable')
    flags=[]
    for name in ('enabled','checked','selected','focused','visible-to-user'):
        value=attrs.get(name)
        if value is not None and value not in {'true','false'}:return AndroidHierarchyTarget(resource,'unavailable')
        flags.append(None if value is None else value=='true')
    text=attrs.get('text')
    if text is not None and len(text.encode('utf-8'))>MAX_TEXT_BYTES:return AndroidHierarchyTarget(resource,'unavailable')
    match = re.fullmatch(r"\[([0-9]{1,6}),([0-9]{1,6})\]\[([0-9]{1,6}),([0-9]{1,6})\]", attrs.get("bounds", ""))
    bounds = tuple(map(int, match.groups())) if match else None
    return AndroidHierarchyTarget(resource,'available',text,*flags,bounds=bounds)


def parse_android_hierarchy(raw:bytes,*,package:str,resource_ids:tuple[str,...],rotation:int,product_scopes=())->AndroidHierarchy:
    """No I/O/persistence; public failures retain no decoder context or input bytes."""
    try:
        return _parse(raw,package=package,resource_ids=resource_ids,rotation=rotation,product_scopes=product_scopes)
    except (ValueError,TypeError,UnicodeError,RecursionError):
        pass
    # A suppressed exception still retains its context; raise after leaving it.
    del raw,package,resource_ids,rotation
    raise AndroidHierarchyRejected('hierarchy_invalid')


def validate_hierarchy_request(package,resource_ids):
    try:
        if (type(package) is not str or len(package)>255
            or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+',package) is None
            or type(resource_ids) is not tuple or len(resource_ids)>MAX_TARGETS):raise ValueError()
        for resource in resource_ids:
            if (type(resource) is not str or len(resource)>512
                or re.fullmatch(re.escape(package)+r':id/[A-Za-z_][A-Za-z0-9_]{0,127}',resource) is None):raise ValueError()
        return tuple(sorted(set(resource_ids)))
    except (ValueError,TypeError,UnicodeError):pass
    del package,resource_ids
    raise AndroidHierarchyRejected('hierarchy_invalid')


def _product_target(root, package, scope, resource):
    """Only an app-reported ready card and explicit render signal are authoritative."""
    def find(node, key):
        return [child for child in node.iter('node') if child.get('resource-id') == key
                and child.get('package') == package]

    def readable(node):
        return node.get('visible-to-user') == 'true' and node.get('password') == 'false'

    unknown = AndroidHierarchyTarget(resource, 'unavailable')
    cards = []
    for card in find(root, scope.container_id):
        ids = find(card, scope.identity_id)
        if len(ids) != 1 or not readable(ids[0]):
            return unknown
        if ids[0].get('text') == scope.identity:
            cards.append(card)
    if len(cards) != 1 or not readable(cards[0]):
        return unknown
    card = cards[0]
    states = find(card, scope.ready_id)
    if len(states) != 1 or not readable(states[0]):
        return unknown
    state = states[0].get('text')
    if state == 'loading':
        return AndroidHierarchyTarget(resource, 'loading')
    if state != 'ready':
        return unknown
    fields = find(card, resource)
    if not fields:
        return AndroidHierarchyTarget(resource, 'absent')
    if len(fields) != 1 or not readable(fields[0]):
        return unknown
    target = _target(resource, fields[0].attrib)
    if scope.field == 'image' and target.text not in {'loaded', 'error'}:
        return unknown
    return target


def _parse(raw,*,package,resource_ids,rotation,product_scopes):
    if type(rotation) is not int or rotation not in {0,90,180,270}:raise ValueError()
    resources=validate_hierarchy_request(package,resource_ids)
    root=read_hierarchy_xml(raw,rotation=rotation)
    matches={resource:[] for resource in resources}
    for element in root.iter('node'):
        resource=element.attrib.get('resource-id')
        if resource in matches and element.attrib.get('package')==package:
            values=matches[resource]
            if values:values[:]=[AndroidHierarchyTarget(resource,'ambiguous')]
            else:values.append(_target(resource,element.attrib))
    for resource, scope in product_scopes:
        if resource not in matches:
            raise ValueError
        matches[resource] = [_product_target(root, package, scope, resource)]
    return AndroidHierarchy(rotation,tuple(values[0] if values else AndroidHierarchyTarget(resource,'missing')
                                           for resource,values in matches.items()), product_scopes)
