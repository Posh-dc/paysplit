import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.auth import get_auth_client
from app.config import Settings
from app.main import create_app
from tools.setup_salary_demo import seed_demo

SALARY = "/api/v1/salary-account"
ALICE = {"Authorization": "Bearer alice-token"}
BOB = {"Authorization": "Bearer bob-token"}


def test_regular_deployment_cannot_select_monnify():
    with pytest.raises(ValueError, match="designated assessment account"):
        Settings(_env_file=None, app_env="development", salary_payment_provider="monnify")


@pytest.mark.parametrize("lost_response", [False, True])
def test_monnify_provision_and_reuse_without_hepaid(auth_http, users, lost_response):
    database = os.getenv("TEST_DATABASE_URL")
    if not database or not (make_url(database).database or "").startswith("paysplit_assessment"):
        pytest.skip("Use a disposable paysplit_assessment database at Alembic head")
    owner = users["alice-token"]
    settings = Settings(
        _env_file=None, app_env="assessment", salary_payment_provider="monnify",
        assessment_database_url=database,
        assessment_accounts={"0000000001": {"owner_id": owner, "recipient": "recipient@example.test"}},
        supabase_url="https://test-project.supabase.co", supabase_publishable_key="test-publishable-key",
        monnify_api_key="MK_TEST_fixture", monnify_secret_key="synthetic-secret",
        monnify_contract_code="fixture-contract", monnify_sandbox_nin="0" * 11 if lost_response else None,
    )
    app = create_app(settings)
    app.dependency_overrides[get_auth_client] = lambda: auth_http
    reference = f"paysplit-salary-{owner}"
    number = f"{owner.int % 10**10:010d}"
    counts = {"login": 0, "create": 0, "lookup": 0}
    details = {
        "accountReference": reference, "contractCode": "fixture-contract",
        "currencyCode": "NGN", "status": "ACTIVE", "customerEmail": "alice-token@example.test",
        "accountName": "Fixture Account", "accounts": [{"accountNumber": number, "bankName": "Fixture Bank"}],
    }

    def provider(request):
        assert request.url.host == "sandbox.monnify.com"
        if request.url.path == "/api/v1/auth/login":
            counts["login"] += 1
            assert request.headers["Authorization"].startswith("Basic ")
            return httpx.Response(200, json={"requestSuccessful": True, "responseBody": {"accessToken": "fixture-token"}})
        assert request.headers["Authorization"] == "Bearer fixture-token"
        if request.method == "GET":
            counts["lookup"] += 1
            assert request.url.path.endswith("/reserved-accounts/" + reference)
            if not counts["create"]:
                return httpx.Response(404)
        else:
            assert request.method == "POST" and request.url.path == "/api/v2/bank-transfer/reserved-accounts"
            counts["create"] += 1
            body = json.loads(request.content)
            assert body["accountReference"] == reference and body["contractCode"] == "fixture-contract"
            assert ("nin" in body) == lost_response and "bvn" not in body
            assert body["preferredBanks"] == ["50515"]
            if lost_response:
                raise httpx.ReadTimeout("Fixture connection closed after creation", request=request)
        return httpx.Response(200, json={"requestSuccessful": True, "responseBody": details})

    payload = {"first_name": "Fixture", "last_name": "Account"}
    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(provider)) as transport:
        app.state.monnify_client = transport
        assert api.post(SALARY, headers=ALICE, json=payload).status_code == 403
        with Session(app.state.engine) as session, session.begin():
            seed_demo(session, owner)
            seed_demo(session, users["bob-token"])
        assert api.post(SALARY, headers=BOB, json=payload).status_code == 403
        response = api.post(SALARY, headers=ALICE, json=payload)
        assert response.status_code == 200
        assert response.json()["account"] == {
            "bank_name": "Fixture Bank", "account_name": "Fixture Account",
            "account_number": number, "currency": "NGN",
        }
        assert api.get(SALARY, headers=ALICE).json() == response.json()
        assert api.post(SALARY, headers=ALICE, json=payload).json() == response.json()
        assert counts == {"login": 1, "create": 1, "lookup": 2}
        deposit_path = "/api/v1/assessment/deposits"
        payload = {"account_number": number, "amount_kobo": 100_000, "request_id": str(owner)}
        assert api.post(deposit_path, headers=BOB, json=payload).status_code == 404
        assert api.post(deposit_path, headers=ALICE, json=payload).status_code == 404
        assert counts == {"login": 1, "create": 1, "lookup": 2}
