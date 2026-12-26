# Clothify Fashion Marketplace

Clothify is a full-stack multi-agent fashion marketplace web application featuring a **Luxury / Minimal / Editorial** storefront built with **FastAPI**, **PostgreSQL (SQLAlchemy + Alembic)**, **LangGraph + Gemini**, and **React (TypeScript + Vite + Tailwind CSS)**.

---

## 1. Project Overview

Clothify brings together a modern buyer storefront, a Seller Studio for merchants, and **Yuzu (ยูซุ)** — Clothify's orange-cat AI concierge chatbot integrated directly into the storefront drawer.

- **Storefront & Seller Platform:** Clean editorial design with full buyer shopping flow (browse catalog, variant-level stock checks, shopping bag, checkout & slip upload, order tracking) and seller operations (listing management, shipment updates, claim approval/rejection, CRM tags).
- **Yuzu (ยูซุ) AI Chatbot:** Floating client care drawer (`ChatWidget.tsx`) with custom mascot avatar (`/yuzu-avatar.png`), bilingual Thai/English support, fast rule-based routing, real database lookups, strict JWT/IDOR protection on orders, and a policy knowledge base (`faq_policies.md`).

---

## 2. Key Features

### Core Marketplace & Storefront (`frontend/` & `backend/`)
- **Authentication & Profile (`/api/auth/*`):** Register, login (JWT HS256 + bcrypt password hashing), profile retrieval & updates. One account can shop as a buyer and open a **Seller Studio** store (`/api/seller/become-seller`).
- **Product Catalog & Variant Stock (`/api/products/*`):** Active product listing, search/category/color/price filters, product detail view, and authoritative variant-level stock checks (`Stock.available_quantity`).
- **Checkout & Fast-Link Sessions (`/api/checkout/*`):** Expiring fast-checkout links bound to specific product/variant/quantity without premature stock locking.
- **Orders, Payment Slip & Tracking (`/api/orders/*`):** Order creation, bank-transfer slip upload (`UPLOADED` evidence state), simulated payment verification, order cancellation, and buyer order history/tracking.
- **Seller Studio (`/api/seller/*`):** Product CRUD, seller order list, shipment tracking updates, warranty/return claim review (explicit human seller approve/reject endpoints), and CRM tags.
- **AI Agent Workflows (`/api/agent/*`):**
  - `POST /api/agent/chat` — Yuzu multi-agent customer support chatbot.
  - `POST /api/agent/logistics/check-and-ticket` — Logistics tracking check & support ticket creation.
  - `POST /api/agent/claim/submit` — Warranty/return claim submission with advisory AI analysis.

### Yuzu AI Chatbot (`POST /api/agent/chat`)
- **Multi-Agent Architecture (LangGraph `StateGraph`):**
  - **Supervisor Router & Synthesizer (`supervisor.py`):** Fast bilingual keyword/rule router first (0 LLM calls for unambiguous `product`, `order`, `faq` intents), falling back to Gemini only for ambiguous queries when a live API key is configured.
  - **Product Agent (`product_agent.py`):** Real SQLAlchemy queries against active `Product` and variant-level `Stock` records (0 LLM calls; deterministic output).
  - **Order Agent (`order_agent.py`):** Enforces verified JWT authentication (`requires_auth=True`, `suggested_action="SIGN_IN"` for guests) and strict ownership filtering (`Order.user_id == verified_user_id`) to prevent IDOR (0 LLM calls; deterministic output).
  - **FAQ Agent (`faq_agent.py`):** Lightweight bilingual section/keyword retriever backed by `knowledge/faq_policies.md` (9 sections covering Shipping, Return & Exchange, Warranty, Refund, Cancellation, Payment & Security, Sizing & Care, Registration, and Customer Support) with `@lru_cache` keyed by file path and modification time.
- **Gemini Integration (`llm.py`):**
  - Code default is `os.getenv("GEMINI_MODEL", "gemini-2.5-flash")`. Configure `GEMINI_MODEL=gemini-3.5-flash-lite` in `.env` for live API keys where `gemini-2.5-flash` is unavailable.
  - Explicit `timeout=15.0`, `max_retries=1`, client caching (`@lru_cache`), compiled graph caching (`@lru_cache`), and automatic skipping of `thinking_budget=0` for `flash-lite` models.
  - Safe offline fallback (`fallback_no_key` / `mock` mode) when `GEMINI_API_KEY` is missing or set to `"mock-gemini-key"`.
- **Yuzu Persona & Output Safeguards:**
  - Cute orange-cat persona (**ยูซุ / นุด / ค้าบ / น้าค้าบ / นะงับ**) with custom circular avatar (`/yuzu-avatar.png`).
  - Instant local Quick Topics (`ค้นหาสินค้า`, `เช็กสต็อก`) with zero unnecessary API calls, while `เช็กออเดอร์` and `นโยบายการจัดส่ง` call `POST /api/agent/chat`.
  - Global output sanitizer **`clean_yuzu_response`** (`backend/app/services/chatbot/formatter.py`) stripping raw Markdown (`**`, `__`, `# `), stray dashes (`—`, `–`, `-`) between Thai characters, and excess newlines while preserving `-` bullet lists and intentional line breaks.
  - Lightweight `time.perf_counter()` timing logs for routing, DB/FAQ lookup, LLM call, synthesis, and total graph latency.

---

## 3. Tech Stack

### Backend (`requirements.txt`)
- **Framework:** FastAPI, Uvicorn
- **Database & ORM:** PostgreSQL (`psycopg[binary]`), SQLAlchemy, Alembic
- **Validation & Config:** Pydantic, `python-dotenv`, `email-validator`
- **Auth & Security:** `python-jose[cryptography]` (JWT), `bcrypt`
- **AI / Multi-Agent:** LangGraph, `langchain-core`, `langchain-google-genai`, `google-genai`
- **Testing:** `pytest`

### Frontend (`frontend/package.json`)
- **Framework:** React `18.3.1`, React DOM `18.3.1`, TypeScript `5.7.3`
- **Routing:** React Router DOM `6.28.1`
- **Styling:** Tailwind CSS `3.4.17`, PostCSS `8.4.49`, Autoprefixer `10.4.20`
- **Build Tool:** Vite `5.4.14` (`@vitejs/plugin-react` `4.3.4`)

---

## 4. Project Structure

```text
.
├── .agents/skills/                     # Engineering role specs (PM, Architect, FE, BE, QA, Security)
├── backend/
│   ├── alembic.ini                     # Alembic configuration
│   ├── app/
│   │   ├── main.py                     # FastAPI entrypoint, CORS, chatbot INFO logging
│   │   ├── config.py                   # Environment settings & JWT secret validation
│   │   ├── auth.py                     # JWT & bcrypt authentication helpers
│   │   ├── database.py                 # Database setup
│   │   ├── db_connection.py            # SQLAlchemy engine, Base, get_db lifecycle
│   │   ├── models.py                   # SQLAlchemy ORM entities
│   │   ├── schemas.py                  # Pydantic request/response schemas
│   │   ├── routers/
│   │   │   ├── auth.py                 # /api/auth/*
│   │   │   ├── products.py             # /api/products/*
│   │   │   ├── checkout.py             # /api/checkout/*
│   │   │   ├── orders.py               # /api/orders/*
│   │   │   ├── seller.py               # /api/seller/*
│   │   │   └── agent.py                # /api/agent/* (Yuzu chat, logistics, claims)
│   │   └── services/
│   │       ├── ai_service.py           # Advisory AI service
│   │       ├── redis_service.py        # Redis helper
│   │       └── chatbot/
│   │           ├── graph.py            # LangGraph StateGraph & cached runner
│   │           ├── state.py            # ChatbotState & UserContext types
│   │           ├── llm.py              # Cached Gemini LLM factory (timeout/retries/thinking)
│   │           ├── prompts.py          # YUZU_BASE_SYSTEM_RULES & agent prompts
│   │           ├── formatter.py        # clean_yuzu_response global sanitizer
│   │           ├── knowledge/
│   │           │   └── faq_policies.md # Bilingual FAQ & marketplace policy knowledge base
│   │           └── agents/
│   │               ├── supervisor.py   # Fast rule/LLM router & response synthesizer
│   │               ├── product_agent.py# DB-backed product & variant stock specialist
│   │               ├── order_agent.py  # JWT/IDOR-safe order concierge
│   │               └── faq_agent.py    # Cached Markdown section retriever
│   ├── migrations/                     # Alembic migration scripts
│   ├── scripts/                        # Seed & database migration utility scripts
│   └── tests/                          # Pytest unit & integration tests (incl. chatbot suites)
├── docs/
│   ├── agent_contract.md               # Multi-agent engineering contract
│   └── data_schema.md                  # Canonical database schema documentation
├── frontend/
│   ├── .env.example                    # Frontend env template
│   ├── public/
│   │   ├── yuzu-avatar.png             # Yuzu mascot avatar for ChatWidget
│   │   └── clothify-*.png / *.jpg      # Storefront hero banners
│   ├── src/
│   │   ├── App.tsx                     # Routes & layout wrapper
│   │   ├── components/
│   │   │   ├── ChatWidget.tsx          # Yuzu floating chat drawer & Quick Topics
│   │   │   ├── Feedback.tsx
│   │   │   ├── ProductCard.tsx
│   │   │   └── SiteLayout.tsx
│   │   ├── features/marketplace/
│   │   │   └── MarketplaceContext.tsx  # Shared marketplace state
│   │   ├── pages/
│   │   │   ├── Pages.tsx               # Storefront, Auth, Cart, Checkout, Seller Studio
│   │   │   └── OrderTrackingPage.tsx   # Order tracking page
│   │   ├── services/
│   │   │   ├── apiClient.ts
│   │   │   ├── authService.ts
│   │   │   ├── chatService.ts
│   │   │   ├── mockMarketplaceService.ts
│   │   │   ├── orderService.ts
│   │   │   └── productService.ts
│   │   └── types/marketplace.ts
│   ├── package.json
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   ├── vercel.json                     # SPA rewrite config for Vercel
│   └── vite.config.ts
├── tests/                              # Root-level DB & payment verification tests
├── clothy-prd.md                       # Product requirements document
├── requirements.txt                    # Python dependencies (repo root)
├── workflow.md                         # Engineering workflow specification
└── README.md
```

---

## 5. Environment Variables

Create a root `.env` file for the backend and a `frontend/.env` file for the frontend. **Never commit real secrets or `.env` files to Git.**

### Backend (`.env`)
| Variable | Purpose |
| :--- | :--- |
| `ENVIRONMENT` | Runtime environment (`development` / `production`; also reads `APP_ENV`). |
| `DATABASE_URL` | PostgreSQL connection string (e.g., Neon or local PostgreSQL). |
| `JWT_SECRET` | Secret key for signing JWT tokens (required, >=32 chars high-entropy in production; `SECRET_KEY` is accepted as an alias). |
| `ALLOWED_ORIGINS` | Comma-separated CORS allowed origins (defaults to `http://localhost:5173,http://127.0.0.1:5173`). |
| `GEMINI_API_KEY` | Google Gemini API key for live Yuzu LLM responses (if omitted or set to `mock-gemini-key`, Yuzu enters deterministic offline fallback mode). |
| `GEMINI_MODEL` | Gemini model ID (code default: `gemini-2.5-flash`; recommended for new keys: `gemini-3.5-flash-lite`). |
| `GEMINI_TIMEOUT_SECONDS` | Optional LLM request timeout in seconds (default: `15`). |
| `GEMINI_MAX_RETRIES` | Optional LLM retry count (default: `1`). |
| `GEMINI_THINKING_BUDGET` | Optional integer override for Gemini thinking budget (auto-skipped for `flash-lite`). |
| `PAYMENT_RECIPIENT_ACCOUNT` | Recipient account identifier used by payment verification. |
| `REDIS_URL` | Optional Redis connection URL (default: `redis://localhost:6379/0`). |
| `CHROMADB_HOST` / `CHROMADB_PORT` | Optional ChromaDB host/port settings. |

### Frontend (`frontend/.env`)
See `frontend/.env.example`:

| Variable | Purpose |
| :--- | :--- |
| `VITE_API_BASE_URL` | Base URL of the FastAPI backend API without a trailing slash (e.g., `http://127.0.0.1:8000` locally, or your Render service URL in production). |

---

## 6. Local Setup & Running

### Backend (FastAPI / Uvicorn)
From the repository root:

```cmd
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Run database migrations and start the server:

```cmd
cd backend
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Interactive API docs will be available at `http://127.0.0.1:8000/docs`.

### Frontend (Vite / React)
From a separate terminal:

```cmd
cd frontend
npm install
npm run dev
```

The storefront will run at `http://localhost:5173`.

### Running Tests & Production Build

- **Chatbot pytest suite:**
  ```cmd
  .venv\Scripts\pytest.exe backend/tests/test_chatbot_graph.py backend/tests/test_chatbot_api.py -v
  ```
- **Full backend test suite:**
  ```cmd
  .venv\Scripts\pytest.exe backend/tests/ -q
  ```
- **Root-level DB & payment tests:**
  ```cmd
  .venv\Scripts\pytest.exe tests/test_database_connection.py tests/test_payment_verification.py -v
  ```
- **Frontend type-check & production build:**
  ```cmd
  cd frontend
  npm run build
  ```

---

## 7. Deployment

No Docker setup is required for deployment:

- **Backend (Render):**
  - Install dependencies from root `requirements.txt` (`pip install -r requirements.txt`).
  - Run the FastAPI app from `backend/` using Uvicorn (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
  - Set `ENVIRONMENT=production`, `DATABASE_URL`, `JWT_SECRET`, `ALLOWED_ORIGINS` (your Vercel frontend URL), `GEMINI_API_KEY`, and `GEMINI_MODEL=gemini-3.5-flash-lite` in Render environment variables.
- **Frontend (Vercel):**
  - Set the project Root Directory to `frontend`.
  - Build command: `npm run build` | Output directory: `dist`.
  - `frontend/vercel.json` is configured with SPA rewrites (`/(.*)` -> `/index.html`) for React Router.
  - Set `VITE_API_BASE_URL` in Vercel environment variables to your deployed Render backend URL (without a trailing slash).
