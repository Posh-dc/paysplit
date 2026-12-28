PaySplit Tool Choices

Tool / Technology | Purpose and Justification
JavaScript, JSX, CSS, and React | Used to develop the frontend interface. React enables reusable components across employee and administrator screens, while CSS provides responsive desktop and mobile layouts.
Vite, Node.js, and npm | Vite provides a fast development server and builds optimized static files for Vercel. Node.js supports the development environment, while npm manages project dependencies.
Python 3.12 and FastAPI | Used to develop the backend logic, including salary splitting and ledger operations. FastAPI handles request validation, API endpoints, and interactive API documentation.
SQLAlchemy, psycopg, and Alembic | SQLAlchemy and psycopg manage PostgreSQL queries and transactions, while Alembic handles database schema versioning and migrations.
Supabase PostgreSQL, Auth, and Gmail SMTP | PostgreSQL provides persistent data storage and transactional support. Supabase Auth manages user accounts and email verification, while Gmail SMTP delivers authentication codes.
Flutterwave Test Mode | Used to test NGN bank-transfer checkout and salary collection flows. Beneficiary payouts are simulated within PaySplit's internal ledger.
Dojah Sandbox | Provides the EasyOnboard widget and webhook for testing Nigerian identity verification and liveness checks using sandbox fixtures.
Git and GitHub | Git provides version control and change tracking, while GitHub hosts the project repository and supports deployment integration with Render and Vercel.
Render and Vercel | Render hosts the Python backend and webhook endpoints, while Vercel deploys the static frontend and supports direct navigation to application screens.
Figma and Chromium | Figma provides the design reference for the user interface, while Chromium is used to test responsiveness, visual consistency, and application interactions.
pytest and Node.js Test Runner | pytest tests backend APIs, salary-splitting logic, and ledger operations. Node.js's built-in test runner tests frontend logic without requiring an additional testing framework.