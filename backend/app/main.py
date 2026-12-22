import asyncio
from contextlib import asynccontextmanager
from os import getenv
from string import hexdigits

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from .api import router
from .admin_api import demo_payin_router, router as admin_router
from .flutterwave_api import router as flutterwave_router
from .split_api import router as split_router
from .config import Settings
from .ledger import entries
from .execution_api import router as execution_router
from .provider_api import router as provider_router
from .hepaid_api import router as hepaid_router
from .history_api import router as history_router
from .demo_api import router as demo_router
from .ledger_models import BeneficiaryPayout, SplitOutcome
from .models import AdminAuditEvent, AdminProfile, Notification, Profile
from .provider_models import FlutterwavePayment, FlutterwaveProvision, FlutterwaveSalaryAccount, FlutterwaveTestCollection
from .notifications import notification_worker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    assessment = settings.app_env == "assessment"
    flutterwave = settings.salary_payment_provider == "flutterwave"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database_url = settings.active_database_url
        engine = (
            create_engine(
                database_url.get_secret_value(),
                pool_pre_ping=True,
                hide_parameters=True,
                connect_args={"connect_timeout": 5},
            )
            if database_url
            else None
        )
        app.state.engine = engine
        stop = asyncio.Event()
        worker = (asyncio.create_task(notification_worker(engine, settings, stop))
                  if engine is not None and settings.smtp_enabled and not settings.demo_mode else None)
        try:
            blocked_provider = httpx.MockTransport(lambda _: httpx.Response(503)) if assessment else None
            with (
                httpx.Client(timeout=5.0) as client,
                httpx.Client(timeout=8.0, transport=blocked_provider) as provider_client,
                httpx.Client(timeout=10.0, follow_redirects=False) as monnify_client,
                httpx.Client(timeout=10.0, follow_redirects=False) as flutterwave_client,
            ):
                app.state.auth_client = client
                app.state.provider_client = provider_client
                app.state.monnify_client = monnify_client
                app.state.flutterwave_client = flutterwave_client
                yield
        finally:
            if worker is not None:
                stop.set()
                await worker
            if engine is not None:
                engine.dispose()

    development = settings.app_env == "development"
    app = FastAPI(
        title="PaySplit API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if development else None,
        redoc_url="/redoc" if development else None,
        openapi_url="/openapi.json" if development else None,
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "The database is unavailable."})

    @app.get("/health", tags=["operations"])
    @app.get("/api/v1/health", tags=["operations"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["operations"])
    @app.get("/api/v1/ready", tags=["operations"])
    def ready(request: Request, response: Response) -> dict[str, str]:
        engine = request.app.state.engine
        if engine is None:
            raise HTTPException(status_code=503, detail="The database is not configured.")
        shared_source = None
        try:
            with engine.connect() as connection:
                connection.execute(select(entries.c.account_id).limit(1))
                connection.execute(select(BeneficiaryPayout.outcome_id).limit(0))
                connection.execute(select(SplitOutcome.destination_name, SplitOutcome.available_kobo).limit(0))
                connection.execute(select(Notification.id).limit(0))
                connection.execute(select(Profile.expected_payday, Profile.setup_completed, Profile.first_rule_created,
                                          Profile.shared_salary_setup_completed,
                                          Profile.split_alerts_enabled).limit(0))
                connection.execute(select(AdminAuditEvent.id).limit(0))
                connection.execute(select(AdminProfile.actor_id).limit(0))
                if flutterwave:
                    connection.execute(select(FlutterwavePayment.reference, FlutterwavePayment.split_error).limit(0))
                    connection.execute(select(FlutterwaveSalaryAccount.owner_id).limit(0))
                    connection.execute(select(FlutterwaveProvision.reference).limit(0))
                    connection.execute(select(FlutterwaveTestCollection.account_number).limit(0))
                    if settings.uses_shared_flutterwave_collection:
                        if settings.shared_flutterwave_collection:
                            shared_source = "configured"
                        elif connection.scalar(select(FlutterwaveTestCollection.account_number).limit(1)):
                            shared_source = "provider"
                        else:
                            shared_source = "awaiting-setup"
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="The database is not ready.") from exc
        revision = getenv("RENDER_GIT_COMMIT", "")
        if len(revision) == 40 and all(character in hexdigits for character in revision):
            response.headers["X-PaySplit-Release"] = revision
        if flutterwave:
            response.headers["X-PaySplit-Flutterwave-Mode"] = settings.flutterwave_mode
            response.headers["X-PaySplit-Salary-Setup"] = (
                "shared" if settings.uses_shared_flutterwave_collection else "dedicated"
            )
            if shared_source:
                response.headers["X-PaySplit-Shared-Account-Source"] = shared_source
        return {"status": "ready"}

    app.include_router(router)
    app.include_router(split_router)
    app.include_router(execution_router)
    app.include_router(provider_router)
    app.include_router(history_router)
    app.include_router(admin_router)
    if flutterwave:
        app.include_router(flutterwave_router)
    elif not assessment:
        app.include_router(hepaid_router)
    if settings.demo_mode:
        app.include_router(demo_router)
        app.include_router(demo_payin_router)
    return app


app = create_app()
