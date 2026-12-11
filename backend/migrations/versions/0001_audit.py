from alembic import op

revision = "0001_audit"
down_revision = None
branch_labels = None
depends_on = None

TABLES = (
    """CREATE TABLE cases (
        id text PRIMARY KEY, workspace text NOT NULL, review_date date NOT NULL,
        declaration jsonb NOT NULL
    )""",
    """CREATE TABLE materials (
        case_id text REFERENCES cases(id), material_id text, page_index integer CHECK (page_index > 0),
        position integer NOT NULL, role text NOT NULL, sha256 text NOT NULL, object_key text NOT NULL,
        PRIMARY KEY (case_id, material_id, page_index)
    )""",
    """CREATE TABLE policy_artifacts (
        sha256 text PRIMARY KEY, version text NOT NULL, body jsonb NOT NULL
    )""",
    """CREATE TABLE audit_runs (
        id text PRIMARY KEY, case_id text NOT NULL REFERENCES cases(id), workspace text NOT NULL,
        version text NOT NULL, policy_sha256 text NOT NULL REFERENCES policy_artifacts(sha256),
        idem_key text NOT NULL, state text NOT NULL DEFAULT 'queued', attempt integer NOT NULL DEFAULT 0,
        lease_until timestamptz, next_seq bigint NOT NULL DEFAULT 0, result jsonb,
        evidence_ids jsonb, UNIQUE (workspace, idem_key)
    )""",
    """CREATE TABLE outbox (
        run_id text PRIMARY KEY REFERENCES audit_runs(id), published boolean NOT NULL DEFAULT false
    )""",
    """CREATE TABLE run_events (
        run_id text REFERENCES audit_runs(id), seq bigint, event text NOT NULL, data jsonb NOT NULL,
        PRIMARY KEY (run_id, seq)
    )""",
    """CREATE TABLE evidence (
        id text PRIMARY KEY, run_id text REFERENCES audit_runs(id), attempt integer NOT NULL,
        tool_call_id text NOT NULL, item_no integer NOT NULL, body jsonb NOT NULL, facts jsonb NOT NULL,
        UNIQUE (run_id, attempt, tool_call_id, item_no)
    )""",
)


def upgrade():
    for ddl in TABLES:
        op.execute(ddl)


def downgrade():
    for table in ("evidence", "run_events", "outbox", "audit_runs", "policy_artifacts", "materials", "cases"):
        op.execute(f"DROP TABLE {table}")
