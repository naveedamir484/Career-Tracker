import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging
import asyncio

from career_tracker.services import _get_db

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

PORTAL_LOGS = {}

class ConnectionManager:
    def __init__(self):
        self.active_connections = {}

    async def connect(self, websocket: WebSocket, workflow_id: str):
        await websocket.accept()
        if workflow_id not in self.active_connections:
            self.active_connections[workflow_id] = []
        self.active_connections[workflow_id].append(websocket)
        
        if workflow_id in PORTAL_LOGS:
            for log_line in PORTAL_LOGS[workflow_id]:
                try:
                    await websocket.send_text(log_line)
                except Exception:
                    pass

    def disconnect(self, websocket: WebSocket, workflow_id: str):
        if workflow_id in self.active_connections:
            if websocket in self.active_connections[workflow_id]:
                self.active_connections[workflow_id].remove(websocket)
            if not self.active_connections[workflow_id]:
                del self.active_connections[workflow_id]

    async def broadcast(self, message: str, workflow_id: str):
        if workflow_id in self.active_connections:
            disconnected = []
            for connection in self.active_connections[workflow_id]:
                try:
                    await connection.send_text(message)
                except Exception:
                    disconnected.append(connection)
            for d in disconnected:
                self.disconnect(d, workflow_id)

manager = ConnectionManager()

@app.websocket("/ws/logs/{workflow_id}")
async def websocket_logs(websocket: WebSocket, workflow_id: str):
    await manager.connect(websocket, workflow_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, workflow_id)

@app.get("/api/health")
def health_check():
    return {"status": "ok"}

@app.get("/api/dashboard/weekly-reach")
def get_weekly_reach(weeks: int = 8):
    """Return weekly application reach data for the seismic graph."""
    from datetime import datetime, timedelta
    db = _get_db()
    
    today = datetime.utcnow()
    # Align to the start of the current week (Monday)
    start_of_week = today - timedelta(days=today.weekday())
    start_of_week = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)
    
    result = []
    for i in range(weeks - 1, -1, -1):
        week_start = start_of_week - timedelta(weeks=i)
        week_end = week_start + timedelta(days=6, hours=23, minutes=59, seconds=59)
        
        ws = week_start.strftime('%Y-%m-%d')
        we = week_end.strftime('%Y-%m-%d 23:59:59')
        
        # Count applications applied in this week
        app_rows = db.execute(
            "SELECT COUNT(*) as c FROM applications WHERE status='APPLIED' AND (applied_at BETWEEN ? AND ? OR (applied_at IS NULL AND created_at BETWEEN ? AND ?))",
            (ws, we, ws, we)
        )
        app_count = app_rows[0]['c'] if app_rows else 0
        
        # Count approved agent_apply approvals in this week
        appr_rows = db.execute(
            "SELECT COUNT(*) as c FROM approval_queue WHERE action_type='agent_apply' AND status IN ('APPROVED', 'APPLIED') AND (reviewed_at BETWEEN ? AND ? OR (reviewed_at IS NULL AND created_at BETWEEN ? AND ?))",
            (ws, we, ws, we)
        )
        appr_count = appr_rows[0]['c'] if appr_rows else 0
        
        total = app_count + appr_count
        
        # Week label
        week_num = weeks - i
        label = f"Week {week_num}"
        date_label = f"{week_start.strftime('%b %d')} – {week_end.strftime('%b %d')}"
        
        result.append({
            "week": week_num,
            "label": label,
            "date_range": date_label,
            "start": ws,
            "end": we,
            "count": total,
        })
    
    return {"weeks": result}

@app.get("/api/dashboard")
def get_dashboard():
    # We query the DB directly to return JSON for the Next.js frontend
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

    # 5. Classifications (for Pie Chart)
    classifications = db.execute("SELECT category as name, COUNT(*) as value FROM emails WHERE category IS NOT NULL GROUP BY category")
    
    # 6. Application Volume (for Bar Chart)
    volume = db.execute("SELECT date(created_at) as date, COUNT(*) as applications FROM applications WHERE created_at >= date('now', '-30 days') GROUP BY date(created_at) ORDER BY date ASC")
    
    # 7. Conversion Metrics
    interviews = db.execute("SELECT COUNT(*) as c FROM interviews")
    total_interviews = interviews[0]['c'] if interviews else 0
    conversion_rate = round((total_interviews / total_applied) * 100, 1) if total_applied > 0 else 0

    # Recent Activity (mocked or simplified if events table schema is unknown)
    try:
        activity_rows = db.execute("SELECT created_at as timestamp, entity_type, entity_id, event_type FROM events ORDER BY created_at DESC LIMIT 10")
        for r in activity_rows:
            r['event_name'] = r['event_type']
    except Exception:
        activity_rows = []
    
    return {
        "stats": {
            "total_jobs": total_jobs,
            "total_resumes": total_resumes,
            "total_emails": total_emails,
            "total_applied": total_applied,
            "total_interviews": total_interviews,
            "conversion_rate": conversion_rate
        },
        "classifications": classifications,
        "volume": volume,
        "activity": activity_rows
    }

@app.get("/api/emails")
def get_emails(status: str = "ALL", limit: int = 50, page: int = 1, search: str = "", account: str = "ALL"):
    db = _get_db()
    
    offset = (page - 1) * limit
    
    count_query = "SELECT COUNT(*) as cnt FROM emails"
    query = "SELECT id, date, sender, recipient, subject, status, labels FROM emails"
    params = []
    conditions = []
    
    if status != "ALL":
        conditions.append("status = ?")
        params.append(status)
    
    if search.strip():
        conditions.append("subject LIKE ?")
        params.append(f"%{search.strip()}%")
        
    if account and account != "ALL":
        conditions.append("recipient = ?")
        params.append(account)
    
    if conditions:
        where = " WHERE " + " AND ".join(conditions)
        count_query += where
        query += where
        
    count_rows = db.execute(count_query, tuple(params))
    total = count_rows[0]["cnt"] if count_rows else 0
        
    query += " ORDER BY date DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    
    rows = db.execute(query, tuple(params))
    return {"emails": rows, "total": total}

from pydantic import BaseModel as BaseModel  # noqa: ensure available

class UpdateEmailStatusRequest(BaseModel):
    status: str

@app.patch("/api/emails/{email_id}/status")
def update_email_status(email_id: str, req: UpdateEmailStatusRequest):
    db = _get_db()
    valid_statuses = ["PENDING", "APPROVED", "REJECTED"]
    if req.status not in valid_statuses:
        return JSONResponse(status_code=400, content={"error": f"Invalid status. Must be one of: {valid_statuses}"})
    db.execute("UPDATE emails SET status = ? WHERE id = ?", (req.status, email_id))
    return {"status": "success", "new_status": req.status}

@app.get("/api/approvals/sent_mail")
def get_sent_mail_approvals(status: str = "PENDING_APPROVAL", limit: int = 50, account: str = "ALL"):
    db = _get_db()
    
    query = "SELECT id, created_at, action_type, status, payload FROM approval_queue WHERE action_type IN ('sent_mail', 'send_email')"
    params = []
    
    if status != "ALL":
        query += " AND status = ?"
        params.append(status)
        
    if account and account != "ALL":
        # Using SQLite json_extract to filter by receiver_email in payload
        query += " AND json_extract(payload, '$.receiver_email') = ?"
        params.append(account)
        
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    
    rows = db.execute(query, tuple(params))
    return {"approvals": rows}

@app.get("/api/approvals/agent_apply")
def get_agent_apply_approvals(status: str = "PENDING_APPROVAL", limit: int = 50, account: str = "ALL"):
    import os
    db = _get_db()
    
    query = "SELECT id, created_at, action_type, status, payload FROM approval_queue WHERE action_type='agent_apply'"
    params = []
    
    if status != "ALL":
        query += " AND status = ?"
        params.append(status)
        
    if account and account != "ALL":
        query += " AND json_extract(payload, '$.receiver_email') = ?"
        params.append(account)
        
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    
    rows = db.execute(query, tuple(params))
    
    # Check screenshot existence for each row
    screenshot_dir = os.path.abspath(os.path.join(os.getcwd(), "data", "screenshots"))
    for row in rows:
        row["has_screenshot"] = os.path.exists(os.path.join(screenshot_dir, f"{row['id']}.png"))
    
    return {"approvals": rows}

@app.get("/api/approvals/all")
def get_all_approvals(status: str = "PENDING_APPROVAL", limit: int = 50, account: str = "ALL"):
    import os
    db = _get_db()
    
    query = "SELECT id, created_at, action_type, status, payload FROM approval_queue WHERE 1=1"
    params = []
    
    if status != "ALL":
        query += " AND status = ?"
        params.append(status)
        
    if account and account != "ALL":
        query += " AND json_extract(payload, '$.receiver_email') = ?"
        params.append(account)
        
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    
    rows = db.execute(query, tuple(params))
    
    # Check screenshot existence for each row
    screenshot_dir = os.path.abspath(os.path.join(os.getcwd(), "data", "screenshots"))
    for row in rows:
        row["has_screenshot"] = os.path.exists(os.path.join(screenshot_dir, f"{row['id']}.png"))
    
    return {"approvals": rows}


@app.get("/api/approvals/screenshot/{approval_id}")
def get_approval_screenshot(approval_id: str):
    import os
    from fastapi.responses import FileResponse, JSONResponse
    
    screenshot_path = os.path.abspath(os.path.join(os.getcwd(), "data", "screenshots", f"{approval_id}.png"))
    if os.path.exists(screenshot_path):
        return FileResponse(screenshot_path, media_type="image/png")
    return JSONResponse(status_code=404, content={"error": "Screenshot not found"})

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
    from career_tracker.services import _get_email_repo
    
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
async def run_workflow_endpoint():
    import threading
    import time
    import asyncio
    
    workflow_id = f"wf_{int(time.time())}"
    PORTAL_LOGS[workflow_id] = ["```bash\n"]
    loop = asyncio.get_running_loop()
    
    def _worker():
        try:
            from career_tracker.graph.workflow import build_workflow, run_workflow
            from datetime import datetime
            
            def _log(msg: str):
                line = msg + "\n"
                PORTAL_LOGS[workflow_id].append(line)
                asyncio.run_coroutine_threadsafe(manager.broadcast(line, workflow_id), loop)
                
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
            _log(f"\n[ERROR] {e}\n")
        finally:
            _log("```\n\n✅ **Workflow Completed!**\n")
            _log("__DONE__")
            
    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    
    return {"workflow_id": workflow_id}

@app.get("/api/approvals/{approval_id}")
def get_approval_detail(approval_id: str):
    """Return full details for a single approval entry, including parsed payload and related data."""
    import os as _os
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
    
    # Check for screenshot
    full_id = row.get("id", "")
    screenshot_path = _os.path.abspath(_os.path.join(_os.getcwd(), "data", "screenshots", f"{full_id}.png"))
    has_screenshot = _os.path.exists(screenshot_path)
    
    return {
        "id": full_id,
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
        "has_screenshot": has_screenshot,
        "screenshot_url": f"/api/approvals/screenshot/{full_id}" if has_screenshot else None,
    }

from pydantic import BaseModel

class ChatRequest(BaseModel):
    message: str
    approval_id: str | None = None

class StartReviewRequest(BaseModel):
    approval_id: str
    type: str

from fastapi.responses import JSONResponse, StreamingResponse


@app.get("/api/chat/logs/{approval_id}")
def get_logs(approval_id: str, offset: int = 0):
    logs = PORTAL_LOGS.get(approval_id, [])
    # filter out __DONE__ from actual text, we just use it as a marker
    return {"logs": logs[offset:], "done": "__DONE__" in logs}

@app.post("/api/chat/start_review")
async def start_review(req: StartReviewRequest):
    from career_tracker.services import _generate_draft_on_demand
    import time
    import asyncio
    
    if req.type == "portal":
        import json
        import threading
        from career_tracker.db.database import get_database
        from career_tracker.agents.browser_agent import run_apply_agent_sync
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        
        PORTAL_LOGS[req.approval_id] = ["```bash\n"]
        loop = asyncio.get_running_loop()
        
        def _log_fn(msg):
            line = msg + "\n\n"
            PORTAL_LOGS[req.approval_id].append(line)
            asyncio.run_coroutine_threadsafe(manager.broadcast(line, req.approval_id), loop)
            
        _log_fn("> Initializing Browser Automation for " + req.approval_id[:8] + "...")
        
        def _worker():
            try:
                db = get_database()
                rows = db.execute("SELECT payload FROM approval_queue WHERE id = ?", (req.approval_id,))
                if not rows:
                    _log_fn("> Error: Draft not found.")
                    return
                    
                p = json.loads(rows[0]["payload"])
                apply_url = p.get("apply_url")
                if not apply_url:
                    _log_fn("> Error: No apply URL found in this entry.")
                    return
                    
                profile = UserProfileRepository().get_default()
                _log_fn(f"> Launching browser for {apply_url}...")
                
                res = run_apply_agent_sync(apply_url, profile, headless=False, log_fn=_log_fn, app_id=req.approval_id)
                _log_fn("\n---\n")
                
                if "USER_LOGIN_REQUIRED" in str(res.get("final_result", "")):
                    _log_fn("⚠️ **Login Required**\n\nPlease log into the portal, then click **Automate Application** again!")
                else:
                    from datetime import datetime
                    from career_tracker.db.repositories.event_repo import EventRepository
                    now = datetime.utcnow().isoformat()
                    db.execute_write("UPDATE approval_queue SET status='APPROVED', reviewed_at=? WHERE id=?", (now, req.approval_id))
                    EventRepository().log("portal_applied", "approval", req.approval_id, {"via": "browser_agent"})
                    _log_fn("✅ **Application successfully submitted!**")
            except Exception as e:
                _log_fn(f"❌ **Error:** {str(e)}")
            finally:
                _log_fn("```\n")
                _log_fn("__DONE__")
                
        threading.Thread(target=_worker, daemon=True).start()
        return JSONResponse({"status": "started", "poll": True})
        
    elif req.type == "email":
        def _stream_email():
            yield "```bash\n"
            yield "> Initializing review session for " + req.approval_id[:8] + "...\n"
            time.sleep(0.4)
            yield "> Loading payload and checking draft status...\n"
            time.sleep(0.6)
            yield "> Running drafting nodes if required...\n"
            time.sleep(0.8)
            
            draft_details = _generate_draft_on_demand(req.approval_id)
            
            yield "> Generation complete.\n"
            yield "```\n\n"
            
            msg = f"I have pulled up the details for `{req.approval_id[:8]}`.\n\n---\n{draft_details}\n---\n\n*Would you like to **approve** this (type 'yes'), **edit** it (type feedback below), or **skip** it (type 'skip')?*"
            yield msg
            
        return StreamingResponse(_stream_email(), media_type="text/event-stream")

@app.post("/api/chat")
def handle_chat(req: ChatRequest):
    msg = req.message.strip().lower()
    if not req.approval_id:
        return {"reply": "I am a career assistant. Please select an item to review from the Approvals or Inbox tab.", "clearReviewId": False}
        
    if msg in ("yes", "approve", "yes with cv", "approve with cv"):
        attach_cv = ("with cv" in msg)
        
        # Check if CV was automatically suggested by the AI
        import json
        from career_tracker.db.database import get_database
        db = get_database()
        rows = db.execute("SELECT payload FROM approval_queue WHERE id = ?", (req.approval_id,))
        if rows:
            p = json.loads(rows[0]["payload"]) if isinstance(rows[0]["payload"], str) else rows[0]["payload"]
            suggested = p.get("suggested_resume") or p.get("draft", {}).get("suggested_resume")
            if suggested:
                attach_cv = True
                
        from career_tracker.services import _send_approval_immediately
        res = _send_approval_immediately(req.approval_id, attach_cv=attach_cv)
        return {"reply": res, "clearReviewId": True}
        
    if msg == "skip":
        return {"reply": "Skipped. You can select another item.", "clearReviewId": True}
        
    # Check action type
    import json
    from career_tracker.db.database import get_database
    db = get_database()
    rows = db.execute("SELECT action_type, payload FROM approval_queue WHERE id = ?", (req.approval_id,))
    if rows:
        action_type = rows[0]["action_type"]
        p = json.loads(rows[0]["payload"]) if isinstance(rows[0]["payload"], str) else rows[0]["payload"]
        
        if action_type == "agent_apply":
            from career_tracker.agents.browser_agent import HUMAN_WAIT_EVENTS
            if req.approval_id in HUMAN_WAIT_EVENTS:
                HUMAN_WAIT_EVENTS[req.approval_id].set()
                return {"reply": "✅ Received your confirmation! The agent will now continue the application process.", "clearReviewId": False}
                
            import re
            urls = re.findall(r"https?://[^\s<>\"'\]\)]+", req.message)
            if urls:
                url = urls[0]
                p["apply_url"] = url
                db.execute_write("UPDATE approval_queue SET payload=? WHERE id=?", (json.dumps(p), req.approval_id))
                return {"reply": f"✅ I've updated the Apply URL to `{url}`.\n\nPlease click **Automate Application** again to run the browser agent!", "clearReviewId": False}
            return {"reply": "⚠️ This is a Portal Application automation task, not an email draft.\n\nIf the Apply URL was missing, please **paste the direct Apply URL** here so I can retry. Or type 'skip' to ignore this application.", "clearReviewId": False}
        
    from career_tracker.services import _rewrite_draft_with_feedback
    res = _rewrite_draft_with_feedback(req.approval_id, req.message)
    return {"reply": f"Here is the updated draft based on your feedback:\n\n{res}", "clearReviewId": False}

from pydantic import BaseModel

class SettingsRequest(BaseModel):
    api_key: str
    api_base: str
    model: str
    poll_interval: str
    cache_ttl: str = "60"

class ProfileRequest(BaseModel):
    name: str
    email: str
    phone: str
    linkedin_url: str
    github_url: str
    portfolio_url: str
    skills: str
    target_roles: str

@app.get("/api/settings/gmail/accounts")
def get_gmail_accounts():
    from career_tracker.mcp_servers.gmail_server import get_all_authenticated_accounts
    accounts = get_all_authenticated_accounts()
    return {"accounts": accounts}

@app.post("/api/settings/gmail/auth")
def auth_gmail_account():
    from career_tracker.mcp_servers.gmail_server import _get_gmail_service
    try:
        # Trigger auth for a new account by passing None and ensuring it forces flow if legacy is not meant to be reused
        # However, _get_gmail_service() with no args tries to use existing token.
        # Let's force an auth flow here directly.
        from career_tracker.config import get_settings
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from pathlib import Path
        import logging
        
        settings = get_settings()
        creds_path = settings.resolve_path(settings.gmail_credentials_path)
        scopes = settings.gmail_scopes
        
        if not creds_path.exists():
            return JSONResponse(status_code=400, content={"error": "Missing credentials.json"})
            
        flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), scopes)
        creds = flow.run_local_server(port=0)
        
        temp_service = build("gmail", "v1", credentials=creds)
        profile = temp_service.users().getProfile(userId="me").execute()
        new_email = profile.get("emailAddress")
        
        if new_email:
            tokens_dir = settings.resolve_path(Path("data/tokens"))
            tokens_dir.mkdir(parents=True, exist_ok=True)
            token_path = tokens_dir / f"{new_email}.json"
            token_path.write_text(creds.to_json())
            return {"status": "success", "email": new_email}
        else:
            return JSONResponse(status_code=500, content={"error": "Could not extract email address"})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/api/settings/linkedin/status")
def get_linkedin_status():
    from career_tracker.services import _get_db
    import os
    
    db = _get_db()
    rows = db.execute("SELECT created_at FROM events WHERE event_type = 'linkedin_auth' ORDER BY created_at DESC LIMIT 1")
    last_auth = rows[0]["created_at"] if rows else None
    
    profile_path = os.path.abspath(os.path.join(os.getcwd(), "data", "ai_agent_profile"))
    has_profile = os.path.exists(profile_path)
    
    if last_auth and has_profile:
        return {"status": "connected", "last_connected": last_auth}
    return {"status": "disconnected"}

@app.post("/api/settings/linkedin/auth")
def auth_linkedin():
    import threading
    def _run_browser():
        try:
            import os
            import subprocess
            profile_path = os.path.abspath(os.path.join(os.getcwd(), "data", "ai_agent_profile"))
            os.makedirs(profile_path, exist_ok=True)
            
            chrome_paths = [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")
            ]
            exec_path = None
            for cp in chrome_paths:
                if os.path.exists(cp):
                    exec_path = cp
                    break
                    
            if not exec_path:
                print("Chrome not found")
                return
                
            # Launch Chrome natively (bypasses Playwright's automation detection)
            proc = subprocess.Popen([
                exec_path,
                f"--user-data-dir={profile_path}",
                "--disable-infobars",
                "--no-first-run",
                "https://www.linkedin.com/login"
            ])
            
            # Wait for user to log in and close the browser manually
            proc.wait()
            
            from career_tracker.db.repositories.event_repo import EventRepository
            EventRepository().log(
                event_type="linkedin_auth",
                entity_type="auth",
                entity_id="linkedin",
                data={"status": "success"}
            )
            
        except Exception as e:
            print(f"LinkedIn auth process failed: {e}")
            
    t = threading.Thread(target=_run_browser, daemon=True)
    t.start()
    
    return {"status": "started", "message": "A standard Chrome window has been opened for you to log in securely. Once you log in, simply CLOSE the window to save your session!"}

@app.get("/api/quota")
def get_quota():
    from career_tracker.services import _get_db
    import json
    from datetime import datetime
    
    db = _get_db()
    today = datetime.utcnow().strftime("%Y-%m-%d")
    
    rows = db.execute(
        "SELECT data FROM events WHERE event_type = 'llm_api_usage' AND created_at LIKE ?",
        (f"{today}%",)
    )
    
    total_tokens = 0
    total_cost = 0.0
    for row in rows:
        try:
            data = json.loads(row["data"]) if isinstance(row["data"], str) else row["data"]
            total_tokens += data.get("total_tokens", 0)
            total_cost += data.get("cost", 0.0)
        except Exception:
            pass
            
    return {
        "tokens_today": total_tokens,
        "cost_today": total_cost
    }

@app.get("/api/settings")
def get_settings_endpoint():
    from career_tracker.services import load_settings
    key, base, model, poll, cache_ttl, msg = load_settings()
    return {"api_key": key, "api_base": base, "model": model, "poll_interval": poll, "cache_ttl": cache_ttl, "message": msg}

@app.post("/api/settings")
def update_settings_endpoint(req: SettingsRequest):
    from career_tracker.services import save_settings
    msg = save_settings(req.api_key, req.api_base, req.model, req.poll_interval, req.cache_ttl)
    return {"status": "success", "message": msg}

@app.get("/api/profile")
def get_profile_endpoint():
    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        profile = UserProfileRepository().get_default()
        return {"profile": profile}
    except Exception as e:
        return {"error": str(e)}

@app.post("/api/profile")
def update_profile_endpoint(req: ProfileRequest):
    from career_tracker.services import save_profile
    msg = save_profile(
        name=req.name,
        email=req.email,
        phone=req.phone,
        linkedin=req.linkedin_url,
        github=req.github_url,
        portfolio=req.portfolio_url,
        skills_str=req.skills,
        roles_str=req.target_roles
    )
    return {"status": "success", "message": msg}

@app.get("/api/setup/status")
def get_setup_status_endpoint():
    from career_tracker.services import check_setup
    status_text = check_setup()
    return {"status_text": status_text}

from fastapi import UploadFile, File
import shutil
import tempfile
import os

@app.post("/api/upload/cv")
async def upload_cv_endpoint(file: UploadFile = File(...)):
    from career_tracker.services import handle_cv_upload
    # Save the uploaded file to a temporary location
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
            
        msg = handle_cv_upload(tmp_path)
        os.unlink(tmp_path)
        return {"status": "success", "message": msg}
    except Exception as e:
        return {"error": str(e)}

@app.get("/api/cv/status")
def get_cv_status_endpoint():
    from career_tracker.services import load_cv_status
    status_text = load_cv_status()
    return {"status_text": status_text}

@app.post("/api/upload/profile")
async def upload_profile_endpoint(file: UploadFile = File(...)):
    from career_tracker.services import handle_profile_upload
    try:
        # Save uploaded file to temp location
        suffix = os.path.splitext(file.filename)[1] if file.filename else ".txt"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
            
        _, msg, _ = handle_profile_upload(tmp_path)
        os.unlink(tmp_path)
        
        if "Error" in msg:
            return JSONResponse(status_code=400, content={"error": msg})
        return {"status": "success", "message": msg}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/api/memory")
def get_memory_stats():
    from career_tracker.memory.store import get_memory_store, _ALL_COLLECTIONS
    store = get_memory_store()
    stats = []
    for coll in _ALL_COLLECTIONS:
        try:
            count = store.count(coll)
        except Exception:
            count = 0
        stats.append({
            "name": coll,
            "count": count
        })
    return {"collections": stats}

@app.get("/api/memory/graph")
def get_memory_graph():
    from career_tracker.memory.graph_builder import build_knowledge_graph
    try:
        graph = build_knowledge_graph()
        return {"graph": graph}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": "Error building memory graph"})

@app.get("/api/memory/{collection_name}")
def get_memory_items(collection_name: str, limit: int = 15):
    from career_tracker.memory.store import get_memory_store
    store = get_memory_store()
    try:
        coll = store._get_collection(collection_name)
        data = coll.get(limit=limit)
        
        items = []
        if data and data.get("ids"):
            for i in range(len(data["ids"])):
                items.append({
                    "id": data["ids"][i],
                    "content": data["documents"][i] if "documents" in data and data["documents"] else None,
                    "metadata": data["metadatas"][i] if "metadatas" in data and data["metadatas"] else None
                })
        return {"items": items}
    except Exception as e:
        return {"error": str(e)}

class PreferenceRequest(BaseModel):
    content: str
    category: str = "general"

@app.post("/api/memory/{collection_name}")
def add_memory_item(collection_name: str, req: PreferenceRequest):
    import uuid
    from career_tracker.memory.store import get_memory_store, _ALL_COLLECTIONS
    if collection_name not in _ALL_COLLECTIONS:
        return JSONResponse(status_code=400, content={"error": "Invalid collection name"})

    store = get_memory_store()
    doc_id = str(uuid.uuid4())
    try:
        store.save(
            collection=collection_name,
            doc_id=doc_id,
            content=req.content,
            metadata={"category": req.category, "source": "manual_entry"}
        )
        return {"status": "success", "id": doc_id}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

if __name__ == "__main__":
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
