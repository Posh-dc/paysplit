🛠️ Tools and Technologies

The following tools and technologies were used in the development, testing, and deployment of PaySplit.

1. Frontend Development
JavaScript, JSX, and React: Used to build the frontend interface, reusable components, employee and administrator dashboards, and interactive features.
CSS: Used to style the application and create responsive layouts for desktop and mobile devices.
Vite: Provides a fast development server and generates optimized production builds.
Node.js and npm: Support the development environment and manage project dependencies.
2. Backend Development
Python 3.12: Used to implement the backend logic, including salary splitting and ledger operations.
FastAPI: Handles API endpoints, request validation, and automatically generated interactive API documentation.
3. Database and Authentication
Supabase PostgreSQL: Provides persistent data storage and transactional support for financial records.
SQLAlchemy and psycopg: Handle database queries, connections, and transactions.
Alembic: Manages database schema versioning and migrations.
Supabase Auth: Handles user authentication and email verification.
Gmail SMTP: Delivers email verification codes.
4. Third-Party Integrations
Flutterwave Test Mode: Used to test NGN bank-transfer checkout and salary collection flows. Beneficiary payouts are simulated within PaySplit's internal ledger.
Dojah Sandbox: Provides the EasyOnboard widget and webhook integration for testing Nigerian identity verification and liveness checks using sandbox fixtures.
5. Version Control and Deployment
Git: Tracks code changes and supports version control throughout development.
GitHub: Hosts the project repository and provides the source code for deployment.
Render: Hosts the FastAPI backend and exposes API and webhook endpoints.
Vercel: Hosts the frontend application and supports direct navigation to application screens.
6. Design and Testing
Figma: Used as the visual design reference during interface development.
Chromium: Used to test responsive layouts, visual consistency, and application interaction flows.
pytest: Used to test backend APIs, salary-splitting logic, and ledger operations against disposable PostgreSQL databases and provider fixtures.
Node.js Test Runner: Used to test frontend logic without introducing an additional testing framework.