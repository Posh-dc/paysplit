"""Prepare the fictional ₦600,000 walkthrough in an isolated database."""

import argparse
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Beneficiary, Profile, SplitRule, Wallet


def seed_demo(session: Session, owner: UUID) -> None:
    def identity(label: str) -> UUID:
        return uuid5(NAMESPACE_URL, f"paysplit-local-salary-demo:{owner}:{label}")

    def save(model, **values):
        session.execute(insert(model).values(owner_id=owner, **values).on_conflict_do_nothing())

    session.execute(insert(Profile).values(id=owner, financially_eligible=True).on_conflict_do_update(
        index_elements=[Profile.id], set_={"financially_eligible": True},
    ))
    for priority, (name, category, fixed, bps) in enumerate((
        ("Emergency Fund", "Emergency", None, 1_000),
        ("Rent Savings", "Bills", 10_000_000, None),
        ("Investment", "Investment", 5_000_000, None),
    ), 1):
        wallet = identity(name)
        save(Wallet, id=wallet, name=name, category=category)
        save(SplitRule, id=identity(name + " rule"), name=name, wallet_id=wallet,
             priority=priority, fixed_kobo=fixed, percentage_bps=bps, status="active")
    beneficiary = identity("Family Support")
    save(Beneficiary, id=beneficiary, name="Demo Family Support", category="Personal",
         bank_name="Fictional Demo Bank", account_last_four="0000")
    save(SplitRule, id=identity("Family Support rule"), name="Family Support", beneficiary_id=beneficiary,
         priority=4, fixed_kobo=20_000_000, status="active")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operator-id", type=UUID, required=True)
    args = parser.parse_args()
    settings = Settings()
    if settings.app_env == "assessment":
        if args.operator_id not in {account.owner_id for account in settings.assessment_accounts.values()}:
            parser.error("Supply a designated assessment user's ID.")
    elif not settings.demo_mode or args.operator_id not in settings.admin_user_ids:
        parser.error("Enable local demo mode and supply an ADMIN_USER_IDS-allowlisted test operator.")
    engine = create_engine(settings.active_database_url.get_secret_value(), hide_parameters=True)
    try:
        with Session(engine) as session, session.begin():
            seed_demo(session, args.operator_id)
    finally:
        engine.dispose()
    print("Isolated profile and four sample rules are ready.")


if __name__ == "__main__":
    main()
