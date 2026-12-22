import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, func
from sqlalchemy.orm import Session

from app.auth import AuthenticatedUser, get_current_user
from app.config import Settings
from app import flutterwave_api
from app.ledger import ExecutionError
from app.main import create_app
from app.ledger_models import BeneficiaryPayout, LedgerMovement, SalaryCredit, SplitRun, TestBeneficiarySettlement as Settlement
from app.models import Notification, Profile
from app.provider_models import FlutterwavePayment, FlutterwaveSalaryAccount, FlutterwaveTestCollection
from tools.setup_salary_demo import seed_demo


@pytest.mark.parametrize(("with_rules", "split_fails"), [(True, False), (False, False), (True, True)])
def test_flutterwave_salary_payment_verification(with_rules, split_fails, monkeypatch):
    database = os.environ.get("TEST_DATABASE_URL", "")
    if "paysplit_assessment" not in database:
        pytest.skip("Requires disposable assessment PostgreSQL")
    owner, actor = uuid4(), uuid4()
    number = f"{owner.int % 10**10:010d}"
    transaction_id = owner.int % (2**63 - 1) or 1
    settings = Settings(
        _env_file=None, app_env="development", database_url=database, salary_payment_provider="flutterwave",
        flutterwave_test_account_mode="dedicated",
        flutterwave_test_secret_key="FLWSECK_TEST-fixture", flutterwave_return_origin="https://example.test",
        frontend_origins=["https://example.test"], admin_user_ids={actor},
        flutterwave_webhook_secret="flutterwave-test-webhook",
    )
    app = create_app(settings)
    identity = AuthenticatedUser(actor, "admin@example.test", True)
    app.dependency_overrides[get_current_user] = lambda: identity
    reference = None
    mode = "missing"
    attempts = []

    def gateway(request):
        nonlocal reference
        assert request.url.host == "api.flutterwave.com"
        if request.method == "POST":
            import json
            payload = json.loads(request.content)
            reference = payload["tx_ref"]
            assert payload["payment_options"] == "banktransfer"
            with Session(app.state.engine) as session:
                assert session.get_one(FlutterwavePayment, reference).account_number == number
            return httpx.Response(200, json={"status": "success", "data": {"link": "https://checkout.flutterwave.com/test"}})
        attempts.append(request.url.path)
        meta = {} if mode == "missing" else {"virtualaccountnumber": number if mode == "match" else "invalid"}
        return httpx.Response(200, json={"status": "success", "data": {
            "status": "successful", "id": transaction_id, "tx_ref": reference,
            "amount": 100, "currency": "NGN", "payment_type": "bank_transfer", "meta": meta,
        }})

    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(gateway)) as client:
        app.state.flutterwave_client = client
        with Session(app.state.engine) as session, session.begin():
            if with_rules:
                seed_demo(session, owner)
            else:
                session.add(Profile(id=owner, financially_eligible=True))
            session.flush()
            session.get_one(Profile, owner).notification_email = "recipient@example.test"
            session.add(FlutterwaveSalaryAccount(owner_id=owner, reference=str(owner), account_number=number,
                                                 bank_name="Fixture Bank", account_name="Fixture User"))
        path = f"/api/v1/admin/users/{owner}/flutterwave-checkout"
        assert api.post(path, json={"amount_kobo": 10000}).status_code == 200
        assert api.post(path, json={"amount_kobo": 10000}).json()["reference"] == reference
        confirm = "/api/v1/admin/flutterwave/confirm"
        body = {"reference": reference, "transaction_id": transaction_id}
        assert "did not confirm the destination" in api.post(confirm, json=body).json()["detail"]
        mode = "mismatch"
        assert "different virtual account" in api.post(confirm, json=body).json()["detail"]
        with Session(app.state.engine) as session:
            assert session.scalar(select(func.count()).select_from(SalaryCredit).where(SalaryCredit.owner_id == owner)) == 0
        mode = "match"
        webhook = "/api/v1/webhooks/flutterwave"
        event = {"event": "charge.completed", "data": {"id": transaction_id, "status": "successful", "tx_ref": reference}}
        assert api.post(webhook, json=event).status_code == 401
        if split_fails:
            execute_split = flutterwave_api.execute_split

            def fail_after_allocating(*args, **kwargs):
                execute_split(*args, **kwargs)
                raise ExecutionError(409, "Automatic split fixture failure.")

            with monkeypatch.context() as patch:
                patch.setattr(flutterwave_api, "execute_split", fail_after_allocating)
                failed = api.post(confirm, json=body)
            assert failed.status_code == 200
            assert failed.json()["run_id"] is None
            assert failed.json()["split_error"] == "Automatic split fixture failure."
            identity = AuthenticatedUser(owner, "recipient@example.test", True)
            credit = api.get("/api/v1/salary-credits").json()[0]
            assert credit["split_error"] == failed.json()["split_error"]
            assert api.get("/api/v1/salary-balance").json()["balance_kobo"] == 10000
            cycle = {"pay_cycle": credit["pay_cycle"]}
            review = api.post("/api/v1/split-runs/preview", json=cycle)
            assert review.status_code == 200
            confirmation = {**cycle, "preview_id": review.json()["preview_id"]}
            manual = api.post("/api/v1/split-runs", json=confirmation)
            assert manual.status_code == 200
            assert manual.json()["trigger"] == "manual"
            assert manual.json()["wallet_allocated_kobo"] > 0
            assert api.post("/api/v1/split-runs", json=confirmation).json() == manual.json()
            identity = AuthenticatedUser(actor, "admin@example.test", True)
        if not split_fails:
            if with_rules:
                with monkeypatch.context() as patch:
                    patch.setattr(app.state.settings, "flutterwave_webhook_secret", None)
                    assert api.post(webhook, json=event).status_code == 503
                    delivery = api.post(confirm, json=body)
            else:
                delivery = api.post(webhook, json=event, headers={"verif-hash": "flutterwave-test-webhook"})
            assert delivery.status_code == 200
            if with_rules:
                identity = AuthenticatedUser(owner, "recipient@example.test", True)
                automatically_posted = api.get(f"/api/v1/split-runs/{delivery.json()['run_id']}").json()
                assert automatically_posted["trigger"] == "automatic"
                assert automatically_posted["wallet_posted_kobo"] > 0
                identity = AuthenticatedUser(actor, "admin@example.test", True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            redirect = pool.submit(api.post, confirm, json=body)
            delivery = pool.submit(api.post, webhook, json=event, headers={"verif-hash": "flutterwave-test-webhook"})
            first, second = redirect.result(), delivery.result()
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json() == api.post(confirm, json=body).json()
        assert bool(first.json()["run_id"]) is with_rules
        assert first.json()["split_error"] is None
        assert len(attempts) == 3
        with Session(app.state.engine) as session:
            for model, expected in ((SalaryCredit, 1), (SplitRun, int(with_rules)), (BeneficiaryPayout, 0)):
                assert session.scalar(select(func.count()).select_from(model).where(model.owner_id == owner)) == expected
            assert session.scalar(select(func.count()).select_from(Notification).where(
                Notification.owner_id == owner, Notification.kind == "salary_received",
            )) == 1
        identity = AuthenticatedUser(owner, "recipient@example.test", True)
        history = api.get("/api/v1/transaction-history").json()
        salary = next(row for row in history if row["name"] == "Salary credit")
        assert salary["source_name"] == "Flutterwave collection"
        assert salary["destination_name"] == "Salary balance"
        assert salary["provider_reference"] == str(transaction_id)
        if with_rules:
            wallet = next(row for row in history if row["destination_type"] == "wallet")
            assert wallet["source_name"] == "Salary balance"
            assert wallet["destination_name"] and wallet["rule_name"]
            assert wallet["provider_reference"] == str(transaction_id)
        if not with_rules:
            assert api.get("/api/v1/salary-balance").json() == {"currency": "NGN", "balance_kobo": 10000}


def test_signed_dojah_opens_one_flutterwave_account():
    import hashlib
    import hmac
    import json

    database = os.environ.get("TEST_DATABASE_URL", "")
    if "paysplit_assessment" not in database:
        pytest.skip("Requires disposable assessment PostgreSQL")
    owner = uuid4()
    number = f"{owner.int % 10**10:010d}"
    settings = Settings(
        _env_file=None, database_url=database, flutterwave_test_secret_key="FLWSECK_TEST-fixture",
        flutterwave_test_account_mode="dedicated",
        flutterwave_test_bvn="00000000000", dojah_sandbox_app_id="app", dojah_sandbox_public_key="public",
        dojah_sandbox_widget_id="widget", dojah_webhook_secret="dojah-fixture",
    )
    app = create_app(settings)
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(owner, "fixture@example.test", True)
    posts = []

    def gateway(request):
        assert request.method == "POST"
        payload = json.loads(request.content)
        posts.append(payload["tx_ref"])
        assert payload["is_permanent"] is True
        return httpx.Response(200, json={"status": "success", "data": {
            "account_number": number, "account_name": "Fixture Account", "bank_name": "Fixture Bank",
            "order_ref": "URF-fixture",
        }})

    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(gateway)) as client:
        app.state.flutterwave_client = client
        attempt = api.post("/api/v1/identity-verification/attempts").json()
        event = {"reference_id": attempt["reference_id"], "widget_id": "widget", "status": True,
                 "verification_status": "Completed", "id_type": "BVN", "data": {
                     "countries": {"status": True, "data": {"country": "Nigeria"}},
                     "government_data": {"status": True, "data": {"bvn": {"first_name": "Fixture", "last_name": "Customer"}}},
                     "selfie": {"status": True},
                 }}
        raw = json.dumps(event).encode()
        headers = {"x-dojah-signature": hmac.new(b"dojah-fixture", raw, hashlib.sha256).hexdigest()}
        path = "/api/v1/webhooks/dojah"
        assert api.post(path, content=raw).status_code == 401
        assert api.post(path, content=raw, headers=headers).json() == {"status": "received"}
        assert api.post(path, content=raw, headers=headers).json() == {"status": "ignored"}
        account = api.get("/api/v1/salary-account").json()
        assert account["account"]["account_number"] == number
        assert api.post("/api/v1/salary-account", json={"first_name": "Fixture", "last_name": "Customer"}).json() == account
        assert len(posts) == 1
        with Session(app.state.engine) as session:
            assert session.get_one(FlutterwaveSalaryAccount, owner).provider_reference == "URF-fixture"


def test_salary_setup_preserves_owner_reference_and_refuses_shared_provider_number():
    import json

    database = os.environ.get("TEST_DATABASE_URL", "")
    if "paysplit_assessment" not in database:
        pytest.skip("Requires disposable assessment PostgreSQL")

    first, second = uuid4(), uuid4()
    number = f"{first.int % 10**10:010d}"
    settings = Settings(
        _env_file=None, database_url=database, flutterwave_test_secret_key="FLWSECK_TEST-fixture",
        flutterwave_test_account_mode="dedicated",
        flutterwave_test_bvn="00000000000",
    )
    app = create_app(settings)
    identity = AuthenticatedUser(first, "first@example.test", True)
    app.dependency_overrides[get_current_user] = lambda: identity
    posts = []

    def gateway(request):
        if request.method == "POST":
            body = json.loads(request.content)
            posts.append(body)
            if len(posts) == 1:
                return httpx.Response(422)
            order = "URF-first" if body["email"] == "first@example.test" else "URF-second"
        else:
            assert request.url.path.endswith("/URF-second")
            order = "URF-second"
        return httpx.Response(200, json={"status": "success", "data": {
            "account_number": number, "bank_name": "Fixture Bank", "order_ref": order,
            "note": "Please make a bank transfer to an unrelated label",
        }})

    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(gateway)) as client:
        app.state.flutterwave_client = client
        with Session(app.state.engine) as session, session.begin():
            session.add_all([Profile(id=user_id, financially_eligible=True) for user_id in (first, second)])
        path = "/api/v1/salary-account"
        first_name = {"first_name": "First", "last_name": "Fixture"}
        assert api.post(path, json=first_name).status_code == 502
        created = api.post(path, json=first_name)
        assert created.status_code == 200
        assert created.json()["account"]["account_name"] is None
        identity = AuthenticatedUser(second, "second@example.test", True)
        for _ in range(2):
            duplicate = api.post(path, json={"first_name": "Second", "last_name": "Fixture"})
            assert duplicate.status_code == 409
            assert "already assigned" in duplicate.json()["detail"]
        assert api.get(path).json()["account"] is None

    assert len(posts) == 3
    assert posts[0]["tx_ref"] == posts[1]["tx_ref"] != posts[2]["tx_ref"]
    assert [(p["firstname"], p["email"]) for p in posts] == [
        ("First", "first@example.test"), ("First", "first@example.test"), ("Second", "second@example.test"),
    ]
    assert len({p["bvn"] for p in posts}) == 1


@pytest.mark.parametrize("configured_override", [False, True])
def test_shared_collection_credits_two_employees_by_intent(configured_override, request):
    import hashlib
    import hmac
    import json

    database = os.environ.get("TEST_DATABASE_URL", "")
    if "paysplit_assessment" not in database:
        pytest.skip("Requires disposable assessment PostgreSQL")
    owners = [uuid4(), uuid4()]
    actor = uuid4()
    number = f"{actor.int % 10**10:010d}"
    settings = Settings(
        _env_file=None, database_url=database, admin_user_ids={actor},
        flutterwave_test_secret_key="FLWSECK_TEST-fixture", flutterwave_test_bvn="00000000000",
        flutterwave_test_collection_account=number if configured_override else None,
        flutterwave_return_origin="http://127.0.0.1:5173", frontend_origins=["http://127.0.0.1:5173"],
        flutterwave_webhook_secret="flutterwave-test-webhook",
        dojah_sandbox_app_id="app", dojah_sandbox_public_key="public",
        dojah_sandbox_widget_id="widget", dojah_webhook_secret="dojah-fixture",
    )
    app = create_app(settings)
    identity = AuthenticatedUser(actor, "admin@example.test", True)
    app.dependency_overrides[get_current_user] = lambda: identity
    verified = {}
    account_requests = []
    beneficiaries = []
    beneficiary_rules = []

    def gateway(request):
        if request.method == "POST":
            payload = json.loads(request.content)
            if request.url.path.endswith("/virtual-account-numbers"):
                assert payload["tx_ref"].startswith("PSSHARED-")
                account_requests.append(payload["tx_ref"])
                return httpx.Response(200, json={"status": "success", "data": {
                    "account_number": number, "bank_name": "Mock Bank", "order_ref": "URF-shared",
                }})
            assert request.url.path.endswith("/payments")
            with Session(app.state.engine) as db:
                intent = db.get_one(FlutterwavePayment, payload["tx_ref"])
                assert intent.account_number == number
                assert intent.owner_id in owners
            return httpx.Response(200, json={"status": "success", "data": {"link": "https://checkout.flutterwave.com/test"}})
        transaction = int(request.url.path.split("/")[-2])
        return httpx.Response(200, json={"status": "success", "data": verified[transaction]})

    with TestClient(app) as api, httpx.Client(transport=httpx.MockTransport(gateway)) as client:
        app.state.flutterwave_client = client
        if not configured_override:
            engine = app.state.engine

            def remove_fixture_collection():
                with engine.begin() as db:
                    db.execute(delete(FlutterwaveTestCollection).where(
                        FlutterwaveTestCollection.provider_reference == "URF-shared",
                    ))

            remove_fixture_collection()
            request.addfinalizer(remove_fixture_collection)
        ready = api.get("/api/v1/ready")
        assert ready.headers["X-PaySplit-Salary-Setup"] == "shared"
        assert ready.headers["X-PaySplit-Shared-Account-Source"] == ("configured" if configured_override else "awaiting-setup")
        with Session(app.state.engine) as db, db.begin():
            db.add(Profile(id=actor))
            db.flush()
            db.add(FlutterwaveSalaryAccount(owner_id=actor, reference=str(actor), account_number=number,
                                            bank_name="Mock Bank", account_name="Private assigned label"))
        for index, owner in enumerate(owners, 1):
            identity = AuthenticatedUser(owner, f"employee{index}@example.test", True)
            setup_path = "/api/v1/salary-account"
            assert api.post(setup_path, json={}).status_code == 403
            attempt = api.post("/api/v1/identity-verification/attempts").json()
            event = {"reference_id": attempt["reference_id"], "widget_id": "widget", "status": True,
                     "verification_status": "Completed", "id_type": "BVN", "data": {
                         "countries": {"status": True, "data": {"country": "Nigeria"}},
                         "government_data": {"status": True, "data": {"bvn": {"first_name": "Fixture"}}},
                         "selfie": {"status": True},
                     }}
            raw = json.dumps(event).encode()
            signature = hmac.new(b"dojah-fixture", raw, hashlib.sha256).hexdigest()
            assert api.post("/api/v1/webhooks/dojah", content=raw,
                            headers={"x-dojah-signature": signature}).json() == {"status": "received"}
            before = api.get(setup_path).json()
            assert before["status"] == "not_started" and before["setup_mode"] == "shared"
            assert before["account"] is None and before["shared_collection_account"] is None
            employee = identity
            identity = AuthenticatedUser(actor, "admin@example.test", True)
            admin_path = f"/api/v1/admin/users/{owner}"
            before_admin = api.get(admin_path).json()
            assert before_admin["user"]["salary_checkout_enabled"] is False
            assert api.post(admin_path + "/flutterwave-checkout", json={"amount_kobo": 10000}).status_code == 409
            identity = employee
            first_setup = api.post(setup_path, json={})
            assert first_setup.status_code == 200
            assert first_setup.json()["status"] == "ready" and first_setup.json()["account"] is None
            assert first_setup.json()["shared_collection_account"]["account_number"] == number
            assert first_setup.json() == api.get(setup_path).json() == api.post(setup_path, json={}).json()
            beneficiary = api.post("/api/v1/beneficiaries", json={"name": f"Recipient {index}", "category": "Bills",
                "bank_name": "Fixture Bank", "account_number": "0123456789"})
            assert beneficiary.status_code == 201
            beneficiaries.append(beneficiary.json()["id"])
            if index == 1:
                wallet = api.post("/api/v1/wallets", json={"name": "First wallet", "category": "Savings"}).json()
                assert api.post("/api/v1/split-rules", json={"name": "Quarter salary", "wallet_id": wallet["id"],
                    "priority": 1, "percentage_bps": 2500, "confirm_activation": True}).status_code == 201
            rule = api.post("/api/v1/split-rules", json={"name": "Beneficiary allocation", "beneficiary_id": beneficiaries[-1],
                "priority": 2, "fixed_kobo": index * 2500, "confirm_activation": True})
            assert rule.status_code == 201
            beneficiary_rules.append(rule.json()["id"])
            if index == 2:
                assert api.put(f"/api/v1/split-rules/{beneficiary_rules[-1]}/status", json={"status": "paused"}).status_code == 200
        identity = AuthenticatedUser(actor, "admin@example.test", True)
        bodies = []
        for index, owner in enumerate(owners, 1):
            response = api.post(f"/api/v1/admin/users/{owner}/flutterwave-checkout",
                                json={"amount_kobo": index * 10000})
            assert response.status_code == 200
            reference = response.json()["reference"]
            transaction = owner.int % (2**63 - 1) or 1
            verified[transaction] = {"id": transaction, "tx_ref": reference, "status": "successful", "amount": index * 100,
                                     "currency": "NGN", "payment_type": "bank_transfer", "meta": {"virtualaccountnumber": number}}
            bodies.append({"reference": reference, "transaction_id": transaction})
        assert bodies[0]["reference"] != bodies[1]["reference"]

        confirm = "/api/v1/admin/flutterwave/confirm"
        reused_transaction = {**bodies[1], "transaction_id": bodies[0]["transaction_id"]}
        assert api.post(confirm, json=reused_transaction).status_code == 409
        webhook = "/api/v1/webhooks/flutterwave"
        headers = {"verif-hash": "flutterwave-test-webhook"}
        event = {"event": "charge.completed", "data": {"id": bodies[0]["transaction_id"],
                 "status": "successful", "tx_ref": bodies[0]["reference"]}}
        first_credit = api.post(webhook, json=event, headers=headers)
        assert first_credit.status_code == 200 and first_credit.json()["run_id"]
        assert api.post(webhook, json=event, headers=headers).json() == first_credit.json()
        identity = AuthenticatedUser(owners[1], "employee2@example.test", True)
        assert api.get("/api/v1/salary-credits").json() == []
        assert api.get("/api/v1/split-runs").json() == []
        identity = AuthenticatedUser(actor, "admin@example.test", True)
        assert api.post(confirm, json=bodies[0]).json() == first_credit.json()
        # Simulate contradictory provider evidence to exercise the database uniqueness guard.
        verified[bodies[0]["transaction_id"]] = {**verified[bodies[1]["transaction_id"]], "id": bodies[0]["transaction_id"]}
        rejected = api.post(confirm, json=reused_transaction)
        assert rejected.status_code == 409 and "already funded" in rejected.json()["detail"]
        second_credit = api.post(confirm, json=bodies[1])
        assert second_credit.status_code == 200 and second_credit.json()["run_id"] is None
        assert api.post(confirm, json=bodies[1]).json() == second_credit.json()
        report = api.get(f"/api/v1/admin/users/{owners[0]}").json()
        assert report["user"]["salary_checkout_enabled"] is True
        assert report["salary_accounts"][-1]["shared"] is True
        assert report["salary_accounts"][-1]["account_last_four"] == number[-4:]
        payin, = report["payins"]
        assert payin["owner_id"] == str(owners[0])
        assert payin["reference"] == bodies[0]["reference"]
        assert payin["provider_transaction_id"] == str(bodies[0]["transaction_id"])
        assert payin["amount_kobo"] == 10000
        assert payin["run"]["overall_status"] == "Successful"
        assert payin["run"]["beneficiary_transferred_kobo"] == 2500
        waiting, = api.get(f"/api/v1/admin/users/{owners[1]}").json()["payins"]
        assert waiting["split_status"] == "not_run" and waiting["run"] is None
        for index, owner in enumerate(owners, 1):
            identity = AuthenticatedUser(owner, f"employee{index}@example.test", True)
            setup = api.get("/api/v1/salary-account").json()
            assert setup["account"] is None
            assert setup["shared_collection_account"] == {"account_number": number, "currency": "NGN", "bank_name": "Mock Bank", "account_name": None}
            assert api.post("/api/v1/salary-account", json={"first_name": "Test", "last_name": "Employee"}).json() == setup
            balance_path = "/api/v1/salary-balance"
            assert api.get(balance_path).json()["balance_kobo"] == (5000 if index == 1 else 20000)
            if index == 1:
                run, = api.get("/api/v1/split-runs").json()
                assert (run["trigger"], run["wallet_posted_kobo"], run["salary_unallocated_kobo"]) == ("automatic", 2500, 5000)
            else:
                assert api.get("/api/v1/split-runs").json() == []
                assert api.put(f"/api/v1/split-rules/{beneficiary_rules[1]}/status",
                               json={"status": "active", "confirm_activation": True}).status_code == 200
                credit, = api.get("/api/v1/salary-credits").json()
                cycle = {"pay_cycle": credit["pay_cycle"]}
                preview = api.post("/api/v1/split-runs/preview", json=cycle)
                assert preview.status_code == 200 and preview.json()["allocations"][0]["projected_kobo"] == 5000
                confirmation = {**cycle, "preview_id": preview.json()["preview_id"]}
                with ThreadPoolExecutor(max_workers=2) as pool:
                    runs = list(pool.map(lambda _: api.post("/api/v1/split-runs", json=confirmation), range(2)))
                assert all(response.status_code == 200 for response in runs)
                run = runs[0].json()
                assert runs[1].json() == run
                assert (run["trigger"], run["salary_unallocated_kobo"]) == ("manual", 15000)
                assert api.get(balance_path).json()["balance_kobo"] == 15000
            assert run["overall_status"] == "Successful"
            assert run["beneficiary_transferred_kobo"] == index * 2500
            assert run["simulated_beneficiary_kobo"] == 0
            assert api.get(f"/api/v1/split-runs/{run['id']}").json() == run
            outcome, = [row for row in run["outcomes"] if row["destination_type"] == "beneficiary"]
            assert outcome["payout_status"] == "succeeded"
            payout, = [row for row in api.get("/api/v1/transaction-history").json() if row["destination_type"] == "beneficiary"]
            assert (payout["id"], payout["status"], payout["reference"], payout["provider_reference"]) == (
                outcome["transaction_id"], "payout_succeeded", outcome["payout_reference"], None,
            )
            assert payout["destination_name"] == f"Recipient {index}"

        identity = AuthenticatedUser(owners[0], "employee1@example.test", True)
        transfers = f"/api/v1/beneficiaries/{beneficiaries[0]}/transfers"
        request_body = {"request_id": str(uuid4()), "amount_kobo": 1000}
        with ThreadPoolExecutor(max_workers=2) as pool:
            sends = list(pool.map(lambda _: api.post(transfers, json=request_body), range(2)))
        assert all(response.status_code == 200 for response in sends)
        assert sends[0].json() == sends[1].json() == api.post(transfers, json=request_body).json()
        assert api.post(transfers, json={**request_body, "amount_kobo": 1001}).status_code == 409
        movement_id = sends[0].json()["transaction_id"]
        transfer, = [row for row in api.get("/api/v1/transaction-history").json() if row["id"] == movement_id]
        assert (transfer["status"], transfer["amount_kobo"], transfer["destination_name"], transfer["source_name"]) == (
            "payout_succeeded", 1000, "Recipient 1", "Salary balance",
        )
        assert api.get(balance_path).json()["balance_kobo"] == 4000
        rejected = api.post(transfers, json={"request_id": str(uuid4()), "amount_kobo": 4001})
        assert rejected.status_code == 409 and "Insufficient salary balance" in rejected.json()["detail"]
        assert api.get(balance_path).json()["balance_kobo"] == 4000
        assert len([row for row in api.get("/api/v1/transaction-history").json() if row["destination_type"] == "beneficiary"]) == 2
        settings.flutterwave_mode = "live"
        assert api.post(transfers, json={"request_id": str(uuid4()), "amount_kobo": 1000}).status_code == 503
        settings.flutterwave_mode = "test"
        assert api.get(balance_path).json()["balance_kobo"] == 4000
        with Session(app.state.engine) as db:
            for index, owner in enumerate(owners, 1):
                assert db.scalar(select(func.count()).select_from(SalaryCredit).where(SalaryCredit.owner_id == owner)) == 1
                assert db.scalar(select(func.count()).select_from(SplitRun).where(SplitRun.owner_id == owner)) == 1
                assert db.get(FlutterwaveSalaryAccount, owner) is None
                settlements = db.execute(select(Settlement.status, LedgerMovement.amount_kobo, LedgerMovement.kind)
                    .join(LedgerMovement, LedgerMovement.id == Settlement.movement_id).where(Settlement.owner_id == owner)).all()
                assert sorted(amount for status, amount, kind in settlements if status == "succeeded" and kind == "payout_reserve") == (
                    [1000, 2500] if index == 1 else [5000]
                )
        assert len(account_requests) == (0 if configured_override else 1)
        assert api.get("/api/v1/ready").headers["X-PaySplit-Shared-Account-Source"] == (
            "configured" if configured_override else "provider"
        )
