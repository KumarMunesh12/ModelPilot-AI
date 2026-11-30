# ModelPilot AI

**Intelligent Task Compilation & Model Routing for Coding Agents — Powered Exclusively by Google Gemini**

ModelPilot AI is a full-stack AI infrastructure layer that sits between coding agents (OpenCode, Antigravity MCP, or any OpenAI-compatible client) and the Google Gemini API. Instead of routing every coding prompt to a single expensive flagship model, ModelPilot compiles each task into a validated **Task Execution Plan (TEP)**, evaluates configured Gemini models against complexity, capability, context, and budget constraints, executes on the lowest-cost eligible model with bounded fallback, and records real usage metrics in SQLite.

---

## Problem Statement

AI coding agents typically send every task — from explaining a 3-line Python function to architecting a multi-tenant authentication service — to the same flagship model. This wastes API credits, tokens, and latency on simple requests while lacking structured observability over model selection and actual spend.

## Solution

ModelPilot AI separates AI inference into two logical Google Gemini responsibilities:

1. **ROLE A — Task Compiler Intelligence (`TaskCompilerService`):** Analyzes natural-language coding tasks with Gemini structured output (`gemini-3.5-flash-lite`) and strictly validates a Pydantic `TaskExecutionPlan` (category, language, framework, complexity 1–10, reasoning/context/risk levels, required capabilities, and token estimates).
2. **ROLE B — Coding Task Execution (`ExecutionService`):** Runs the requirement-first `RoutingEngine` to select the lowest-cost eligible Gemini model, executes the coding task via the official `google-genai` SDK with bounded fallback, extracts real provider usage metadata, calculates actual cost only when verified pricing and token counts exist, and persists metrics to SQLite.

---

## Key Features

- **Google Gemini Only (`google-genai` SDK):** Zero third-party AI inference providers. All analysis, routing execution, streaming, and tool calling run exclusively through Google Gemini.
- **Validated Task Compiler:** Strict Pydantic validation (`extra="forbid"`, complexity 1–10, enum categories/risk/capabilities) rejecting invalid structured outputs.
- **Configurable Gemini Model Registry:** Verified metadata, capabilities, context/output limits, standard-tier pricing, and live API availability checks via `client.models.list()`. Unrecognized models are marked `unknown` rather than guessed.
- **Requirement-First Cost-Optimal Router:** Never selects a model solely because it is cheap; enforces capability, complexity, reasoning tier, context window, output token, availability, and user budget (`budget_usd`) constraints, with bounded quota/availability fallback.
- **OpenAI-Compatible Gateway (`/v1/chat/completions`):** Drop-in compatibility for coding agents (non-streaming, SSE streaming, tool/function calling) backed 100% by Google Gemini.
- **MCP Server (`app.integrations.mcp_server`):** Official Python `mcp` SDK server exposing 6 tools (`analyze_task`, `recommend_model`, `estimate_cost`, `get_routing_plan`, `execute_task`, `get_usage_stats`).
- **SQLite Persistence & Real Analytics:** Stores non-sensitive task metadata and execution metrics (never raw user source code) with Recharts visualizations and a real baseline comparison mode.
- **SaaS Dashboard (React + Vite + Tailwind CSS + Recharts):** 7 responsive pages — Overview, Task Analyzer, Model Routing, Execution & History, Usage Analytics, Agent Integrations, and Settings.

---

## Architecture

```mermaid
flowchart LR
    Agent["Coding Agents (OpenCode / Antigravity MCP / Dashboard)"] --> Gateway["FastAPI API & OpenAI-Compatible Gateway (/v1/chat/completions)"]
    Agent --> MCP["ModelPilot MCP Server (stdio, 6 tools)"]
    Gateway --> Compiler["ROLE A: Gemini Task Compiler (TaskExecutionPlan)"]
    MCP --> Compiler
    Compiler --> Router["Intelligent Routing Engine (Capabilities, Complexity, Context, Budget)"]
    Registry["Gemini Model Registry (Verified Metadata & Live Availability)"] --> Router
    Router --> Executor["ROLE B: Execution Service (Bounded Fallback)"]
    Executor --> Gemini["Google Gemini API (Official google-genai SDK)"]
    Executor --> DB["SQLite + SQLAlchemy (TaskRecord & ExecutionRecord)"]
    DB --> Dashboard["React + Vite + Recharts Dashboard"]
```

---

## Gemini Model Registry (Default Configuration)

| Model ID | Display Name | Context / Max Output | Standard Paid Tier Pricing (per 1M) | Max Complexity | Reasoning Tier |
| --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | Gemini 3.5 Flash-Lite | 1,048,576 / 65,536 | \$0.30 in / \$2.50 out | 4 / 10 | low |
| `gemini-3.5-flash` | Gemini 3.5 Flash | 1,048,576 / 65,536 | \$1.50 in / \$9.00 out | 7 / 10 | medium |
| `gemini-3.1-pro-preview` | Gemini 3.1 Pro Preview | 1,048,576 / 65,536 | \$2.00 in / \$12.00 out (≤200k) | 10 / 10 | high |

Routing aliases exposed on `GET /v1/models`:
- `modelpilot/auto` — Automatic Task Compiler + lowest-cost eligible Gemini model
- `modelpilot/economy` — Cost-prioritized routing for low-to-medium tasks
- `modelpilot/balanced` — Balanced routing (minimum medium reasoning tier)
- `modelpilot/reasoning` — High-reasoning tier routing for complex architecture & security

---

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health and Gemini configuration status |
| `GET` | `/api/providers` | Live Google Gemini connectivity and verified model availability |
| `GET` | `/api/models` | Detailed Gemini model registry & routing aliases (`?refresh=true` syncs live) |
| `GET` | `/v1/models` | OpenAI-compatible model & alias listing |
| `POST` | `/api/analyze-task` | Compile a coding task into a validated `TaskExecutionPlan` |
| `POST` | `/api/route-task` | Evaluate models and return a `RoutingDecision` with candidate breakdown |
| `POST` | `/api/execute-task` | Compile, route, execute on Gemini, persist metrics, and return usage/cost |
| `GET` | `/api/executions` | Recent in-memory execution records |
| `GET` | `/api/analytics` | Aggregate SQLite analytics (tasks, tokens, estimated vs actual cost, latency) |
| `GET` | `/api/analytics/executions` | Persisted SQLite execution history |
| `POST` | `/api/analytics/compare` | Run both ModelPilot auto-routing and a fixed Gemini baseline on the same task |
| `POST` | `/v1/chat/completions` | OpenAI-compatible Gemini gateway (auth via `MODELPILOT_API_KEY`, streaming + tools) |

---

## Coding Agent Integrations

### 1. OpenCode (Custom OpenAI-Compatible Provider)

Copy [docs/opencode-config.example.json](docs/opencode-config.example.json) into your OpenCode configuration (`opencode.json`), set `MODELPILOT_API_KEY` in your shell, and point `baseURL` to your ModelPilot backend (`/v1`):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "modelpilot": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "ModelPilot AI (Gemini Router)",
      "options": {
        "baseURL": "http://127.0.0.1:8000/v1",
        "apiKey": "{env:MODELPILOT_API_KEY}"
      },
      "models": {
        "modelpilot/auto": { "name": "ModelPilot Auto (Gemini)" },
        "modelpilot/economy": { "name": "ModelPilot Economy (Gemini)" },
        "modelpilot/balanced": { "name": "ModelPilot Balanced (Gemini)" },
        "modelpilot/reasoning": { "name": "ModelPilot Reasoning (Gemini)" }
      }
    }
  },
  "model": "modelpilot/modelpilot/auto"
}
```

### 2. Antigravity & MCP-Compatible Agents

Add [docs/antigravity-mcp-config.example.json](docs/antigravity-mcp-config.example.json) to your MCP client configuration:

```json
{
  "mcpServers": {
    "modelpilot-ai": {
      "command": "/home/munesh-kumar/ModelPilot/backend/.venv/bin/python",
      "args": ["-m", "app.integrations.mcp_server"],
      "cwd": "/home/munesh-kumar/ModelPilot/backend",
      "env": {
        "PYTHONPATH": "/home/munesh-kumar/ModelPilot/backend"
      }
    }
  }
}
```

> **Important boundary:** MCP exposes ModelPilot's 6 tools (`analyze_task`, `recommend_model`, `estimate_cost`, `get_routing_plan`, `execute_task`, `get_usage_stats`) for explicit agent tool calls; it does not automatically intercept an agent's native model requests. Use `/v1/chat/completions` for automatic completion routing.

---

## Local Installation

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edit backend/.env and add your GEMINI_API_KEY and MODELPILOT_API_KEY
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api`, `/v1`, and `/health` to `http://127.0.0.1:8000`.

### Run Tests & Live Demo

```bash
# Backend unit & API test suite (41 tests)
cd backend && .venv/bin/pytest -v

# Live 3-task Gemini demonstration + baseline comparison
cd backend && PYTHONPATH=. .venv/bin/python scripts/run_demo.py
```

---

## Live 3-Task Demonstration Results (Observed Against Real Google Gemini API)

Executed with `backend/scripts/run_demo.py` using real Google Gemini API calls:

1. **Task 1 (Simple):** *"Explain this Python function: `def fib(n): ...`"*
   - Compiled: `code_explanation`, complexity `1/10`, low risk
   - **Baseline Comparison (same task executed twice):**
     - ModelPilot Auto-Routed (`gemini-3.5-flash-lite`): `852` tokens, **\$0.0019298**, `2,408 ms`
     - Fixed Baseline (`gemini-3.5-flash`): **\$0.0180105**
     - **Measured Savings:** **89.29%** (**\$0.0160807**)
2. **Task 2 (Medium):** *"Create a React registration component with validation."*
   - Compiled: `frontend_development`, complexity `4/10`, TypeScript/React
   - Routed to & executed on `gemini-3.5-flash`: `4,333` tokens (`68` in / `3,225` out / `1,040` thoughts), **\$0.038487**, `16,686 ms`
3. **Task 3 (Complex):** *"Design a FastAPI authentication system with JWT, database models and role-based authorization."*
   - Compiled: `backend_development`, complexity `8/10`, high risk, capabilities `['code_generation', 'security_analysis', 'architecture', 'structured_reasoning']`
   - Router selected `gemini-3.1-pro-preview`; upon encountering a free-tier `429 RESOURCE_EXHAUSTED` quota limit, bounded fallback completed on `gemini-3.5-flash`: `5,252` tokens, **\$0.046698**, `21,074 ms`

---

## Deployment

### Backend (Render)

A ready-to-use Blueprint is provided in [render.yaml](render.yaml):
- **Root Directory:** `backend`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check:** `/health`
- **Required Env Vars:** `GEMINI_API_KEY`, `MODELPILOT_API_KEY`, `CORS_ORIGINS=https://your-vercel-app.vercel.app`

### Frontend (Vercel)

Configured via [frontend/vercel.json](frontend/vercel.json) and [frontend/.env.example](frontend/.env.example):
- **Root Directory:** `frontend`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **Environment Variable:** `VITE_API_URL=https://YOUR-RENDER-BACKEND-URL`
- **Never** add `GEMINI_API_KEY` or `MODELPILOT_API_KEY` to Vercel frontend environment variables.

---

## Security & Known Limitations

- **Secret Isolation:** `GEMINI_API_KEY` is read strictly on the backend and never exposed to the frontend, logs, or coding agents. Agents authenticate with a separate `MODELPILOT_API_KEY`.
- **Input & Abuse Controls:** Request body size limit (`MAX_REQUEST_BODY_BYTES`), sliding-window rate limiting (`RATE_LIMIT_REQUESTS_PER_MINUTE`), strict model/alias validation, CORS allow-listing, no arbitrary URL forwarding, and no backend shell/code execution.
- **Minimal Data Retention:** SQLite persists only task category, language, complexity, token counts, costs, and latency — not raw user code or prompts.
- **Known Limitations:**
  - SQLite is intended for single-instance MVP deployments; swap `DATABASE_URL` to PostgreSQL (`postgresql+asyncpg://...`) for multi-replica production scaling.
  - Pricing estimates reflect Google's standard paid-tier rates for prompts ≤ 200k tokens; actual billing depends on your Google AI account tier.
  - On free-tier Gemini keys, `gemini-3.1-pro-preview` may enforce strict 429 rate limits; ModelPilot records failed attempts and falls back cleanly to eligible models within budget.
  - OpenAI-compatible gateway has been tested on non-streaming chat, SSE streaming, and single-turn function tool calling; multi-modal image inputs and OpenAI Assistants/Batch APIs are out of scope.

---

## Implementation Checklist

- [x] Phase 1: Environment Setup & Project Structure
- [x] Phase 2: Gemini API Integration
- [x] Phase 3: Gemini Task Compiler
- [x] Phase 4: Gemini Model Registry
- [x] Phase 5: Intelligent Routing Engine
- [x] Phase 6: Real Coding Task Execution
- [x] Phase 7: OpenAI-Compatible API Gateway (Gemini-backed)
- [x] Phase 8: MCP Server Integration
- [x] Phase 9: Database & Analytics
- [x] Phase 10: Frontend Dashboard
- [x] Phase 11: Coding Agent Integrations (OpenCode & Antigravity MCP)
- [x] Phase 12: Security & Reliability
- [x] Phase 13: Deployment Readiness (Render + Vercel)
- [x] Phase 14: Documentation & Hackathon Demo
