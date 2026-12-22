import pytest

WALLETS = "/api/v1/wallets"
ME = "/api/v1/me"
VALID = {"name": "Emergency fund", "category": "Emergency"}


def bearer(token="alice-token"):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("path, method", [
    (ME, "GET"), (WALLETS, "GET"), (WALLETS, "POST"),
    (f"{WALLETS}/00000000-0000-0000-0000-000000000001", "PUT"),
])
def test_missing_authentication(api_client, path, method):
    response = api_client.request(method, path, json=VALID if method in ("POST", "PUT") else None)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("token", ["invalid-token", "no-user-token"])
def test_invalid_authentication(api_client, token):
    assert api_client.get(WALLETS, headers=bearer(token)).status_code == 401


def test_auth_outage(api_client):
    assert api_client.get(WALLETS, headers=bearer("outage-token")).status_code == 503


def test_health_and_readiness(api_client, monkeypatch):
    monkeypatch.setattr(api_client.app.state, "engine", None)
    assert api_client.get("/health").json() == {"status": "ok"}
    assert api_client.get("/ready").status_code == 503
    assert api_client.get("/docs").status_code == 200


def test_cors_allows_configured_origin_only(api_client):
    headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    allowed = api_client.options(WALLETS, headers={**headers, "Origin": "http://localhost:5173"})
    denied = api_client.options(WALLETS, headers={**headers, "Origin": "https://unlisted.example"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize("changed", [
    {"name": " "}, {"name": "x" * 46}, {"name": "bad\x00name"}, {"category": "Unknown"},
    {"target_kobo": -1}, {"target_kobo": 0}, {"target_kobo": 1.25}, {"target_kobo": "300"},
    {"target_kobo": True}, {"target_kobo": 100_000_000_001}, {"owner_id": "browser-supplied"},
    {"balance_kobo": 1}, {"currency": "USD"}, {"color": "invalid"},
])
def test_create_wallet_rejects_invalid_input(postgres_client, changed):
    response = postgres_client.post(WALLETS, headers=bearer(), json={**VALID, **changed})
    assert response.status_code == 422
    assert postgres_client.get(WALLETS, headers=bearer()).json() == []


def test_create_wallet_and_list_roundtrip(postgres_client, users):
    profile = postgres_client.get(ME, headers=bearer())
    assert profile.status_code == 200
    assert profile.json()["id"] == str(users["alice-token"])
    assert profile.json()["email"] == "alice-token@example.test"

    result = postgres_client.post(WALLETS, headers=bearer(), json={
        **VALID, "name": "  Emergency fund  ", "category": "Education", "target_kobo": 123_456,
        "color": "Purple", "description": " School fees "
    })
    assert result.status_code == 201
    wallet = result.json()
    assert wallet["name"] == "Emergency fund"
    assert wallet["category"] == "Education"
    assert wallet["description"] == "School fees"
    assert wallet["color"] == "Purple"
    assert wallet["target_kobo"] == 123_456
    assert wallet["balance_kobo"] == 0
    assert wallet["currency"] == "NGN"
    assert "owner_id" not in wallet
    assert postgres_client.get(WALLETS, headers=bearer()).json() == [wallet]


def test_two_users_have_isolated_wallets(postgres_client, users):
    alice = bearer()
    bob = bearer("bob-token")
    first = postgres_client.post(WALLETS, headers=alice, json=VALID)
    assert first.status_code == 201
    assert first.json()["target_kobo"] is None
    assert postgres_client.get(WALLETS, headers=bob).json() == []
    forged = postgres_client.post(
        WALLETS, headers=bob, json={**VALID, "owner_id": str(users["alice-token"])}
    )
    assert forged.status_code == 422

    second = postgres_client.post(WALLETS, headers=bob, json={**VALID, "name": "Bob's wallet"})
    assert second.status_code == 201
    assert postgres_client.get(WALLETS, headers=alice).json() == [first.json()]
    assert postgres_client.get(WALLETS, headers=bob).json() == [second.json()]
    assert postgres_client.get(ME, headers=bob).json()["id"] == str(users["bob-token"])


@pytest.mark.parametrize("changed", [
    {"name": " "}, {"category": "Unknown"}, {"target_kobo": -1}, {"color": "invalid"},
    {"balance_kobo": 1}, {"owner_id": "browser-supplied"},
])
def test_update_wallet_rejects_invalid_input(postgres_client, changed):
    wallet = postgres_client.post(WALLETS, headers=bearer(), json=VALID).json()
    response = postgres_client.put(f"{WALLETS}/{wallet['id']}", headers=bearer(), json={**VALID, **changed})
    assert response.status_code == 422
    assert postgres_client.get(WALLETS, headers=bearer()).json() == [wallet]


def test_update_wallet_rejects_other_user(postgres_client):
    wallet = postgres_client.post(WALLETS, headers=bearer(), json=VALID).json()
    response = postgres_client.put(
        f"{WALLETS}/{wallet['id']}", headers=bearer("bob-token"), json={**VALID, "name": "Forbidden"},
    )
    assert response.status_code == 404
    assert postgres_client.get(WALLETS, headers=bearer()).json() == [wallet]
