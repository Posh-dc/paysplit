"""Provision salary accounts after verification, without persisting identity numbers."""
import hashlib
import hmac
import re
from uuid import uuid4

from fastapi import Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .flutterwave import Flutterwave, FlutterwaveRejected
from .ledger import _lock_profile
from .paystack import ProviderError, as_object
from .provider_models import FlutterwavePayment, FlutterwaveProvision, FlutterwaveSalaryAccount, FlutterwaveTestCollection

SHARED_COLLECTION_ID = 1
SHARED_COLLECTION_LOCK = 1876231556


class FlutterwaveDuplicateAccount(ProviderError):
    """The provider returned an account already owned by another PaySplit user."""


def provider(request: Request) -> Flutterwave:
    settings = request.app.state.settings
    key = settings.flutterwave_test_secret_key if settings.flutterwave_mode == "test" else settings.flutterwave_live_secret_key
    return Flutterwave(request.app.state.flutterwave_client, key, settings.flutterwave_mode)


def read_shared_collection(settings, session):
    number = settings.shared_flutterwave_collection
    if number:
        bank = session.scalar(select(FlutterwaveSalaryAccount.bank_name).where(
            FlutterwaveSalaryAccount.account_number == number, FlutterwaveSalaryAccount.test_mode.is_(True),
        ))
    else:
        saved = session.get(FlutterwaveTestCollection, SHARED_COLLECTION_ID)
        if not saved or not saved.account_number:
            return None
        number, bank = saved.account_number, saved.bank_name
    return {"account_number": number, "bank_name": bank, "account_name": None, "currency": "NGN"}


def shared_collection_for_employee(session, profile, collection):
    if not collection or not profile or not profile.financially_eligible:
        return None
    if profile.shared_salary_setup_completed:
        return collection
    previous_credit = session.scalar(select(FlutterwavePayment.reference).where(
        FlutterwavePayment.owner_id == profile.id, FlutterwavePayment.test_mode.is_(True),
        FlutterwavePayment.account_number == collection["account_number"], FlutterwavePayment.credit_id.is_not(None),
    ).limit(1))
    return collection if previous_credit else None


def prepare_shared_collection(request: Request, email: str) -> None:
    settings = request.app.state.settings
    if not settings.uses_shared_flutterwave_collection:
        raise ProviderError("Shared salary collection is only available in Flutterwave Test Mode.")
    with request.app.state.engine.connect() as connection, Session(connection, expire_on_commit=False) as db:
        # Keep one database connection locked across the dispatch and recovery commits.
        lock_args = {"key": SHARED_COLLECTION_LOCK}
        db.execute(text("SELECT pg_advisory_lock(:key)"), lock_args)
        try:
            if read_shared_collection(settings, db):
                return
            if not settings.flutterwave_test_bvn:
                raise ProviderError("The Flutterwave Test Mode identity fixture is unavailable.")
            client = provider(request)
            saved = db.get(FlutterwaveTestCollection, SHARED_COLLECTION_ID)
            if saved is None:
                saved = FlutterwaveTestCollection(id=SHARED_COLLECTION_ID, reference="PSSHARED-" + uuid4().hex)
                db.add(saved)
            order = saved.provider_reference
            if order:
                details = client.lookup_account(order)
                if details.get("order_ref") != order:
                    raise ProviderError("Flutterwave returned a different shared account order.")
            else:
                if saved.dispatched:
                    raise ProviderError("Flutterwave is still reconciling the shared Test Mode account request.")
                saved.dispatched = True
                db.commit()
                try:
                    details = client.provision(
                        reference=saved.reference, email=email, first_name="PaySplit", last_name="Collection",
                        phone="+2348000000000", identity_type="bvn",
                        identity_number=settings.flutterwave_test_bvn.get_secret_value(),
                    )
                except FlutterwaveRejected:
                    saved.dispatched = False
                    db.commit()
                    raise
                order = details.get("order_ref")
                if isinstance(order, str) and 0 < len(order) <= 100:
                    saved.provider_reference = order
                    db.commit()
            account = client.account_details(details)
            saved.account_number = account["account_number"]
            saved.bank_name = account["bank_name"]
            db.commit()
        finally:
            db.rollback()
            db.execute(text("SELECT pg_advisory_unlock(:key)"), lock_args)
            db.commit()


def verification_identity(event):
    data = as_object(event.get("data"))
    kind = str(event.get("id_type", "")).lower()
    government = as_object(as_object(data.get("government_data")).get("data"))
    verified = as_object(government.get(kind))
    fields = as_object(verified.get("entity")) or verified
    number = fields.get(kind) or event.get("value")
    if kind not in {"bvn", "nin"} or not isinstance(number, str) or not re.fullmatch(r"[0-9]{11}", number):
        number = None
    person = as_object(as_object(data.get("user_data")).get("data"))
    first = fields.get("first_name") or person.get("first_name")
    last = fields.get("last_name") or person.get("last_name")
    names = tuple(value.strip()[:60] if isinstance(value, str) else "" for value in (first, last))
    return kind, number, *names


def provision_account(request, session, owner, *, first="", last="", phone=None, kind=None, number=None, verified_event=False):
    settings = request.app.state.settings
    test = settings.flutterwave_mode == "test"
    profile = _lock_profile(session, owner)
    key = (owner, test)
    saved = session.get(FlutterwaveSalaryAccount, owner)
    if saved:
        if saved.test_mode != test:
            raise ProviderError("This salary account belongs to a different Flutterwave mode.")
        session.commit()
        return saved
    if not profile.financially_eligible or not profile.notification_email:
        raise ProviderError("Verification and a confirmed email are required for salary setup.")
    email = profile.notification_email
    if test:
        if not settings.flutterwave_test_bvn:
            raise ProviderError("Configure the Flutterwave sandbox BVN.")
        kind, number = "bvn", settings.flutterwave_test_bvn.get_secret_value()
        first, last = first or "PaySplit", last or "Customer"
        phone = phone or "+2348000000000"
    client = provider(request)
    provision = session.get(FlutterwaveProvision, key)
    if provision is None:
        provision = FlutterwaveProvision(owner_id=owner, test_mode=test, reference="PSSTATIC-" + uuid4().hex)
        session.add(provision)
    if not test and number:
        digest = hmac.new(client.key.encode(), f"{owner}:{kind}:{number}".encode(), hashlib.sha256).hexdigest()
        if verified_event:
            provision.identity_digest = digest
        elif not hmac.compare_digest(provision.identity_digest or "", digest):
            raise ProviderError("Enter the same BVN or NIN used for your verified Dojah check.")
    if not number or not first or not last:
        session.commit()
        raise ProviderError("Complete salary setup with your verified name and the BVN or NIN used in Dojah.")
    if provision.dispatched and not provision.provider_reference:
        raise ProviderError("Flutterwave account creation is awaiting reconciliation. Contact support before retrying.")
    reference, order_reference = provision.reference, provision.provider_reference
    provision.dispatched = True
    session.commit()
    if order_reference:
        details = client.lookup_account(order_reference)
        if details.get("order_ref") != order_reference:
            raise ProviderError("Flutterwave returned a different virtual account order reference.")
    else:
        try:
            details = client.provision(reference=reference, email=email, first_name=first, last_name=last, phone=phone,
                                       identity_type=kind, identity_number=number)
        except FlutterwaveRejected:
            provision.dispatched = False
            session.commit()
            raise
        order_reference = details.get("order_ref")
        if isinstance(order_reference, str) and 0 < len(order_reference) <= 100:
            provision.provider_reference = order_reference
            session.commit()
        else:
            raise ProviderError("Flutterwave did not return the virtual account order reference. Contact support.")
    values = client.account_details(details)
    _lock_profile(session, owner)
    saved = session.scalar(select(FlutterwaveSalaryAccount).where(FlutterwaveSalaryAccount.owner_id == owner))
    if saved is None:
        if session.scalar(select(FlutterwaveSalaryAccount.owner_id).where(
            FlutterwaveSalaryAccount.account_number == values["account_number"],
        )) is not None:
            mode = "Test Mode" if test else "Live Mode"
            raise FlutterwaveDuplicateAccount(
                f"Flutterwave {mode} returned an account already assigned to another user. No account was assigned."
            )
        saved = FlutterwaveSalaryAccount(owner_id=owner, reference=reference, provider_reference=order_reference,
                                         test_mode=test, **values)
        session.add(saved)
    session.commit()
    return saved
