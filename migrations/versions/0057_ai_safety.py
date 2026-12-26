"""Project pause switch and minimal, durable model dispatch history."""


def apply(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS ai_controls (
            project_id TEXT PRIMARY KEY NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 0),
            paused INTEGER NOT NULL CHECK (paused IN (0,1)),
            FOREIGN KEY (project_id) REFERENCES projects(project_id)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS ai_call_audit (
            event_id TEXT PRIMARY KEY NOT NULL,
            project_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            call_id TEXT,
            role TEXT,
            model TEXT,
            outcome TEXT NOT NULL,
            alert TEXT,
            input_tokens INTEGER,
            cached_tokens INTEGER,
            output_tokens INTEGER,
            estimated_usd TEXT,
            FOREIGN KEY (project_id) REFERENCES projects(project_id)
        )
    """)
    connection.execute("CREATE INDEX ai_call_audit_recent ON ai_call_audit(project_id, created_at)")
    connection.execute("CREATE INDEX ai_call_audit_actor ON ai_call_audit(project_id, actor_id, created_at)")
