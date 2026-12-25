"""Immutable human opinions, independent from recording approvals and machine verdicts."""


def apply(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS check_reviews (
            project_id TEXT NOT NULL,
            receipt_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            request_key TEXT NOT NULL,
            case_run_id TEXT NOT NULL,
            case_version_id TEXT NOT NULL,
            attempt_id TEXT NOT NULL,
            action_id TEXT NOT NULL,
            check_id TEXT NOT NULL,
            artifact_id TEXT NOT NULL,
            image_hash TEXT NOT NULL,
            expected_hash TEXT NOT NULL,
            pin TEXT NOT NULL,
            label TEXT NOT NULL CHECK (label IN ('PASS','FAIL','INCONCLUSIVE')),
            origin TEXT NOT NULL CHECK (origin IN ('blind','followup')),
            created_at TEXT NOT NULL,
            PRIMARY KEY (project_id, receipt_id),
            UNIQUE (project_id, actor_id, request_key),
            UNIQUE (project_id, actor_id, attempt_id, check_id),
            FOREIGN KEY (project_id, case_run_id) REFERENCES case_runs(project_id, case_run_id),
            FOREIGN KEY (project_id, attempt_id, check_id) REFERENCES check_results(project_id, attempt_id, check_id)
        )
    """)
    for event in ('UPDATE', 'DELETE'):
        connection.execute(f"""
            CREATE TRIGGER IF NOT EXISTS check_reviews_no_{event.lower()}
            BEFORE {event} ON check_reviews BEGIN
                SELECT RAISE(ABORT, 'check review is immutable');
            END
        """)
