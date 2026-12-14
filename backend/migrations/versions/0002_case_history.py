from alembic import op

revision = '0002_case_history'
down_revision = '0001_audit'


def upgrade():
    for table in ('cases', 'audit_runs'):
        op.execute(f'ALTER TABLE {table} ADD COLUMN created_at timestamptz')
        op.execute(f'ALTER TABLE {table} ALTER COLUMN created_at SET DEFAULT now()')
    op.execute('ALTER TABLE cases ADD COLUMN source text')
    op.execute('CREATE INDEX cases_recent ON cases (workspace, created_at DESC NULLS LAST, id DESC)')
    op.execute('CREATE INDEX runs_by_case ON audit_runs (case_id, workspace)')


def downgrade():
    op.execute('DROP INDEX runs_by_case')
    op.execute('DROP INDEX cases_recent')
    op.execute('ALTER TABLE cases DROP COLUMN source')
    for table in ('cases', 'audit_runs'):
        op.execute(f'ALTER TABLE {table} DROP COLUMN created_at')
