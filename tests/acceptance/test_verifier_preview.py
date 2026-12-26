"""The wizard selects a verifier by id. Only the server can establish its role."""
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

from aiqa.domain.executions import _key_blockers


def test_preview_checks_current_project_verifier_and_key():
    project = uuid4()
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
            CREATE TABLE model_bindings(project_id, binding_id, latest_revision_id);
            CREATE TABLE binding_revisions(project_id, binding_id, revision_id, revision,
                role, key_ref_id, key_revision, compatibility_status);
            CREATE TABLE secret_refs(project_id, ref_id, revision, availability);
        """)
        db.execute("INSERT INTO model_bindings VALUES (?, 'model', 'active')", (str(project),))
        for rev, role, number in [('active', 'verification', 1), ('other', 'authoring', 2)]:
            db.execute("INSERT INTO binding_revisions VALUES (?, 'model', ?, ?, ?, 'key', 1, 'compatible')",
                       (str(project), rev, number, role))
        db.execute("INSERT INTO secret_refs VALUES (?, 'key', 1, 'available')", (str(project),))
        selected = {'method': 'ai_visual', 'binding_id': 'model', 'allow_unknown_supplement': False}

        def blocked(scope=project):
            return _key_blockers(SimpleNamespace(connection=db), scope, {'verifier_bindings': [selected]})

        assert not blocked()
        assert blocked(uuid4())
        selected['role'] = 'verification'
        db.execute("UPDATE model_bindings SET latest_revision_id='other'")
        assert blocked()
        db.execute("UPDATE model_bindings SET latest_revision_id='active'")
        assert not blocked()
        db.execute("UPDATE secret_refs SET revision=2")
        assert blocked()
        db.execute("UPDATE secret_refs SET revision=1, availability='unavailable'")
        assert blocked()
    finally:
        db.close()
