import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.auth import get_auth_client
from app.config import Settings
from app.main import create_app
from app.models import Beneficiary, Profile, SplitRule, Wallet


@pytest.fixture
def users():
    return {"alice-token": uuid4(), "bob-token": uuid4()}


@pytest.fixture
def auth_http(users):
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == "https://test-project.supabase.co/auth/v1/user"
        assert request.headers["apikey"] == "test-publishable-key"
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if token == "outage-token":
            raise httpx.ConnectError("Simulated auth outage", request=request)
        if token == "no-user-token":
            return httpx.Response(200, json={"id": "invalid"})
        if token not in users:
            return httpx.Response(401)
        return httpx.Response(200, json={
            "id": str(users[token]), "email": f"{token}@example.test", "email_confirmed_at": "2026-12-01T12:00:00Z",
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        yield client


def make_client(auth_http, database_url=None, **provider_settings):
    settings = Settings(
        _env_file=None,
        app_env="development",
        database_url=database_url,
        supabase_url="https://test-project.supabase.co",
        supabase_publishable_key="test-publishable-key",
        frontend_origins=["http://localhost:5173"],
        **provider_settings,
    )
    app = create_app(settings)
    app.dependency_overrides[get_auth_client] = lambda: auth_http
    return app


@pytest.fixture
def api_client(auth_http):
    with TestClient(make_client(auth_http)) as client:
        yield client


@pytest.fixture
def postgres_client(auth_http, users):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated, disposable PostgreSQL test database")

    app = make_client(auth_http, database_url)
    with TestClient(app) as client:
        assert client.get("/api/v1/ready").status_code == 200, "Apply Alembic migrations to TEST_DATABASE_URL first"
        try:
            yield client
        finally:
            with Session(app.state.engine) as session:
                session.execute(delete(SplitRule).where(SplitRule.owner_id.in_(users.values())))
                session.execute(delete(Beneficiary).where(Beneficiary.owner_id.in_(users.values())))
                session.execute(delete(Wallet).where(Wallet.owner_id.in_(users.values())))
                session.execute(delete(Profile).where(Profile.id.in_(users.values())))
                session.commit()


@pytest.fixture
def postgres_ledger_client(auth_http):
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated, disposable PostgreSQL test database")
    with TestClient(make_client(auth_http, database_url)) as client:
        assert client.get("/api/v1/ready").status_code == 200, "Apply Alembic migrations to TEST_DATABASE_URL first"
        # Ledger fixtures use fresh UUIDs. Posted rows are retained in the disposable database.
        yield client
