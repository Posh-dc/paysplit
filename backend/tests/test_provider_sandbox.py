import hashlib
import hmac
import json
import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.ledger import entries
from app.ledger_models import LedgerMovement, SalaryCredit, SplitRun
from app.paystack import DVA_UNAVAILABLE
from app.provider_models import IdentityAttempt
from conftest import make_client

ALICE = {"Authorization": "Bearer alice-token"}
BOB = {"Authorization": "Bearer bob-token"}
DOJAH_SECRET = "fixture-dojah-webhook"
PAYSTACK_KEY = "sk_test_fixture"
WIDGET = "fixture-nigerian-id-liveness"
NAMES = {"first_name": "Fictional", "last_name": "Tester", "phone": "+2348000000000"}


class Sandbox:
    def __init__(self):
        self.account_number = f"{uuid4().int % 10**10:010d}"
        self.customer_code = "CUS_" + uuid4().hex
        self.reference = "fixture-" + uuid4().hex
        self.requests = []
        self.customer_exists = False
        self.verify_http_status = 200
        self.provider_account = {
            "id": uuid4().int % 10**12 + 1, "account_number": self.account_number, "active": True, "assigned": True,
            "account_name": "PaySplit / Fictional Tester", "currency": "NGN",
            "bank": {"slug": "test-bank", "name": "Test Bank"},
            "customer": {"customer_code": self.customer_code},
        }
        self.verified = {
            "status": "success", "domain": "test", "reference": self.reference, "amount": 60_000_000,
            "currency": "NGN", "paid_at": "2026-11-30T23:30:00Z",
            "customer": {"customer_code": self.customer_code},
            "authorization": {"channel": "dedicated_nuban", "receiver_bank_account_number": self.account_number},
        }

    def handle(self, request):
        assert request.url.host == "api.paystack.co"
        assert request.headers["authorization"] == f"Bearer {PAYSTACK_KEY}"
        path = request.url.path
        self.requests.append((request.method, path))
        if path.startswith("/transaction/verify/") and request.method == "GET":
            if self.verify_http_status != 200:
                return httpx.Response(self.verify_http_status, json={"status": False, "message": "Transaction not found."})
            return httpx.Response(200, json={"status": True, "data": self.verified})
        if path.startswith("/customer/") and request.method == "GET":
            assert path == "/customer/alice-token@example.test"
            if not self.customer_exists:
                return httpx.Response(404)
        elif path == "/customer" and request.method == "POST":
            assert json.loads(request.content) == {**NAMES, "email": "alice-token@example.test"}
            self.customer_exists = True
        elif path == "/dedicated_account" and request.method == "POST":
            assert json.loads(request.content) == {"customer": self.customer_code, "preferred_bank": "test-bank"}
            return httpx.Response(201, json={"status": True, "data": self.provider_account})
        else:
            pytest.fail(f"Unexpected provider request: {request.method} {path}")
        return httpx.Response(200, json={"status": True, "data": {
            "domain": "test", "email": "alice-token@example.test", "customer_code": self.customer_code,
        }})


@pytest.fixture
def sandbox_app(auth_http):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database at the Phase 4A revision")
    app = make_client(
        auth_http, database_url, salary_payment_provider="paystack", dojah_sandbox_app_id="fixture-app", dojah_sandbox_public_key="fixture-public",
        dojah_sandbox_widget_id=WIDGET, dojah_webhook_secret=DOJAH_SECRET, paystack_test_secret_key=PAYSTACK_KEY,
    )
    sandbox = Sandbox()
    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(sandbox.handle)) as provider:
        app.state.provider_client = provider
        yield api, sandbox


def send_event(api, name, payload, *, signed=True):
    secret, algorithm = (DOJAH_SECRET, hashlib.sha256) if name == "dojah" else (PAYSTACK_KEY, hashlib.sha512)
    raw = json.dumps(payload, indent=2).encode()
    digest = hmac.new(secret.encode(), raw + (b"" if signed else b" "), algorithm).hexdigest()
    return api.post(f"/api/v1/webhooks/{name}", content=raw, headers={
        "Content-Type": "application/json", f"x-{name}-signature": digest,
    })


def identity_event(api, *, checks=None):
    started = api.post("/api/v1/identity-verification/attempts", headers=ALICE)
    assert started.status_code == 200, started.text
    return {
        "reference_id": started.json()["reference_id"], "widget_id": WIDGET, "id_type": "NIN",
        "status": True, "verification_status": "Completed",
        "data": {
            "countries": {"status": True, "data": {"country": "Nigeria"}},
            "government_data": {
                "status": True, "data": {"nin": {"entity": {"number": "fixture-redacted-number"}}},
            },
            "selfie": {"status": True, "data": {"selfie_url": "https://example.test/private-fixture-image"}},
            **(checks or {}),
        },
    }


def provision(api):
    assert send_event(api, "dojah", identity_event(api)).status_code == 200
    result = api.post("/api/v1/salary-account", headers=ALICE, json=NAMES)
    assert result.status_code == 200, result.text
    return result.json()


@pytest.mark.parametrize("value", [None, "", " \t"])
def test_missing_or_blank_dojah_webhook_secret_is_named(auth_http, value):
    app = make_client(
        auth_http, "postgresql+psycopg://fixture@127.0.0.1:1/unused",
        dojah_sandbox_app_id="fixture-app", dojah_sandbox_public_key="fixture-public",
        dojah_sandbox_widget_id=WIDGET, dojah_webhook_secret=value,
    )
    with TestClient(app) as api:
        response = api.post("/api/v1/identity-verification/attempts", headers=ALICE)
    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Dojah sandbox verification is not configured. Set DOJAH_WEBHOOK_SECRET."
    )


@pytest.mark.parametrize("failed_check", ["government_data", "selfie", "countries"])
def test_rejected_verification_does_not_enable_provisioning(sandbox_app, failed_check):
    api, sandbox = sandbox_app
    event = identity_event(api, checks={failed_check: {"status": False}})
    assert send_event(api, "dojah", event, signed=False).status_code == 401
    assert api.get("/api/v1/identity-verification", headers=ALICE).json()["status"] == "pending"
    assert send_event(api, "dojah", event).json() == {"status": "received"}
    assert api.get("/api/v1/identity-verification", headers=ALICE).json() == {
        "status": "rejected", "financially_eligible": False,
    }
    assert [notice["kind"] for notice in api.get("/api/v1/notifications", headers=ALICE).json()] == ["verification_result"]
    assert api.post("/api/v1/salary-account", headers=ALICE, json=NAMES).status_code == 403
    assert sandbox.requests == []


def test_dojah_binds_reference_and_widget_without_persisting_identity_data(sandbox_app, users):
    api, _ = sandbox_app
    event = identity_event(api)
    assert api.get("/api/v1/identity-verification").status_code == 401
    assert send_event(api, "dojah", {**event, "widget_id": "unrelated"}).json()["status"] == "ignored"
    assert send_event(api, "dojah", {**event, "verification_status": "Pending"}).json()["status"] == "ignored"
    assert send_event(api, "dojah", event).json() == {"status": "received"}
    assert send_event(api, "dojah", {**event, "status": False}).json()["status"] == "ignored"
    assert api.get("/api/v1/identity-verification", headers=BOB).json()["financially_eligible"] is False
    assert api.get("/api/v1/identity-verification", headers=ALICE).json() == {
        "status": "verified", "financially_eligible": True,
    }
    assert [notice["kind"] for notice in api.get("/api/v1/notifications", headers=ALICE).json()] == ["verification_result"]
    with Session(api.app.state.engine) as session:
        attempt = session.get_one(IdentityAttempt, event["reference_id"])
        assert attempt.owner_id == users["alice-token"]
        assert set(IdentityAttempt.__table__.columns.keys()) == {"reference", "owner_id", "widget_id", "status", "created_at"}


def test_test_key_required():
    with pytest.raises(ValueError, match="must be a Paystack test secret key"):
        Settings(_env_file=None, paystack_test_secret_key="sk_live_fixture")


def test_unavailable_dva_is_reported_and_linked_account_is_recovered_before_retry(sandbox_app, caplog):
    api, sandbox = sandbox_app
    assert send_event(api, "dojah", identity_event(api)).status_code == 200
    sandbox.customer_exists = True
    linked = False
    creates = 0
    private_marker = "private-customer-fixture@example.test"

    def provider(request):
        nonlocal creates
        assert request.headers["authorization"] == f"Bearer {PAYSTACK_KEY}"
        path = request.url.path
        if path.startswith("/customer/") and request.method == "GET":
            data = {
                "domain": "test", "email": "alice-token@example.test", "customer_code": sandbox.customer_code,
                **NAMES, "dedicated_account": {"id": sandbox.provider_account["id"]} if linked else None,
            }
            return httpx.Response(200, json={"status": True, "data": data})
        if path == "/dedicated_account" and request.method == "POST":
            creates += 1
            assert json.loads(request.content) == {"customer": sandbox.customer_code, "preferred_bank": "test-bank"}
            return httpx.Response(403, json={
                "status": False, "message": f"Dedicated accounts are not available. {private_marker}",
            })
        if path == f"/dedicated_account/{sandbox.provider_account['id']}" and request.method == "GET":
            return httpx.Response(200, json={"status": True, "data": sandbox.provider_account})
        pytest.fail("Unexpected provider operation")

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        api.app.state.provider_client = client
        with caplog.at_level("INFO", logger="uvicorn.error.paysplit.paystack"):
            failed = api.post("/api/v1/salary-account", headers=ALICE, json=NAMES)
            assert failed.status_code == 502 and failed.json()["detail"] == DVA_UNAVAILABLE
            assert api.get("/api/v1/salary-account", headers=ALICE).json()["status"] == "failed"
            linked = True
            recovered = api.post("/api/v1/salary-account", headers=ALICE, json=NAMES)
        assert recovered.status_code == 200 and recovered.json()["status"] == "ready"
        assert api.get("/api/v1/salary-account", headers=ALICE).json() == recovered.json()

    assert creates == 1
    assert "step=create_dedicated_account upstream_status=403" in caplog.text
    assert DVA_UNAVAILABLE in caplog.text
    assert "step=fetch_dedicated_account upstream_status=200" in caplog.text
    for private_value in (private_marker, sandbox.account_number, sandbox.customer_code, PAYSTACK_KEY):
        assert private_value not in caplog.text


def test_invalid_paystack_signature_does_not_call_provider(sandbox_app):
    api, sandbox = sandbox_app
    payload = {"event": "charge.success", "data": sandbox.verified}
    assert send_event(api, "paystack", payload, signed=False).status_code == 401
    assert not sandbox.requests


@pytest.mark.parametrize("mismatch", ["account", "unknown_account", "customer", "currency", "reference", "amount"])
def test_verified_paystack_mismatches_do_not_credit(sandbox_app, mismatch):
    api, sandbox = sandbox_app
    provision(api)
    event = deepcopy(sandbox.verified)
    if mismatch in {"account", "unknown_account"}:
        sandbox.verified["authorization"]["receiver_bank_account_number"] = (
            "0000000000" if sandbox.account_number != "0000000000" else "0000000001"
        )
        if mismatch == "unknown_account":
            event = deepcopy(sandbox.verified)
    elif mismatch == "customer":
        sandbox.verified["customer"]["customer_code"] = "CUS_wrong"
    else:
        sandbox.verified[mismatch] = {"currency": "USD", "reference": "different", "amount": 1}[mismatch]
    response = send_event(api, "paystack", {"event": "charge.success", "data": event})
    assert response.status_code == 422, response.text
    assert api.get("/api/v1/transaction-history", headers=ALICE).json() == []


def test_deposit_redelivery_posts_once_after_provider_confirms_transaction(sandbox_app):
    api, sandbox = sandbox_app
    provision(api)
    wallet = api.post("/api/v1/wallets", headers=ALICE, json={"name": "Salary Savings", "category": "Savings"})
    assert wallet.status_code == 201
    rule = api.post("/api/v1/split-rules", headers=ALICE, json={
        "name": "Savings allocation", "wallet_id": wallet.json()["id"], "priority": 1, "fixed_kobo": 6_000_000,
    })
    assert rule.status_code == 201
    status = api.put(f"/api/v1/split-rules/{rule.json()['id']}/status", headers=ALICE,
                     json={"status": "active", "confirm_activation": True})
    assert status.status_code == 200
    event = {"event": "charge.success", "data": deepcopy(sandbox.verified)}

    sandbox.verify_http_status = 404
    assert send_event(api, "paystack", event).status_code == 503
    sandbox.verify_http_status = 200
    sandbox.verified["status"] = "pending"
    assert send_event(api, "paystack", event).status_code == 422
    assert api.get("/api/v1/salary-credits", headers=ALICE).json() == []
    assert api.get("/api/v1/transaction-history", headers=ALICE).json() == []

    sandbox.verified["status"] = "success"
    posted = send_event(api, "paystack", event)
    assert posted.status_code == 200 and posted.json()["run_id"]
    replay = send_event(api, "paystack", event)
    assert replay.status_code == 200 and replay.json() == posted.json()
    credits = api.get("/api/v1/salary-credits", headers=ALICE).json()
    assert len(credits) == 1 and credits[0]["run_id"] == posted.json()["run_id"]
    history = api.get("/api/v1/transaction-history", headers=ALICE).json()
    assert len(history) == 2 and all(row["status"] == "posted" for row in history)


def test_test_deposit_posts_once_and_keeps_beneficiaries_out_of_ledger(sandbox_app, users):
    api, sandbox = sandbox_app
    account = provision(api)
    assert account["account"]["account_number"] == sandbox.account_number
    assert api.post("/api/v1/salary-account", headers=ALICE, json=NAMES).json() == account
    assert sandbox.requests.count(("POST", "/dedicated_account")) == 1
    assert api.get("/api/v1/salary-account", headers=BOB).json()["account"] is None

    for index, amount in enumerate((6_000_000, 10_000_000, 5_000_000, 20_000_000), start=1):
        if index < 4:
            destination = api.post("/api/v1/wallets", headers=ALICE, json={"name": f"Wallet {index}", "category": "Savings"})
            field = "wallet_id"
        else:
            destination = api.post("/api/v1/beneficiaries", headers=ALICE, json={
                "name": "Fictional beneficiary", "category": "Personal", "bank_name": "Fixture bank", "account_number": "0123456789",
            })
            field = "beneficiary_id"
        assert destination.status_code == 201, destination.text
        rule = api.post("/api/v1/split-rules", headers=ALICE, json={
            "name": f"Rule {index}", field: destination.json()["id"], "priority": index, "fixed_kobo": amount,
        }).json()
        path = f"/api/v1/split-rules/{rule['id']}/status"
        assert api.put(path, headers=BOB, json={"status": "active"}).status_code == 404
        assert api.put(path, headers=ALICE, json={"status": "active", "confirm_activation": True}).json()["status"] == "active"

    event = {"event": "charge.success", "data": deepcopy(sandbox.verified)}
    with ThreadPoolExecutor(max_workers=4) as threads:
        responses = list(threads.map(lambda _: send_event(api, "paystack", event), range(4)))
    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    recorded = responses[0].json()
    assert recorded["run_id"]
    assert all(response.json() == recorded for response in responses)
    assert api.post("/api/v1/split-runs", headers=ALICE, json={"pay_cycle": "2026-12-01"}).json()["id"] == recorded["run_id"]
    different = {**sandbox.verified, "reference": "another-" + uuid4().hex}
    sandbox.verified = different
    assert send_event(api, "paystack", {"event": "charge.success", "data": different}).status_code == 409
    result = api.get(f"/api/v1/split-runs/{recorded['run_id']}", headers=ALICE).json()
    assert (result["allocated_kobo"], result["wallet_allocated_kobo"], result["remaining_kobo"]) == (41_000_000, 21_000_000, 19_000_000)
    assert api.get("/api/v1/salary-balance", headers=ALICE).json()["balance_kobo"] == 39_000_000
    assert sum(row["balance_kobo"] for row in api.get("/api/v1/wallets", headers=ALICE).json()) == 21_000_000
    history = api.get("/api/v1/transaction-history", headers=ALICE).json()
    assert len(history) == 5
    assert sum(row["status"] == "posted" for row in history) == 4
    assert [row["status"] for row in history if row["destination_type"] == "beneficiary"] == ["awaiting_payout_integration"]
    assert api.get("/api/v1/transaction-history", headers=BOB).json() == []

    owner = users["alice-token"]
    with Session(api.app.state.engine) as session:
        for model, count in [(LedgerMovement, 4), (SalaryCredit, 1), (SplitRun, 1)]:
            assert session.scalar(select(func.count()).select_from(model).where(model.owner_id == owner)) == count
        totals = dict(session.execute(
            select(entries.c.side, func.sum(entries.c.amount_kobo))
            .join(LedgerMovement, LedgerMovement.id == entries.c.movement_id)
            .where(LedgerMovement.owner_id == owner).group_by(entries.c.side)
        ).all())
        assert totals == {"credit": 81_000_000, "debit": 81_000_000}
