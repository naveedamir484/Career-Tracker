# Phase 1 Walkthrough — Career Tracker

## Summary

Implemented a complete local-first AI Job Application Assistant with **45+ production files** across 7 packages. The system monitors Gmail, classifies recruitment emails using LLM, extracts structured data, drafts responses, and queues everything for human approval.

---

## Architecture Built

```mermaid
graph TB
    CLI["CLI Runner<br/>(7 commands)"] --> WF["LangGraph Workflow<br/>(12 nodes)"]
    WF --> MCP["4 MCP Tool Servers"]
    WF --> LLM["OpenAI-Compatible LLM"]
    MCP --> Gmail["Gmail API"]
    MCP --> SQLite["SQLite<br/>(7 tables)"]
    MCP --> Chroma["ChromaDB<br/>(4 collections)"]
    MCP --> FS["Local Filesystem"]
```

---

## Files Created

### Core Infrastructure

| File | Purpose |
|---|---|
| [pyproject.toml](file:///c:/Users/navee/Desktop/Career%20Tracker/pyproject.toml) | Project config with 14 dependencies |
| [config.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/config.py) | Pydantic-settings with 20+ config fields |
| [main.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/main.py) | CLI with `init`, `run`, `watch`, `approvals`, `approve`, `reject`, `apps` |

### 7 Pydantic Models

| File | Models |
|---|---|
| [email.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/models/email.py) | `EmailMessage`, `EmailClassification`, `EmailCategory`, `AttachmentInfo`, `DraftReply` |
| [application.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/models/application.py) | `JobApplication`, `ApplicationStatus` |
| [recruiter.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/models/recruiter.py) | `Recruiter` with interaction tracking |
| [interview.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/models/interview.py) | `Interview`, `InterviewType`, `InterviewStatus` |
| [approval.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/models/approval.py) | `ApprovalAction`, `ApprovalStatus` |
| [state.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/models/state.py) | `WorkflowState` (TypedDict), `WorkflowError` |

### Database Layer (SQLite)

| File | Purpose |
|---|---|
| [schema.sql](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/schema.sql) | 7 tables, 11 indexes, WAL mode, foreign keys |
| [database.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/database.py) | Connection manager, schema init, dict results |
| [application_repo.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/repositories/application_repo.py) | Full CRUD + search by company/status/email |
| [recruiter_repo.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/repositories/recruiter_repo.py) | CRUD + upsert-by-email deduplication |
| [email_repo.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/repositories/email_repo.py) | CRUD + classification updates + thread lookup |
| [interview_repo.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/repositories/interview_repo.py) | CRUD + upcoming interviews query |
| [event_repo.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/repositories/event_repo.py) | Audit logging + entity timeline |
| [user_profile_repo.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/db/repositories/user_profile_repo.py) | Profile CRUD with JSON array handling |

### Memory Layer (ChromaDB)

| File | Purpose |
|---|---|
| [store.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/memory/store.py) | 4 collections, semantic search, upsert/delete |
| [embeddings.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/memory/embeddings.py) | Local SentenceTransformer embedding factory |

### 4 MCP Tool Servers (21 tools total)

| Server | Tools |
|---|---|
| [gmail_server.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/mcp_servers/gmail_server.py) | `list_unread_emails`, `get_email`, `send_email`, `download_attachment` |
| [filesystem_server.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/mcp_servers/filesystem_server.py) | `list_resumes`, `get_resume`, `list_cover_letters`, `get_cover_letter`, `save_file` |
| [memory_server.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/mcp_servers/memory_server.py) | `save_memory`, `search_memory`, `delete_memory`, `get_memory_stats` |
| [database_server.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/mcp_servers/database_server.py) | `create_application`, `update_application`, `get_application`, `upsert_recruiter`, `get_recruiter`, `create_event`, `get_entity_timeline`, `enqueue_approval`, `get_pending_approvals`, `review_approval` |

### LangGraph Workflow (12 nodes)

| Node File | Responsibility |
|---|---|
| [fetch_emails.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/fetch_emails.py) | Fetch unread Gmail emails, deduplicate |
| [classify_email.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/classify_email.py) | LLM classification into 6 categories |
| [extract_job_info.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/extract_job_info.py) | Extract company, role, salary, location |
| [extract_recruiter_info.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/extract_recruiter_info.py) | Extract recruiter name, email, company |
| [draft_reply.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/draft_reply.py) | Context-aware reply generation |
| [store_application.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/store_application.py) | Persist to SQLite with cross-links |
| [human_approval.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/human_approval.py) | Queue for human review (interrupt) |
| [send_reply.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/send_reply.py) | Send approved email + save to memory |
| [interview.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/interview.py) | Extract interview details + create record |
| [rejection.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/rejection.py) | Update application to REJECTED |
| [ignore.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/ignore.py) | Mark non-recruitment email as processed |
| [error_recovery.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/nodes/error_recovery.py) | Log errors, classify retryability |

| Workflow File | Purpose |
|---|---|
| [edges.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/edges.py) | 3 conditional routing functions |
| [workflow.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/graph/workflow.py) | Graph compilation + run/resume functions |

### LLM Layer

| File | Purpose |
|---|---|
| [client.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/llm/client.py) | OpenAI-compatible client + structured output |
| [prompts.py](file:///c:/Users/navee/Desktop/Career%20Tracker/src/career_tracker/llm/prompts.py) | 6 prompt templates with system/user pairs |

### Tests

| File | Tests |
|---|---|
| [conftest.py](file:///c:/Users/navee/Desktop/Career%20Tracker/tests/conftest.py) | Isolated fixtures, sample emails |
| [test_models.py](file:///c:/Users/navee/Desktop/Career%20Tracker/tests/test_models.py) | 12 model unit tests |
| [test_db.py](file:///c:/Users/navee/Desktop/Career%20Tracker/tests/test_db.py) | 9 repository integration tests |
| [test_graph.py](file:///c:/Users/navee/Desktop/Career%20Tracker/tests/test_graph.py) | 10 edge routing tests |

---

## Key Design Decisions

1. **State as dicts, not Pydantic objects** — LangGraph checkpointing requires JSON-serializable state. The `WorkflowState` uses `dict` types for entities, with Pydantic models used at the boundaries for validation.

2. **MCP tools called directly** — In Phase 1, MCP tools are invoked as regular Python functions within the LangGraph nodes (not via stdio transport). This simplifies development while maintaining the MCP interface contract for future decoupling.

3. **Recruiter upsert-by-email** — Deduplicate recruiters using email address as natural key. If the same recruiter emails again, their info is updated and interaction count incremented.

4. **Classification fallback** — Low confidence (< 0.7) or LLM failures automatically route to `HUMAN_REVIEW`. The system never guesses when uncertain.

5. **Interrupt-before pattern** — The workflow pauses *before* `human_approval` node execution. This ensures the approval queue entry exists before the human reviews it, and the graph can resume from the checkpoint.

---

## What's Tested

- All Pydantic models: creation, validation, lifecycle transitions, JSON serialization
- All database repositories: CRUD operations, upsert logic, search queries
- All edge routing functions: every classification category, empty/null states
- Test isolation: every test uses a temp directory, no real data touched

---

## Next Steps for User

1. **Set up Google Cloud project** → Enable Gmail API → Download `credentials.json`
2. **Configure `.env`** → Set OpenAI API key (or local model endpoint)
3. **Run `career-tracker init`** → Verify all systems
4. **Add resumes** to `data/resumes/`
5. **Run `career-tracker run`** → Process first batch of emails
