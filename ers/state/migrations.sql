-- ERS state store (MD §8.5). Entities are JSON blobs plus key columns.
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS entities (
    kind        TEXT NOT NULL,   -- projects, items, activities, documents, promise_events, vendor_posteriors,
                                 -- beliefs, runs, recommendations, review_tasks, actions, commitments
    project_id  TEXT NOT NULL,
    entity_id   TEXT NOT NULL,
    body        TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (kind, project_id, entity_id)
);
CREATE INDEX IF NOT EXISTS ix_entities_kind_project ON entities(kind, project_id);

CREATE TABLE IF NOT EXISTS processed_events (
    key          TEXT PRIMARY KEY,
    project_id   TEXT,
    processed_at TEXT NOT NULL,
    note         TEXT
);

CREATE TABLE IF NOT EXISTS approvals (
    idempotency_key TEXT PRIMARY KEY,
    approval_id     TEXT NOT NULL,
    project_id      TEXT NOT NULL,
    action_id       TEXT NOT NULL,
    body            TEXT NOT NULL,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_approvals_approval ON approvals(approval_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    ts               TEXT NOT NULL,
    caller           TEXT,
    specialist       TEXT,
    tool             TEXT NOT NULL,
    request_id       TEXT,
    input_sha256     TEXT,
    output_summary   TEXT,
    needs_human      INTEGER,
    confidence       REAL,
    provenance_count INTEGER,
    timing_ms        INTEGER,
    llm_model        TEXT,
    tokens_in        INTEGER,
    tokens_out       INTEGER,
    est_cost_usd     REAL,
    error            TEXT
);
