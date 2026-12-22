"""salary ledger and execution

Revision ID: 20261209_0003
Revises: 20261209_0002
Create Date: 2026-12-09 16:50:04.062496
"""
from alembic import op
import sqlalchemy as sa


revision = '20261209_0003'
down_revision = '20261209_0002'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('ledger_accounts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('wallet_id', sa.Uuid(), nullable=True),
        sa.CheckConstraint("(kind = 'wallet' AND wallet_id IS NOT NULL) OR (kind IN ('salary', 'clearing') AND wallet_id IS NULL)", name='ledger_account_kind'),
        sa.ForeignKeyConstraint(['owner_id', 'wallet_id'], ['paysplit.wallets.owner_id', 'paysplit.wallets.id']),
        sa.ForeignKeyConstraint(['owner_id'], ['paysplit.profiles.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'id', name='ledger_account_owner_id_key'),
        sa.UniqueConstraint('wallet_id', name='ledger_one_account_per_wallet'),
        schema='paysplit'
    )
    op.create_index('ledger_one_account_per_owner_kind', 'ledger_accounts', ['owner_id', 'kind'], unique=True, schema='paysplit', postgresql_where=sa.text('wallet_id IS NULL'))
    op.create_table('ledger_movements',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=False),
        sa.Column('debit_account_id', sa.Uuid(), nullable=False),
        sa.Column('credit_account_id', sa.Uuid(), nullable=False),
        sa.Column('amount_kobo', sa.BigInteger(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('reversal_of_id', sa.Uuid(), nullable=True),
        sa.Column('posted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("(kind IN ('salary_credit', 'wallet_allocation') AND reversal_of_id IS NULL) OR (kind = 'reversal' AND reversal_of_id IS NOT NULL AND reversal_of_id <> id)", name='ledger_movement_kind'),
        sa.CheckConstraint('amount_kobo > 0', name='ledger_movement_positive'),
        sa.CheckConstraint('debit_account_id <> credit_account_id', name='ledger_distinct_accounts'),
        sa.ForeignKeyConstraint(['owner_id', 'credit_account_id'], ['paysplit.ledger_accounts.owner_id', 'paysplit.ledger_accounts.id']),
        sa.ForeignKeyConstraint(['owner_id', 'debit_account_id'], ['paysplit.ledger_accounts.owner_id', 'paysplit.ledger_accounts.id']),
        sa.ForeignKeyConstraint(['owner_id', 'reversal_of_id', 'credit_account_id', 'debit_account_id', 'amount_kobo'], ['paysplit.ledger_movements.owner_id', 'paysplit.ledger_movements.id', 'paysplit.ledger_movements.debit_account_id', 'paysplit.ledger_movements.credit_account_id', 'paysplit.ledger_movements.amount_kobo'], name='ledger_reversal_mirrors_original'),
        sa.ForeignKeyConstraint(['owner_id'], ['paysplit.profiles.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'id', 'debit_account_id', 'credit_account_id', 'amount_kobo', name='ledger_reversal_target_key'),
        sa.UniqueConstraint('owner_id', 'id', name='ledger_movement_owner_id_key'),
        sa.UniqueConstraint('reversal_of_id', name='ledger_single_reversal'),
        schema='paysplit'
    )
    op.create_index('ledger_movements_credit_account', 'ledger_movements', ['credit_account_id'], unique=False, schema='paysplit')
    op.create_index('ledger_movements_debit_account', 'ledger_movements', ['debit_account_id'], unique=False, schema='paysplit')
    op.create_table('salary_credits',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=False),
        sa.Column('reference', sa.String(length=120), nullable=False),
        sa.Column('pay_cycle', sa.Date(), nullable=False),
        sa.Column('movement_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint('extract(day FROM pay_cycle) = 1', name='salary_credit_month_start'),
        sa.ForeignKeyConstraint(['owner_id', 'movement_id'], ['paysplit.ledger_movements.owner_id', 'paysplit.ledger_movements.id']),
        sa.ForeignKeyConstraint(['owner_id'], ['paysplit.profiles.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('movement_id', name='salary_credit_movement_key'),
        sa.UniqueConstraint('owner_id', 'id', name='salary_credit_owner_id_key'),
        sa.UniqueConstraint('owner_id', 'pay_cycle', name='salary_credit_owner_cycle_key'),
        sa.UniqueConstraint('reference', name='salary_credit_reference_key'),
        schema='paysplit'
    )
    op.create_table('split_runs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=False),
        sa.Column('salary_credit_id', sa.Uuid(), nullable=False),
        sa.Column('trigger', sa.String(length=12), nullable=False),
        sa.Column('salary_kobo', sa.BigInteger(), nullable=False),
        sa.Column('wallet_allocated_kobo', sa.BigInteger(), nullable=False),
        sa.Column('simulated_beneficiary_kobo', sa.BigInteger(), nullable=False),
        sa.Column('remaining_kobo', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("trigger IN ('automatic', 'manual')", name='split_run_trigger'),
        sa.CheckConstraint('salary_kobo > 0 AND wallet_allocated_kobo >= 0 AND simulated_beneficiary_kobo >= 0 AND remaining_kobo >= 0 AND salary_kobo = wallet_allocated_kobo + simulated_beneficiary_kobo + remaining_kobo', name='split_run_amounts'),
        sa.ForeignKeyConstraint(['owner_id', 'salary_credit_id'], ['paysplit.salary_credits.owner_id', 'paysplit.salary_credits.id']),
        sa.ForeignKeyConstraint(['owner_id'], ['paysplit.profiles.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'id', name='split_run_owner_id_key'),
        sa.UniqueConstraint('salary_credit_id', name='split_run_one_per_salary_credit'),
        schema='paysplit'
    )
    op.create_table('split_outcomes',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=False),
        sa.Column('run_id', sa.Uuid(), nullable=False),
        sa.Column('rule_id', sa.Uuid(), nullable=False),
        sa.Column('rule_name', sa.String(length=45), nullable=False),
        sa.Column('destination_type', sa.String(length=12), nullable=False),
        sa.Column('destination_id', sa.Uuid(), nullable=False),
        sa.Column('priority', sa.SmallInteger(), nullable=False),
        sa.Column('position', sa.BigInteger(), nullable=False),
        sa.Column('requested_kobo', sa.BigInteger(), nullable=False),
        sa.Column('allocated_kobo', sa.BigInteger(), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('skip_reason', sa.String(length=24), nullable=True),
        sa.Column('movement_id', sa.Uuid(), nullable=True),
        sa.CheckConstraint("destination_type IN ('wallet', 'beneficiary')", name='split_outcome_destination_type'),
        sa.CheckConstraint("requested_kobo >= 0 AND allocated_kobo >= 0 AND ((status = 'skipped' AND allocated_kobo = 0 AND skip_reason IS NOT NULL AND movement_id IS NULL) OR (status = 'wallet_posted' AND destination_type = 'wallet' AND allocated_kobo = requested_kobo AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NOT NULL) OR (status = 'beneficiary_simulated' AND destination_type = 'beneficiary' AND allocated_kobo = requested_kobo AND allocated_kobo > 0 AND skip_reason IS NULL AND movement_id IS NULL))", name='split_outcome_amounts'),
        sa.ForeignKeyConstraint(['owner_id', 'movement_id'], ['paysplit.ledger_movements.owner_id', 'paysplit.ledger_movements.id']),
        sa.ForeignKeyConstraint(['owner_id', 'run_id'], ['paysplit.split_runs.owner_id', 'paysplit.split_runs.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('movement_id', name='split_outcome_one_per_movement'),
        sa.UniqueConstraint('run_id', 'position', name='split_outcome_order'),
        sa.UniqueConstraint('run_id', 'rule_id', name='split_outcome_one_per_rule'),
        schema='paysplit'
    )
    op.add_column('profiles', sa.Column('financially_eligible', sa.Boolean(), server_default=sa.text('false'), nullable=False), schema='paysplit')
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM paysplit.wallets WHERE balance_kobo <> 0) THEN
                RAISE EXCEPTION 'Existing nonzero wallet balances must be reconciled before enabling the ledger';
            END IF;
        END $$
    """)
    op.drop_column('wallets', 'balance_kobo', schema='paysplit')
    op.drop_constraint('split_rule_draft_only', 'split_rules', schema='paysplit', type_='check')
    op.create_check_constraint('split_rule_status', 'split_rules', "status IN ('draft', 'active')", schema='paysplit')
    op.execute("""
        CREATE VIEW paysplit.ledger_entries AS
        SELECT id AS movement_id, owner_id, debit_account_id AS account_id, 'debit'::text AS side, amount_kobo, posted_at
        FROM paysplit.ledger_movements
        UNION ALL
        SELECT id, owner_id, credit_account_id, 'credit'::text, amount_kobo, posted_at
        FROM paysplit.ledger_movements
    """)
    op.execute("""
        CREATE FUNCTION paysplit.prevent_ledger_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
            RAISE EXCEPTION 'Posted ledger records are immutable';
        END $$
    """)
    for name in ('ledger_movements', 'ledger_accounts', 'salary_credits', 'split_runs', 'split_outcomes'):
        op.execute(f"""
            CREATE TRIGGER prevent_ledger_mutation BEFORE UPDATE OR DELETE ON paysplit.{name}
            FOR EACH ROW EXECUTE FUNCTION paysplit.prevent_ledger_mutation()
        """)
    op.execute("""
        CREATE FUNCTION paysplit.validate_movement_accounts() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE debit_kind text; credit_kind text;
        BEGIN
            SELECT kind INTO debit_kind FROM paysplit.ledger_accounts WHERE id = NEW.debit_account_id;
            SELECT kind INTO credit_kind FROM paysplit.ledger_accounts WHERE id = NEW.credit_account_id;
            IF (NEW.kind = 'salary_credit' AND (debit_kind IS DISTINCT FROM 'clearing' OR credit_kind IS DISTINCT FROM 'salary'))
                OR (NEW.kind = 'wallet_allocation' AND (debit_kind IS DISTINCT FROM 'salary' OR credit_kind IS DISTINCT FROM 'wallet')) THEN
                RAISE EXCEPTION 'Invalid ledger accounts for movement kind' USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.kind = 'reversal' AND NOT EXISTS (
                SELECT 1 FROM paysplit.ledger_movements WHERE id = NEW.reversal_of_id AND kind <> 'reversal'
            ) THEN
                RAISE EXCEPTION 'A reversal must reference an original movement' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER validate_movement_accounts BEFORE INSERT ON paysplit.ledger_movements
        FOR EACH ROW EXECUTE FUNCTION paysplit.validate_movement_accounts()
    """)

def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM paysplit.ledger_movements) THEN
                RAISE EXCEPTION 'Cannot remove a ledger that contains posted movements';
            END IF;
        END $$
    """)
    op.execute('DROP VIEW paysplit.ledger_entries')
    op.drop_constraint('split_rule_status', 'split_rules', schema='paysplit', type_='check')
    op.execute("UPDATE paysplit.split_rules SET status = 'draft' WHERE status = 'active'")
    op.create_check_constraint('split_rule_draft_only', 'split_rules', "status = 'draft'", schema='paysplit')
    op.add_column('wallets', sa.Column('balance_kobo', sa.BIGINT(), server_default=sa.text('0'), autoincrement=False, nullable=False), schema='paysplit')
    op.drop_column('profiles', 'financially_eligible', schema='paysplit')
    op.drop_table('split_outcomes', schema='paysplit')
    op.drop_table('split_runs', schema='paysplit')
    op.drop_table('salary_credits', schema='paysplit')
    op.drop_index('ledger_movements_debit_account', table_name='ledger_movements', schema='paysplit')
    op.drop_index('ledger_movements_credit_account', table_name='ledger_movements', schema='paysplit')
    op.drop_table('ledger_movements', schema='paysplit')
    op.drop_index('ledger_one_account_per_owner_kind', table_name='ledger_accounts', schema='paysplit', postgresql_where=sa.text('wallet_id IS NULL'))
    op.drop_table('ledger_accounts', schema='paysplit')
    op.create_check_constraint('wallet_nonnegative_balance', 'wallets', 'balance_kobo >= 0', schema='paysplit')
    op.execute('DROP FUNCTION paysplit.validate_movement_accounts()')
    op.execute('DROP FUNCTION paysplit.prevent_ledger_mutation()')
