import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger_models import BeneficiaryPayout, SalaryCredit, SplitOutcome, SplitRun
from app.models import AdminAuditEvent, Beneficiary, Profile, SplitRule, Wallet
from app.provider_models import HePaidSalaryAccount
from conftest import make_client

ADMIN = {"Authorization": "Bearer alice-token"}
CUSTOMER = {"Authorization": "Bearer bob-token"}
PREFERENCES = "/api/v1/me/salary-preferences"


def simulation_client(auth_http, users, database):
    return make_client(
        auth_http, None, demo_mode=True, demo_database_url=database, salary_simulation_enabled=True,
        admin_user_ids=str(users["alice-token"]),
    )


def seed_cycle_profile(session, owner):
    session.add(Profile(id=owner, financially_eligible=True))
    session.flush()
    wallet = Wallet(id=uuid4(), owner_id=owner, name="Rent savings", category="Bills")
    beneficiary = Beneficiary(id=uuid4(), owner_id=owner, name="Test recipient", category="Personal",
                              bank_name="Test bank", account_last_four="0000", payout_destination=b"fixture")
    session.add_all([wallet, beneficiary, HePaidSalaryAccount(
        owner_id=owner, provider_id=uuid4(), product_id=uuid4(), reference=f"test-account:{owner}",
        account_number=f"{owner.int % 10**10:010d}", account_name="Test account", bank_name="Test bank",
    )])
    session.flush()
    session.add(SplitRule(owner_id=owner, wallet_id=wallet.id, name="Rent allocation", priority=1,
                          fixed_kobo=40_000, status="active"))
    session.add(SplitRule(owner_id=owner, beneficiary_id=beneficiary.id, name="Test recipient allocation",
                          priority=2, fixed_kobo=15_000, status="active"))
    session.commit()
    return wallet.id


def salary_count(session, owner):
    return session.scalar(select(func.count()).select_from(SalaryCredit).where(SalaryCredit.owner_id == owner))


def wallet_balance(api, owner, wallet_id):
    rows = api.get("/api/v1/admin/users/" + str(owner), headers=ADMIN).json()["wallets"]
    return next(row["balance_kobo"] for row in rows if row["id"] == str(wallet_id))


def test_salary_preferences_create_no_payment_or_split(auth_http, users):
    database = os.getenv("TEST_DATABASE_URL")
    if not database:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    app = simulation_client(auth_http, users, database)
    with TestClient(app) as api:
        response = api.put(PREFERENCES, headers=CUSTOMER, json={
            "expected_salary_kobo": 75_000_000, "expected_payday": 31,
        })
        assert response.status_code == 200, response.text
        assert api.get(PREFERENCES, headers=CUSTOMER).json() == {
            "expected_payday": 31, "expected_salary_kobo": 75_000_000,
        }
        assert api.get("/api/v1/salary-credits", headers=CUSTOMER).json() == []
        assert api.get("/api/v1/salary-balance", headers=CUSTOMER).json()["balance_kobo"] == 0
        with Session(app.state.engine) as session:
            assert salary_count(session, users["bob-token"]) == 0
            assert session.scalar(select(func.count()).select_from(SplitRun).where(
                SplitRun.owner_id == users["bob-token"],
            )) == 0
        # The day is range-checked but never turned into a credit.
        assert api.put(PREFERENCES, headers=CUSTOMER, json={
            "expected_salary_kobo": 75_000_000, "expected_payday": 32,
        }).status_code == 422


def test_ordinary_user_cannot_initiate_a_payin(auth_http, users):
    database = os.getenv("TEST_DATABASE_URL")
    if not database:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    app = simulation_client(auth_http, users, database)
    with TestClient(app) as api, Session(app.state.engine) as session:
        profile = Profile(id=users["bob-token"], financially_eligible=True)
        session.add(profile)
        session.commit()
        url = f"/api/v1/admin/users/{users['bob-token']}/salary-payins"
        assert api.post(url, json={"amount_kobo": 60_000_000}).status_code == 401
        response = api.post(url, headers=CUSTOMER, json={"amount_kobo": 60_000_000})
        assert response.status_code == 403
        assert salary_count(session, users["bob-token"]) == 0


def test_admin_payin_auto_splits_each_cycle_and_retries_are_idempotent(auth_http, users):
    database = os.getenv("TEST_DATABASE_URL")
    if not database:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    customer = users["bob-token"]
    app = simulation_client(auth_http, users, database)
    with TestClient(app) as api, Session(app.state.engine) as session:
        wallet_id = seed_cycle_profile(session, customer)
        url = f"/api/v1/admin/users/{customer}/salary-payins"

        first = api.post(url, headers=ADMIN, json={"amount_kobo": 100_000, "pay_cycle": "2026-11-01"})
        assert first.status_code == 200, first.text
        first = first.json()
        assert first["pay_cycle"] == "2026-11-01"
        assert first["split_status"] == "completed" and first["run"]["trigger"] == "automatic"
        assert first["run"]["simulated"] is True
        assert first["run_error"] is None
        assert first["run"]["remaining_kobo"] == 45_000
        assert [outcome["status"] for outcome in first["run"]["outcomes"]] == [
            "wallet_posted", "beneficiary_simulated",
        ]
        assert first["recorded_by"] == str(users["alice-token"])
        assert wallet_balance(api, customer, wallet_id) == 40_000

        retry = api.post(url, headers=ADMIN, json={"amount_kobo": 100_000, "pay_cycle": "2026-11-01"})
        assert retry.status_code == 200, retry.text
        assert retry.json()["id"] == first["id"]
        assert retry.json()["run"]["id"] == first["run"]["id"]
        assert wallet_balance(api, customer, wallet_id) == 40_000
        assert salary_count(session, customer) == 1
        assert session.scalar(select(func.count()).select_from(SplitRun).where(
            SplitRun.owner_id == customer,
        )) == 1
        assert api.post(url, headers=ADMIN, json={"amount_kobo": 99_999, "pay_cycle": "2026-11-01"}).status_code == 409

        # Run Now must reuse the automatic run, not reallocate the same salary.
        manual = api.post("/api/v1/split-runs", headers=CUSTOMER, json={"pay_cycle": "2026-11-01"})
        assert manual.status_code == 200, manual.text
        assert manual.json()["id"] == first["run"]["id"]
        assert wallet_balance(api, customer, wallet_id) == 40_000

        second = api.post(url, headers=ADMIN, json={"amount_kobo": 100_000, "pay_cycle": "2026-12-01"})
        assert second.status_code == 200, second.text
        second = second.json()
        assert second["id"] != first["id"] and second["run"]["id"] != first["run"]["id"]
        assert second["run"]["remaining_kobo"] == 45_000
        assert wallet_balance(api, customer, wallet_id) == 80_000
        assert salary_count(session, customer) == 2

        detail = api.get(f"/api/v1/admin/users/{customer}", headers=ADMIN).json()
        cycles = [row["pay_cycle"] for row in detail["payins"]]
        assert cycles == ["2026-12-01", "2026-11-01"]
        assert all(row["reference"].startswith("admin:") for row in detail["payins"])
        assert all(row["recorded_by"] == str(users["alice-token"]) for row in detail["payins"])
        assert all(row["split_status"] == "completed" for row in detail["payins"])

        # Salary balance retains both cycles' unallocated remainder (2 × 60,000 kobo).
        assert api.get("/api/v1/salary-balance", headers=CUSTOMER).json()["balance_kobo"] == 120_000
        outcomes = session.scalars(select(SplitOutcome).where(SplitOutcome.owner_id == customer)).all()
        assert len(outcomes) == 4
        assert session.scalar(select(func.count()).select_from(BeneficiaryPayout).where(
            BeneficiaryPayout.owner_id == customer,
        )) == 0
        history = api.get("/api/v1/transaction-history", headers=CUSTOMER).json()
        assert len(history) == 6 and all(row["simulated"] for row in history)
        wallet_history = [row for row in history if row["destination_type"] == "wallet"]
        assert len(wallet_history) == 2
        assert all(row["destination_id"] == str(wallet_id) and row["wallet_direction"] == "in" for row in wallet_history)

        audit = session.scalar(select(func.count()).select_from(AdminAuditEvent).where(
            AdminAuditEvent.actor_id == users["alice-token"],
            AdminAuditEvent.action == "salary_payin_recorded",
        ))
        assert audit == 2


def test_payin_requires_simulation_enabled_and_verified_profile(auth_http, users):
    database = os.getenv("TEST_DATABASE_URL")
    if not database:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    unverified = uuid4()
    customer = users["bob-token"]

    disabled = make_client(auth_http, "postgresql://fixture@hosted.invalid/postgres",
                           demo_mode=True, demo_database_url=database,
                           admin_user_ids=str(users["alice-token"]))
    with TestClient(disabled) as api, Session(disabled.state.engine) as session:
        session.add(Profile(id=customer, financially_eligible=True))
        session.commit()
        response = api.post(f"/api/v1/admin/users/{customer}/salary-payins", headers=ADMIN,
                            json={"amount_kobo": 100_000})
        assert response.status_code == 404
        assert response.json()["detail"] == "Salary simulation is disabled for this deployment"

    app = simulation_client(auth_http, users, database)
    with TestClient(app) as api, Session(app.state.engine) as session:
        session.add(Profile(id=unverified))
        session.commit()
        response = api.post(f"/api/v1/admin/users/{unverified}/salary-payins", headers=ADMIN,
                            json={"amount_kobo": 100_000})
        assert response.status_code == 403
        assert salary_count(session, unverified) == 0
