"""Keep existing build IDs and objects valid across metadata upgrades."""


def apply(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS app_build_identities (
            project_id TEXT NOT NULL,
            build_id TEXT NOT NULL,
            version_code TEXT,
            signer_sha256 TEXT,
            registered_by TEXT,
            PRIMARY KEY (project_id, build_id),
            FOREIGN KEY (project_id, build_id) REFERENCES app_builds(project_id, build_id)
        )
    """)
