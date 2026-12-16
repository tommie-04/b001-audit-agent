"""Account ownership, human decisions, support and notifications."""
from alembic import op

revision = "0003_portal"
down_revision = "0002_case_history"


def upgrade():
    for stmt in [
        """CREATE TABLE users (
         id text PRIMARY KEY, username text UNIQUE NOT NULL, name text NOT NULL,
         role text NOT NULL CHECK(role IN ('merchant','reviewer')), password_hash text NOT NULL,
         active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now())""",
        """CREATE TABLE merchants (
         id text PRIMARY KEY, user_id text NOT NULL UNIQUE REFERENCES users(id),
         shop_name text NOT NULL, market text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""",
        """ALTER TABLE cases ADD COLUMN merchant_id text REFERENCES merchants(id),
           ADD COLUMN parent_run_id text REFERENCES audit_runs(id)""",
        "CREATE INDEX merchant_history ON cases(merchant_id,created_at DESC)",
        """CREATE TABLE manual_reviews (
         id text PRIMARY KEY, run_id text NOT NULL UNIQUE REFERENCES audit_runs(id),
         origin text NOT NULL CHECK(origin IN ('ambiguous','appeal')), appeal text,
         reviewer_id text REFERENCES users(id), decision text CHECK(decision IN ('pass','reject','supplement')),
         reason text, created_at timestamptz NOT NULL DEFAULT now(), decided_at timestamptz,
         CHECK ((decision IS NULL AND reviewer_id IS NULL AND decided_at IS NULL AND reason IS NULL)
          OR (decision IS NOT NULL AND reviewer_id IS NOT NULL AND decided_at IS NOT NULL AND reason IS NOT NULL)))""",
        "CREATE INDEX pending_reviews ON manual_reviews(created_at) WHERE decision IS NULL",
        """INSERT INTO manual_reviews(id,run_id,origin,created_at)
        SELECT id,id,'ambiguous',coalesce(created_at,now()) FROM audit_runs
        WHERE state='completed' AND result->>'label'='ambiguous'""",
        """CREATE TABLE support_tickets (
         id text PRIMARY KEY, merchant_id text NOT NULL REFERENCES merchants(id),
         case_id text REFERENCES cases(id), category text NOT NULL, subject text NOT NULL,
         status text NOT NULL CHECK(status IN ('open','answered','closed')) DEFAULT 'open',
         created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX ticket_by_owner ON support_tickets(merchant_id,updated_at DESC)",
        """CREATE TABLE conversations (
         id text PRIMARY KEY, merchant_id text NOT NULL REFERENCES merchants(id),
         ticket_id text UNIQUE REFERENCES support_tickets(id), title text NOT NULL,
         scope text NOT NULL, run_id text REFERENCES audit_runs(id),
         created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX conversation_owner ON conversations(merchant_id,updated_at DESC)",
        """CREATE TABLE messages (
         id bigserial PRIMARY KEY, conversation_id text NOT NULL REFERENCES conversations(id),
         user_id text REFERENCES users(id), sender text NOT NULL CHECK(sender IN ('merchant','reviewer','assistant')),
         body text NOT NULL, detail jsonb, created_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX message_thread ON messages(conversation_id,id)",
        """CREATE TABLE notifications (
         id bigserial PRIMARY KEY, user_id text NOT NULL REFERENCES users(id),
         kind text NOT NULL, target_id text NOT NULL, content text NOT NULL, read_at timestamptz,
         created_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX notify_stream ON notifications(user_id,id)",
        """CREATE TABLE operation_logs (
         id bigserial PRIMARY KEY, operator_id text REFERENCES users(id), action text NOT NULL,
         target_id text NOT NULL, detail jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now())""",
        "CREATE INDEX operation_target ON operation_logs(target_id,id)",
    ]:
        op.execute(stmt)


def downgrade():
    raise RuntimeError("Portal contains business records. Restore a verified backup for rollback.")
