import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .api import Database, User, ensure_profile
from .notifications import record_notification, remember_notification_email
from .hepaid import HePaid
from .flutterwave_accounts import FlutterwaveDuplicateAccount, prepare_shared_collection, provision_account, read_shared_collection, shared_collection_for_employee, verification_identity
from .ledger import ExecutionError, record_confirmed_salary
from .models import Profile
from .monnify import Monnify
from .paystack import Deposit, Paystack, ProviderError, as_object, pay_cycle
from .provider_models import FlutterwaveSalaryAccount, HePaidSalaryAccount, IdentityAttempt, MonnifySalaryAccount, SalaryAccount

router = APIRouter(prefix="/api/v1", tags=["provider sandbox"])
ATTEMPT_DURATION = timedelta(hours=24)
logger = logging.getLogger("uvicorn.error.paysplit.dojah")


def lock_profile(session, owner_id) -> Profile:
    return session.scalars(select(Profile).where(Profile.id == owner_id).with_for_update()).one()


def current_attempt(session, owner_id):
    return session.scalar(select(IdentityAttempt).where(IdentityAttempt.owner_id == owner_id)
                          .order_by(IdentityAttempt.created_at.desc(), IdentityAttempt.reference.desc()).limit(1))


def identity_status(profile, attempt) -> dict:
    status = attempt.status if attempt else "not_started"
    if status == "pending" and attempt.created_at < datetime.now(UTC) - ATTEMPT_DURATION:
        status = "expired"
    return {"status": status, "financially_eligible": bool(profile and profile.financially_eligible)}


def configured_identity_status(request, profile, attempt):
    settings = request.app.state.settings
    if settings.salary_payment_provider == "flutterwave" and settings.flutterwave_mode == "live":
        widget = settings.dojah_configuration[2]
        if not attempt or attempt.widget_id != widget:
            return {"status": "not_started", "financially_eligible": False}
        result = identity_status(profile, attempt)
        result["financially_eligible"] = result["status"] == "verified" and result["financially_eligible"]
        return result
    return identity_status(profile, attempt)


@router.get("/identity-verification")
def get_identity_verification(request: Request, user: User, session: Database):
    remember_notification_email(session, user)
    session.commit()
    return configured_identity_status(request, session.get(Profile, user.id), current_attempt(session, user.id))


@router.post("/identity-verification/attempts")
def start_identity_verification(request: Request, user: User, session: Database):
    settings = request.app.state.settings
    app_id, public_key, widget_id, secret = settings.dojah_configuration
    required = {
        "DOJAH_SANDBOX_APP_ID": app_id,
        "DOJAH_SANDBOX_PUBLIC_KEY": public_key,
        "DOJAH_SANDBOX_WIDGET_ID": widget_id,
        "DOJAH_WEBHOOK_SECRET": secret,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise HTTPException(503, "Dojah sandbox verification is not configured. Set " + ", ".join(missing) + ".")
    ensure_profile(session, user.id)
    remember_notification_email(session, user)
    profile = lock_profile(session, user.id)
    attempt = current_attempt(session, user.id)
    status = configured_identity_status(request, profile, attempt)
    if status["financially_eligible"]:
        raise HTTPException(409, "This profile is already eligible.")
    if status["status"] != "pending" or attempt.widget_id != widget_id:
        attempt = IdentityAttempt(reference=token_hex(16), owner_id=user.id,
                                  widget_id=widget_id, status="pending")
        session.add(attempt)
    session.commit()
    return {"reference_id": attempt.reference, "widget_id": attempt.widget_id,
            "app_id": app_id, "public_key": public_key}


async def signed_event(request: Request, header: str, secret, algorithm) -> dict:
    if not secret:
        raise HTTPException(503, "This provider webhook is not configured.")
    supplied = request.headers.get(header, "")
    if len(supplied) != algorithm().digest_size * 2 or not supplied.isascii():
        raise HTTPException(401, "Invalid provider signature.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1024 * 1024:
            raise HTTPException(413, "Provider event is too large.")
        raw.extend(chunk)
    expected = hmac.new(secret.get_secret_value().encode(), raw, algorithm).hexdigest()
    if not hmac.compare_digest(expected, supplied):
        raise HTTPException(401, "Invalid provider signature.")
    try:
        parsed = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Invalid provider event.") from None
    if not isinstance(parsed, dict):
        raise HTTPException(400, "Invalid provider event.")
    return parsed


async def dojah_event(request: Request) -> dict:
    try:
        return await signed_event(request, "x-dojah-signature", request.app.state.settings.dojah_configuration[3], hashlib.sha256)
    except HTTPException as exc:
        logger.warning("Dojah webhook refused: HTTP %d", exc.status_code)
        raise


def ignored_dojah_event(reason: str) -> dict[str, str]:
    logger.info("Dojah webhook ignored: %s", reason)
    return {"status": "ignored"}


@router.post("/webhooks/dojah")
def process_identity_verification(
    event: Annotated[dict, Depends(dojah_event)], request: Request, session: Database,
):
    reference = event.get("reference_id")
    if not isinstance(reference, str) or len(reference) != 32:
        return ignored_dojah_event("missing or invalid attempt reference")
    attempt = session.get(IdentityAttempt, reference)
    if attempt is None:
        return ignored_dojah_event("attempt reference not found")
    if event.get("widget_id") != attempt.widget_id or attempt.widget_id != request.app.state.settings.dojah_configuration[2]:
        return ignored_dojah_event("widget does not match")
    profile = lock_profile(session, attempt.owner_id)
    session.refresh(attempt)
    now = datetime.now(UTC)
    latest = current_attempt(session, attempt.owner_id)
    if attempt.status != "pending" or latest is not attempt or attempt.created_at < now - ATTEMPT_DURATION:
        return ignored_dojah_event("attempt already processed, superseded, or expired")
    result = event.get("verification_status")
    if result not in ("Completed", "Failed", "Abandoned"):
        return ignored_dojah_event("no recognized terminal result")

    steps = as_object(event.get("data"))
    country = as_object(steps.get("countries"))
    government = as_object(steps.get("government_data"))
    id_type = event.get("id_type")
    country_passed = country.get("status") is True and as_object(country.get("data")).get("country") == "Nigeria"
    identity_passed = (
        id_type in ("BVN", "NIN") and government.get("status") is True
        and bool(as_object(as_object(government.get("data")).get(id_type.lower())))
    )
    liveness_passed = as_object(steps.get("selfie")).get("status") is True
    approved = result == "Completed" and event.get("status") is True and country_passed and identity_passed and liveness_passed
    attempt.status = "verified" if approved else "rejected"
    if approved:
        profile.financially_eligible = True
    record_notification(
        session, attempt.owner_id, "verification_result", UUID(hex=reference),
        "Verification complete" if approved else "Verification needs attention",
        "Your identity and liveness checks are complete. You can continue salary setup."
        if approved else "Your verification was not approved. Open Verification to review the next step.",
    )
    session.commit()
    logger.info(
        "Dojah webhook saved: status=%s nigeria=%s identity=%s liveness=%s",
        attempt.status, country_passed, identity_passed, liveness_passed,
    )
    if (approved and request.app.state.settings.salary_payment_provider == "flutterwave"
            and not request.app.state.settings.uses_shared_flutterwave_collection):
        kind, number, first, last = verification_identity(event)
        try:
            provision_account(request, session, attempt.owner_id, first=first, last=last,
                              kind=kind, number=number, verified_event=True)
        except (ProviderError, IntegrityError):
            session.rollback()
            logger.info("Flutterwave salary account requires follow-up after verified Dojah event")
    return {"status": "received"}


AccountName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\p{Cc}]+$")]


class ProvisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: AccountName | None = None
    last_name: AccountName | None = None
    phone: Annotated[str, StringConstraints(pattern=r"^\+234[0-9]{10}$")] | None = None
    identity_type: Literal["bvn", "nin"] | None = None
    identity_number: Annotated[str, StringConstraints(pattern=r"^[0-9]{11}$")] | None = None


def salary_account_status(profile, account, *, environment="test", provider="paystack",
                          setup_mode="dedicated", shared_account=None) -> dict:
    status = (account.status if provider == "paystack" else "ready") if account else "not_started"
    return {
        "status": "ready" if shared_account else status,
        "setup_mode": setup_mode,
        "provider": provider,
        "financially_eligible": bool(profile and profile.financially_eligible),
        "environment": environment,
        "shared_collection_account": shared_account,
        "account": {
            "bank_name": account.bank_name, "account_name": account.account_name or None,
            "account_number": account.account_number, "currency": "NGN",
        } if status == "ready" else None,
    }


@router.get("/salary-account")
def read_salary_account(request: Request, user: User, session: Database):
    settings = request.app.state.settings
    provider = settings.salary_payment_provider
    profile = session.get(Profile, user.id)
    mode = settings.flutterwave_mode if provider == "flutterwave" else "test"
    if settings.uses_shared_flutterwave_collection:
        shared_account = None
        if profile and profile.financially_eligible and user.email and user.email_confirmed:
            shared_account = shared_collection_for_employee(session, profile, read_shared_collection(settings, session))
        return salary_account_status(profile, None, provider=provider, environment=mode,
                                     setup_mode="shared", shared_account=shared_account)
    model = {"hepaid": HePaidSalaryAccount, "monnify": MonnifySalaryAccount, "flutterwave": FlutterwaveSalaryAccount, "paystack": SalaryAccount}[provider]
    account = session.get(model, user.id)
    if provider == "flutterwave" and account and account.test_mode != (mode == "test"):
        account = None
    return salary_account_status(profile, account, provider=provider, environment=mode)


def paystack_client(request: Request) -> Paystack:
    secret = request.app.state.settings.paystack_test_secret_key
    if not secret:
        raise HTTPException(503, "Paystack test account access is not configured.")
    return Paystack(request.app.state.provider_client, secret.get_secret_value())


@router.post("/salary-account")
def provision_salary_account(payload: ProvisionRequest, request: Request, user: User, session: Database):
    settings = request.app.state.settings
    shared = settings.uses_shared_flutterwave_collection
    if not shared and (not payload.first_name or not payload.last_name):
        raise HTTPException(422, "Enter your first and last name.")
    if settings.salary_payment_provider not in {"monnify", "flutterwave"} and payload.phone is None:
        raise HTTPException(422, "Enter a test phone number.")
    profile = session.scalar(select(Profile).where(Profile.id == user.id).with_for_update())
    if not profile or not profile.financially_eligible:
        raise HTTPException(403, "Complete identity and liveness verification to set up a salary account.")
    remember_notification_email(session, user)
    if settings.salary_payment_provider == "flutterwave":
        if not user.email or not user.email_confirmed:
            raise HTTPException(403, "Confirm your Supabase email before setting up a salary account.")
        if shared:
            # Release the profile lock before the system-wide sandbox provisioning call.
            session.commit()
            try:
                prepare_shared_collection(request, user.email)
            except ProviderError as exc:
                raise HTTPException(502, str(exc)) from None
            profile = session.scalar(select(Profile).where(Profile.id == user.id).with_for_update()
                                     .execution_options(populate_existing=True))
            if not profile or not profile.financially_eligible:
                raise HTTPException(403, "Complete identity and liveness verification to set up a salary account.")
            profile.shared_salary_setup_completed = True
            session.commit()
            return read_salary_account(request, user, session)
        try:
            saved = provision_account(request, session, user.id, first=payload.first_name, last=payload.last_name,
                                      phone=payload.phone, kind=payload.identity_type, number=payload.identity_number)
        except FlutterwaveDuplicateAccount as exc:
            raise HTTPException(409, str(exc)) from None
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "Flutterwave returned an account already assigned to another user. No account was assigned.") from None
        return salary_account_status(profile, saved, provider="flutterwave", environment=settings.flutterwave_mode)
    if settings.salary_payment_provider == "monnify":
        if not any(account.owner_id == user.id for account in settings.assessment_accounts.values()):
            raise HTTPException(403, "This account is not designated for Monnify sandbox setup.")
        if not user.email or not user.email_confirmed:
            raise HTTPException(403, "Confirm your Supabase email before setting up a salary account.")
        existing = session.get(MonnifySalaryAccount, user.id)
        if existing is not None:
            session.commit()
            return salary_account_status(profile, existing, provider="monnify")
        if not (settings.monnify_api_key and settings.monnify_secret_key and settings.monnify_contract_code):
            raise HTTPException(503, "Configure Monnify sandbox credentials.")
        try:
            details = Monnify(request.app.state.monnify_client, settings).provision(
                owner=user.id, email=user.email, name=f"{payload.first_name} {payload.last_name}",
            )
            saved = MonnifySalaryAccount(owner_id=user.id, **details)
            session.add(saved)
            session.commit()
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "This Monnify test account is already assigned.") from None
        return salary_account_status(profile, saved, provider="monnify")
    if settings.salary_payment_provider == "hepaid":
        existing = session.get(HePaidSalaryAccount, user.id)
        if existing is not None:
            session.commit()
            return salary_account_status(profile, existing, provider="hepaid")
        if not user.email or not user.email_confirmed:
            raise HTTPException(403, "Confirm your Supabase email before setting up a salary account.")
        if not settings.hepaid_secret_key or not settings.hepaid_sandbox_bvn:
            raise HTTPException(503, "HePaid sandbox account provisioning is not configured.")
        try:
            details = HePaid(request.app.state.provider_client, settings).provision(
                owner=user.id, email=user.email, name=f"{payload.first_name} {payload.last_name}",
                bvn=settings.hepaid_sandbox_bvn.get_secret_value(),
            )
            saved = HePaidSalaryAccount(owner_id=user.id, **details)
            session.add(saved)
            session.commit()
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "This HePaid test account is already assigned.") from None
        return salary_account_status(profile, saved, provider="hepaid")
    account = session.get(SalaryAccount, user.id)
    if account and account.status == "ready":
        session.commit()
        return salary_account_status(profile, account)
    if not user.email or not user.email_confirmed:
        raise HTTPException(403, "Confirm your Supabase email before setting up a salary account.")
    provider = paystack_client(request)
    try:
        details = provider.provision(user.email, payload.first_name, payload.last_name, payload.phone)
        if account is None:
            account = SalaryAccount(owner_id=user.id, status="ready", **details)
            session.add(account)
        else:
            for field, value in details.items():
                setattr(account, field, value)
            account.status = "ready"
        session.commit()
    except ProviderError as exc:
        if account is None:
            session.add(SalaryAccount(owner_id=user.id, status="failed"))
        session.commit()
        raise HTTPException(502, str(exc)) from None
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "This Paystack test account is already assigned.") from None
    return salary_account_status(profile, account)


async def paystack_event(request: Request) -> dict:
    if request.app.state.settings.salary_payment_provider != "paystack":
        raise HTTPException(404, "Paystack is not the configured salary provider.")
    return await signed_event(request, "x-paystack-signature",
                              request.app.state.settings.paystack_test_secret_key, hashlib.sha512)


@router.post("/webhooks/paystack")
def process_salary_deposit(event: Annotated[dict, Depends(paystack_event)], request: Request, session: Database):
    data = as_object(event.get("data"))
    if event.get("event") != "charge.success" or as_object(data.get("authorization")).get("channel") != "dedicated_nuban":
        return {"status": "ignored"}
    try:
        deposit = Deposit.from_payload(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    try:
        verified = paystack_client(request).verify(deposit.reference)
        confirmed = Deposit.from_payload(verified)
        cycle = pay_cycle(verified)
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "Paystack did not verify a successful test salary deposit.") from None
    if confirmed != deposit:
        raise HTTPException(422, "Paystack verification did not match the deposit event.")
    account = session.scalar(select(SalaryAccount).where(
        SalaryAccount.status == "ready", SalaryAccount.account_number == confirmed.account_number,
        SalaryAccount.customer_code == confirmed.customer_code,
    ))
    if account is None:
        raise HTTPException(422, "This deposit does not match a PaySplit test salary account.")
    try:
        credit, run, _ = record_confirmed_salary(
            session, account.owner_id, f"paystack:{confirmed.reference}", cycle, confirmed.amount,
        )
        session.commit()
    except ExecutionError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    return {"status": "recorded", "credit_id": credit.id, "run_id": run.id if run else None}
