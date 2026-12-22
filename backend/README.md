# PaySplit API

The FastAPI backend verifies Supabase sessions, handles provider callbacks, and records salary credits and splits in PostgreSQL.

## Run locally

Use Python 3.12. Run these commands from `backend/`.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
```

Set `DATABASE_URL` for your development database. Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and `FRONTEND_ORIGINS` so the API can accept sign-ins from your frontend. Put the confirmed admin’s Supabase user UUID in `ADMIN_USER_IDS`. The deployment guide lists the Flutterwave Test Mode and Dojah sandbox settings. [Deployment guide](../STANDALONE_DEPLOYMENT_GUIDE.md)

```sh
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Open [local API docs](http://127.0.0.1:8000/docs) or check [database readiness](http://127.0.0.1:8000/api/v1/ready).


