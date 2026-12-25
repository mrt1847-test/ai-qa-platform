"""Project-scoped hosted browser sessions. No external credentials are persisted."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from aiqa.domain.projects import CAPABILITY_ROLES, MembershipDenied
from aiqa.store.models import Actor, BrowserSession


def issue_session(connection, actor, origin, instant, *, ttl=8 * 3600) -> BrowserSession:
    session_id = uuid4()
    csrf = secrets.token_urlsafe(32)
    expires = (instant + timedelta(seconds=ttl)).isoformat()
    connection.execute(
        """INSERT INTO browser_sessions
           (session_id, origin, csrf_hash, actor_id, project_scope, is_local_owner, expires_at)
           VALUES (?, ?, ?, ?, ?, 0, ?)""",
        (str(session_id), origin, hashlib.sha256(csrf.encode()).hexdigest(),
         str(actor.actor_id), str(actor.project_scope), expires),
    )
    return BrowserSession(session_id=session_id, origin=origin, csrf_token=csrf, actor=actor, expires_at=expires)


def start_supabase_session(connection, issuer, subject, origin, project_id, expires):
    # Identity and role must already exist. Never link by email or create an admin on sign-in.
    sql = """SELECT i.actor_id, m.project_id, m.role FROM oidc_identities i
             JOIN project_memberships m ON m.actor_id = i.actor_id
             JOIN projects p ON p.project_id = m.project_id
             WHERE i.issuer = ? AND i.subject = ? AND m.revoked_at IS NULL"""
    args = [issuer, subject]
    if project_id is not None:
        sql += ' AND m.project_id = ?'
        args.append(str(project_id))
    row = connection.execute(sql + ' ORDER BY (p.archived_at IS NOT NULL), m.created_at, m.project_id LIMIT 1',
                             tuple(args)).fetchone()
    now = datetime.now(timezone.utc)
    ttl = int((expires - now).total_seconds())
    if not row or row[2] not in CAPABILITY_ROLES['project_view'] or ttl < 1:
        raise MembershipDenied('No active membership')
    actor = Actor(UUID(str(row[0])), UUID(str(row[1])), False)
    return issue_session(connection, actor, origin, now, ttl=ttl)


def session_project(request, issuer):
    """Check current membership and issuer even for direct navigation and read-only APIs."""
    try:
        sid = request.cookies.get('aiqa_session', '')
        if str(UUID(sid)) != sid:
            return None
    except ValueError:
        return None
    store = request.app.state.open_store()
    try:
        # Reuse the authorized project and role for this request's sidebar only.
        navigation = request.method == 'GET' and request.url.path.startswith('/ui/projects/')
        row = store._connection.execute(
            """SELECT s.actor_id, s.project_scope, s.expires_at, m.role, p.name,
                      CASE WHEN ? = 1 THEN (SELECT count(*) FROM automation_cases c
                          WHERE c.project_id=p.project_id AND c.archived_at IS NULL) END
               FROM browser_sessions s
               JOIN projects p ON p.project_id=s.project_scope
               JOIN oidc_identities i ON i.actor_id = s.actor_id
               JOIN project_memberships m ON m.actor_id=s.actor_id AND m.project_id=s.project_scope
               WHERE s.session_id=? AND s.origin=? AND i.issuer=? AND s.is_local_owner=0
                 AND m.revoked_at IS NULL""",
            (int(navigation), sid, request.app.state.settings.public_origin, issuer),
        ).fetchone()
        if (not row or row[3] not in CAPABILITY_ROLES['project_view']
                or datetime.fromisoformat(str(row[2])) <= datetime.now(timezone.utc)):
            return None
        actor = Actor(UUID(str(row[0])), UUID(str(row[1])), False)
        if request.method == 'GET':
            request.state.hosted_page_actor = actor
            if navigation:
                request.state.hosted_navigation = (row[4], row[5], row[3])
        return actor.project_scope
    finally:
        store.close()
