def test_setup_completion_is_persisted_for_only_the_signed_in_user(postgres_client):
    alice = {"Authorization": "Bearer alice-token"}
    bob = {"Authorization": "Bearer bob-token"}
    assert postgres_client.get("/api/v1/me", headers=alice).json()["setup_completed"] is False
    for _ in range(2):
        assert postgres_client.put("/api/v1/me/setup-completion", headers=alice).status_code == 204
    assert postgres_client.get("/api/v1/me", headers=alice).json()["setup_completed"] is True
    assert postgres_client.get("/api/v1/me", headers=alice).json()["first_rule_created"] is False
    assert postgres_client.get("/api/v1/me", headers=bob).json()["setup_completed"] is False


def test_first_rule_completes_setup_and_deleting_it_keeps_completion(postgres_client):
    alice = {"Authorization": "Bearer alice-token"}
    wallet = postgres_client.post("/api/v1/wallets", headers=alice, json={
        "name": "Completion wallet", "category": "Savings",
    })
    assert wallet.status_code == 201
    assert postgres_client.get("/api/v1/me", headers=alice).json()["setup_completed"] is False
    rule = postgres_client.post("/api/v1/split-rules", headers=alice, json={
        "name": "First rule", "wallet_id": wallet.json()["id"], "fixed_kobo": 100, "priority": 1,
    })
    assert rule.status_code == 201
    assert postgres_client.get("/api/v1/me", headers=alice).json()["first_rule_created"] is True
    assert postgres_client.get("/api/v1/me", headers=alice).json()["setup_completed"] is True
    assert postgres_client.get("/api/v1/me", headers=alice).json()["first_rule_created"] is True
    assert postgres_client.delete("/api/v1/split-rules/" + rule.json()["id"], headers=alice).status_code == 204
    assert postgres_client.get("/api/v1/me", headers=alice).json()["setup_completed"] is True


def test_split_alert_preference_is_saved_and_honored(postgres_client, users):
    from uuid import uuid4

    from sqlalchemy import delete
    from sqlalchemy.orm import Session

    from app.models import Notification
    from app.notifications import record_notification

    alice = {"Authorization": "Bearer alice-token"}
    bob = {"Authorization": "Bearer bob-token"}
    assert postgres_client.get("/api/v1/me/notification-preferences", headers=alice).json() == {
        "split_alerts_enabled": True
    }
    with Session(postgres_client.app.state.engine) as session, session.begin():
        record_notification(session, users["alice-token"], "split_completed", uuid4(), "Split completed", "Your salary split completed.")
        record_notification(session, users["alice-token"], "payout_failed", uuid4(), "Transfer failed", "A transfer failed.")
    assert {row["kind"] for row in postgres_client.get("/api/v1/notifications", headers=alice).json()} == {
        "split_completed", "payout_failed"
    }
    assert postgres_client.put("/api/v1/me/notification-preferences", headers=alice, json={
        "split_alerts_enabled": False
    }).json()["split_alerts_enabled"] is False
    assert postgres_client.get("/api/v1/me/notification-preferences", headers=alice).json()["split_alerts_enabled"] is False
    assert {row["kind"] for row in postgres_client.get("/api/v1/notifications", headers=alice).json()} == {
        "payout_failed"
    }
    assert postgres_client.get("/api/v1/me/notification-preferences", headers=bob).json()["split_alerts_enabled"] is True
    with Session(postgres_client.app.state.engine) as session, session.begin():
        session.execute(delete(Notification).where(Notification.owner_id == users["alice-token"]))
