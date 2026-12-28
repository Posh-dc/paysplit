PaySplit API

The PaySplit API is a FastAPI-powered backend responsible for authentication, provider integrations, and salary transaction processing.

It verifies Supabase authentication sessions, handles third-party provider callbacks, and manages salary credits and split records in PostgreSQL.

Getting Started
Prerequisites
Python 3.12
PostgreSQL
Supabase project credentials
Local Setup

Run the following commands from the backend/ directory.

1. Create and activate a virtual environment

bash
python3.12 -m venv .venv


2. Install dependencies

bash
.venv/bin/python -m pip install -r requirements.txt


3. Configure environment variables

Create your local environment file from the example:

bash
cp -n .env.example .env


Update .env with the required database connection details, Supabase credentials, and provider configuration.

Running the API

4. Apply database migrations

bash
.venv/bin/alembic upgrade head


5. Start the development server

bash
.venv/bin/uvicorn app.main:app --reload --port 8000


The API will be available at:

http://127.0.0.1:8000

API Documentation & Health Checks

Once the development server is running, you can access the following endpoints:

Resource	URL	Description
API Documentation	http://127.0.0.1:8000/docs	Interactive Swagger UI documentation
Readiness Check	http://127.0.0.1:8000/api/v1/ready	Checks API and database readiness