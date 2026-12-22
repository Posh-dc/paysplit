"""Local demo-only salary deposit simulation.

This router is registered by `main.py` only when `Settings.demo_mode` is true,
which in turn is only accepted when `APP_ENV=development` (see `config.py`).
It must never be reachable on the hosted API.

The endpoint lets an authorized demo operator (the same Supabase-authenticated,
backend-allowlisted identity used for `/admin/*`) credit a demo user's salary
account without any call to HePaid, Paystack, or any other payment provider.
It reuses the exact ledger and split engine a real provider-confirmed webhook
would use (`record_confirmed_salary` in `ledger.py`), so the resulting salary
credit, wallet allocations, remaining balance, and transaction history are
produced by the same code path the hosted API relies on for a real deposit.
It does not and cannot stand in for a provider-confirmed incoming credit:
the hosted webhook in `hepaid_api.py` still requires a signed, independently
verified HePaid event before it will record a salary credit.

The deposit reference is derived deterministically from the owner and pay
cycle (`demo:{owner_id}:{pay_cycle}`), matching the one-credit-per-owner-per-
cycle constraint already enforced in `ledger.py`. Resubmitting the same
owner, amount, and cycle therefore replays the existing credit and split run
instead of creating a second one.
"""

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .admin_api import require_admin
from .api import Database, User
from .execution_api import RunRead, read_run
from .ledger import ExecutionError, _lock_profile, record_confirmed_salary
from .models import MAX_TARGET_KOBO, Profile

router = APIRouter(prefix="/api/v1/demo", tags=["local demo"], dependencies=[Depends(require_admin)])

LAGOS = ZoneInfo("Africa/Lagos")


class DemoDepositRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_kobo: Annotated[int, Field(strict=True, ge=1, le=MAX_TARGET_KOBO)]


class DemoDepositResponse(BaseModel):
    simulated: bool = True
    reference: str
    pay_cycle: date
    salary_kobo: int
    run: RunRead | None
    run_error: str | None


def _demo_pay_cycle() -> date:
    return datetime.now(LAGOS).date().replace(day=1)


@router.get("/session")
def demo_session(user: User, session: Database) -> dict[str, bool]:
    profile = session.get(Profile, user.id)
    return {"eligible": bool(profile and profile.financially_eligible)}


@router.post("/salary-deposits", response_model=DemoDepositResponse)
def simulate_salary_deposit(payload: DemoDepositRequest, user: User, session: Database) -> DemoDepositResponse:
    """Post a synthetic credit for the signed-in, eligible demo operator."""
    pay_cycle = _demo_pay_cycle()
    reference = f"demo:{user.id}:{pay_cycle.isoformat()}"
    try:
        if not _lock_profile(session, user.id).financially_eligible:
            raise ExecutionError(403, "Set up the local demo profile before simulating a salary.")
        credit, run, run_error = record_confirmed_salary(
            session, user.id, reference, pay_cycle, payload.amount_kobo,
        )
        session.commit()
    except ExecutionError as exc:
        raise HTTPException(exc.status, str(exc)) from None

    return DemoDepositResponse(
        reference=credit.reference, pay_cycle=credit.pay_cycle, salary_kobo=payload.amount_kobo,
        run=read_run(session, run) if run else None, run_error=run_error,
    )
