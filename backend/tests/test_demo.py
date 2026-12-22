import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.ledger_models import BeneficiaryPayout
from app.provider_models import HePaidSalaryAccount
from conftest import make_client
from tools.setup_salary_demo import seed_demo

ADMIN = {"Authorization": "Bearer alice-token"}
CUSTOMER = {"Authorization": "Bearer bob-token"}
DEPOSITS = "/api/v1/demo/salary-deposits"


def reject_provider(request):
    pytest.fail(f"Local demo tried to call an external provider: {request.method}")


@pytest.fixture
def demo_app(auth_http, users):
    database = os.getenv("TEST_DATABASE_URL")
    if not database:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    app = make_client(
        auth_http, "postgresql://fixture@hosted.invalid/postgres",
        demo_mode=True, demo_database_url=database,
        admin_user_ids=str(users["alice-token"]), salary_payment_provider="hepaid",
        smtp_host="mail.invalid", smtp_from_email="demo@example.test",
    )
    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(reject_provider)) as provider:
        app.state.provider_client = provider
        yield api, users


def test_demo_deposit_splits_and_replays(demo_app):
    api, users = demo_app
    actor = users["alice-token"]
    with Session(api.app.state.engine) as session, session.begin():
        seed_demo(session, actor)
        seed_demo(session, actor)
        # Even a pre-existing provider mapping can't turn a demo credit into a payout.
        session.add(HePaidSalaryAccount(
            owner_id=actor, provider_id=uuid4(), product_id=uuid4(), reference=f"local-demo-fixture-{actor}",
            account_number=f"{actor.int % 10**10:010d}", account_name="Fixture", bank_name="Fictional Bank",
        ))

    assert api.get("/api/v1/demo/session", headers=ADMIN).json() == {"eligible": True}
    payload = {"amount_kobo": 60_000_000}
    response = api.post(DEPOSITS, headers=ADMIN, json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["simulated"] is True
    assert body["salary_kobo"] == 60_000_000
    run = body["run"]
    assert run and run["simulated"], body["run_error"]
    assert [row["allocated_kobo"] for row in run["outcomes"]] == [6_000_000, 10_000_000, 5_000_000, 20_000_000]
    assert run["wallet_allocated_kobo"] == 21_000_000
    assert run["simulated_beneficiary_kobo"] == 20_000_000
    assert run["allocated_kobo"] == 41_000_000
    assert run["remaining_kobo"] == 19_000_000
    assert run["outcomes"][-1]["status"] == "beneficiary_simulated"
    assert api.post(DEPOSITS, headers=ADMIN, json=payload).json() == body
    assert api.post(DEPOSITS, headers=ADMIN, json={"amount_kobo": 1}).status_code == 409
    credits = api.get("/api/v1/salary-credits", headers=ADMIN).json()
    assert [(row["run_id"], row["simulated"]) for row in credits] == [(run["id"], True)]
    assert api.get("/api/v1/salary-credits", headers=CUSTOMER).json() == []
    assert api.get(f"/api/v1/split-runs/{run['id']}", headers=ADMIN).json() == run
    assert api.post(f"/api/v1/split-runs/{run['id']}/reconcile", headers=ADMIN).json() == run
    assert api.get("/api/v1/salary-balance", headers=ADMIN).json()["balance_kobo"] == 39_000_000
    history = api.get("/api/v1/transaction-history", headers=ADMIN).json()
    assert len(history) == 5 and all(row["simulated"] for row in history)
    assert sum(row["name"] == "Salary credit" for row in history) == 1
    with Session(api.app.state.engine) as session:
        assert session.scalar(select(func.count()).select_from(BeneficiaryPayout).where(BeneficiaryPayout.owner_id == actor)) == 0


def test_demo_requires_authorized_eligible_operator(demo_app):
    api, users = demo_app
    payload = {"amount_kobo": 60_000_000}
    assert api.post(DEPOSITS, json=payload).status_code == 401
    assert api.post(DEPOSITS, headers=CUSTOMER, json=payload).status_code == 403
    assert api.get("/api/v1/demo/session", headers=CUSTOMER).status_code == 403
    assert api.get("/api/v1/me", headers=ADMIN).status_code == 200
    assert api.get("/api/v1/demo/session", headers=ADMIN).json() == {"eligible": False}
    assert api.post(DEPOSITS, headers=ADMIN, json=payload).status_code == 403
    assert api.post(DEPOSITS, headers=ADMIN, json={**payload, "owner_id": str(users["bob-token"])}).status_code == 422
    assert api.get("/api/v1/salary-credits", headers=ADMIN).json() == []


def test_demo_endpoint_unavailable_outside_demo_mode(auth_http):
    with TestClient(make_client(auth_http)) as api:
        assert api.post(DEPOSITS, headers=ADMIN, json={"amount_kobo": 60_000_000}).status_code == 404
        assert api.get("/api/v1/demo/session").status_code == 404


@pytest.mark.parametrize("settings", [
    {"app_env": "production"},
    {"demo_database_url": None},
    {"demo_database_url": "postgresql://fixture@hosted.invalid/demo"},
    {"demo_database_url": "postgresql://fixture@127.0.0.1/demo?hostaddr=192.0.2.1"},
    {"database_url": "postgresql://other@localhost/demo"},
])
def test_demo_mode_requires_a_separate_loopback_database(settings):
    values = {
        "app_env": "development",
        "database_url": None,
        "demo_database_url": "postgresql://fixture@127.0.0.1/demo",
        **settings,
    }
    with pytest.raises(ValidationError):
        Settings(_env_file=None, demo_mode=True, **values)
