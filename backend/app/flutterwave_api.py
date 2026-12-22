import hmac
import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .admin_api import PayInRequest, _current_pay_cycle, require_admin
from .api import Database, User
from .flutterwave import confirmation_issue
from .flutterwave_accounts import provider, read_shared_collection, shared_collection_for_employee
from .ledger import ExecutionError, _lock_profile, execute_split, record_confirmed_salary
from .ledger_models import SalaryCredit, SplitRun
from .models import SplitRule
from .paystack import ProviderError
from .provider_models import FlutterwavePayment, FlutterwaveSalaryAccount

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)


def payment_result(session: Database, pending: FlutterwavePayment, *, attempt_split: bool, test_mode: bool):
    run = session.scalar(select(SplitRun).where(SplitRun.salary_credit_id == pending.credit_id))
    if run:
        pending.split_error = None
    elif attempt_split:
        try:
            with session.begin_nested():
                run = execute_split(session, pending.owner_id, pending.pay_cycle, trigger="automatic", test_mode=test_mode)
        except ExecutionError as exc:
            pending.split_error = str(exc)[:250]
        except Exception as exc:
            logger.warning("Automatic salary split failed (%s)", type(exc).__name__)
            pending.split_error = "Automatic split could not be completed. Try Run Now for this pay cycle."
        else:
            pending.split_error = None
    result = {"credit_id": pending.credit_id, "run_id": run.id if run else None, "split_error": pending.split_error}
    session.commit()
    return result


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: Annotated[str, StringConstraints(pattern=r"^PSCHECK-[a-f0-9]{32}$")]
    transaction_id: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]


def lock_eligible(session, owner):
    profile = _lock_profile(session, owner)
    if not profile.financially_eligible:
        raise ExecutionError(403, "This user is not eligible to receive salary.")
    return profile


@router.post("/admin/users/{owner_id}/flutterwave-checkout", dependencies=[Depends(require_admin)])
def checkout(owner_id: UUID, payload: PayInRequest, request: Request, user: User, session: Database):
    settings = request.app.state.settings
    test_mode = settings.flutterwave_mode == "test"
    if not test_mode and not settings.flutterwave_live_checkout_enabled:
        raise HTTPException(503, "Flutterwave live checkout is disabled.")
    if not settings.flutterwave_return_origin:
        raise HTTPException(503, "Configure the Flutterwave return origin.")
    cycle = payload.pay_cycle or _current_pay_cycle()
    try:
        client = provider(request)
        profile = lock_eligible(session, owner_id)
        if not profile.notification_email:
            raise ExecutionError(409, "The employee needs a confirmed email before paying salary.")
        email = profile.notification_email
        if session.scalar(select(SalaryCredit.id).where(SalaryCredit.owner_id == owner_id, SalaryCredit.pay_cycle == cycle)):
            raise ExecutionError(409, "Salary is already recorded for this pay cycle.")
        pending = session.scalar(select(FlutterwavePayment).where(
            FlutterwavePayment.owner_id == owner_id, FlutterwavePayment.pay_cycle == cycle,
        ))
        if settings.uses_shared_flutterwave_collection:
            collection = shared_collection_for_employee(session, profile, read_shared_collection(settings, session))
            if not collection:
                raise ExecutionError(409, "Complete shared Flutterwave Test Mode salary setup before paying salary.")
            collection_account = collection["account_number"]
        else:
            wallet = session.get(FlutterwaveSalaryAccount, owner_id)
            if not wallet or not wallet.account_number or wallet.test_mode != test_mode:
                raise ExecutionError(409, "Complete Flutterwave Salary Setup before paying salary.")
            collection_account = wallet.account_number
        if pending is None:
            pending = FlutterwavePayment(
                reference="PSCHECK-" + uuid4().hex, owner_id=owner_id, actor_id=user.id,
                account_number=collection_account, amount_kobo=payload.amount_kobo, currency="NGN", pay_cycle=cycle, test_mode=test_mode,
            )
            session.add(pending)
        elif pending.test_mode != test_mode or pending.amount_kobo != payload.amount_kobo:
            raise ExecutionError(409, "A different salary checkout already exists for this pay cycle.")
        reference = pending.reference
        session.commit()
        pending = session.scalar(select(FlutterwavePayment).where(
            FlutterwavePayment.reference == reference,
        ).with_for_update())
        if not pending.checkout_url:
            pending.checkout_url = client.checkout(pending, email, settings.flutterwave_return_origin)
        result = {"reference": reference, "checkout_url": pending.checkout_url}
        session.commit()
        return result
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from None
    except ExecutionError as exc:
        raise HTTPException(exc.status, str(exc)) from None


def confirm_payment(body: Confirmation, request: Request, session: Database):
    pending = session.get(FlutterwavePayment, body.reference)
    settings = request.app.state.settings
    test_mode = settings.flutterwave_mode == "test"
    if not pending or pending.test_mode != test_mode:
        raise HTTPException(404, "Pending salary payment not found.")
    try:
        lock_eligible(session, pending.owner_id)
        pending = session.scalar(select(FlutterwavePayment).where(
            FlutterwavePayment.reference == body.reference,
        ).with_for_update().execution_options(populate_existing=True))
        if pending.credit_id:
            if pending.provider_transaction_id != body.transaction_id:
                raise ExecutionError(409, "A different Flutterwave transaction already funded this salary.")
            return payment_result(session, pending, attempt_split=pending.split_error is not None,
                                  test_mode=settings.uses_flutterwave_test_mode)
        verified = provider(request).verify(body.transaction_id)
        problem = confirmation_issue(pending, verified, body.transaction_id)
        if problem:
            raise ExecutionError(409, problem)
        pending.provider_transaction_id = body.transaction_id
        session.flush()
        has_rules = session.scalar(select(SplitRule.id).where(
            SplitRule.owner_id == pending.owner_id, SplitRule.status == "active",
        ).limit(1)) is not None
        prefix = "flutterwave-test:" if test_mode else "flutterwave:"
        credit, _, _ = record_confirmed_salary(
            session, pending.owner_id, prefix + pending.reference,
            pending.pay_cycle, pending.amount_kobo, automatic=False, recorded_by=pending.actor_id,
        )
        pending.credit_id = credit.id
        return payment_result(session, pending, attempt_split=has_rules, test_mode=settings.uses_flutterwave_test_mode)
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "flutterwave_payments_provider_transaction_id_key":
            raise HTTPException(409, "This Flutterwave transaction already funded a salary.") from None
        raise
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from None
    except ExecutionError as exc:
        session.rollback()
        raise HTTPException(exc.status, str(exc)) from None



@router.post("/admin/flutterwave/confirm", dependencies=[Depends(require_admin)])
def confirm(body: Confirmation, request: Request, session: Database):
    return confirm_payment(body, request, session)


def verify_webhook(request: Request):
    secret = request.app.state.settings.flutterwave_webhook_secret
    if not secret:
        raise HTTPException(503, "Flutterwave webhooks are not configured.")
    supplied = request.headers.get("verif-hash", "").encode()
    if not hmac.compare_digest(supplied, secret.get_secret_value().encode()):
        raise HTTPException(401, "Invalid Flutterwave webhook signature.")


@router.post("/webhooks/flutterwave", dependencies=[Depends(verify_webhook)])
def webhook(payload: dict, request: Request, session: Database):
    data = payload.get("data")
    if payload.get("event") != "charge.completed" or not isinstance(data, dict):
        return {"status": "ignored"}
    if data.get("status") != "successful":
        return {"status": "ignored"}
    try:
        body = Confirmation(reference=data.get("tx_ref"), transaction_id=data.get("id"))
    except ValidationError:
        return {"status": "ignored"}
    try:
        return confirm_payment(body, request, session)
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"status": "ignored"}
        raise
