"""Small, non-verdict annotations. Never retain free-form provider or device text."""
import json


FINDINGS = {
    "visible": "대상이 보임", "absent": "대상이 보이지 않음",
    "matches": "내용이 기대와 일치함", "differs": "내용이 기대와 다름",
    "obscured": "다른 화면에 가려짐", "loading": "로딩 중",
    "ambiguous": "화면만으로 확인하기 어려움",
}


def valid_box(bounds, size):
    return (type(size) is list and len(size) == 2
            and all(type(n) is int and 0 < n <= 65536 for n in size)
            and type(bounds) is list and len(bounds) == 4
            and all(type(n) is int for n in bounds)
            and 0 <= bounds[0] < bounds[2] <= size[0]
            and 0 <= bounds[1] < bounds[3] <= size[1])


def visual_basis(reply, expected, image_hash):
    """Keep only enumerated findings, literal parts of the trusted expectation and boxes."""
    findings = reply.get("evidence", [])
    if type(findings) is not list or len(findings) > 5:
        raise ValueError("invalid visual evidence")
    for fact in findings:
        if (type(fact) is not dict or set(fact) != {"subject", "finding", "bounds"}
                or type(fact["subject"]) is not str or not 0 < len(fact["subject"].strip()) <= 120
                or fact["subject"] not in expected or fact["finding"] not in FINDINGS
                or fact["bounds"] is not None and not valid_box(fact["bounds"], [1000, 1000])):
            raise ValueError("invalid visual finding")
    if not findings:
        return ""
    return json.dumps({"source": "visual", "image_hash": image_hash, "findings": findings},
                      ensure_ascii=False, separators=(",", ":"))


def xml_basis(raw, target, digest):
    """Bind a worker's rectangle to the approved resource and the exact stored PNG."""
    try:
        if not target or not raw or len(raw) > 512:
            return ""
        doc = json.loads(raw)
        if (type(doc) is dict and set(doc) == {"source", "image_hash", "bounds", "size"}
                and doc["source"] == "xml" and doc["image_hash"] == digest
                and valid_box(doc["bounds"], doc["size"])):
            return json.dumps({**doc, "resource_id": target}, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError):
        pass
    return ""
