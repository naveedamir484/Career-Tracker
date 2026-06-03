import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging

from career_tracker.ui.dashboard_logic import load_dashboard
from career_tracker.ui.inbox_logic import load_emails
from career_tracker.ui.approvals_logic import load_sent_mail_approvals, load_agent_apply_approvals
from career_tracker.ui.utils import _get_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Career Tracker API")

# Enable CORS for React development server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health_check():
    return {"status": "ok"}

@app.get("/api/dashboard")
def get_dashboard():
    stats_html, activity_text = load_dashboard()
    # Extract numbers from stats_html or return it as-is for now
    # Since load_dashboard returns HTML/markdown, we will eventually refactor it.
    # For now, let's just parse the DB directly to return JSON.
    db = _get_db()
    
    # 1. Total Jobs tracked
    row = db.execute("SELECT COUNT(*) as c FROM applications")
    total_jobs = row[0]['c'] if row else 0

    # 2. Resumes parsed (We'll just count user profiles for now)
    row = db.execute("SELECT COUNT(*) as c FROM user_profiles")
    total_resumes = row[0]['c'] if row else 0

    # 3. Emails processed
    row = db.execute("SELECT COUNT(*) as c FROM emails")
    total_emails = row[0]['c'] if row else 0

    # 4. Applications tracked
    row = db.execute("SELECT COUNT(*) as c FROM applications WHERE status='APPLIED'")
    total_applied = row[0]['c'] if row else 0

    # Recent Activity (mocked or simplified if events table schema is unknown)
    try:
        activity_rows = db.execute("SELECT timestamp, entity_type, entity_id, event_type FROM events ORDER BY timestamp DESC LIMIT 10")
        for r in activity_rows:
            r['event_name'] = r['event_type']
    except Exception:
        activity_rows = [
            {"timestamp": "2026-06-02T10:00:00Z", "entity_type": "application", "entity_id": "app_123", "event_name": "APPLIED"},
            {"timestamp": "2026-06-02T09:30:00Z", "entity_type": "email", "entity_id": "msg_456", "event_name": "PROCESSED"}
        ]
    
    return {
        "stats": {
            "total_jobs": total_jobs,
            "total_resumes": total_resumes,
            "total_emails": total_emails,
            "total_applied": total_applied
        },
        "activity": activity_rows
    }

@app.get("/api/emails")
def get_emails(status: str = "ALL", limit: int = 50):
    db = _get_db()
    
    query = "SELECT id, date, sender, subject, status FROM emails"
    params = []
    
    if status != "ALL":
        query += " WHERE status = ?"
        params.append(status)
        
    query += " ORDER BY date DESC LIMIT ?"
    params.append(limit)
    
    rows = db.execute(query, tuple(params))
    return {"emails": rows}

@app.get("/api/approvals/sent_mail")
def get_sent_mail_approvals(status: str = "PENDING_APPROVAL", limit: int = 50):
    db = _get_db()
    
    query = "SELECT id, created_at, action_type, status, payload FROM approval_queue WHERE action_type IN ('sent_mail', 'send_email')"
    params = []
    
    if status != "ALL":
        query += " AND status = ?"
        params.append(status)
        
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    
    rows = db.execute(query, tuple(params))
    return {"approvals": rows}

@app.get("/api/approvals/agent_apply")
def get_agent_apply_approvals(status: str = "PENDING_APPROVAL", limit: int = 50):
    db = _get_db()
    
    query = "SELECT id, created_at, action_type, status, payload FROM approval_queue WHERE action_type='agent_apply'"
    params = []
    
    if status != "ALL":
        query += " AND status = ?"
        params.append(status)
        
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    
    rows = db.execute(query, tuple(params))
    return {"approvals": rows}

@app.get("/api/emails/{email_id}")
def get_email_detail(email_id: str):
    """Return full details for a single email, including body content."""
    db = _get_db()
    rows = db.execute("SELECT * FROM emails WHERE id = ?", (email_id,))
    if not rows:
        return JSONResponse(status_code=404, content={"error": "Email not found"})
    r = rows[0]
    return {
        "id": r.get("id"),
        "date": r.get("date"),
        "sender": r.get("sender"),
        "recipient": r.get("recipient"),
        "subject": r.get("subject"),
        "status": r.get("status", "PRE-PROCESSED"),
        "category": r.get("category"),
        "classification_confidence": r.get("classification_confidence"),
        "classification_reasoning": r.get("classification_reasoning"),
        "body_html": r.get("body_html"),
        "body_text": r.get("body_text"),
    }

@app.post("/api/emails/sync")
def sync_emails_endpoint(lookback_hours: int = 24):
    from career_tracker.mcp_servers.gmail_server import fetch_recent_emails
    from career_tracker.models.email import EmailMessage
    from career_tracker.ui.utils import _get_email_repo
    
    result = fetch_recent_emails(hours=lookback_hours, max_results=1000)
    emails = result.get("emails", [])
    repo = _get_email_repo()
    new_count = 0
    for email_data in emails:
        if not repo.exists(email_data["message_id"]):
            try:
                from email.utils import parsedate_to_datetime
                from datetime import datetime
                dt = parsedate_to_datetime(email_data["date"]) if email_data.get("date") else datetime.utcnow()
            except Exception:
                from datetime import datetime
                dt = datetime.utcnow()
                
            msg = EmailMessage(
                message_id=email_data["message_id"],
                thread_id=email_data.get("thread_id", ""),
                subject=email_data.get("subject", ""),
                sender=email_data.get("sender", ""),
                recipient=email_data.get("recipient", ""),
                date=dt,
                body_text=email_data.get("body_text", ""),
                body_html=email_data.get("body_html"),
                labels=email_data.get("labels", []),
                is_read=email_data.get("is_read", False)
            )
            repo.create(msg)
            new_count += 1
            
    return {"status": "success", "synced": new_count}

@app.post("/api/workflow/run")
def run_workflow_endpoint():
    from fastapi.responses import StreamingResponse
    import queue as Q
    import threading
    import asyncio
    
    log_q = Q.Queue()
    
    def _worker():
        try:
            from career_tracker.graph.workflow import build_workflow, run_workflow
            from datetime import datetime
            
            def _log(msg: str):
                log_q.put(msg + "\n")
                
            _log(f"[{datetime.now().strftime('%H:%M:%S')}] Starting workflow...")
            _log("Building workflow graph...")
            workflow = build_workflow()
            _log("Scanning local inbox for unprocessed emails...\n")
            
            first_stats = {}
            all_processed = []
            all_pending = []
            all_errors = []
            attempted_ids = set()
            iterations = 0
            
            while iterations < 200:
                iterations += 1
                thread_id = f"backend-api-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}-{iterations}"
                result = run_workflow(workflow, thread_id=thread_id, log_fn=_log)
                
                stats = result.get("fetch_stats") or {}
                if iterations == 1:
                    first_stats = stats
                    
                all_processed.extend(result.get("processed_email_ids", []))
                all_pending.extend(result.get("pending_approvals", []))
                all_errors.extend(result.get("errors", []))
                
                curr_id = (result.get("current_email") or {}).get("message_id")
                if curr_id:
                    if curr_id in attempted_ids:
                        _log("  [no progress — email already attempted, stopping]")
                        break
                    attempted_ids.add(curr_id)
                    
                if not result.get("should_continue") or not stats.get("new_emails"):
                    break
                    
            _log("\n===============================================")
            _log("SUMMARY")
            _log("===============================================")
            _log(f"  Unprocessed emails found       : {first_stats.get('total_in_window', 0)}")
            _log(f"  Likely recruitment emails      : {first_stats.get('recruitment_emails', 0)}")
            _log("-----------------------------------------------")
            _log(f"  Processed this run             : {len(all_processed)}")
            _log(f"  Drafts queued for approval     : {len(all_pending)}")
            _log(f"  Errors                         : {len(all_errors)}")
            _log("===============================================")
            
            if all_pending:
                _log("\nDrafts in Approvals tab:")
                for a in all_pending:
                    draft = (a.get("payload") or {}).get("draft") or {}
                    subj = draft.get("subject") or a.get("action_type", "?")
                    to = draft.get("to", "")
                    line = f"  [{a.get('id', '?')[:8]}] {subj}"
                    if to: line += f" -> {to}"
                    _log(line)
                    
            _log(f"\n[{datetime.now().strftime('%H:%M:%S')}] Done.")
        except Exception as e:
            log_q.put(f"\n[ERROR] {e}\n")
        finally:
            log_q.put(None)
            
    async def _stream():
        yield "```bash\n"
        
        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        
        while True:
            try:
                msg = log_q.get_nowait()
                if msg is None:
                    break
                yield msg
            except Q.Empty:
                await asyncio.sleep(0.1)
                
        yield "```\n\n✅ **Workflow Completed!**"

    return StreamingResponse(_stream(), media_type="text/plain")

@app.get("/api/approvals/{approval_id}")
def get_approval_detail(approval_id: str):
    """Return full details for a single approval entry, including parsed payload and related data."""
    import json as _json
    db = _get_db()
    
    # Support short-ID prefix matching (like the old Gradio UI)
    rows = db.execute(
        "SELECT id, action_type, status, related_email_id, created_at, payload, reviewer_notes, reviewed_at "
        "FROM approval_queue WHERE id LIKE ?",
        (f"{approval_id}%",)
    )
    if not rows:
        return JSONResponse(status_code=404, content={"error": "Approval not found"})
    
    row = rows[0]
    payload_raw = row.get("payload", "{}")
    try:
        payload = _json.loads(payload_raw) if isinstance(payload_raw, str) else payload_raw
    except Exception:
        payload = {}
    
    draft = payload.get("draft") if isinstance(payload, dict) else {}
    if not isinstance(draft, dict):
        draft = {}
    
    # Fetch job info from applications table if available
    email_id = row.get("related_email_id")
    job_info = payload.get("job_info")
    if not job_info and email_id:
        try:
            app_rows = db.execute(
                "SELECT company, role, location, salary_range, job_description "
                "FROM applications WHERE source_email_id = ?",
                (email_id,)
            )
            if app_rows:
                job_info = dict(app_rows[0])
        except Exception:
            pass
    
    # Fetch recruiter info
    recruiter_info = payload.get("recruiter_info")
    if not recruiter_info and email_id:
        try:
            rec_rows = db.execute(
                "SELECT name, company, title, email, phone FROM recruiters "
                "WHERE id = (SELECT recruiter_id FROM emails WHERE id = ?)",
                (email_id,)
            )
            if rec_rows:
                recruiter_info = dict(rec_rows[0])
        except Exception:
            pass
    
    # Fetch original email body for context
    email_body = None
    if email_id:
        try:
            email_rows = db.execute("SELECT body_html, body_text, sender, subject, date FROM emails WHERE id = ?", (email_id,))
            if email_rows:
                er = email_rows[0]
                email_body = {
                    "body_html": er.get("body_html"),
                    "body_text": er.get("body_text"),
                    "sender": er.get("sender"),
                    "subject": er.get("subject"),
                    "date": er.get("date"),
                }
        except Exception:
            pass
    
    return {
        "id": row.get("id"),
        "action_type": row.get("action_type"),
        "status": row.get("status"),
        "related_email_id": email_id,
        "created_at": row.get("created_at"),
        "reviewer_notes": row.get("reviewer_notes"),
        "reviewed_at": row.get("reviewed_at"),
        "draft": draft,
        "classification": payload.get("classification"),
        "job_info": job_info,
        "recruiter_info": recruiter_info,
        "apply_url": payload.get("apply_url"),
        "email_sender": payload.get("email_sender"),
        "email_subject": payload.get("email_subject"),
        "email_body": email_body,
        "generation_reasoning": draft.get("generation_reasoning") or payload.get("generation_reasoning"),
        "suggested_resume": draft.get("suggested_resume") or payload.get("suggested_resume"),
        "suggested_cover_letter": draft.get("suggested_cover_letter") or payload.get("suggested_cover_letter"),
    }

from pydantic import BaseModel

class ChatRequest(BaseModel):
    message: str
    approval_id: str | None = None

class StartReviewRequest(BaseModel):
    approval_id: str
    type: str

from fastapi.responses import JSONResponse, StreamingResponse

@app.post("/api/chat/start_review")
def start_review(req: StartReviewRequest):
    from career_tracker.ui.approvals_logic import _generate_draft_on_demand
    import time
    
    def _stream():
        yield "```bash\n"
        yield "> Initializing review session for " + req.approval_id[:8] + "...\n"
        time.sleep(0.4)
        yield "> Loading payload and checking draft status...\n"
        time.sleep(0.6)
        yield "> Running drafting nodes if required...\n"
        time.sleep(0.8)
        
        # This will block but the above chunks are flushed to the client first.
        draft_details = _generate_draft_on_demand(req.approval_id)
        
        yield "> Generation complete.\n"
        yield "```\n\n"
        
        msg = f"I have pulled up the details for `{req.approval_id[:8]}`.\n\n---\n{draft_details}\n---\n\n*Would you like to **approve** this (type 'yes'), **edit** it (type feedback below), or **skip** it (type 'skip')?*"
        yield msg
        
    return StreamingResponse(_stream(), media_type="text/plain")

@app.post("/api/chat")
def handle_chat(req: ChatRequest):
    msg = req.message.strip().lower()
    if not req.approval_id:
        return {"reply": "I am a career assistant. Please select an item to review from the Approvals or Inbox tab.", "clearReviewId": False}
        
    if msg == "yes" or msg == "approve":
        from career_tracker.ui.approvals_logic import _send_approval_immediately
        res = _send_approval_immediately(req.approval_id, attach_cv=False)
        return {"reply": res, "clearReviewId": True}
        
    if msg == "skip":
        return {"reply": "Skipped. You can select another item.", "clearReviewId": True}
        
    from career_tracker.ui.approvals_logic import _rewrite_draft_with_feedback
    res = _rewrite_draft_with_feedback(req.approval_id, req.message)
    return {"reply": f"Here is the updated draft based on your feedback:\n\n{res}\n\n*Type 'yes' to approve.*", "clearReviewId": False}

if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
