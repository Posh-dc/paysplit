# PaySplit API

The FastAPI backend verifies Supabase sessions, handles provider callbacks, and records salary credits and splits in PostgreSQL.

## Run locally

Use Python 3.12. Run these commands from `backend/`.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
```


```sh
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Open [local API docs](http://127.0.0.1:8000/docs) or check [database readiness](http://127.0.0.1:8000/api/v1/ready).


