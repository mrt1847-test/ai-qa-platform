"""Independent, non-blocking feature checks for an immutable CI run."""


def apply(connection):
    connection.execute("""CREATE TABLE pr_features (
        feature_id TEXT PRIMARY KEY NOT NULL,
        run_id TEXT NOT NULL UNIQUE REFERENCES ci_runs(run_id),
        project_id TEXT NOT NULL,
        request_key TEXT NOT NULL,
        request_hash TEXT NOT NULL,
        document_json TEXT NOT NULL,
        actor_id TEXT NOT NULL,
        environment_id TEXT NOT NULL,
        stage TEXT NOT NULL,
        created_at TEXT NOT NULL,
        deadline TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('planning','running','finished','error','timed_out')),
        reason TEXT NOT NULL DEFAULT '',
        UNIQUE(project_id,request_key)
    )""")
    connection.execute("""CREATE TABLE pr_candidates (
        candidate_id TEXT PRIMARY KEY NOT NULL,
        feature_id TEXT NOT NULL REFERENCES pr_features(feature_id),
        position INTEGER NOT NULL,
        plan_json TEXT NOT NULL,
        case_id TEXT NOT NULL UNIQUE,
        input_version_id TEXT NOT NULL,
        recording_id TEXT UNIQUE,
        recording_job TEXT UNIQUE,
        version_id TEXT,
        trial_id TEXT UNIQUE,
        trial_job TEXT UNIQUE,
        state TEXT NOT NULL CHECK (state IN ('queued','recording','trial','finished','error','timed_out')),
        reason TEXT NOT NULL DEFAULT '',
        UNIQUE(feature_id,position)
    )""")
