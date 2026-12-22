from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID
    email: str | None = None
    email_confirmed: bool = False


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def get_auth_client(request: Request) -> httpx.Client:
    return request.app.state.auth_client


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    client: Annotated[httpx.Client, Depends(get_auth_client)],
) -> AuthenticatedUser:
    if credentials is None:
        raise unauthorized("A Supabase access token is required.")

    settings = request.app.state.settings
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(status_code=503, detail="Supabase Auth is not configured.")

    try:
        response = client.get(
            f"{str(settings.supabase_url).rstrip('/')}/auth/v1/user",
            headers={
                "Authorization": f"Bearer {credentials.credentials}",
                "apikey": settings.supabase_publishable_key.get_secret_value(),
            },
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Supabase Auth is unavailable.") from exc

    if response.status_code in {400, 401, 403, 404, 422}:
        raise unauthorized("The Supabase access token is invalid or expired.")
    if response.status_code != 200:
        raise HTTPException(status_code=503, detail="Supabase Auth is unavailable.")

    try:
        data = response.json()
        user_id = UUID(data["id"])
        email = data.get("email")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise unauthorized("Supabase did not return a valid user identity.") from exc

    return AuthenticatedUser(user_id, email if isinstance(email, str) else None, bool(data.get("email_confirmed_at")))
