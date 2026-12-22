# PaySplit frontend

The React app contains the employee and admin dashboards. Vite runs the development server and builds the site.

## Run locally

Use Node.js 22.12 or later in the 22.x line. Run these commands from `frontend/`.

```sh
npm ci
cp -n .env.example .env.local
```

Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` for the same project the backend uses. Set `VITE_API_BASE_URL` to the API URL including `/api/v1`. The example points to the local backend on port 8000.

```sh
npm run dev
```

## Build and test

```sh
npm run build
node --test tests/*.test.js
```
