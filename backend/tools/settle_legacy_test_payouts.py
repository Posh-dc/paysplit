"""Settle explicitly selected historical Flutterwave Test Mode split outcomes."""

from argparse import ArgumentParser
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.ledger import ExecutionError, account_balance, settle_legacy_test_outcome
from app.ledger_models import SplitOutcome, SplitRun


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", required=True)
    parser.add_argument("outcome_ids", nargs="+", type=UUID)
    args = parser.parse_args()
    settings = Settings(_env_file=args.env_file)
    if not settings.uses_flutterwave_test_mode or settings.active_database_url is None:
        parser.error("Configure a Flutterwave Test Mode database.")

    outcome_ids = set(args.outcome_ids)
    engine = create_engine(settings.active_database_url.get_secret_value(), hide_parameters=True)
    results = []
    try:
        with Session(engine) as session, session.begin():
            outcomes = session.scalars(
                select(SplitOutcome).join(SplitRun, SplitRun.id == SplitOutcome.run_id)
                .where(SplitOutcome.id.in_(outcome_ids))
                .order_by(SplitOutcome.owner_id, SplitRun.created_at, SplitRun.id, SplitOutcome.position)
            ).all()
            if len(outcomes) != len(outcome_ids):
                parser.error("One or more selected outcomes could not be found.")
            for outcome in outcomes:
                try:
                    with session.begin_nested():
                        movement = settle_legacy_test_outcome(session, outcome)
                        balance = account_balance(session, movement.debit_account_id)
                except ExecutionError as exc:
                    results.append(f"{outcome.id} Pending: {exc}")
                else:
                    results.append(f"{outcome.id} Successful: movement {movement.id}, salary balance {balance} kobo")
    finally:
        engine.dispose()
    print("\n".join(results))


if __name__ == "__main__":
    main()
