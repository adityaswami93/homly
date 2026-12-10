# Homly

Homly is a **family operating system** — a platform that brings together the financial and administrative life of a household into one place, meeting families where they already are: WhatsApp.

The first module is expense tracking. Household members photograph receipts in a shared WhatsApp group; the bot OCR-analyses them, stores structured data, and delivers weekly summaries back to the group. A web dashboard covers spending analytics, reimbursements, insurance policy management, and bot configuration. The architecture is intentionally modular — built to grow new modules (tasks, documents, calendars, etc.) on top of the same multi-tenant shell.

**[Live demo →](https://homly-six.vercel.app)** · [How AI is used](AI.md) · [Roadmap](ROADMAP.md)

> Demo credentials available on request.

---

## Screenshots

**Expenses — weekly overview**
![Expenses overview](documents/screenshots/expenses-overview.png)

**Insurance — policy manager**
![Insurance policies](documents/screenshots/insurance-policies.png)

**Insurance — AI coverage checker**
![Coverage checker](documents/screenshots/coverage-checker.png)

---

## Modules

### Expenses
- **WhatsApp receipt capture** — photo a receipt in the group; the bot OCRs and categorises it automatically
- **Structured line items** — vendor, total, tax, individual items, categories (groceries, transport, F&B, etc.)
- **Weekly summaries** — scheduled digest sent to the WhatsApp group with category totals and flagged receipts
- **Overview** — this week's spending by category with receipt list
- **History** — full transaction history across all weeks
- **Analytics** — category and vendor breakdown with charts
- **Insights** — price trends and spending patterns over time
- **Pantry** — household stock tracker (in stock / low / out), updated from grocery receipts and fridge photos after the group confirms
- **Budgets** — set monthly category budgets; track burn rate in real time
- **Price Intelligence** — cross-household item price comparison by vendor
- **Reimburse** — mark receipts as reimbursable; track and settle outstanding amounts
- **Commands** — household-defined custom WhatsApp commands

### Insurance
- **Policies** — store policies with provider, coverage type, premium, renewal date, and insured person
- **Renewals** — countdown sorted by date; reminders go to the WhatsApp group at 30 and 7 days out
- **Coverage Checker** — ask a plain-English question ("am I covered for overseas hospitalisation?"); AI answers based on your household's actual policies
- **Gaps** — analyses your household profile against your policies to surface coverage gaps

### Chores
- **Today / History** — recurring household chores (once, daily, weekly), marked done or skipped from the dashboard or by chat
- **Helper leave** — leave requests from the group, approved or denied by an admin
- **Agent-assisted setup** — describe the helper's week in free text; an LLM proposes starter chores and off-days for the family to review
- **Daily task message** — sent to the group each morning, skipped on the helper's off-days

### Savings
- **Overview / History** — household savings and net-worth tracking

### WhatsApp assistant
- **Chat** — members ask questions in the group in plain language ("how much did we spend on groceries this month?", "add milk to the shopping list", "mark laundry done") and the assistant answers from the household's data
- **Proactive check-ins** — once a day the assistant reviews the household's data and messages the group only if something is worth flagging (a budget running over, a policy renewing soon, a staple running low)
- **Memory** — keeps the group's recent conversation for follow-ups, and remembers standing preferences ("remember I don't eat pork")
- **Configurable persona** — name, tone, and when it speaks up (only when addressed, smart, or always) are per-household settings

### Platform
- **Multi-household** — one backend and one WhatsApp bot serve multiple households; all data is isolated by `household_id`
- **Invite system** — admins invite members by email; role-based access (admin / member)
- **MCP server** — query a household's data from Claude (Claude Code, Claude Desktop, or a claude.ai custom connector) with a per-household key
- **Extensible shell** — two-level nav (rail + subnav) designed to accommodate new modules without layout changes
- **Mobile** — the frontend is wrapped for iOS and Android with Capacitor (see `frontend/MOBILE.md`)

---

## Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 16, React, TypeScript, Tailwind CSS, Capacitor |
| Backend | FastAPI, Python 3.11, APScheduler |
| Agents | LangGraph, LangChain |
| Database | Supabase (PostgreSQL + Auth + Storage), migrations via Alembic |
| WhatsApp bot | Node.js, Baileys (WA multi-device) |
| LLMs (all via OpenRouter) | Claude Sonnet for the tool-calling agents; Gemini 2.5 Flash Lite for receipt OCR and message classification |
| MCP | Python `mcp` SDK — stdio and Streamable HTTP transports |
| Hosting | Vercel (frontend) · Railway (backend + bot) |

---

## Architecture

```mermaid
graph TD
    WA["📱 WhatsApp Group"]

    subgraph Railway
        BOT["WhatsApp Bot\nNode.js · Baileys"]
        subgraph API["Backend API · FastAPI"]
            GRAPH["Message graph\nLangGraph: classify → route"]
            SUP["Chat supervisor\nReAct tool-calling loop"]
            PRO["Proactive agent\nsame ReAct loop, daily"]
            TOOLS["Domain tools\nexpenses · budgets · pantry · insurance\nsavings · reminders · chores · preferences"]
            SCHED["APScheduler\nsummaries · renewals · daily chores"]
            MCP["MCP server"]
        end
    end

    subgraph External
        LLM["OpenRouter\nClaude · Gemini"]
    end

    subgraph Supabase
        DB["PostgreSQL"]
        AUTH["Auth"]
        STORAGE["Storage\n(receipt images)"]
    end

    FE["Dashboard\nNext.js · Vercel"]
    CLAUDE["Claude\n(MCP client)"]

    WA -->|"every group message"| BOT
    BOT -->|"POST /internal/graph-invoke"| GRAPH
    GRAPH -->|"receipt / fridge photo → OCR"| LLM
    GRAPH -->|"questions & commands"| SUP
    SUP --> TOOLS
    PRO --> TOOLS
    SUP & PRO -->|"reasoning + tool calls"| LLM
    SCHED --> PRO
    TOOLS --> DB
    GRAPH --> STORAGE
    API -->|"reply / queued message"| BOT
    BOT -->|"send"| WA
    FE -->|"JWT requests"| API
    AUTH -->|"JWT verification"| API
    CLAUDE -->|"per-household key"| MCP
    MCP --> DB
```

### How a WhatsApp message is handled

The bot forwards every group message — text or image — to `POST /internal/graph-invoke`. It holds no database credential and runs no business logic of its own: it routes by group (`groupJid → household`), forwards, and sends whatever comes back.

The backend runs each message through a LangGraph state machine (`backend/agents/homly_graph.py`):

1. **Classify.** Images are sorted into receipt / recipe / fridge photo / other. Text is classified by a small LLM call, with a keyword fallback if that call fails. The same node decides whether the bot should answer at all, based on the household's engagement mode and whether the bot was @mentioned, replied to, named, or is mid-conversation (`services/bot_profile.py`).
2. **Route.** Receipts go to vision OCR and are saved. Grocery receipts and fridge photos then ask the group to confirm pantry updates; the reply is handled in a later run, joined by a database row. Questions and commands go to the chat supervisor.
3. **Supervisor.** `backend/agents/orchestrator/supervisor.py` is a Claude tool-calling agent. Its tools are the eight domain handlers registered in `agents/orchestrator/registry.py`. It loops — call a tool, read the result, call another if needed — then answers. If it hits its iteration cap mid-tool-call, it is forced to answer in text, so the group never gets silence.
4. **Memory.** The group's recent transcript (`services/conversation.py`) and remembered preferences (`services/preferences.py`) are folded into the prompt on every run.

### The shared ReAct loop

The chat supervisor and the proactive agent are built on the same agent ⇄ tools skeleton, `backend/agents/orchestrator/react_loop.py`. Each supplies its own tool executor and system prompt; they differ in what happens at the iteration cap (the supervisor must answer; the proactive agent may end silently).

Adding a domain means writing one handler class with a manifest and registering it in `registry.py`. The supervisor can then call it, and `/help` lists it.

### Proactive agent

`backend/agents/proactive_agent.py` runs at 08:00 SGT for every household that hasn't switched it off. Nobody has asked it anything: it checks budgets, pantry, insurance, savings, reminders and chores through **read-only** tools, then either calls `notify_household` with a message it writes, or `no_action`. Write intents are refused in code, not just in the prompt. The same finding isn't re-sent within 24 hours (`services/proactive_notifications.py`).

### Scheduled jobs

All scheduled work runs in the backend (`backend/services/whatsapp_scheduler.py`), not the bot: per-household weekly summaries, insurance renewal reminders (09:00 SGT), the daily chores message (07:00 SGT), and the proactive check (08:00 SGT). Outgoing messages are queued and delivered by the bot, which polls `/internal/messages`.

### MCP server

Lets Claude query and analyse one household's receipts, weeks, vendors, budgets, insurance and price history. Two transports share the same tools and data layer (`backend/services/mcp_queries.py`):

- **Local stdio** — `backend/mcp_server/server.py`, for Claude Code / Claude Desktop
- **Remote Streamable HTTP** — mounted at `/mcp/server/<key>/`, for claude.ai's "Add custom connector"

Household admins generate and revoke keys under Settings → MCP. Only a SHA-256 hash of each key is stored, each key is bound to one household, and revocation applies on the next request. Setup: `backend/mcp_server/README.md`.

---

## Project Structure

```
homly/
├── backend/
│   ├── api/
│   │   ├── main.py                  # FastAPI app, middleware, routers, MCP mount, scheduler startup
│   │   ├── middleware/auth.py       # Supabase JWT auth (JWKS)
│   │   └── routers/                 # One router per domain — expenses, households, settings,
│   │                                #   insurance, tasks (chores), pantry, budgets, savings,
│   │                                #   reimbursements, reminders, recipe, analytics, insights,
│   │                                #   admin, setup (QR flow), internal + wa_auth (bot-only),
│   │                                #   mcp_data + mcp_keys, …
│   ├── agents/
│   │   ├── homly_graph.py           # LangGraph message graph: classify → route
│   │   ├── orchestrator/
│   │   │   ├── supervisor.py        # Chat supervisor (Claude, tool-calling)
│   │   │   ├── react_loop.py        # Shared agent ⇄ tools loop
│   │   │   └── registry.py          # Registered domain tools — the extension point
│   │   ├── query/                   # Domain handlers: grocery, budgets, pantry, insurance,
│   │   │                            #   savings, reminders, tasks, preferences
│   │   ├── proactive_agent.py       # Daily unprompted check
│   │   └── receipt_agent.py         # Vision OCR → structured receipt JSON
│   ├── services/                    # Shared logic: db client, LLM clients, conversation memory,
│   │                                #   preferences, bot persona, reimbursement, scheduler, …
│   ├── mcp_server/                  # MCP server (stdio + remote)
│   ├── alembic/                     # Migration runner
│   ├── migrations/                  # Source-of-truth SQL, applied via Alembic
│   ├── tests/                       # pytest suite (run in CI)
│   ├── whatsapp/                    # Node.js bot (Baileys)
│   │   ├── index.js                 # Connect, forward messages, deliver queued messages
│   │   └── db-auth-state.js         # Baileys session, persisted via /internal/wa-auth/*
│   └── requirements.txt
├── frontend/
│   ├── config/apps.ts               # Navigation config (single source of truth)
│   ├── app/
│   │   ├── (shell)/                 # Auth-guarded shell layout
│   │   │   ├── expenses/            # Overview, Pantry, History, Analytics, Budgets, Reimburse, …
│   │   │   ├── insurance/           # Policies, Renewals, Coverage, Gaps
│   │   │   ├── chores/              # Today, History, Leave, Setup wizard
│   │   │   ├── savings/             # Overview, History
│   │   │   ├── admin/               # Super-admin: households, invites, price intelligence
│   │   │   ├── settings/page.tsx    # Household, assistant, WhatsApp and MCP settings
│   │   │   └── setup/page.tsx       # QR scan + group selection
│   │   └── components/shell/        # Rail, Subnav, Topbar, BottomTabBar
│   ├── lib/                         # Supabase client, API URL, axios with JWT interceptor
│   ├── android/ · ios/              # Capacitor native shells
│   └── capacitor.config.ts
├── documents/                       # Per-change implementation + release notes
└── .github/workflows/ci.yml         # Backend lint + tests, frontend lint + typecheck + build
```

---

## Local Development

### Prerequisites

- Node.js 18+
- Python 3.11+
- A [Supabase](https://supabase.com) project (free tier)
- An [OpenRouter](https://openrouter.ai) API key

### 1. Backend + database

```bash
cd backend
pip install -r requirements.txt

# Create backend/.env
SUPABASE_URL=https://yourproject.supabase.co
SUPABASE_KEY=your_service_role_key
# Session pooler connection string (Supabase → Connect). Used by Alembic and by
# the LangGraph checkpointer; without it the message graph runs stateless.
SUPABASE_DB_URL=postgresql://postgres.[project-ref]:[password]@aws-0-[region].pooler.supabase.com:5432/postgres
OPENROUTER_API_KEY=your_openrouter_key
# Shared secret for the bot's /internal/* calls. Use a random value: it grants
# access to every household.
INTERNAL_KEY=choose-a-random-secret
# Optional: override the agents' model (default: Claude Sonnet via OpenRouter)
# AGENT_MODEL=anthropic/claude-sonnet-5

alembic upgrade head        # apply all migrations — see backend/migrations/README.md
uvicorn api.main:app --reload --port 8000
```

Run tests with `pytest` from `backend/`.

### 2. WhatsApp Bot

```bash
cd backend/whatsapp
npm install

# Create backend/whatsapp/.env
# No Supabase credentials here — the bot reaches the database only through the
# backend's /internal/* endpoints. See "Authentication" below.
FASTAPI_URL=http://localhost:8000
INTERNAL_KEY=choose-a-random-secret   # must match backend/.env

npm start
# Scan the QR code in your terminal with WhatsApp → Linked Devices → Link a Device
```

### 3. Frontend

```bash
cd frontend
npm install

# Create frontend/.env.local
NEXT_PUBLIC_SUPABASE_URL=https://yourproject.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your_supabase_anon_key
NEXT_PUBLIC_API_URL=http://localhost:8000

npm run dev
# Open http://localhost:3000
```

---

## Deployment

### Backend + Bot → Railway

1. Create two Railway services from the same repo:
   - **FastAPI**: root `backend/`, start command `uvicorn api.main:app --host 0.0.0.0 --port $PORT`
   - **WhatsApp bot**: root `backend/whatsapp/`, start command `npm start`
2. Add env variables to each service; set the bot's `FASTAPI_URL` to the FastAPI Railway URL
3. First run: open Railway logs for the bot service and scan the QR code

### Frontend → Vercel

1. Import the repo, set root directory to `frontend/`
2. Add env variables (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_API_URL`)
3. Update CORS in `backend/api/main.py` to include your Vercel deployment URL

---

## Estimated Running Cost

| Service | Cost |
|---------|------|
| Railway (backend + bot) | ~$5/month |
| Supabase | Free tier |
| Vercel | Free tier |
| OpenRouter — receipt OCR | ~$0.10/month (≈20 receipts/week) |
| OpenRouter — chat and proactive agents | Varies with message volume |
| **Total** | **~$5/month + agent usage** |

---

## Authentication

- **Users** — Supabase JWT; the frontend attaches it as `Authorization: Bearer` on every request.
  Super-admin status is read from the token's `app_metadata` claim, never `user_metadata`
  (which the user can write to themselves — see `backend/migrations/037_super_admin_app_metadata.sql`)
- **WhatsApp bot** — `X-Internal-Key` only. It holds **no** Supabase credential: the service
  role key bypasses RLS on every table, and that process parses untrusted input from the
  public internet, so its three database operations go through `/internal/settings`,
  `/internal/reminders` and `/internal/wa-auth/*` instead
- **Internal endpoints** (`/internal/*`) — validated via `X-Internal-Key`, not JWT, through
  `services/internal_auth.py`, the only code that reads the key (a test enforces this). It
  has no default — if `INTERNAL_KEY` is unset, every internal request is refused with 503. `/setup/*` is **not** in this group — those are ordinary JWT endpoints,
  and `/setup/reset-qr` additionally requires household admin
- **MCP clients** — per-household keys from `POST /mcp/keys` (admin only), stored as SHA-256
  hashes and independently revocable. The local server sends the key as a bearer token; the
  remote server takes it in the URL path, because claude.ai's connector dialog has no header field

---

## License

This repository is public for viewing purposes only. All rights reserved — see [LICENSE](LICENSE) for details. No permission is granted to copy, modify, or reuse this code without prior written consent.
