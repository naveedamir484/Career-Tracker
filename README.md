# 🎯 Career Tracker

**Local-first AI Job Application Assistant** — Phase 1: Email Intelligence & Recruitment Workflow Management

A production-ready LangGraph workflow that monitors your Gmail inbox, classifies recruitment-related emails, extracts structured data, drafts professional responses, and queues everything for your approval. **No data ever leaves your machine.**

---

## ✨ Features

- **📧 Gmail Monitoring** — Fetch and process unread emails automatically
- **🤖 AI Classification** — Categorize emails: job postings, recruiter outreach, interviews, rejections
- **📊 Structured Extraction** — Pull company, role, salary, recruiter info from emails
- **✍️ Smart Draft Replies** — AI-generated responses using past context via semantic memory
- **📎 Resume Suggestions** — Recommend the best resume/cover letter for each opportunity
- **✅ Human Approval** — No email sent without your explicit approval
- **💾 Local Storage** — SQLite + ChromaDB, everything stays on your machine
- **📝 Full Audit Trail** — Every action logged for complete transparency

---

## 🏗️ Architecture

```
LangGraph Workflow ─→ MCP Tool Servers ─→ Gmail API / SQLite / ChromaDB
                   ─→ OpenAI-Compatible LLM (local or API)
```

| Layer | Technology |
|---|---|
| Orchestration | LangGraph (StateGraph + Checkpointing) |
| Tool Layer | MCP (FastMCP) — 4 tool servers |
| LLM | OpenAI-compatible (GPT-4o, Ollama, LM Studio) |
| Database | SQLite (WAL mode) |
| Vector Memory | ChromaDB (PersistentClient) |
| Models | Pydantic v2 |
| Logging | structlog |

---

## 🚀 Quick Start

### 1. Prerequisites

- Python 3.11+
- A Google Cloud project with Gmail API enabled
- An OpenAI API key (or local LLM endpoint)

### 2. Install

```bash
cd "Career Tracker"
pip install -e ".[dev]"
```

### 3. Configure

```bash
# Copy the template
cp .env.example .env

# Edit .env with your settings:
# - OPENAI_API_KEY (or OPENAI_API_BASE for local models)
# - Place credentials.json in data/ (from Google Cloud Console)
```

### 4. Initialize

```bash
career-tracker init
```

### 5. Run

```bash
# Single processing cycle
career-tracker run

# Continuous polling mode
career-tracker watch --interval 300

# View pending approvals
career-tracker approvals

# Approve a draft
career-tracker approve <approval-id>

# View applications
career-tracker apps
```

---

## 📂 Project Structure

```
src/career_tracker/
├── main.py                    # CLI entry point
├── config.py                  # Pydantic-settings configuration
├── models/                    # Pydantic data models
├── db/                        # SQLite database + repositories
├── memory/                    # ChromaDB semantic memory
├── mcp_servers/               # 4 MCP tool servers
├── graph/                     # LangGraph workflow + 12 nodes
├── llm/                       # LLM client + prompt templates
└── utils/                     # Logging, retry utilities
```

---

## 📧 Workflow

```
Fetch Emails → Classify → Extract Info → Draft Reply → Store → Human Approval → Send
                  ↓              ↓            ↓
              INTERVIEW     REJECTION      IGNORE
```

### Email Categories

| Category | Action |
|---|---|
| `APPLY_JOB` | Extract job info → Draft reply → Queue for approval |
| `REPLY_RECRUITER` | Extract recruiter info → Draft reply → Queue for approval |
| `INTERVIEW` | Extract scheduling → Create interview record |
| `REJECTION` | Update application status to REJECTED |
| `IGNORE` | Mark as processed, no action |
| `HUMAN_REVIEW` | Queue for manual review |

---

## 🔒 Privacy & Safety

- **100% Local** — All data stored in `data/` directory on your machine
- **No Auto-Send** — Every email draft requires explicit approval
- **Audit Trail** — Full event log in the `events` table
- **OAuth2** — Secure Gmail access via Google's official OAuth flow

---

## 🧪 Testing

```bash
pytest tests/ -v
```

---

## 🗺️ Roadmap

- [ ] **Phase 2**: LinkedIn Easy Apply integration
- [ ] **Phase 3**: ATS support (Greenhouse, Lever, Workday)
- [ ] **Phase 4**: Browser automation (Playwright)
- [ ] **Phase 5**: Resume optimization & interview prep
- [ ] **Phase 6**: Web UI dashboard

---

## 📄 License

MIT
