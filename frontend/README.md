PaySplit Frontend

The PaySplit frontend is a React-based web application that provides employee and admin dashboards for managing salary credits, payment splits, and related account activities.

Vite powers the development environment and production build process.

Getting Started
Prerequisites
Node.js 22.12 or later (22.x release line)
npm
Local Setup

Run the following commands from the frontend/ directory.

1. Install dependencies

bash
npm ci


2. Configure environment variables

Create your local environment file from the example:

bash
cp -n .env.example .env.local


Update .env.local with the appropriate configuration:

Variable	Description
VITE_SUPABASE_URL	Supabase project URL
VITE_SUPABASE_PUBLISHABLE_KEY	Supabase publishable key
VITE_API_BASE_URL	Backend API base URL, including /api/v1

Ensure that VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY point to the same Supabase project configured in the backend.

The example configuration uses the local backend running on port 8000.

Running the Development Server

Start the Vite development server:

bash
npm run dev


Vite will start the frontend development server and provide a local URL for accessing the application.

Build & Testing
Production Build

Generate an optimized production build:

bash
npm run build

Run Tests

Execute the frontend test suite using Node.js:

bash
node --test tests/*.test.js