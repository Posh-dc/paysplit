import pytest

PAYDAY = "/api/v1/me/payday"
ALICE = {"Authorization": "Bearer alice-token"}
BOB = {"Authorization": "Bearer bob-token"}


def test_payday_is_private_and_does_not_fund_a_split(postgres_client):
    api = postgres_client
    assert api.get(PAYDAY).status_code == 401
    assert api.put(PAYDAY, json={"expected_payday": 31}).status_code == 401
    assert api.get(PAYDAY, headers=ALICE).json() == {"expected_payday": None}
    for day in (31, 1):
        result = api.put(PAYDAY, headers=ALICE, json={"expected_payday": day})
        assert result.status_code == 200, result.text
        assert api.get(PAYDAY, headers=ALICE).json() == {"expected_payday": day}
    assert api.get(PAYDAY, headers=BOB).json() == {"expected_payday": None}
    assert api.get("/api/v1/salary-credits", headers=ALICE).json() == []
    run = api.post("/api/v1/split-runs", headers=ALICE, json={"pay_cycle": "2026-12-01"})
    assert run.status_code == 404 and "No confirmed salary credit" in run.json()["detail"]
    assert api.put(PAYDAY, headers=ALICE, json={"expected_payday": None}).json() == {"expected_payday": None}


@pytest.mark.parametrize("day", [0, 32, 2.5, "31", True])
def test_payday_rejects_invalid_values(postgres_client, day):
    response = postgres_client.put(PAYDAY, headers=ALICE, json={"expected_payday": day})
    assert response.status_code == 422
