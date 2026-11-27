<div align="center">

# Enterprise Fleet Dashboard

**A B2B analytics platform for corporate ride-hailing operations — balance, employees, orders, recharges and compliance in one place.**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![React](https://img.shields.io/badge/React%2019-149ECA?logo=react&logoColor=white)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Ant Design](https://img.shields.io/badge/Ant%20Design-5.27-0170FE?logo=antdesign&logoColor=white)](https://ant.design/)
[![MySQL](https://img.shields.io/badge/MySQL-4479A1?logo=mysql&logoColor=white)](https://www.mysql.com/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

</div>

![Overview Dashboard](docs/images/overview.png)

---

## Overview

**Enterprise Fleet Dashboard** is a full-stack business intelligence system built for the operations team of a ride-hailing company in Lagos, Nigeria. It consolidates data that is otherwise scattered across multiple operational databases and an external partner platform, and presents it through a clean, role-aware web console.

The platform serves five workspaces — **Overview, Employees, Orders, Recharge, and Permissions** — and supports company-level filtering, fine-grained access control, bilingual UI, scheduled data synchronization, and one-click Excel export.

The backend is a **single FastAPI application running in one process on one port**, while the frontend is a modern **React 19 + Vite** single-page application.

## Features

- **Overview dashboard** — corporate available balance, employee count, monthly recharge / ride / order metrics, a spend trend chart, an orders & average-order-value combo chart, and an order-approval donut.
- **Employee details** — corporate wallet balances, recharge thresholds, monthly spend and recharge per employee, with period-over-period comparison and keyword search.
- **Order details** — completed orders and GMV lookup across up to two months, with quick/detailed time granularity, multi-dimensional filters, and compliance status.
- **Recharge details** — recharge count, amount and queue, reconciliation records, and status filtering for daily operations and auditing.
- **Permission management** — account creation, password changes, company-scoped row isolation, and granular per-module / per-metric / per-field visibility control (RBAC).
- **Scheduled synchronization** — background jobs keep local tables fresh without manual intervention.
- **Excel export** — employee, order and recharge lists can be exported for offline reporting.
- **Bilingual i18n** — built-in Chinese / English language switching with a lightweight custom context.
- **Secure by design** — token-based authentication, server-side-only credentials, and password hashing with PBKDF2.

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Backend | FastAPI, Uvicorn, SQLAlchemy 2, Pydantic 2, PyMySQL, itsdangerous |
| Frontend | React 19, TypeScript, Vite 7, Ant Design 5, React Router 7, TanStack Query, Zustand, React Hook Form, Zod, dayjs |
| Data | MySQL (multiple operational databases), local snapshot tables |
| Integration | External Lagride partner API (corporate allocation balance) |

## Architecture

```
Browser (React SPA, :8685)
        │  /api/v1/* (dev proxy / Nginx in production)
        ▼
Single FastAPI application (:6563)
        ├── management      auth, accounts, RBAC, templates
        ├── data_dashboard  daily snapshot analytics
        ├── employee        wallets & ride details
        ├── order           completed orders & GMV
        └── recharge        recharge records & reconciliation
        │
        ▼
MySQL databases (gac_user, gac_pay, gac_order, management)
        + external Lagride API
```

Each module follows the same layered structure — `api/routes` (HTTP), `schemas` (validation), `services` (business logic), `models` (ORM), and `core` (database engines, settings and external clients). Modules communicate only through well-defined service interfaces.

The **Overview** workspace does not query operational databases on demand. Instead, a background job materializes daily snapshots into four local tables once a day, so the dashboard stays fast and stable even when upstream data changes.

## Project Structure

```
toB-Dashboard/
├── backend/                     # Single FastAPI application
│   ├── app.py                   # Sole entrypoint — uvicorn on 127.0.0.1:6563
│   ├── management/              # Accounts, authentication, RBAC, templates
│   ├── data_dashboard/          # Daily snapshot analytics (Overview)
│   ├── employee/                # Employee wallets & ride details
│   ├── order/                   # Completed orders & GMV
│   └── recharge/                # Recharge records & reconciliation
├── frontend/                    # React 19 + Vite single-page app
│   ├── src/
│   │   ├── features/            # admin, auth, columns, order, overview
│   │   ├── i18n/                # Custom zh/en language context
│   │   ├── services/
│   │   ├── App.tsx
│   │   └── main.tsx
│   └── vite.config.ts           # Dev proxy: /api -> 127.0.0.1:6563
├── port/                        # Shared .env + per-module docs & OpenAPI
│   └── .env                     # Local configuration (git-ignored)
├── SQL/                         # Database schema scripts
├── docs/
│   └── images/                  # UI screenshots
├── LICENSE
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.10+
- Node.js 18+ and npm
- Access to the MySQL data sources

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r management/requirements.txt
```

Create the shared configuration file at `port/.env` (see [Configuration](#configuration)), then start the API:

```bash
python app.py
```

The backend listens on `http://127.0.0.1:6563`. Interactive API docs are available at `http://127.0.0.1:6563/docs`.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:8685` in your browser. The Vite dev server automatically proxies `/api` requests to the backend on port `6563`.

### Production build

```bash
cd frontend
npm run build      # outputs to dist/
npm run preview    # preview the production build locally
```

## Configuration

All configuration is read from a single git-ignored file, `port/.env`. **Never commit real credentials.** The table below lists the available variables; provide values appropriate to your environment.

| Group | Variables | Purpose |
| --- | --- | --- |
| Management DB | `MGMT_DB_HOST`, `MGMT_DB_PORT`, `MGMT_DB_USER`, `MGMT_DB_PASSWORD`, `MGMT_DB_NAME` | Local management database (accounts, permissions) |
| Security | `MGMT_CORS_ORIGINS`, `MGMT_TOKEN_SECRET`, `MGMT_TOKEN_EXPIRE_SECONDS` | CORS allow-list, token signing secret and lifetime |
| User DB | `GAC_USER_DB_HOST`, `GAC_USER_DB_PORT`, `GAC_USER_DB_USER`, `GAC_USER_DB_PASSWORD`, `GAC_USER_DB_NAME` | Read-only user / company database |
| Payment DB | `GAC_PAY_DB_HOST`, `GAC_PAY_DB_PORT`, `GAC_PAY_DB_USER`, `GAC_PAY_DB_PASSWORD`, `GAC_PAY_DB_NAME` | Read-only payment / wallet database |
| Recharge | `RECHARGE_CUTOFF`, `RECHARGE_SYNC_INTERVAL_SECONDS` | Sync window and cadence |
| Order | `ORDER_CUTOFF`, `ORDER_SYNC_INTERVAL_SECONDS` | Sync window and cadence |
| Lagride API | `LAGRIDE_BASE_URL`, `LAGRIDE_WEB_ORIGIN`, `LAGRIDE_ACCOUNT`, `LAGRIDE_PASSWORD`, `LAGRIDE_COMM_HEADER`, `LAGRIDE_MODULE` | Upstream partner integration (server-side only) |
| Dashboard | `DASHBOARD_SYNC_HOUR`, `DASHBOARD_SYNC_MINUTE`, `DASHBOARD_TIMEZONE`, `DASHBOARD_HISTORY_START_MONTH` | Daily snapshot schedule and history range |

## Scheduled Jobs

| Job | Schedule | Description |
| --- | --- | --- |
| Overview snapshot | Every day at 17:00 (Asia/Shanghai) | Full refresh of company, monthly, daily-trend and order-composition snapshot tables, including the Lagride balance |
| Order sync | Every hour | Pulls completed orders within the configured window |
| Recharge sync | Every 2 hours | Pulls recharge records within the configured window |

## API Documentation

- Interactive Swagger UI: `http://127.0.0.1:6563/docs` (with the backend running)
- Per-module documentation and OpenAPI exports live under [`port/`](port/)
- A consolidated interface reference is available in `接口文档.md`

## Screenshots

### Employees

Employee wallets, recharge thresholds, monthly spend and period-over-period comparison.

![Employees](docs/images/employees.png)

### Orders

Completed order and GMV lookup with multi-dimensional filters.

![Orders](docs/images/orders.png)

### Recharge

Recharge amount, queue, reconciliation records and status.

![Recharge](docs/images/recharge.png)

### Permissions

Account management and granular module / field access control.

![Permissions](docs/images/permissions.png)

## Deployment

For a Linux server deployment (Nginx reverse proxy, process management and firewall), refer to `服务器部署文档-HCE.md`.

## License

Released under the [MIT License](LICENSE).
