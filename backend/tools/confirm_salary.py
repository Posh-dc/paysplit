"""Local-only entry point for a fictional confirmed salary credit."""
import argparse
import json
from datetime import date
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import Settings
from app.ledger import ExecutionError, record_confirmed_salary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-id", required=True, type=UUID)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--pay-cycle", required=True, type=date.fromisoformat)
    parser.add_argument("--amount-kobo", required=True, type=int)
    parser.add_argument("--record-only", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    if settings.app_env != "development" or settings.database_url is None:
        parser.error("This harness requires a local development database.")
    url = make_url(settings.database_url.get_secret_value())
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("This harness only supports a loopback database host.")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    try:
        with Session(engine) as session, session.begin():
            credit, run, reason = record_confirmed_salary(
                session, args.owner_id, args.reference, args.pay_cycle, args.amount_kobo,
                automatic=not args.record_only,
            )
            output = {
                "salary_credit_id": str(credit.id),
                "movement_id": str(credit.movement_id),
                "run_id": str(run.id) if run else None,
                "automatic_processing_message": reason,
            }
        print(json.dumps(output))
    except ExecutionError as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
