"""Authorized display context shared by product pages."""

from uuid import UUID

from aiqa.api.auth import AuthRequired, OriginRejected, ProjectHidden, authorize_page, bound_auth_store


def project_navigation(request, context, *, store=None):
    raw = context.get("project_id") or request.path_params.get("project_id")
    if not raw:
        return None
    project = UUID(str(raw))
    row = getattr(request.state, "hosted_navigation", None)
    owned = row is None and store is None
    if owned:
        store = request.app.state.open_store()
    try:
        if row is not None:
            actor = authorize_page(request, project)
        else:
            with bound_auth_store(store):
                actor = authorize_page(request, project)
            row = store._connection.execute(
                """SELECT p.name, (SELECT count(*) FROM automation_cases c
                                  WHERE c.project_id=p.project_id AND c.archived_at IS NULL),
                          (SELECT role FROM project_memberships WHERE project_id=p.project_id AND actor_id=? AND revoked_at IS NULL)
                   FROM projects p WHERE p.project_id=?""", (str(actor.actor_id),str(project))
            ).fetchone()
        if row is None:
            return None
        path = request.url.path
        base = f"/ui/projects/{project}"
        section = _section_for_path(path)
        return {
            "id": str(project),
            "name": str(row[0]),
            "section": section,
            "base": base,
            "case_total": int(row[1]),
            "search": request.query_params.get("q", ""),
            "links": [
                {"key": "overview", "label": "프로젝트 개요", "href": f"{base}/overview"},
                {"key": "cases", "label": "TC 목록", "href": f"{base}/cases"},
                {"key": "ai-tests", "label": "AI 생성 테스트", "href": f"{base}/ai-tests"},
                {"key": "suites", "label": "스위트", "href": f"{base}/suites"},
                {"key": "runs", "label": "테스트 실행", "href": f"{base}/executions"},
                {"key": "reports", "label": "리포트", "href": f"{base}/reports"},
                *([{"key": "check-reviews", "label": "독립 검수", "href": f"{base}/check-reviews"}]
                  if actor.is_local_owner or row[2] in ('operator','admin') else []),
                {"key": "environment", "label": "실행 환경", "href": f"{base}/environments"},
                {"key": "settings", "label": "프로젝트 설정", "href": f"{base}/settings"},
            ],
        }
    except (AuthRequired, OriginRejected, ProjectHidden):
        return None
    finally:
        if owned:
            store.close()


def _section_for_path(path: str) -> str:
    if "/ai-tests" in path:
        return "ai-tests"
    if "/check-reviews" in path:
        return "check-reviews"
    if any(part in path for part in ("/environments", "/datasets", "/app-builds", "/environment")):
        return "environment"
    if "/settings" in path and "/cases/" not in path:
        return "settings"
    if "/suites" in path:
        return "suites"
    if path.endswith("/report") or "/report/" in path or "/reports" in path or "/analytics" in path:
        return "reports"
    if "/executions" in path or "/case-runs/" in path:
        return "runs"
    if any(part in path for part in ("/cases", "/recordings")):
        return "cases"
    return "overview"
