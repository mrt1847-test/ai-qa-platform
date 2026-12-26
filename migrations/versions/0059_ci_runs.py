"""Each CI run owns one ordinary regression execution and a time-bound device reservation."""


def apply(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS ci_runs (
            run_id TEXT PRIMARY KEY NOT NULL,
            project_id TEXT NOT NULL,
            scope_hash TEXT NOT NULL,
            request_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            github_run_id TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            build_id TEXT NOT NULL,
            apk_hash TEXT NOT NULL,
            suite_version_id TEXT NOT NULL,
            resource_id TEXT NOT NULL,
            worker_id TEXT NOT NULL,
            native_id TEXT NOT NULL,
            item_count INTEGER NOT NULL CHECK (item_count > 0),
            created_at TEXT NOT NULL,
            deadline TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active','finished','timed_out')),
            UNIQUE(scope_hash,request_key),
            FOREIGN KEY (project_id,run_id) REFERENCES executions(project_id,execution_id),
            FOREIGN KEY (project_id,build_id) REFERENCES app_builds(project_id,build_id)
        )
    """)
    connection.execute("CREATE INDEX ci_runs_active ON ci_runs(state,native_id)")
