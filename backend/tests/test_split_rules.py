from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.models import Profile

from test_wallets import bearer

BENEFICIARIES = "/api/v1/beneficiaries"
RULES = "/api/v1/split-rules"
WALLETS = "/api/v1/wallets"
ALICE = bearer()
BOB = bearer("bob-token")
BENEFICIARY = {
    "name": "Fictional rent recipient",
    "bank_name": "Demo Lagos Bank",
    "category": "Bills",
    "account_number": "0000007821",
}


def create(client, path, payload, headers=ALICE):
    response = client.post(path, headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def wallet(client, headers=ALICE):
    return create(client, WALLETS, {"name": "Savings", "category": "Savings"}, headers)["id"]


def test_activation_requires_eligibility_and_explicit_confirmation(postgres_client, users):
    first_wallet = wallet(postgres_client)
    draft = rule(postgres_client, wallet_id=first_wallet, fixed_kobo=100)
    assert draft["status"] == "draft"
    path = RULES + "/" + draft["id"]
    assert postgres_client.put(
        path + "/status", headers=ALICE, json={"status": "active", "confirm_activation": True}
    ).status_code == 403
    payload = {"name": "First wallet", "wallet_id": first_wallet, "priority": 1, "fixed_kobo": 100}
    assert postgres_client.put(path, headers=ALICE, json={**payload, "confirm_activation": True}).status_code == 403
    with Session(postgres_client.app.state.engine) as session, session.begin():
        session.get_one(Profile, users["alice-token"]).financially_eligible = True
    assert postgres_client.put(path + "/status", headers=ALICE, json={"status": "active"}).status_code == 409
    assert postgres_client.put(path, headers=ALICE, json=payload).json()["status"] == "draft"
    assert postgres_client.put(path, headers=ALICE, json={**payload, "confirm_activation": True}).json()["status"] == "active"
    second_wallet = create(postgres_client, WALLETS, {"name": "Eligible wallet", "category": "Savings"})["id"]
    active = rule(postgres_client, wallet_id=second_wallet, percentage_bps=2500, confirm_activation=True)
    assert active["status"] == "active"
    third_wallet = create(postgres_client, WALLETS, {"name": "Second draft", "category": "Savings"})["id"]
    assert rule(postgres_client, wallet_id=third_wallet, fixed_kobo=100)["status"] == "draft"


def rule(client, priority=1, **fields):
    return create(client, RULES, {"name": "Draft allocation", "priority": priority, **fields})


def estimate(client, salary, rules, headers=ALICE):
    return client.post(
        RULES + "/preview", headers=headers,
        json={"salary_kobo": salary, "rule_ids": [item["id"] for item in rules]},
    )


@pytest.mark.parametrize("path", [BENEFICIARIES, RULES])
def test_split_setup_requires_authentication(api_client, path):
    assert api_client.get(path).status_code == 401
    assert api_client.post(path, json={}).status_code == 401


def test_beneficiary_is_masked_and_owner_scoped(postgres_client):
    invalid = postgres_client.post(
        BENEFICIARIES, headers=ALICE, json={**BENEFICIARY, "account_number": "987654321"}
    )
    assert invalid.status_code == 422
    assert "987654321" not in invalid.text

    record = create(postgres_client, BENEFICIARIES, BENEFICIARY)
    assert record["account_last_four"] == "7821"
    assert "account_number" not in record
    path = BENEFICIARIES + "/" + record["id"]
    assert postgres_client.get(BENEFICIARIES, headers=BOB).json() == []
    assert postgres_client.get(path, headers=BOB).status_code == 404
    assert postgres_client.put(path, headers=BOB, json=BENEFICIARY).status_code == 404

    changes = {key: value for key, value in BENEFICIARY.items() if key != "account_number"}
    changes["name"] = "Updated fictional name"
    modified = postgres_client.put(path, headers=ALICE, json=changes)
    assert modified.status_code == 200
    assert modified.json()["name"] == changes["name"]
    assert modified.json()["account_last_four"] == "7821"


def test_cross_user_rules_and_preview(postgres_client):
    alice_wallet = wallet(postgres_client)
    alice_beneficiary = create(postgres_client, BENEFICIARIES, BENEFICIARY)
    payload = {"name": "Draft", "priority": 1, "fixed_kobo": 100}
    for destination in ({"wallet_id": alice_wallet}, {"beneficiary_id": alice_beneficiary["id"]}):
        assert postgres_client.post(RULES, headers=BOB, json={**payload, **destination}).status_code == 404
    saved = rule(postgres_client, wallet_id=alice_wallet, fixed_kobo=100)
    assert postgres_client.get(RULES, headers=BOB).json() == []
    path = RULES + "/" + saved["id"]
    assert postgres_client.get(path, headers=BOB).status_code == 404
    assert postgres_client.put(path, headers=BOB, json={**payload, "wallet_id": alice_wallet}).status_code == 404
    assert estimate(postgres_client, 1_000, [saved], BOB).status_code == 404


def test_only_one_rule_per_destination_on_create_and_edit(postgres_client):
    wallet_id = wallet(postgres_client)
    beneficiary_id = create(postgres_client, BENEFICIARIES, BENEFICIARY)["id"]
    first = rule(postgres_client, wallet_id=wallet_id, fixed_kobo=200)
    second = rule(postgres_client, beneficiary_id=beneficiary_id, percentage_bps=1500)
    assert first["status"] == second["status"] == "draft"
    payload = {"name": "Duplicate", "priority": 2, "fixed_kobo": 300}
    for destination in ({"wallet_id": wallet_id}, {"beneficiary_id": beneficiary_id}):
        assert postgres_client.post(RULES, headers=ALICE, json={**payload, **destination}).status_code == 409
    path = RULES + "/" + second["id"]
    assert postgres_client.put(path, headers=ALICE, json={**payload, "wallet_id": wallet_id}).status_code == 409
    assert postgres_client.get(path, headers=ALICE).json() == second
    assert postgres_client.put(path + "/status", headers=ALICE, json={"status": "paused"}).json()["status"] == "paused"
    updated = postgres_client.put(path, headers=ALICE, json={**payload, "beneficiary_id": beneficiary_id})
    assert updated.status_code == 200
    assert updated.json()["status"] == "paused"


@pytest.mark.parametrize("changes", [
    {"priority": 0}, {"priority": 11}, {"priority": "2"}, {"status": "active"},
    {"wallet_id": None}, {"beneficiary_id": str(uuid4())},
    {"fixed_kobo": None}, {"fixed_kobo": -1}, {"fixed_kobo": 12.3},
    {"percentage_bps": 10}, {"fixed_kobo": None, "percentage_bps": 10001},
    {"fixed_kobo": None, "percentage_bps": 0},
])
def test_rule_validation(postgres_client, changes):
    response = postgres_client.post(
        RULES, headers=ALICE,
        json={**{"name": "Draft", "priority": 1, "wallet_id": str(uuid4()), "fixed_kobo": 100}, **changes},
    )
    assert response.status_code == 422


def test_rounding_uses_original_salary_and_continues_after_skip(postgres_client):
    first = rule(postgres_client, priority=1, wallet_id=wallet(postgres_client), fixed_kobo=4_000)
    skipped = rule(postgres_client, priority=2, wallet_id=wallet(postgres_client), fixed_kobo=7_000)
    percent = rule(postgres_client, priority=2, wallet_id=wallet(postgres_client), percentage_bps=3_333)
    unselected = rule(postgres_client, priority=1, wallet_id=wallet(postgres_client), fixed_kobo=50)
    selected = [percent, skipped, first]
    response = estimate(postgres_client, 10_003, selected)
    assert response.status_code == 200
    result = response.json()
    rows = result["allocations"]
    assert [row["rule_id"] for row in rows] == [item["id"] for item in [first, skipped, percent]]
    assert [row["requested_kobo"] for row in rows] == [4_000, 7_000, 3_333]
    assert [row["projected_kobo"] for row in rows] == [4_000, 0, 3_333]
    assert rows[1]["status"] == "skipped"
    assert rows[1]["skip_reason"] == "insufficient_funds"
    assert rows[2]["skip_reason"] is None
    assert result["remaining_kobo"] == 2_670
    assert estimate(postgres_client, 10_003, [first, first]).status_code == 422
    assert estimate(postgres_client, -1, [unselected]).status_code == 422


def test_600000_naira_preview_keeps_balances_and_rules_unchanged(postgres_client):
    rules = [
        rule(postgres_client, priority=1, wallet_id=wallet(postgres_client), percentage_bps=1_000),
        rule(postgres_client, priority=2, wallet_id=wallet(postgres_client), fixed_kobo=10_000_000),
        rule(postgres_client, priority=3, wallet_id=wallet(postgres_client), fixed_kobo=5_000_000),
        rule(postgres_client, priority=4, beneficiary_id=create(postgres_client, BENEFICIARIES, BENEFICIARY)["id"], fixed_kobo=20_000_000),
    ]
    initial_wallets = postgres_client.get(WALLETS, headers=ALICE).json()
    result = estimate(postgres_client, 60_000_000, rules)
    assert result.status_code == 200
    body = result.json()
    assert body["currency"] == "NGN"
    assert [row["projected_kobo"] for row in body["allocations"]] == [6_000_000, 10_000_000, 5_000_000, 20_000_000]
    assert body["remaining_kobo"] == 19_000_000
    assert postgres_client.get(WALLETS, headers=ALICE).json() == initial_wallets
    assert postgres_client.get(RULES, headers=ALICE).json() == rules


def test_origins_accept_local_dotenv_format():
    from app.config import Settings

    settings = Settings(
        _env_file=None, frontend_origins="http://localhost:5173, https://app.example.test",
    )
    assert settings.frontend_origins == ["http://localhost:5173", "https://app.example.test"]
