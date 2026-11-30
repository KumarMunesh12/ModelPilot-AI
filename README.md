# ModelPilot AI

**Intelligent Task Compilation & Model Routing for Coding Agents (Google Gemini)**

ModelPilot AI analyzes incoming coding tasks using Google Gemini, produces a structured Task Execution Plan, routes each task to the lowest-cost eligible Gemini model that satisfies its complexity, capability, context, and budget constraints, executes the task, and records real usage metrics and analytics.

## Project Status

- [x] Phase 1: Environment Setup & Project Structure
- [x] Phase 2: Gemini API Integration
- [x] Phase 3: Gemini Task Compiler
- [x] Phase 4: Gemini Model Registry
- [x] Phase 5: Intelligent Routing Engine
- [x] Phase 6: Real Coding Task Execution
- [x] Phase 7: OpenAI-Compatible API Gateway (Gemini-backed)
- [ ] Phase 8: MCP Server Integration
- [ ] Phase 9: Database & Analytics
- [ ] Phase 10: Frontend Dashboard
- [ ] Phase 11: Coding Agent Integrations (OpenCode & Antigravity MCP)
- [ ] Phase 12: Security & Reliability
- [ ] Phase 13: Deployment Readiness (Render + Vercel)
- [ ] Phase 14: Documentation & Hackathon Demo

## Local Setup

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY and MODELPILOT_API_KEY
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```
