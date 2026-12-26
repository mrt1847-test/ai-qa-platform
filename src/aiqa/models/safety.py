"""Short rolling window and durable dispatch audit, shared by all server model roles."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from aiqa.models.measurements import provider_measurements

USER_BURST_ALERT = 10
PROJECT_BURST_ALERT = 24
WINDOW = timedelta(seconds=60)


def _now():
    return datetime.now(timezone.utc)


def globally_paused():
    return os.environ.get("AIQA_AI_DISABLED", "").strip().lower() not in {"", "0", "off", "false"}


def control(connection, project):
    row = connection.execute("SELECT revision,paused FROM ai_controls WHERE project_id=?",
                             (str(project),)).fetchone()
    return (row[0], bool(row[1])) if row else (0, False)


def set_paused(connection, project, actor, revision, paused):
    """Caller owns an authorized writer transaction. A stale tab cannot undo a stop."""
    current, previous = control(connection, project)
    if revision != current:
        return False
    if previous != paused:
        connection.execute("""INSERT INTO ai_controls(project_id,revision,paused) VALUES(?,?,?)
            ON CONFLICT(project_id) DO UPDATE SET revision=excluded.revision,paused=excluded.paused""",
            (str(project), current + 1, int(paused)))
        connection.execute("""INSERT INTO ai_call_audit(event_id,project_id,actor_id,created_at,outcome)
            VALUES(?,?,?,?,?)""", (str(uuid4()), str(project), str(actor), _now().isoformat(),
                                    "pause" if paused else "resume"))
    return True


def _estimate(model, usage):
    """Exact model tariff in USD per million tokens. Missing data is never free."""
    try:
        rates = json.loads(os.environ.get("AIQA_MODEL_RATES_USD", "{}"))[model]
        incoming, cached, outgoing = (Decimal(str(rates[k])) for k in ("input", "cached", "output"))
        if not all(v.is_finite() and 0 <= v <= 1_000_000 for v in (incoming, cached, outgoing)):
            return None
        i, c, o = (usage[k] for k in ("input_tokens", "cached_input_tokens", "output_tokens"))
        if i is None or o is None or (c is None and incoming != cached):
            return None
        return format(((i - (c or 0)) * incoming + (c or 0) * cached + o * outgoing) / 1_000_000, "f")
    except (KeyError, InvalidOperation, TypeError, ValueError, RecursionError):
        return None


def _can_send(connection, project, actor, hosted):
    row = connection.execute("""SELECT role,revoked_at FROM project_memberships
        WHERE project_id=? AND actor_id=?""", (project, actor)).fetchone()
    if row:
        return row[1] is None and row[0] in ("admin", "operator")
    if hosted:
        return False
    return connection.execute("""SELECT 1 FROM local_owner_identity WHERE actor_id=?
        UNION ALL SELECT 1 FROM projects WHERE project_id=? AND actor_id=? AND actor_is_local_owner=1""",
        (actor, project, actor)).fetchone() is not None


class DispatchAudit:
    def __init__(self, store, project, actor, request, model):
        self.store = store
        self.project, self.actor = str(project), str(actor)
        self.event = str(uuid4())
        self.call, self.role, self.model = str(request.call_id), request.role, model
        self.started = False

    def start(self):
        from aiqa.models.broker import ModelRequestDenied

        # BEGIN IMMEDIATE / the Postgres writer advisory lock serializes the
        # count and reservation with other admissions and control changes.
        with self.store.transaction() as db:
            now = _now()
            hosted = self.store.config.hosted
            outcome, alert = "sending", None
            if globally_paused() or control(db, self.project)[1]:
                outcome = "paused"
            elif not _can_send(db, self.project, self.actor, hosted):
                outcome = alert = "permission"
            else:
                total, personal = db.execute("""SELECT COUNT(*),COUNT(CASE WHEN actor_id=? THEN 1 END)
                    FROM ai_call_audit WHERE project_id=? AND created_at>?
                    AND outcome IN ('sending','success','failed')""",
                    (self.actor, self.project, (now - WINDOW).isoformat())).fetchone()
                if personal + 1 == USER_BURST_ALERT or total + 1 == PROJECT_BURST_ALERT:
                    alert = "burst"
            db.execute("""INSERT INTO ai_call_audit
                (event_id,project_id,actor_id,created_at,call_id,role,model,outcome,alert)
                VALUES(?,?,?,?,?,?,?,?,?)""", (self.event, self.project, self.actor, now.isoformat(),
                                                self.call, self.role, self.model, outcome, alert))
        if outcome != "sending":
            status = {"paused": 503, "permission": 403}[outcome]
            raise ModelRequestDenied("ai_" + outcome, status=status)
        self.started = True

    def finish(self, result=None):
        if not self.started:
            return
        usage = provider_measurements(result)
        amount = _estimate(result.actual_model, usage) if result is not None else None
        with self.store.transaction() as db:
            alert = None
            if result is None:
                failures = db.execute("""SELECT COUNT(*) FROM ai_call_audit
                    WHERE project_id=? AND actor_id=? AND created_at>? AND outcome='failed'""",
                    (self.project, self.actor, (_now() - WINDOW).isoformat())).fetchone()[0]
                if failures >= 2:
                    alert = "failures"
            db.execute("""UPDATE ai_call_audit SET outcome=?,alert=COALESCE(alert,?),
                input_tokens=?,cached_tokens=?,output_tokens=?,estimated_usd=?
                WHERE project_id=? AND event_id=? AND outcome='sending'""",
                ("success" if result is not None else "failed", alert, usage["input_tokens"],
                 usage["cached_input_tokens"], usage["output_tokens"], amount, self.project, self.event))


def dashboard(db, project):
    revision, paused = control(db, project)
    rows = db.execute("""SELECT actor_id,created_at,role,model,outcome,input_tokens,output_tokens,
        estimated_usd,call_id FROM ai_call_audit WHERE project_id=? ORDER BY created_at DESC LIMIT 50""",
        (str(project),)).fetchall()
    alerts = db.execute("""SELECT actor_id,created_at,alert FROM ai_call_audit
        WHERE project_id=? AND created_at>? AND alert IS NOT NULL ORDER BY created_at DESC LIMIT 5""",
        (str(project), (_now() - timedelta(minutes=15)).isoformat())).fetchall()
    return dict(revision=revision, paused=paused, disabled=globally_paused(), rows=rows, alerts=alerts)
