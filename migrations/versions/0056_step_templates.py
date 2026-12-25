"""Project-local immutable procedure definitions and exact draft insertion receipts."""


def apply(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS step_template_versions (
            project_id TEXT NOT NULL,
            template_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision > 0),
            name TEXT NOT NULL,
            body TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            case_id TEXT NOT NULL,
            version_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            request_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            PRIMARY KEY (project_id, template_id, revision),
            UNIQUE (project_id, actor_id, request_key),
            FOREIGN KEY (project_id, case_id, version_id) REFERENCES case_versions(project_id,case_id,version_id)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS step_template_uses (
            project_id TEXT NOT NULL,
            template_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            case_id TEXT NOT NULL,
            version_id TEXT NOT NULL,
            step_ids TEXT NOT NULL,
            variables TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            request_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            PRIMARY KEY (project_id, version_id),
            UNIQUE (project_id, actor_id, request_key),
            FOREIGN KEY (project_id, template_id, revision) REFERENCES step_template_versions(project_id,template_id,revision),
            FOREIGN KEY (project_id, case_id, version_id) REFERENCES case_versions(project_id,case_id,version_id)
        )
    """)
    for table in ('step_template_versions','step_template_uses'):
        for event in ('UPDATE', 'DELETE'):
            connection.execute(f"""
                CREATE TRIGGER IF NOT EXISTS {table}_no_{event.lower()}
                BEFORE {event} ON {table} BEGIN
                    SELECT RAISE(ABORT, 'step template history is immutable');
                END
            """)
