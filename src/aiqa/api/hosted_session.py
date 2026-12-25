"""Project-scoped hosted browser sessions. No external credentials are persisted."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from aiqa.domain.projects import MembershipDenied, require_project_capability
from aiqa.store.models import Actor, BrowserSession, Transaction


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
    sql = """SELECT i.actor_id, m.project_id FROM oidc_identities i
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
    if not row or ttl < 1:
        raise MembershipDenied('No active membership')
    actor = Actor(UUID(str(row[0])), UUID(str(row[1])), False)
    require_project_capability(Transaction(connection), actor, actor.project_scope, 'project_view')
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
        with store.transaction() as connection:
            row = connection.execute(
                """SELECT s.actor_id, s.project_scope, s.expires_at FROM browser_sessions s
                   JOIN oidc_identities i ON i.actor_id = s.actor_id
                   WHERE s.session_id = ? AND s.origin = ? AND i.issuer = ? AND s.is_local_owner = 0""",
                (sid, request.app.state.settings.public_origin, issuer),
            ).fetchone()
            if not row or datetime.fromisoformat(str(row[2])) <= datetime.now(timezone.utc):
                return None
            actor = Actor(UUID(str(row[0])), UUID(str(row[1])), False)
            require_project_capability(Transaction(connection), actor, actor.project_scope, 'project_view')
            return actor.project_scope
    except MembershipDenied:
        return None
    finally:
        store.close()
