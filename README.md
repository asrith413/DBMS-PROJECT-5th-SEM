# CIMS 2.0 - Cybersecurity Incident Management System

CIMS is a 5th-semester DBMS project built around a small security operations workflow. Reporters raise incidents, administrators assign them to analysts, analysts investigate and resolve them, and every step is audited. PostgreSQL holds the relational data and enforces many of the rules itself. MongoDB stores security-log documents. It is an academic project, not a production SOC platform.

**At a glance:** 22 application tables, 11 views, 5 triggers, 12 stored functions, 12 migrations, 1 MongoDB collection, a FastAPI backend and a React frontend.

## Quick Start

You need Python 3.11+, Node.js 22, Docker Desktop, and free local ports `5432`, `27017`, `8000` and `5173`. Run these from the project root in PowerShell.

1. Install the backend and create your `.env`:

   ```powershell
   py -m venv .venv
   & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   Copy-Item -LiteralPath ".env.example" -Destination ".env"
   ```

2. Generate a signing secret and paste it into `.env` as `JWT_SECRET_KEY`. The placeholder is rejected at startup.

   ```powershell
   & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

3. Start the databases, create the schema and load demo data:

   ```powershell
   docker compose up -d --wait
   & .\.venv\Scripts\python.exe scripts\init_db.py
   & .\.venv\Scripts\python.exe scripts\seed_data.py
   & .\.venv\Scripts\python.exe scripts\seed_mongodb.py
   ```

4. Start the backend, and leave it running:

   ```powershell
   & .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
   ```

5. In a second terminal, start the frontend:

   ```powershell
   Set-Location frontend-web
   npm install
   npm run dev
   ```

| Service | URL |
|---|---|
| Web app | <http://127.0.0.1:5173> |
| API documentation (Swagger) | <http://127.0.0.1:8000/docs> |
| Dependency health | <http://127.0.0.1:8000/health/dependencies> |

On macOS or Linux, use `python3 -m venv .venv` and `./.venv/bin/python` instead.

### Demo accounts

| Role | Email |
|---|---|
| Administrator | `admin@cims.edu` |
| Analyst | `maya.analyst@cims.edu` |
| Analyst | `noah.analyst@cims.edu` |
| Reporter | `reporter@cims.edu` |
| Reporter | `vikram.reporter@cims.edu` |

`scripts/seed_data.py` prints their shared password. They are for local demonstration only.

## Architecture

```text
React single-page app (frontend-web/)
          |
          | JSON over HTTP, JWT bearer token
          v
FastAPI application (backend/app/)
       /              |                 \
PostgreSQL 16      MongoDB 8.0      Local ML model
relational truth   security_logs    severity suggestion
```

The frontend never connects to a database. FastAPI validates input, checks permissions and coordinates the workflow. Changes to relational data and their audit records commit in one PostgreSQL transaction. PostgreSQL and MongoDB do not share a distributed transaction.

| Area | Technology |
|---|---|
| Frontend | React 18, Vite 6, Tailwind CSS, React Router 7, Axios, Recharts |
| API | FastAPI, Uvicorn, Pydantic |
| Relational persistence | PostgreSQL 16, SQLAlchemy 2, Alembic, psycopg 3 |
| Document persistence | MongoDB 8.0, PyMongo |
| Authentication | PyJWT, OAuth2 password flow, pwdlib/Argon2 |
| ML advisory | scikit-learn: severity suggestion (TF-IDF and logistic regression) and [similar incidents](docs/SIMILAR_INCIDENTS.md) (TF-IDF and cosine similarity) |
| Tests | pytest, SQLite and mongomock doubles, live PostgreSQL/MongoDB tests, Playwright |

`frontend/` holds the original Streamlit interface. It is kept for reference, and the React app replaces it.

## Features

- **Incident workflow:** `Open -> Assigned -> Under Investigation -> In Progress -> Resolved -> Closed`, enforced by the API and by a database trigger.
- **Assignments:** reassignment with full history, workload derived from live data, and analyst recommendations.
- **SLA tracking:** versioned policies per severity, so a policy change does not rewrite old deadlines.
- **Audit trail:** a SHA-256 hash chain, a verification endpoint and signed checkpoints.
- **Accounts:** Argon2 password hashing, short-lived access tokens with rotating refresh tokens, logout, and login rate limiting.
- **Reports:** dashboard, monthly trends and formula-safe CSV export.
- **SQL console** (`/sql-console`, administrators only): read-only queries under a restricted database login.
- **Database Intelligence Lab** (`/db-lab`, administrators only): ER diagram, normalization, query plans, transactions, locking, isolation levels, integrity and hybrid-storage demonstrations.

## Database Design

| Group | Tables |
|---|---|
| Identity and skills | `users`, `departments`, `analysts`, `expertise`, `analyst_expertise` |
| Lookups and policy | `incident_types`, `severity`, `sla_policies`, `asset_types`, `assignment_roles` |
| Incident workflow | `incidents`, `incident_status_history`, `incident_assignment`, `actions` |
| Assets and threats | `assets`, `asset_network_addresses`, `incident_assets`, `threat_actors`, `incident_threat_actors` |
| Audit and synchronization | `audit_logs`, `audit_checkpoints`, `event_outbox` |

Two tables are not counted: Alembic's own `alembic_version`, and `lab.on_call`, a scratch table for the isolation-level demonstration. The reasoning behind the design is in [`docs/NORMALIZATION.md`](docs/NORMALIZATION.md), and the structures that deliberately keep some redundancy are listed in [`docs/NORMALIZATION_EXCEPTIONS.md`](docs/NORMALIZATION_EXCEPTIONS.md).

### Migrations

| Revision | Purpose |
|---|---|
| `20261122_0001` | Initial 12-table schema, constraints and indexes |
| `20261122_0002` | Unique audit `prev_hash` and foreign-key indexes |
| `20261129_0003` | Assignment history |
| `20261206_0004` | Audit immutability trigger, first views and SLA function |
| `20261206_0005` | Status history and lifecycle, role and workload triggers |
| `20261206_0006` | Departments, expertise, asset types, assignment roles, network addresses and versioned SLA policies |
| `20261206_0007` | Stored operations, reporting views, database roles, row-level security and audit checkpoints |
| `20261206_0008` | Event outbox and trigram search indexes |
| `20261206_0009` | Removal of 9 redundant columns, with views and functions rebuilt |
| `20261227_0010` | Enforced row-level security and least-privilege logins |
| `20261227_0011` | Scratch table for the isolation-level demonstration |
| `20261229_0012` | Drops leftover skill defaults so unverified skills stay `NULL`, and indexes `sla_policies.created_by` |

Revision `0009` cannot be downgraded, because it drops columns. Restore a backup instead.

### Who can see what

| Area | ADMIN | ANALYST with profile | REPORTER |
|---|---|---|---|
| Incidents | All | Assigned | Self-reported |
| Incident assets, actions and threat actors | Full | Full when assigned | Hidden |
| Users | Manage | Denied | Denied |
| Analyst profiles | Manage | Own profile only | Denied |
| Assets | Full | Assets of assigned incidents | Denied |
| Assignments | Create, reassign, unassign, full history | Own current assignments, and history of assigned incidents | Denied |
| Security logs | All | Assigned incidents | Denied |
| Audit logs | All, and verify | Assigned incidents | Denied |
| Reports, SQL console, Database Lab | Full | Denied | Denied |

The API enforces these rules. For `incidents`, PostgreSQL also enforces them through row-level security: the API connects as a restricted login and identifies the current user in each transaction. See [`docs/DBMS_V2_ARCHITECTURE.md`](docs/DBMS_V2_ARCHITECTURE.md#3-how-database-authorization-is-enforced).

## Configuration

Settings are read from `.env`, which Git ignores.

| Setting | Default | Purpose |
|---|---|---|
| `JWT_SECRET_KEY` | None; required | Signing key |
| `DATABASE_URL` | Local demo database | Schema owner, for migrations and seeding only |
| `APP_DATABASE_URL` | Derived from `DATABASE_URL` | Restricted login used by the API |
| `READONLY_DATABASE_URL` | Derived from `DATABASE_URL` | Read-only login used by the SQL console |
| `MONGODB_URI` | `mongodb://127.0.0.1:27017` | Document-store connection |
| `MONGODB_DATABASE` | `cims_logs` | Database containing `security_logs` |
| `OUTBOX_POLL_SECONDS` | `10` | How often the API delivers security logs that are waiting for MongoDB; `0` turns it off |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Access-token lifetime |
| `CORS_ORIGINS` | `http://localhost:8501` | Origins allowed to call the API directly. The React development server uses a proxy, so it needs no entry. |
| `ENVIRONMENT` | `development` | `production` rejects demo passwords, shared database logins, unauthenticated MongoDB and localhost CORS |

Use `127.0.0.1` rather than `localhost` for the database hosts, because Compose publishes the ports on IPv4 only.

`scripts/init_db.py` applies pending migrations, then creates or updates the two restricted logins. Run it after pulling new migrations or changing either login URL. Running `alembic upgrade head` on its own does not create the logins.

### Without Docker

Docker Compose is the tested setup. To use a native PostgreSQL 16 instead, create the owner as a superuser, which matches the Docker image. The migrations create database roles, and other owner privileges have not been tested.

```sql
CREATE ROLE cims WITH LOGIN SUPERUSER PASSWORD '<database-password>';
CREATE DATABASE cims OWNER cims;
```

## Daily Commands

```powershell
docker compose stop
```
```powershell
docker compose start
```
```powershell
& .\.venv\Scripts\python.exe scripts\backup_databases.py
```

The first two stop and restart the databases without losing data. `docker compose down -v` deletes all data, so use it only for a deliberate reset. Backup and restore steps are in [`docs/BACKUP_AND_RECOVERY.md`](docs/BACKUP_AND_RECOVERY.md).

Both seed scripts skip a database that already contains data. Training the model with `scripts/train_model.py` is optional, because the API trains it on first use.

## Tests

Run the fast suite, which uses SQLite and mongomock:

```powershell
Push-Location backend
& ..\.venv\Scripts\python.exe -m pytest
Pop-Location
```

PostgreSQL and MongoDB tests are skipped unless you point them at running servers. They clean up after themselves: some roll back, and the row-level security tests use a temporary database.

```powershell
$env:TEST_POSTGRES_URL = "postgresql+psycopg://cims:cims_password@127.0.0.1:5432/cims"
$env:TEST_MONGODB_URI = "mongodb://127.0.0.1:27017"
Push-Location backend
& ..\.venv\Scripts\python.exe -m pytest tests/test_postgres_integration.py tests/test_normalization_regression.py tests/test_rls_enforcement.py
Pop-Location
```

GitHub Actions runs both groups against PostgreSQL 16 and MongoDB 8.0, runs `alembic check` so that the models and migrations cannot drift apart, and builds the frontend. The browser tests (`npm run test:e2e` in `frontend-web/`) are run by hand.

## Known Limitations

- Row-level security covers `incidents` and the views built on it. Other tables rely on the API's checks.
- PostgreSQL and MongoDB are eventually consistent. If MongoDB is down, new security logs are saved in PostgreSQL and appear in searches once it returns, but existing logs cannot be read until then.
- Login rate limits and revoked tokens are held in memory, so a restart clears them and multiple API processes would not share them.
- List endpoints return no total count, so the interface cannot show page numbers. Incident lists return at most 200 rows, and audit and security logs at most 1,000.
- The audit chain is tamper-evident, not tamper-proof. A database superuser could rewrite it, and checkpoints are created only on request.
- The local MongoDB has no authentication, although its port is loopback-only.
- Security logs are entered through the API or seed script. There is no live SIEM feed.
- SLA state is calculated when read, and nothing sends alerts.
- Similar incidents are matched on wording, not meaning, and the match quality has not been measured.
- The severity model is trained on 332 made-up incidents. It picks the right level for 71% of held-out examples, but expect less on real incidents. See [ML_SEVERITY_MODEL.md](docs/ML_SEVERITY_MODEL.md).

## Directory Map

| Path | Contents |
|---|---|
| `backend/app/` | API routers, services, models, schemas, database sessions and ML |
| `backend/alembic/versions/` | Database migrations |
| `backend/tests/` | Unit and live-database tests |
| `frontend-web/` | React application and browser tests |
| `frontend/` | Original Streamlit interface, kept for reference |
| `scripts/` | Setup, seeding, backup, benchmark and model training |
| `docs/` | Design, normalization, API and study guides |

## Further Reading

- **Start here:** [How the website works](docs/HOW_THE_WEBSITE_WORKS.txt), [Architecture and syllabus mapping](docs/DBMS_V2_ARCHITECTURE.md), [Viva guide](docs/DBMS_VIVA_GUIDE.md)
- **Database:** [ER diagram](docs/ER_DIAGRAM.md), [Relational schema](docs/RELATIONAL_SCHEMA.md), [Normalization](docs/NORMALIZATION.md), [Functions, triggers and views](docs/STORED_PROCEDURES.md), [SQL study guide](docs/SQL_COMMANDS_BASIC_TO_HARD.txt)
- **Application:** [API reference](docs/API_DOCUMENTATION.md), [React frontend guide](docs/REACT_FRONTEND_GUIDE.md), [Security and validation](docs/SECURITY_AND_VALIDATION_DOCUMENTATION.md)
