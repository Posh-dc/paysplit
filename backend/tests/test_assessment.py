from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_legacy_deposits_are_unavailable_in_normal_and_assessment_modes():
    normal = Settings(_env_file=None)
    assessment = Settings(
        _env_file=None,
        app_env="assessment",
        assessment_database_url="postgresql://fixture@127.0.0.1:1/paysplit_assessment_unused",
        assessment_accounts={"0000000001": {
            "owner_id": "00000000-0000-4000-8000-000000000001",
            "recipient": "fixture@example.test",
        }},
    )
    for settings in (normal, assessment):
        with TestClient(create_app(settings)) as api:
            assert api.post("/api/v1/assessment/deposits", json={}).status_code == 404
            assert api.post("/api/v1/admin/users/00000000-0000-4000-8000-000000000001/salary-payins", json={}).status_code == 404
