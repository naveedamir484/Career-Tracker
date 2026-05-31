"""Career Tracker — Gradio Web UI

Run with:
    py ui.py

Then open http://localhost:7860 in your browser.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo
from pathlib import Path

def _format_ist(date_str: str, date_only: bool = False) -> str:
    """Convert UTC ISO string to IST (India Standard Time)."""
    if not date_str:
        return "—"
    try:
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ist_dt = dt.astimezone(ZoneInfo("Asia/Kolkata"))
        if date_only:
            return ist_dt.strftime("%Y-%m-%d")
        return ist_dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        # Fallback to simple slicing if parsing fails
        if date_only:
            return str(date_str)[:10]
        return str(date_str)[:16].replace("T", " ")

# ── Make sure src/ is on the path ───────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)  # Ensure relative paths resolve correctly

import gradio as gr

# ── Lazy imports from career_tracker (avoids slow startup for non-used tabs) ─

def _get_db():
    from career_tracker.db.database import get_database
    db = get_database()
    try:
        db.execute_write("ALTER TABLE emails ADD COLUMN status TEXT DEFAULT 'PRE-PROCESSED'")
    except Exception:
        pass
    return db

def _get_app_repo():
    from career_tracker.db.repositories.application_repo import ApplicationRepository
    return ApplicationRepository()

def _get_email_repo():
    from career_tracker.db.repositories.email_repo import EmailRepository
    return EmailRepository()

def _get_event_repo():
    from career_tracker.db.repositories.event_repo import EventRepository
    return EventRepository()

def _get_settings():
    from career_tracker.config import get_settings
    return get_settings()

# ════════════════════════════════════════════════════════════════════════════
# DASHBOARD
# ════════════════════════════════════════════════════════════════════════════

def load_dashboard():
    """Return stats for the dashboard overview."""
    try:
        db = _get_db()

        # Application counts by status
        rows = db.execute("SELECT status, COUNT(*) as cnt FROM applications GROUP BY status")
        status_counts = {r["status"]: r["cnt"] for r in rows}

        total_apps   = sum(status_counts.values())
        applied      = status_counts.get("APPLIED", 0)
        interviewing = status_counts.get("INTERVIEWING", 0)
        offers       = status_counts.get("OFFER", 0)
        rejected     = status_counts.get("REJECTED", 0)

        # Pending approvals
        pending_rows = db.execute(
            "SELECT COUNT(*) as cnt FROM approval_queue WHERE status='PENDING_APPROVAL'"
        )
        pending_approvals = pending_rows[0]["cnt"] if pending_rows else 0

        # Total emails processed
        email_rows = db.execute("SELECT COUNT(*) as cnt FROM emails")
        total_emails = email_rows[0]["cnt"] if email_rows else 0

        # Recent events (last 5)
        events = db.execute(
            "SELECT event_type, entity_type, entity_id, created_at FROM events ORDER BY created_at DESC LIMIT 5"
        )

        # Build recent activity string
        activity_lines = []
        for e in events:
            ts = _format_ist(e.get("created_at", ""))
            activity_lines.append(f"[{ts}] {e['event_type']} — {e.get('entity_type','')} {e.get('entity_id','')[:8]}")
        activity = "\n".join(activity_lines) if activity_lines else "No activity yet."

        stats_md = f"""
## Overview

| Metric | Value |
|--------|-------|
| Total Applications | **{total_apps}** |
| Applied | {applied} |
| Interviewing | {interviewing} |
| Offers | {offers} |
| Rejected | {rejected} |
| Pending Approvals | **{pending_approvals}** |
| Emails Processed | {total_emails} |
"""
        return stats_md, activity

    except Exception as e:
        return f"Error loading dashboard: {e}", ""


# ════════════════════════════════════════════════════════════════════════════
# WORKFLOW RUNNER
# ════════════════════════════════════════════════════════════════════════════

_workflow_running = False


def _batch_worker(log_q):
    """
    Background thread: runs the full batch loop and pushes log lines to log_q.
    Sends None as a sentinel when done.
    """
    import os, sys
    # Ensure UTF-8 output to avoid Windows charmap errors
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    def log(msg: str):
        """Push a line to the queue (ASCII-safe)."""
        try:
            safe = msg.encode("ascii", errors="replace").decode("ascii")
        except Exception:
            safe = msg
        log_q.put(safe)

    try:
        from career_tracker.graph.workflow import build_workflow, run_workflow

        log(f"[{datetime.now().strftime('%H:%M:%S')}] Starting workflow...")
        log("Building workflow graph...")
        workflow = build_workflow()
        log("Scanning local inbox for unprocessed emails...")
        log("")

        # ── Batch stats ───────────────────────────────────────────────────
        first_stats     = {}
        all_processed   = []
        all_pending     = []
        all_errors      = []
        attempted_ids   = set()   # guard against infinite loop on repeated errors
        email_count     = 0
        iterations      = 0
        MAX_ITERATIONS  = 200

        while iterations < MAX_ITERATIONS:
            iterations += 1
            thread_id = f"ui-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}-{iterations}"

            result = run_workflow(workflow, thread_id=thread_id, log_fn=log)

            stats     = result.get("fetch_stats") or {}
            processed = result.get("processed_email_ids", [])
            pending   = result.get("pending_approvals",   [])
            errors    = result.get("errors",               [])
            emails    = result.get("emails",               [])

            if iterations == 1:
                first_stats = stats

            all_processed.extend(processed)
            all_pending.extend(pending)
            all_errors.extend(errors)
            email_count += len(processed)

            # Track email IDs we've processed to detect infinite loops
            curr_email = result.get("current_email") or {}
            curr_id = curr_email.get("message_id")
            if curr_id:
                if curr_id in attempted_ids:
                    log("  [no progress — email already attempted, stopping]")
                    break
                attempted_ids.add(curr_id)

            # Stop when inbox is clear
            if not result.get("should_continue") or not stats.get("new_emails"):
                break

            log("")  # blank line between emails

        # ── Final summary ─────────────────────────────────────────────────
        log("")
        log("=" * 47)
        log("SUMMARY")
        log("=" * 47)
        log(f"  Unprocessed emails found       : {first_stats.get('total_in_window', 0)}")
        log(f"  Unread                         : {first_stats.get('unread_count', 0)}")
        log(f"  Likely recruitment emails      : {first_stats.get('recruitment_emails', 0)}")
        log("-" * 47)
        log(f"  Processed this run             : {len(all_processed)}")
        log(f"  Drafts queued for approval     : {len(all_pending)}")
        log(f"  Errors                         : {len(all_errors)}")
        log("=" * 47)

        if all_pending:
            log("")
            log("Drafts in Approvals tab:")
            for a in all_pending:
                draft   = (a.get("payload") or {}).get("draft") or {}
                subject = draft.get("subject") or a.get("action_type", "?")
                to      = draft.get("to", "")
                line    = f"  [{a.get('id','?')[:8]}] {subject}"
                if to:
                    line += f" -> {to}"
                log(line.encode("ascii", errors="replace").decode("ascii"))

        log(f"\n[{datetime.now().strftime('%H:%M:%S')}] Done.")

    except Exception as e:
        err = str(e).encode("ascii", errors="replace").decode("ascii")
        log(f"\n[ERROR] {err}")
    finally:
        log_q.put(None)   # sentinel — signals generator to stop


# ── INTERACTIVE APPROVAL SESSION STATE & HELPERS ────────────────────────────

_active_approval_session = {
    "ids": [],
    "current_index": 0,
    "active": False,
    "waiting_for_cv_confirm": False
}

def _get_draft_details_for_bot(approval_id: str) -> str:
    """Load draft payload from database and format as a clean markdown card for the bot."""
    try:
        db = _get_db()
        rows = db.execute("SELECT id, payload FROM approval_queue WHERE id = ?", (approval_id,))
        if not rows:
            return "*(Draft not found in database)*"
        
        p = json.loads(rows[0]["payload"] or "{}") if isinstance(rows[0]["payload"], str) else rows[0]["payload"]
        draft = p.get("draft", {}) if isinstance(p, dict) else {}
        to = draft.get("to", "—")
        subject = draft.get("subject", "—")
        body = draft.get("body", "—")
        
        return f"**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{body}\n```"
    except Exception as e:
        return f"*(Error loading draft details: {e})*"


def _generate_draft_on_demand(approval_id: str) -> str:
    """Generate draft reply on-demand for a pending approval queue entry."""
    try:
        db = _get_db()
        rows = db.execute("SELECT id, payload, related_email_id FROM approval_queue WHERE id = ?", (approval_id,))
        if not rows:
            return "*(Draft not found in database)*"
        
        payload = json.loads(rows[0]["payload"] or "{}") if isinstance(rows[0]["payload"], str) else rows[0]["payload"]
        related_email_id = rows[0]["related_email_id"]
        
        if payload.get("draft"):
            # Already generated!
            return _get_draft_details_for_bot(approval_id)
            
        classification = payload.get("classification") or {}
        category = classification.get("category", "APPLY_JOB")
        
        # Load related email from DB
        email_rows = db.execute("SELECT * FROM emails WHERE id = ?", (related_email_id,))
        if not email_rows:
            return "*(Associated email not found in database)*"
            
        r = email_rows[0]
        try:
            labels = json.loads(r["labels"]) if r.get("labels") else []
        except:
            labels = []
            
        email_dict = {
            "message_id": r["id"],
            "thread_id": r.get("thread_id", ""),
            "subject": r.get("subject", ""),
            "sender": r.get("sender", ""),
            "recipient": r.get("recipient", ""),
            "date": r.get("date", ""),
            "body_text": r.get("body_text", ""),
            "body_html": r.get("body_html"),
            "labels": labels,
            "is_read": bool(r.get("is_read")),
        }
        
        state = {
            "current_email": email_dict,
            "emails": [email_dict],
            "classification": classification,
            "job_info": None,
            "recruiter_info": None,
            "draft_reply": None,
            "suggested_resume": None,
            "suggested_cover_letter": None,
            "pending_approvals": [],
            "processed_email_ids": [],
            "errors": [],
            "fetch_stats": None,
            "current_node": "start",
            "should_continue": True,
        }
        
        # 1. Run extraction nodes if relevant
        if category == "APPLY_JOB":
            from career_tracker.graph.nodes.extract_job_info import extract_job_info_node
            try:
                res = extract_job_info_node(state)
                state.update(res)
            except Exception as e:
                print(f"Error in extract_job_info_node: {e}")
        elif category == "REPLY_RECRUITER":
            from career_tracker.graph.nodes.extract_recruiter_info import extract_recruiter_info_node
            try:
                res = extract_recruiter_info_node(state)
                state.update(res)
            except Exception as e:
                print(f"Error in extract_recruiter_info_node: {e}")
                
        # 2. Run draft reply node
        from career_tracker.graph.nodes.draft_reply import draft_reply_node
        res = draft_reply_node(state)
        state.update(res)
        
        draft = state.get("draft_reply")
        if not draft:
            return "*(Agent failed to generate draft professional reply)*"
            
        # 3. Update database entry
        payload["draft"] = draft
        payload["job_info"] = state.get("job_info")
        payload["recruiter_info"] = state.get("recruiter_info")
        payload["suggested_resume"] = state.get("suggested_resume")
        payload["suggested_cover_letter"] = state.get("suggested_cover_letter")
        
        db.execute_write(
            "UPDATE approval_queue SET payload = ? WHERE id = ?",
            (json.dumps(payload), approval_id)
        )
        
        # Format and return details
        to = draft.get("to", "—")
        subject = draft.get("subject", "—")
        body = draft.get("body", "—")
        
        return f"**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{body}\n```"
    except Exception as e:
        import traceback
        return f"*(Error generating draft reply: {e}\n{traceback.format_exc()})*"

def _send_approval_immediately(approval_id: str, attach_cv: bool = False) -> str:
    """Immediately dispatch the approved draft via Gmail API, record memory and events."""
    try:
        db = _get_db()
        rows = db.execute("SELECT id, payload, action_type FROM approval_queue WHERE id = ?", (approval_id,))
        if not rows:
            return "Error: Draft not found."
            
        full_id = rows[0]["id"]
        action_type = rows[0]["action_type"]
        payload = rows[0]["payload"]
        p = json.loads(payload or "{}") if isinstance(payload, str) else payload
        draft = p.get("draft", {}) if isinstance(p, dict) else {}
        
        if not draft:
            return "Error: Draft payload is empty."
            
        to = draft.get("to")
        subject = draft.get("subject")
        body = draft.get("body")
        reply_to = draft.get("reply_to_message_id")
        
        if not to or not subject or not body:
            return "Error: Draft is missing required fields (To, Subject, or Body)."
            
        # Determine CV attachment path if requested and present
        attachment_path = None
        if attach_cv:
            settings = _get_settings()
            resumes_dir = settings.resolve_path(settings.resumes_dir)
            cv_path = resumes_dir / "my_cv.pdf"
            if cv_path.exists():
                attachment_path = str(cv_path)

        # Send immediately via Gmail
        from career_tracker.mcp_servers.gmail_server import send_email
        send_result = send_email(
            to=to,
            subject=subject,
            body=body,
            reply_to_message_id=reply_to,
            attachment_path=attachment_path,
        )
        
        # Save to semantic memory for context
        try:
            from career_tracker.memory.store import APPROVED_RESPONSES, get_memory_store
            store = get_memory_store()
            store.save(
                collection=APPROVED_RESPONSES,
                doc_id=send_result.get("message_id", reply_to or ""),
                content=body,
                metadata={
                    "company": p.get("job_info", {}).get("company", "") if isinstance(p, dict) else "",
                    "role": p.get("job_info", {}).get("role", "") if isinstance(p, dict) else "",
                    "to": to,
                    "subject": subject,
                    "outcome": "sent",
                },
            )
        except Exception:
            pass
            
        # Log event
        from career_tracker.db.repositories.event_repo import EventRepository
        EventRepository().log(
            event_type="email_sent",
            entity_type="email",
            entity_id=send_result.get("message_id", ""),
            data={"to": to, "subject": subject, "reply_to": reply_to, "via": "interactive_chatbot"},
        )
        
        # Update Approval Queue status to APPROVED
        now = datetime.utcnow().isoformat()
        db.execute_write(
            "UPDATE approval_queue SET status='APPROVED', reviewed_at=?, reviewer_notes='Sent immediately via interactive chatbot' WHERE id=?",
            (now, full_id)
        )
        
        # Update related email status in emails table
        db.execute_write(
            "UPDATE emails SET status='APPROVED' WHERE id = (SELECT related_email_id FROM approval_queue WHERE id = ?)",
            (full_id,)
        )
        
        return f"Email successfully sent to `{to}`!"
    except Exception as e:
        return f"Failed to send email immediately: {e}"

def _rewrite_draft_with_feedback(approval_id: str, feedback: str) -> str:
    """Call LLM to update the draft body based on user feedback, updating database payload."""
    try:
        db = _get_db()
        rows = db.execute("SELECT id, payload FROM approval_queue WHERE id = ?", (approval_id,))
        if not rows:
            return "Error: Draft not found."
            
        payload = rows[0]["payload"]
        p = json.loads(payload or "{}") if isinstance(payload, str) else payload
        draft = p.get("draft", {}) if isinstance(p, dict) else {}
        to = draft.get("to", "—")
        subject = draft.get("subject", "—")
        body = draft.get("body", "—")
        
        settings = _get_settings()
        system_prompt = f"""\
You are an expert career assistant. The user wants to edit an email drafted to a recruiter/employer.
Rewrite the email body based strictly on their feedback. Maintain a highly professional, polite, and engaging tone.

CURRENT EMAIL DETAILS:
To: {to}
Subject: {subject}

CURRENT EMAIL BODY:
{body}

USER FEEDBACK:
{feedback}

Output ONLY the rewritten email body. Do not include any introductory or concluding text, no subject line, no markdown backticks around the text unless it is part of the email body itself.
"""
        
        from openai import OpenAI
        client = OpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_api_base or "https://api.openai.com/v1",
        )
        resp = client.chat.completions.create(
            model=settings.llm_model or "gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": feedback}
            ],
            max_tokens=600,
            temperature=0.3,
        )
        new_body = resp.choices[0].message.content or ""
        new_body = new_body.strip()
        
        # Clean any accidental enclosing markdown backticks from the LLM
        if new_body.startswith("```") and new_body.endswith("```"):
            lines = new_body.splitlines()
            if len(lines) > 2:
                new_body = "\n".join(lines[1:-1]).strip()
        
        # Update the payload with the new body
        draft["body"] = new_body
        p["draft"] = draft
        
        db.execute_write(
            "UPDATE approval_queue SET payload=? WHERE id=?",
            (json.dumps(p), approval_id)
        )
        
        return f"**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{new_body}\n```"
    except Exception as e:
        return f"*(Failed to rewrite draft: {e})*\n\n**Email Body:**\n```\n{body}\n```"

def start_interactive_approval_session(history: list, selected_ids_str: str):
    """Start guided chatbot review and approvals for the selected checkboxes."""
    global _active_approval_session
    history = list(history or [])
    
    if not selected_ids_str or not selected_ids_str.strip():
        history.append({
            "role": "assistant",
            "content": "⚠️ **Please select at least one draft checkbox in the Approvals table first.**"
        })
        yield history, str(time.time())
        return

    # Parse short IDs from comma-separated string
    short_ids = [s.strip() for s in selected_ids_str.split(",") if s.strip()]
    full_ids = []
    
    db = _get_db()
    for s_id in short_ids:
        rows = db.execute("SELECT id FROM approval_queue WHERE id LIKE ? AND status='PENDING_APPROVAL'", (f"{s_id}%",))
        if rows:
            full_ids.append(rows[0]["id"])
            
    if not full_ids:
        history.append({
            "role": "assistant",
            "content": "⚠️ **No matching pending drafts found for the selected items.**"
        })
        yield history, str(time.time())
        return

    # Initialize the session state
    _active_approval_session = {
        "ids": full_ids,
        "current_index": 0,
        "active": True,
        "waiting_for_cv_confirm": False
    }
    
    # Load first draft details, generating on-demand if needed
    first_id = full_ids[0]
    draft_details = _generate_draft_on_demand(first_id)
    
    msg = f"🤖 **Interactive Approval Session Started**\n\nYou have selected **{len(full_ids)} draft(s)** to review. Let's look at the first one:\n\n---\n{draft_details}\n---\n\n*Would you like to **approve** this (type 'yes'), **edit** it (type feedback below), or **skip** it (type 'skip')?*"
    
    history.append({
        "role": "assistant",
        "content": msg
    })
    
    yield history, str(time.time())


def run_workflow_from_inbox(history: list, status_filter: str = "ALL", limit: int = 50):
    """Gradio generator: starts batch worker thread, streams log lines to Chatbot,
    opens the chatbot panel, and automatically refreshes the Inbox tab when complete.
    """
    global _workflow_running
    history = list(history or [])
    if _workflow_running:
        history.append({
            "role": "assistant",
            "content": "⚠️ **Workflow is already running.** Please wait for the current run to finish."
        })
        yield history, gr.skip(), gr.skip(), gr.skip()
        return

    _workflow_running = True
    
    # Append the starting message block to chatbot history
    log_msg_index = len(history)
    history.append({
        "role": "assistant",
        "content": "⚙️ **Starting Workflow...**\n\n```bash\nInitializing batch run...\n```"
    })
    
    # Yield immediately to open chatbot and show the initial log
    # We update the invisible `open_chat_trigger` with a new value
    yield history, str(time.time()), gr.skip(), gr.skip()

    import queue as Q
    import threading

    log_q = Q.Queue()
    t = threading.Thread(target=_batch_worker, args=(log_q,), daemon=True)
    t.start()

    lines = []
    try:
        while True:
            new_msgs = False
            while True:
                try:
                    # check for messages
                    msg = log_q.get(timeout=0.1 if not new_msgs else 0)
                except Q.Empty:
                    break
                
                if msg is None:   # sentinel — worker finished
                     # Final update with completed status
                    history[log_msg_index] = {
                        "role": "assistant",
                        "content": "⚙️ **Workflow Execution**\n\n```bash\n" + "\n".join(lines) + "\n```\n\n✅ **Workflow Completed!**"
                    }
                    
                    # Try to fetch fresh emails automatically
                    try:
                        html, status = load_emails(status_filter, int(limit))
                    except Exception as e:
                        html, status = f"<p style='color:red;'>Error reloading emails: {e}</p>", f"Error: {e}"
                        
                    yield history, gr.skip(), html, status
                    return
                
                lines.append(msg)
                new_msgs = True
                
            if new_msgs:
                history[log_msg_index] = {
                    "role": "assistant",
                    "content": "⚙️ **Running Workflow...**\n\n```bash\n" + "\n".join(lines) + "\n```"
                }
                yield history, gr.skip(), gr.skip(), gr.skip()
                
            # If thread died for some reason, break
            if not t.is_alive() and log_q.empty():
                break

    except Exception as e:
        history[log_msg_index] = {
            "role": "assistant",
            "content": f"⚙️ **Workflow Error**\n\n```bash\n" + "\n".join(lines) + f"\n\n[CRITICAL ERROR] {e}\n```"
        }
        yield history, gr.skip(), gr.skip(), gr.skip()
    finally:
        _workflow_running = False


# ════════════════════════════════════════════════════════════════════════════
# HTML TABLE HELPER (replaces gr.Dataframe to avoid Svelte freeze bug)
# ════════════════════════════════════════════════════════════════════════════

import html as _html

def _build_html_table(headers: list[str], rows: list[list[str]], row_ids: list[str] | None = None, target_elem_id: str | None = None, checkboxes: bool = False) -> str:
    """Build a styled HTML table string from headers and rows.
    
    If row_ids and target_elem_id are provided, rows become clickable.
    Clicking a row sets the value of the hidden Gradio Textbox (identified
    by target_elem_id) and dispatches an 'input' event so Gradio picks it up.
    """
    if not rows or (len(rows) == 1 and all(c == "" for c in rows[0])):
        return "<p style='color:#94a3b8; padding:12px;'>No data to display.</p>"

    clickable = row_ids is not None and target_elem_id is not None

    lines = [
        '<div style="max-height:420px; overflow:auto; border:1px solid #334155; border-radius:8px;">',
        '<table style="width:100%; border-collapse:collapse; font-size:13px;">',
        '<thead><tr>',
    ]
    
    if checkboxes and clickable:
        lines.append('<th style="position:sticky;top:0;background:#1e293b;color:#e2e8f0;padding:8px 10px;text-align:center;border-bottom:2px solid #475569;width:30px;"><input type="checkbox" onclick="event.stopPropagation(); (function(master){ var cbs=document.querySelectorAll(\'.approval-row-checkbox\'); cbs.forEach(function(cb){cb.checked=master.checked;}); (function(){ var checked = Array.from(document.querySelectorAll(\'.approval-row-checkbox:checked\')).map(cb => cb.value); var el = document.querySelector(\'#approval-selected-ids textarea, #approval-selected-ids input\'); if(el) { el.value = checked.join(\',\\n\'); el.dispatchEvent(new Event(\'input\', {bubbles: true})); el.dispatchEvent(new Event(\'change\', {bubbles: true})); } })(); })(this)" style="cursor:pointer;" /></th>')
        
    for h in headers:
        lines.append(f'<th style="position:sticky;top:0;background:#1e293b;color:#e2e8f0;padding:8px 10px;text-align:left;border-bottom:2px solid #475569;white-space:nowrap;">{_html.escape(str(h))}</th>')
    lines.append('</tr></thead><tbody>')

    for i, row in enumerate(rows):
        bg = "#0f172a" if i % 2 == 0 else "#1e293b"
        hover = "onmouseover=\"this.style.background='#334155'\" onmouseout=\"this.style.background='" + bg + "'\"" if clickable else ""
        cursor = "cursor:pointer;" if clickable else ""
        
        if clickable and i < len(row_ids):
            rid = _html.escape(str(row_ids[i]))
            btn_id = target_elem_id.replace("-id", "-btn")
            onclick = (
                f"onclick=\"(function(row){{"
                f"try {{"
                f"  var el = document.querySelector('#{target_elem_id} textarea, #{target_elem_id} input');"
                f"  if(el) {{"
                f"    el.value = '{rid}';"
                f"    el.dispatchEvent(new Event('input', {{bubbles: true}}));"
                f"    el.dispatchEvent(new Event('change', {{bubbles: true}}));"
                f"  }}"
                f"  var btn = document.querySelector('#{btn_id}');"
                f"  if(btn) btn.click();"
                f"  document.querySelectorAll('[data-table-target={target_elem_id}]').forEach(function(r){{r.classList.remove('row-selected');}});"
                f"  row.classList.add('row-selected');"
                f"}} catch(e) {{ console.error('Table click error:', e); }}"
                f"}})(this)\""
            )
        else:
            onclick = ""
            
        lines.append(f'<tr data-table-target="{target_elem_id if clickable else ""}" style="background:{bg};{cursor}" {hover} {onclick}>')
        
        if checkboxes and clickable and i < len(row_ids):
            rid = _html.escape(str(row_ids[i]))
            lines.append('<td style="padding:6px 10px;color:#cbd5e1;border-bottom:1px solid #334155;width:30px;text-align:center;"><input type="checkbox" class="approval-row-checkbox" value="' + rid + '" onclick="event.stopPropagation(); (function(){ var checked = Array.from(document.querySelectorAll(\'.approval-row-checkbox:checked\')).map(cb => cb.value); var el = document.querySelector(\'#approval-selected-ids textarea, #approval-selected-ids input\'); if(el) { el.value = checked.join(\',\'); el.dispatchEvent(new Event(\'input\', {bubbles: true})); el.dispatchEvent(new Event(\'change\', {bubbles: true})); } })();" style="cursor:pointer;" /></td>')
            
        for cell in row:
            lines.append(f'<td style="padding:6px 10px;color:#cbd5e1;border-bottom:1px solid #334155;max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{_html.escape(str(cell))}</td>')
        lines.append('</tr>')

    lines.append('</tbody></table></div>')
    
    # Add CSS for selected row highlight
    if clickable:
        lines.append(f"""<style>
        tr.row-selected {{ background: #1d4ed8 !important; }}
        tr.row-selected td {{ color: #ffffff !important; }}
        </style>""")
    
    return "\n".join(lines)


# ════════════════════════════════════════════════════════════════════════════
# APPROVALS
# ════════════════════════════════════════════════════════════════════════════

def load_approvals(draft_filter: str = "ALL", sent_filter: str = "NOT SENT"):
    """Load approvals by draft status and sent status, and return (html_str, status_msg)."""
    print(f"[DEBUG] load_approvals called with: draft_filter={draft_filter!r}, sent_filter={sent_filter!r}")
    try:
        db = _get_db()
        if sent_filter == "SENT":
            rows = db.execute(
                "SELECT id, action_type, status, related_email_id, created_at, payload FROM approval_queue "
                "WHERE status = 'APPROVED' ORDER BY created_at DESC"
            )
        elif sent_filter == "NOT SENT":
            rows = db.execute(
                "SELECT id, action_type, status, related_email_id, created_at, payload FROM approval_queue "
                "WHERE status != 'APPROVED' ORDER BY created_at DESC"
            )
        else:
            rows = db.execute(
                "SELECT id, action_type, status, related_email_id, created_at, payload FROM approval_queue "
                "ORDER BY created_at DESC"
            )
            
        if not rows:
            return "<p style='color:#94a3b8;padding:12px;'>No approvals found.</p>", "No approvals found."

        table_rows = []
        row_ids = []
        for r in rows:
            payload = r.get("payload", "{}")
            try:
                p = json.loads(payload) if isinstance(payload, str) else payload
            except Exception:
                p = {}

            draft = p.get("draft") if isinstance(p, dict) else {}
            if not isinstance(draft, dict):
                draft = {}
            
            body_val = draft.get("body")
            
            # Dynamic Python filtering based on drafting status
            if draft_filter == "DRAFTED" and not body_val:
                continue
            if draft_filter == "AWAITING_DRAFTING" and body_val:
                continue

            to = draft.get("to") or p.get("email_sender") or "—"
            subject = draft.get("subject") or p.get("email_subject") or p.get("classification", {}).get("category", "—")
            
            if body_val:
                body_preview = body_val[:80] + "..."
            else:
                body_preview = "*(Pending dynamic AI drafting)*"

            short_id = r["id"][:8]
            sent_str = "Yes" if r["status"] == "APPROVED" else "No"
            table_rows.append([
                short_id + "...",
                sent_str,
                r["action_type"],
                to,
                subject,
                body_preview,
                _format_ist(r["created_at"]),
            ])
            row_ids.append(r["id"][:8])

        if not table_rows:
            return "<p style='color:#94a3b8;padding:12px;'>No approvals found matching the active filters.</p>", "No approvals found matching the active filters."

        html = _build_html_table(["ID", "Email Sent", "Type", "To", "Subject", "Preview", "Created"], table_rows, row_ids=row_ids, target_elem_id="approval-hidden-id", checkboxes=True)
        return html, f"{len(table_rows)} approval(s) found"
    except Exception as e:
        import html
        return f"<p style='color:#ef4444;'>Error: {html.escape(str(e))}</p>", f"Error: {e}"


def load_approval_detail_by_id(selected_val: str):
    """Show full draft body by short approval ID with a premium, emoji-free HTML dashboard."""
    if not selected_val or not selected_val.strip():
        return "<p style='color:#94a3b8; font-style:italic; padding:12px;'>Click a row in the table above to preview.</p>"

    short_id = selected_val.split(" - ")[0].strip().rstrip("...")
    
    try:
        db = _get_db()
        rows = db.execute(
            "SELECT id, payload, related_email_id FROM approval_queue WHERE id LIKE ?",
            (f"{short_id}%",)
        )
        if not rows:
            return f"<p style='color:#ef4444; padding:12px;'>No approval found with ID starting with '{short_id}'.</p>"
        full_id = rows[0]["id"]
        email_id = rows[0].get("related_email_id")
        payload = rows[0].get("payload", "{}")
        p = json.loads(payload) if isinstance(payload, str) else payload
        draft = p.get("draft") if isinstance(p, dict) else {}
        if not isinstance(draft, dict):
            draft = None

        # Fetch / Fallback for job_info
        job_info = p.get("job_info")
        if not job_info and email_id:
            app_rows = db.execute(
                "SELECT company, role, location, salary_range, job_description "
                "FROM applications WHERE source_email_id = ?",
                (email_id,)
            )
            if app_rows:
                job_info = dict(app_rows[0])

        # Fetch / Fallback for recruiter_info
        recruiter_info = p.get("recruiter_info")
        if not recruiter_info and email_id:
            rec_rows = db.execute(
                "SELECT name, company, title, email, phone FROM recruiters "
                "WHERE id = (SELECT recruiter_id FROM emails WHERE id = ?)",
                (email_id,)
            )
            if rec_rows:
                recruiter_info = dict(rec_rows[0])

        html_out = []
        # Inject standard style definitions
        html_out.append("""
        <style>
        .approval-details-container { font-family: inherit; color: #f8fafc; line-height: 1.5; padding: 4px; }
        .preview-header-meta { font-size: 12px; color: #64748b; margin-bottom: 16px; font-family: monospace; }
        .preview-card { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 16px; margin-bottom: 16px; }
        .preview-card-title { font-size: 14px; font-weight: 700; color: #f1f5f9; text-transform: uppercase; letter-spacing: 0.05em; border-bottom: 1px solid #334155; padding-bottom: 8px; margin-bottom: 16px; margin-top: 0; }
        .insight-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; }
        .insight-item { display: flex; flex-direction: column; }
        .insight-key { color: #94a3b8; font-weight: 500; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 4px; }
        .insight-val { color: #f8fafc; font-size: 14px; font-weight: 600; }
        .alert-pending { background: #172554; border-left: 4px solid #3b82f6; padding: 12px 16px; border-radius: 4px; margin-bottom: 16px; color: #93c5fd; font-size: 13px; }
        .badge-indigo { background: #1e1b4b; color: #818cf8; border: 1px solid #3730a3; padding: 4px 10px; border-radius: 4px; font-size: 12px; font-weight: 600; display: inline-block; }
        .badge-green { background: #064e3b; color: #34d399; border: 1px solid #047857; padding: 4px 10px; border-radius: 4px; font-size: 12px; font-weight: 600; display: inline-block; }
        .badge-gray { background: #0f172a; color: #94a3b8; border: 1px solid #334155; padding: 4px 8px; border-radius: 4px; font-size: 12px; font-family: monospace; display: inline-block; }
        .email-pre { background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 16px; font-family: monospace; font-size: 13px; color: #e2e8f0; white-space: pre-wrap; word-break: break-word; max-height: 280px; overflow-y: auto; line-height: 1.6; }
        .reasoning-box { background: #0f172a; border-left: 3px solid #818cf8; padding: 12px 16px; border-radius: 4px; font-style: italic; color: #cbd5e1; font-size: 13px; margin-top: 8px; }
        </style>
        """)

        html_out.append("<div class='approval-details-container'>")
        html_out.append(f"<div class='preview-header-meta'>Full ID: {full_id}</div>")
        
        if draft and draft.get("body"):
            # Case 2: Drafted layout
            to_val = _html.escape(str(draft.get("to") or "—"))
            subject_val = _html.escape(str(draft.get("subject") or "—"))
            body_val = _html.escape(str(draft.get("body") or "—"))

            html_out.append(f"""
            <div class='preview-card'>
                <div class='preview-card-title'>Draft Professional Reply</div>
                <div class='insight-grid' style='margin-bottom:16px;'>
                    <div class='insight-item'>
                        <span class='insight-key'>To</span>
                        <strong class='insight-val'>{to_val}</strong>
                    </div>
                    <div class='insight-item'>
                        <span class='insight-key'>Subject</span>
                        <strong class='insight-val'>{subject_val}</strong>
                    </div>
                </div>
                <div class='insight-key' style='margin-bottom:8px;'>Email Body</div>
                <div class='email-pre'>{body_val}</div>
            </div>
            """)

            # Attachments
            resume = draft.get("suggested_resume") or p.get("suggested_resume") or "None"
            cover_letter = draft.get("suggested_cover_letter") or p.get("suggested_cover_letter") or "None"
            resume_val = _html.escape(str(resume))
            cl_val = _html.escape(str(cover_letter))

            html_out.append(f"""
            <div class='preview-card'>
                <div class='preview-card-title'>Suggested Attachments</div>
                <div class='insight-grid'>
                    <div class='insight-item'>
                        <span class='insight-key'>Resume</span>
                        <div><span class='badge-gray'>{resume_val}</span></div>
                    </div>
                    <div class='insight-item'>
                        <span class='insight-key'>Cover Letter</span>
                        <div><span class='badge-gray'>{cl_val}</span></div>
                    </div>
                </div>
            </div>
            """)

            # Generation Reasoning
            gen_reason = draft.get("generation_reasoning") or p.get("generation_reasoning")
            if gen_reason:
                gen_val = _html.escape(str(gen_reason))
                html_out.append(f"""
                <div class='preview-card'>
                    <div class='preview-card-title'>Generation Insights</div>
                    <div class='insight-key'>How this Draft was Generated</div>
                    <div class='reasoning-box'>{gen_val}</div>
                </div>
                """)

            # Job context summary
            if job_info:
                role_val = _html.escape(str(job_info.get("role") or "—"))
                comp_val = _html.escape(str(job_info.get("company") or "—"))
                loc_val = _html.escape(str(job_info.get("location") or "—"))
                sal_val = _html.escape(str(job_info.get("salary_range") or "—"))

                html_out.append(f"""
                <div class='preview-card'>
                    <div class='preview-card-title'>Target Job Context</div>
                    <div class='insight-grid'>
                        <div class='insight-item'>
                            <span class='insight-key'>Role</span>
                            <strong class='insight-val'>{role_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Company</span>
                            <strong class='insight-val'>{comp_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Location</span>
                            <strong class='insight-val'>{loc_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Salary</span>
                            <strong class='insight-val'>{sal_val}</strong>
                        </div>
                    </div>
                </div>
                """)
        else:
            # Case 1: Undrafted dashboard layout
            html_out.append("""
            <div class='alert-pending'>
                <strong>Draft Pending:</strong> This email has been pre-processed. Click the button above to generate a custom reply in the chatbot.
            </div>
            """)

            # AI Classification
            classif = p.get("classification") or {}
            category = classif.get("category") or p.get("category") or "—"
            conf = classif.get("confidence") or p.get("classification_confidence")
            reason = classif.get("reasoning") or p.get("classification_reasoning") or "—"
            conf_str = f"{(conf * 100):.0f}%" if isinstance(conf, (int, float)) else "—"

            cat_val = _html.escape(str(category))
            conf_val = _html.escape(str(conf_str))
            reason_val = _html.escape(str(reason))

            html_out.append(f"""
            <div class='preview-card'>
                <div class='preview-card-title'>AI Classification</div>
                <div class='insight-grid' style='margin-bottom:16px;'>
                    <div class='insight-item'>
                        <span class='insight-key'>Category</span>
                        <div><span class='badge-indigo'>{cat_val}</span></div>
                    </div>
                    <div class='insight-item'>
                        <span class='insight-key'>Confidence</span>
                        <div><span class='badge-green'>{conf_val}</span></div>
                    </div>
                </div>
                <div class='insight-key' style='margin-bottom:4px;'>Reasoning</div>
                <div style='color: #cbd5e1; font-size:13px; font-style:italic; line-height: 1.5;'>{reason_val}</div>
            </div>
            """)

            # Job Insights
            if job_info:
                role_val = _html.escape(str(job_info.get("role") or "—"))
                comp_val = _html.escape(str(job_info.get("company") or "—"))
                loc_val = _html.escape(str(job_info.get("location") or "—"))
                sal_val = _html.escape(str(job_info.get("salary_range") or "—"))

                desc_block = ""
                if job_info.get('job_description'):
                    desc_val = _html.escape(str(job_info.get('job_description')))
                    desc_block = f"""
                    <div style='margin-top:12px; border-top: 1px solid #334155; padding-top:12px;'>
                        <span class='insight-key' style='margin-bottom:4px;'>Description</span>
                        <div style='color:#cbd5e1; font-size:13px; line-height:1.5;'>{desc_val}</div>
                    </div>
                    """
                html_out.append(f"""
                <div class='preview-card'>
                    <div class='preview-card-title'>Extracted Job Insights</div>
                    <div class='insight-grid'>
                        <div class='insight-item'>
                            <span class='insight-key'>Role</span>
                            <strong class='insight-val'>{role_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Company</span>
                            <strong class='insight-val'>{comp_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Location</span>
                            <strong class='insight-val'>{loc_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Salary Range</span>
                            <strong class='insight-val'>{sal_val}</strong>
                        </div>
                    </div>
                    {desc_block}
                </div>
                """)

            # Recruiter Info
            if recruiter_info:
                name_val = _html.escape(str(recruiter_info.get("name") or "—"))
                email_val = _html.escape(str(recruiter_info.get("email") or "—"))
                phone_val = _html.escape(str(recruiter_info.get("phone") or "—"))

                title_comp = []
                if recruiter_info.get("title"):
                    title_comp.append(recruiter_info["title"])
                if recruiter_info.get("company"):
                    title_comp.append(recruiter_info["company"])
                title_val = _html.escape(", ".join(title_comp) if title_comp else "—")

                html_out.append(f"""
                <div class='preview-card'>
                    <div class='preview-card-title'>Recruiter Contacts</div>
                    <div class='insight-grid'>
                        <div class='insight-item'>
                            <span class='insight-key'>Name</span>
                            <strong class='insight-val'>{name_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Title</span>
                            <strong class='insight-val'>{title_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Email</span>
                            <strong class='insight-val'>{email_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Phone</span>
                            <strong class='insight-val'>{phone_val}</strong>
                        </div>
                    </div>
                </div>
                """)

            # Basic Email details fallback
            if not job_info:
                from_val = _html.escape(str(p.get('email_sender') or '—'))
                subj_val = _html.escape(str(p.get('email_subject') or '—'))
                html_out.append(f"""
                <div class='preview-card'>
                    <div class='preview-card-title'>Original Email Details</div>
                    <div class='insight-grid'>
                        <div class='insight-item'>
                            <span class='insight-key'>From</span>
                            <strong class='insight-val'>{from_val}</strong>
                        </div>
                        <div class='insight-item'>
                            <span class='insight-key'>Subject</span>
                            <strong class='insight-val'>{subj_val}</strong>
                        </div>
                    </div>
                </div>
                """)

        html_out.append("</div>")
        return "".join(html_out)
    except Exception as e:
        import traceback
        err_val = _html.escape(str(e))
        trace_val = _html.escape(str(traceback.format_exc()))
        return f"<div style='color:#ef4444; padding:12px; font-family:monospace;'>Error loading preview: {err_val}<br>{trace_val}</div>"


def approve_action(approval_id_short: str, notes: str):
    """Approve an action by matching its short ID prefix."""
    return _review_action(approval_id_short, "APPROVED", notes)

def reject_action(approval_id_short: str, notes: str):
    """Reject an action by matching its short ID prefix."""
    return _review_action(approval_id_short, "REJECTED", notes)

def _review_action(selected_val: str, decision: str, notes: str):
    """Find full ID from short prefix and update approval status."""
    if not selected_val or not selected_val.strip():
        return load_approvals()[0], "Please select an Approval ID first."

    short_id = selected_val.split(" - ")[0].strip().rstrip("...")
    try:
        db = _get_db()
        rows = db.execute(
            "SELECT id, action_type, payload FROM approval_queue WHERE id LIKE ?",
            (f"{short_id}%",)
        )
        if not rows:
            return load_approvals()[0], f"No approval found with ID starting with '{short_id}'"

        full_id = rows[0]["id"]
        now = datetime.utcnow().isoformat()
        db.execute_write(
            "UPDATE approval_queue SET status=?, reviewer_notes=?, reviewed_at=? WHERE id=?",
            (decision, notes or None, now, full_id)
        )
        
        # Update related email status in emails table
        db.execute_write(
            "UPDATE emails SET status = ? WHERE id = (SELECT related_email_id FROM approval_queue WHERE id = ?)",
            (decision, full_id)
        )

        _get_event_repo().log(
            event_type=f"approval_{decision.lower()}",
            entity_type="approval",
            entity_id=full_id,
            data={"decision": decision, "notes": notes},
        )

        msg = f"[{decision}] Approval {full_id[:8]}... reviewed."
        if decision == "APPROVED" and rows[0].get("action_type") == "send_email":
            msg += "\n[INFO] Email approved — run the workflow to send it."

        new_html = load_approvals()[0]
        return new_html, msg

    except Exception as e:
        return load_approvals()[0], f"Error: {e}"


# ════════════════════════════════════════════════════════════════════════════
# APPLICATIONS
# ════════════════════════════════════════════════════════════════════════════

def load_applications(status_filter: str = "ALL", search: str = ""):
    """Load applications and return (html_str, status_msg, dropdown_update)."""
    try:
        db = _get_db()

        sql = "SELECT * FROM applications"
        params: list = []
        clauses = []

        if status_filter and status_filter != "ALL":
            clauses.append("status = ?")
            params.append(status_filter)

        if search.strip():
            clauses.append("(company LIKE ? OR role LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])

        if clauses:
            sql += " WHERE " + " AND ".join(clauses)

        sql += " ORDER BY updated_at DESC LIMIT 100"
        rows = db.execute(sql, tuple(params))

        table_rows = []
        row_ids = []
        for r in rows:
            short_id = r.get("id", "")[:8]
            table_rows.append([
                r.get("company", "—"),
                r.get("role", "—"),
                r.get("status", "—"),
                r.get("location", "—"),
                r.get("salary_range", "—"),
                _format_ist(r.get("applied_at"), date_only=True) if r.get("applied_at") else "—",
                _format_ist(r.get("updated_at"), date_only=True) if r.get("updated_at") else "—",
                short_id + "...",
            ])
            row_ids.append(short_id)

        html = _build_html_table(["Company", "Role", "Status", "Location", "Salary", "Applied", "Updated", "ID"], table_rows, row_ids=row_ids, target_elem_id="app-hidden-id")
        return html, f"{len(table_rows)} application(s)"
    except Exception as e:
        return f"<p style='color:#ef4444;'>Error: {_html.escape(str(e))}</p>", f"Error: {e}"


def load_app_detail_by_id(selected_val: str):
    """Show full application details by short ID."""
    if not selected_val or not selected_val.strip():
        return "*Click a row in the table above to see full details.*"

    short_id = selected_val.strip()
    try:
        db = _get_db()
        rows = db.execute("SELECT * FROM applications WHERE id LIKE ?", (f"{short_id}%",))
        if not rows:
            return f"No application found with ID starting with '{short_id}'."
        r = rows[0]
        app_id = r["id"]

        # Get associated events
        events = _get_event_repo().get_timeline("application", app_id)

        lines = [
            f"## {r['company']} — {r['role']}",
            "",
            f"**Full ID:** `{app_id}`",
            f"**Status:** `{r['status']}`",
            f"**Location:** {r.get('location') or '—'}",
            f"**Salary:** {r.get('salary_range') or '—'}",
            f"**URL:** {r.get('url') or '—'}",
            f"**Applied:** {_format_ist(r.get('applied_at'), date_only=True) if r.get('applied_at') else '—'}",
            f"**Notes:** {r.get('notes') or '—'}",
            "",
            "### Job Description",
            r.get("job_description") or "—",
            "",
            f"### Timeline ({len(events)} events)",
        ]
        for e in events[-10:]:
            ts = _format_ist(e.get("created_at", ""))
            lines.append(f"- `[{ts}]` **{e['event_type']}**")

        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"



# ════════════════════════════════════════════════════════════════════════════
# EMAILS
# ════════════════════════════════════════════════════════════════════════════

def load_emails(status_filter: str = "ALL", limit: int = 50):
    """Load processed emails and return (html_str, status_msg)."""
    try:
        db = _get_db()

        if status_filter == "APPROVED":
            rows = db.execute(
                "SELECT * FROM emails WHERE status = 'APPROVED' ORDER BY date DESC LIMIT ?",
                (limit,)
            )
        elif status_filter == "REJECTED":
            rows = db.execute(
                "SELECT * FROM emails WHERE status = 'REJECTED' ORDER BY date DESC LIMIT ?",
                (limit,)
            )
        elif status_filter == "PRE-PROCESSED":
            rows = db.execute(
                "SELECT * FROM emails WHERE (status = 'PRE-PROCESSED' OR status IS NULL) ORDER BY date DESC LIMIT ?",
                (limit,)
            )
        else:
            rows = db.execute(
                "SELECT * FROM emails ORDER BY date DESC LIMIT ?",
                (limit,)
            )

        table_rows = []
        row_ids = []
        for r in rows:
            full_id = str(r.get("id", ""))
            status = r.get("status") or "PRE-PROCESSED"
            
            remark = r.get("classification_reasoning") or "—"
            if len(remark) > 80:
                remark = remark[:77] + "..."
                
            table_rows.append([
                _format_ist(r.get("date") or ""),
                r.get("sender", "—")[:40],
                r.get("subject", "—")[:60],
                remark,
                f"{(r.get('classification_confidence') or 0):.0%}",
                status,
            ])
            row_ids.append(full_id)

        html = _build_html_table(["Date", "From", "Subject", "LLM Remark", "Confidence", "Status"], table_rows, row_ids=row_ids, target_elem_id="email-hidden-id")
        return html, f"{len(table_rows)} email(s)"
    except Exception as e:
        return f"<p style='color:#ef4444;'>Error: {_html.escape(str(e))}</p>", f"Error: {e}"

def load_email_detail_by_id(selected_val: str):
    """Show full email details by ID."""
    print(f"DEBUG: load_email_detail_by_id triggered with value: '{selected_val}'")
    if not selected_val or not selected_val.strip():
        return "<p style='color:#94a3b8; font-style:italic;'>Click a row in the table above to see full details.</p>", gr.skip()

    email_id = selected_val.strip()
    try:
        db = _get_db()
        rows = db.execute("SELECT * FROM emails WHERE id = ?", (email_id,))
        if not rows:
            return f"No email found with ID '{email_id}'.", gr.skip()
        r = rows[0]

        body_html = r.get("body_html")
        body_text = r.get("body_text")
        
        import html as _html_lib
        
        import re
        if body_html and body_html.strip():
            body_content = body_html
            # Force light mode defaults in the iframe to prevent OS dark mode from turning text white
            head_injection = "<meta name='color-scheme' content='light'><style>body, html { color: #000000; background-color: #ffffff; }</style>"
            if "<head>" in body_content.lower():
                body_content = re.sub(r'(<head[^>]*>)', r'\1' + head_injection, body_content, count=1, flags=re.IGNORECASE)
            else:
                body_content = f"<head>{head_injection}</head>" + body_content
        elif body_text and body_text.strip():
            body_content = f"<head><meta name='color-scheme' content='light'><style>body, html {{ color: #000000; background-color: #ffffff; }}</style></head><pre style='white-space: pre-wrap; font-family: sans-serif; padding: 10px; color: #000000;'>{_html_lib.escape(body_text)}</pre>"
        else:
            body_content = "<head><meta name='color-scheme' content='light'><style>body, html { color: #000000; background-color: #ffffff; }</style></head><p style='color: #000000;'><i>(No body content)</i></p>"

        # Use an iframe with srcdoc to isolate the email's HTML/CSS from the Gradio UI
        iframe_src = _html_lib.escape(body_content)
        
        # Add unique timestamp so Gradio always sees fresh content and re-renders
        import time as _time
        unique_ts = _time.time()
        
        html_str = f"""
        <!-- ts={unique_ts} -->
        <div style="padding: 16px; border: 1px solid var(--border-color-primary, #e2e8f0); border-radius: 8px; background: var(--background-fill-primary, transparent);">
            <h2 style="margin-top: 0; color: var(--body-text-color, inherit);">{_html_lib.escape(r.get('subject') or '(No Subject)')}</h2>
            <div style="margin-bottom: 16px; color: var(--body-text-color-subdued, #64748b); font-size: 0.9em; line-height: 1.5;">
                <div><strong style="color: var(--body-text-color, inherit);">From:</strong> {_html_lib.escape(r.get('sender', '—'))}</div>
                <div><strong style="color: var(--body-text-color, inherit);">To:</strong> {_html_lib.escape(r.get('recipient', '—'))}</div>
                <div><strong style="color: var(--body-text-color, inherit);">Date:</strong> {_format_ist(r.get('date') or '')}</div>
                <div><strong style="color: var(--body-text-color, inherit);">Category:</strong> {_html_lib.escape(r.get('category') or 'UNPROCESSED')}</div>
            </div>
            <hr style="border: 0; border-top: 1px solid var(--border-color-primary, #e2e8f0); margin: 16px 0;" />
            <iframe srcdoc="{iframe_src}" style="width: 100%; height: 600px; border: none; background: #ffffff; border-radius: 4px;"></iframe>
        </div>
        """
        return html_str, r.get("status") or "PRE-PROCESSED"
    except Exception as e:
        return f"<p style='color:red;'>Error loading email: {e}</p>", gr.skip()

def sync_and_load_emails(status_filter: str = "ALL", limit: int = 50, lookback_hours: int = None):
    """Sync emails from Gmail to local DB, then load them."""
    try:
        from career_tracker.mcp_servers.gmail_server import fetch_recent_emails
        from career_tracker.models.email import EmailMessage
        from email.utils import parsedate_to_datetime
        
        settings = _get_settings()
        hours = lookback_hours if lookback_hours is not None else getattr(settings, "email_lookback_hours", 24)
        
        # Fetch from Gmail (increased max_results to ensure we don't truncate the time window)
        result = fetch_recent_emails(hours=hours, max_results=1000)
        emails = result.get("emails", [])
        
        # Save to DB
        repo = _get_email_repo()
        new_count = 0
        for email_data in emails:
            if not repo.exists(email_data["message_id"]):
                # Parse date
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
                
        # Load table
        html, msg = load_emails(status_filter, limit)
        return html, f"Synced {new_count} new emails. " + msg
        
    except Exception as e:
        html, msg = load_emails(status_filter, limit)
        return html, f"Sync Error: {e}. " + msg


# ════════════════════════════════════════════════════════════════════════════
# SETTINGS
# ════════════════════════════════════════════════════════════════════════════

def load_settings():
    """Read current .env values."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return "", "", "", "", "No .env file found. Copy .env.example to .env first."

    values = {}
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            values[k.strip()] = v.strip()

    return (
        values.get("OPENAI_API_KEY", ""),
        values.get("OPENAI_API_BASE", "https://api.openai.com/v1"),
        values.get("LLM_MODEL", "gpt-4o-mini"),
        values.get("EMAIL_POLL_INTERVAL_SECONDS", "300"),
        "Settings loaded."
    )


def save_settings(api_key, api_base, model, poll_interval):
    """Write updated settings to .env."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        # Create from example
        example = ROOT / ".env.example"
        if example.exists():
            import shutil
            shutil.copy(example, env_path)
        else:
            env_path.write_text("")

    # Read existing lines
    lines = env_path.read_text().splitlines()
    updates = {
        "OPENAI_API_KEY": api_key,
        "OPENAI_API_BASE": api_base,
        "LLM_MODEL": model,
        "EMAIL_POLL_INTERVAL_SECONDS": poll_interval,
    }

    new_lines = []
    updated_keys = set()
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _, _ = stripped.partition("=")
            k = k.strip()
            if k in updates:
                new_lines.append(f"{k}={updates[k]}")
                updated_keys.add(k)
                continue
        new_lines.append(line)

    # Add any keys not already present
    for k, v in updates.items():
        if k not in updated_keys:
            new_lines.append(f"{k}={v}")

    env_path.write_text("\n".join(new_lines) + "\n")
    return "Settings saved to .env"


def check_setup():
    """Check which setup steps are complete."""
    lines = []
    env_path = ROOT / ".env"
    creds_path = ROOT / "data" / "credentials.json"
    token_path = ROOT / "data" / "token.json"
    db_path = ROOT / "data" / "career_tracker.db"
    chroma_path = ROOT / "data" / "chroma"

    lines.append(f"{'[OK]' if env_path.exists() else '[!!]'} .env file: {'found' if env_path.exists() else 'MISSING'}")
    lines.append(f"{'[OK]' if creds_path.exists() else '[!!]'} Gmail credentials: {'found' if creds_path.exists() else 'MISSING'}")
    lines.append(f"{'[OK]' if token_path.exists() else '[ ]'} Gmail token: {'found (authenticated)' if token_path.exists() else 'not yet'}")
    lines.append(f"{'[OK]' if db_path.exists() else '[!!]'} Database: {'found' if db_path.exists() else 'MISSING'}")
    lines.append(f"{'[OK]' if chroma_path.exists() else '[!!]'} ChromaDB: {'found' if chroma_path.exists() else 'MISSING'}")

    # Check API key
    api_key = ""
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("OPENAI_API_KEY="):
                api_key = line.split("=", 1)[1].strip()
    lines.append(f"{'[OK]' if api_key and api_key != 'your-api-key-here' else '[!!]'} OpenAI API Key: {'configured' if api_key and api_key != 'your-api-key-here' else 'NOT SET'}")

    # Check user profile
    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        profile = UserProfileRepository().get_default()
        has_name = profile and profile.get("name")
        lines.append(f"{'[OK]' if has_name else '[!!]'} User profile: {'configured' if has_name else 'NOT SET — go to Settings > My Profile'}")
    except Exception:
        lines.append("[!!] User profile: could not check")

    return "\n".join(lines)


def initialize_system():
    """Run the init command."""
    try:
        from career_tracker.config import get_settings
        from career_tracker.db.database import get_database
        from career_tracker.memory.store import get_memory_store

        get_settings.cache_clear()
        settings = get_settings()
        settings.ensure_directories()

        db = get_database()
        store = get_memory_store()

        return "System initialized successfully!\n- Database ready\n- ChromaDB ready\n- Directories created"
    except Exception as e:
        return f"Error during initialization: {e}"


# ════════════════════════════════════════════════════════════════════════════
# USER PROFILE
# ════════════════════════════════════════════════════════════════════════════

def _render_profile_html(profile: dict) -> str:
    """Generate a clean HTML card for the profile."""
    if not profile:
        return "<p style='color:#94a3b8;'>No profile found. Upload a resume or text dump below to build your profile.</p>"
    
    html = "<div style='display: flex; flex-direction: column; gap: 16px; font-family: sans-serif;'>"
    
    # Header
    name = profile.get('name') or "Unknown User"
    email = profile.get('email') or ""
    html += f"<div><h2 style='margin: 0; color: #1e293b;'>{name}</h2><div style='color: #64748b; font-size: 0.9em;'>{email}</div></div>"
    
    # Social Links & Contact
    contact_parts = []
    if profile.get('phone'): contact_parts.append(f"📞 {profile['phone']}")
    if profile.get('linkedin_url'): contact_parts.append(f"<a href='{profile['linkedin_url']}' target='_blank'>LinkedIn</a>")
    if profile.get('github_url'): contact_parts.append(f"<a href='{profile['github_url']}' target='_blank'>GitHub</a>")
    if profile.get('portfolio_url'): contact_parts.append(f"<a href='{profile['portfolio_url']}' target='_blank'>Portfolio</a>")
    
    if profile.get('social_links'):
        import json
        try:
            sl = profile['social_links'] if isinstance(profile['social_links'], list) else json.loads(profile['social_links'])
            for link in sl:
                if isinstance(link, dict) and 'platform' in link and 'url' in link:
                    contact_parts.append(f"<a href='{link['url']}' target='_blank'>{link['platform']}</a>")
        except: pass
        
    if contact_parts:
        html += f"<div style='display: flex; gap: 12px; font-size: 0.85em;'>{' | '.join(contact_parts)}</div>"
    
    # Skills & Target Roles
    if profile.get('skills'):
        skills = profile['skills']
        html += f"<div><strong>Skills:</strong> <span style='color: #475569;'>{', '.join(skills)}</span></div>"
    if profile.get('target_roles'):
        roles = profile['target_roles']
        html += f"<div><strong>Target Roles:</strong> <span style='color: #475569;'>{', '.join(roles)}</span></div>"
        
    # Experience
    if profile.get('experience'):
        html += "<div><h3 style='margin-bottom: 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px;'>Experience</h3>"
        for exp in sorted(profile['experience'], key=lambda x: str(x.get('start_date', '')), reverse=True):
            html += f"<div style='margin-bottom: 8px;'>"
            html += f"<div style='font-weight: 600;'>{exp.get('role', '')} at {exp.get('company', '')}</div>"
            date_str = f"{exp.get('start_date', '')} - {exp.get('end_date', 'Present')}".strip(" -")
            if date_str: html += f"<div style='font-size: 0.8em; color: #64748b;'>{date_str}</div>"
            if exp.get('description'): html += f"<div style='font-size: 0.9em; margin-top: 4px; color: #334155;'>{exp.get('description')}</div>"
            html += "</div>"
        html += "</div>"
        
    # Education
    if profile.get('education'):
        html += "<div><h3 style='margin-bottom: 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px;'>Education</h3>"
        for edu in profile['education']:
            html += f"<div style='margin-bottom: 8px;'>"
            html += f"<div style='font-weight: 600;'>{edu.get('institution', '')}</div>"
            deg = f"{edu.get('degree', '')} {edu.get('field', '')}".strip()
            if deg: html += f"<div style='font-size: 0.9em;'>{deg}</div>"
            if edu.get('graduation_year'): html += f"<div style='font-size: 0.8em; color: #64748b;'>{edu.get('graduation_year')}</div>"
            html += "</div>"
        html += "</div>"
    # Projects
    if profile.get('projects'):
        html += "<div><h3 style='margin-bottom: 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px;'>Projects</h3>"
        for proj in profile['projects']:
            html += f"<div style='margin-bottom: 8px;'>"
            
            # Title & Link
            title_html = f"<span style='font-weight: 600;'>{proj.get('name', '')}</span>"
            if proj.get('url'):
                title_html += f" <a href='{proj.get('url')}' target='_blank' style='font-size: 0.85em;'>[Link]</a>"
            html += f"<div>{title_html}</div>"
            
            if proj.get('description'): 
                html += f"<div style='font-size: 0.9em; margin-top: 2px; color: #334155;'>{proj.get('description')}</div>"
            html += "</div>"
        html += "</div>"
        
    # Certifications
    if profile.get('certifications'):
        html += "<div><h3 style='margin-bottom: 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px;'>Certifications</h3>"
        for cert in profile['certifications']:
            html += f"<div style='margin-bottom: 4px;'>"
            html += f"<span style='font-weight: 600;'>{cert.get('name', '')}</span>"
            details = []
            if cert.get('issuer'): details.append(cert.get('issuer'))
            if cert.get('year'): details.append(str(cert.get('year')))
            if details:
                html += f" <span style='font-size: 0.9em; color: #64748b;'>({', '.join(details)})</span>"
            html += "</div>"
        html += "</div>"
        
    # Publications
    if profile.get('publications'):
        html += "<div><h3 style='margin-bottom: 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px;'>Publications</h3>"
        for pub in profile['publications']:
            html += f"<div style='margin-bottom: 4px;'>"
            
            title_html = f"<span style='font-weight: 600;'>{pub.get('title', '')}</span>"
            if pub.get('url'):
                title_html += f" <a href='{pub.get('url')}' target='_blank' style='font-size: 0.85em;'>[Link]</a>"
            html += f"<div>{title_html}</div>"
            
            if pub.get('year'):
                html += f"<div style='font-size: 0.8em; color: #64748b;'>{pub.get('year')}</div>"
            html += "</div>"
        html += "</div>"

    # Awards & Languages
    if profile.get('awards'):
        html += f"<div><strong>Awards:</strong> <span style='color: #475569;'>{', '.join(profile['awards'])}</span></div>"
    if profile.get('languages'):
        html += f"<div><strong>Languages:</strong> <span style='color: #475569;'>{', '.join(profile['languages'])}</span></div>"

    html += "</div>"
    return html


def _render_parsed_files(profile: dict) -> str:
    """Generate HTML for the list of parsed files."""
    if not profile or not profile.get("parsed_files"):
        return "<p style='color:#94a3b8; font-size: 0.9em;'>No documents processed yet.</p>"
    
    html = "<ul style='margin: 0; padding-left: 20px; font-size: 0.9em; color: #334155;'>"
    for fname in profile["parsed_files"]:
        html += f"<li>{fname}</li>"
    html += "</ul>"
    return html

def load_profile():
    """Load the user profile from the database and render as HTML."""
    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        profile = UserProfileRepository().get_default()
        return _render_profile_html(profile), "", _render_parsed_files(profile)
    except Exception as e:
        return "", f"Error loading profile: {e}", ""

def handle_profile_upload(filepath):
    if not filepath:
        p_html, _, f_html = load_profile()
        return p_html, "No file uploaded.", f_html
    try:
        from career_tracker.graph.profile_builder import build_profile_workflow
        wf = build_profile_workflow()
        
        # We need to run the profile builder workflow
        # Since it's a separate state graph without interrupts, we can run it synchronously with invoke.
        state = {"file_path": filepath, "raw_text": None, "extracted_profile": None, "status": "", "error": None}
        final_state = wf.invoke(state)
        
        p_html, _, f_html = load_profile()
        
        if final_state.get("error"):
            return p_html, f"Error: {final_state['error']}", f_html
        
        return p_html, "Profile updated successfully from document!", f_html
    except Exception as e:
        import traceback
        p_html, _, f_html = load_profile()
        return p_html, f"Error parsing document: {e}\n{traceback.format_exc()}", f_html


def handle_cv_upload(filepath):
    """Save the uploaded PDF file as my_cv.pdf inside the resumes directory."""
    if not filepath:
        return "No file uploaded."
    try:
        import shutil
        settings = _get_settings()
        resumes_dir = settings.resolve_path(settings.resumes_dir)
        resumes_dir.mkdir(parents=True, exist_ok=True)
        
        dest_path = resumes_dir / "my_cv.pdf"
        shutil.copy(filepath, dest_path)
        
        return "CV successfully uploaded and saved as 'my_cv.pdf'!"
    except Exception as e:
        return f"Error saving CV: {e}"


def load_cv_status():
    """Check if the CV PDF exists and return status text."""
    try:
        settings = _get_settings()
        resumes_dir = settings.resolve_path(settings.resumes_dir)
        cv_path = resumes_dir / "my_cv.pdf"
        if cv_path.exists():
            size_kb = cv_path.stat().st_size / 1024
            return f"Active CV: my_cv.pdf ({size_kb:.1f} KB)"
        return "No CV uploaded yet."
    except Exception as e:
        return f"Error checking CV status: {e}"


def save_profile(name, email, phone, linkedin, github, portfolio, skills_str, roles_str):
    """Save the user profile to the database."""
    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        import uuid

        repo = UserProfileRepository()
        existing = repo.get_default()

        skills = [s.strip() for s in skills_str.split(",") if s.strip()]
        roles  = [r.strip() for r in roles_str.split(",")  if r.strip()]

        profile_data = {
            "name":          name.strip(),
            "email":         email.strip(),
            "phone":         phone.strip(),
            "linkedin_url":  linkedin.strip(),
            "github_url":    github.strip(),
            "portfolio_url": portfolio.strip(),
            "skills":        skills,
            "target_roles":  roles,
        }

        if existing:
            repo.update(existing["id"], profile_data)
            return f"Profile updated for {name}. Drafts will now use your real name and contact info."
        else:
            profile_data["id"] = str(uuid.uuid4())
            repo.create(profile_data)
            return f"Profile created for {name}. Drafts will now use your real name and contact info."

    except Exception as e:
        return f"Error saving profile: {e}"


# ════════════════════════════════════════════════════════════════════════════
# AI ASSISTANT CHATBOT
# ════════════════════════════════════════════════════════════════════════════

CHAT_MEMORY_PATH = ROOT / "data" / "chat_memory.json"


def _load_chat_memory() -> dict:
    """Load persistent key-value memory from disk."""
    if CHAT_MEMORY_PATH.exists():
        try:
            return json.loads(CHAT_MEMORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_chat_memory(new_facts: dict) -> None:
    """Merge new facts into persistent memory and write to disk."""
    existing = _load_chat_memory()
    existing.update({k: v for k, v in new_facts.items() if v})
    CHAT_MEMORY_PATH.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")


def _bot_approve(short_id: str | None) -> str:
    """Approve a pending approval (by ID prefix or first pending)."""
    try:
        db = _get_db()
        if short_id:
            rows = db.execute(
                "SELECT id FROM approval_queue WHERE id LIKE ? AND status='PENDING_APPROVAL'",
                (f"{short_id.strip()}%",)
            )
        else:
            rows = db.execute(
                "SELECT id FROM approval_queue WHERE status='PENDING_APPROVAL' ORDER BY created_at ASC LIMIT 1"
            )
        if not rows:
            return "No matching pending approval found."
        full_id = rows[0]["id"]
        now = datetime.utcnow().isoformat()
        db.execute_write(
            "UPDATE approval_queue SET status='APPROVED', reviewed_at=? WHERE id=?",
            (now, full_id)
        )
        _get_event_repo().log("approval_approved", "approval", full_id, {"via": "chatbot"})
        return f"Approved draft `{full_id[:8]}...` — it will be sent on next workflow run."
    except Exception as e:
        return f"Error approving: {e}"


def _bot_reject(short_id: str | None) -> str:
    """Reject a pending approval (by ID prefix or first pending)."""
    try:
        db = _get_db()
        if short_id:
            rows = db.execute(
                "SELECT id FROM approval_queue WHERE id LIKE ? AND status='PENDING_APPROVAL'",
                (f"{short_id.strip()}%",)
            )
        else:
            rows = db.execute(
                "SELECT id FROM approval_queue WHERE status='PENDING_APPROVAL' ORDER BY created_at ASC LIMIT 1"
            )
        if not rows:
            return "No matching pending approval found."
        full_id = rows[0]["id"]
        now = datetime.utcnow().isoformat()
        db.execute_write(
            "UPDATE approval_queue SET status='REJECTED', reviewed_at=? WHERE id=?",
            (now, full_id)
        )
        _get_event_repo().log("approval_rejected", "approval", full_id, {"via": "chatbot"})
        return f"Rejected draft `{full_id[:8]}...`."
    except Exception as e:
        return f"Error rejecting: {e}"


def _pending_approvals_summary() -> str:
    """Return a short summary of pending drafts for the bot context."""
    try:
        db = _get_db()
        rows = db.execute(
            "SELECT id, action_type, payload, created_at FROM approval_queue "
            "WHERE status='PENDING_APPROVAL' ORDER BY created_at ASC"
        )
        if not rows:
            return "None"
        items = []
        for r in rows:
            try:
                p = json.loads(r.get("payload", "{}"))
            except Exception:
                p = {}
            draft = p.get("draft") or {}
            subject = draft.get("subject") or r["action_type"]
            to      = draft.get("to", "")
            items.append(
                f"  [{r['id'][:8]}]  {subject}" + (f"  ->  {to}" if to else "")
            )
        return "\n".join(items)
    except Exception:
        return "Unable to load"


def chat_handler(message: str, history: list):
    """
    Main chatbot handler (Gradio 6.x messages format).
    history is a list of {role, content} dicts.
    """
    if not message or not message.strip():
        return history, ""

    msg = message.strip()

    # Intercept for active interactive approvals session
    global _active_approval_session
    if _active_approval_session.get("active"):
        msg_lower = msg.lower()
        curr_index = _active_approval_session["current_index"]
        ids = _active_approval_session["ids"]
        
        if curr_index < len(ids):
            current_id = ids[curr_index]
            
            # Check if we are waiting for CV attachment confirmation
            if _active_approval_session.get("waiting_for_cv_confirm"):
                # Treat user response as answer to "Attach CV?"
                attach = False
                if any(word in msg_lower for word in ("yes", "y", "yep", "sure", "ok", "send it", "attach", "with cv")):
                    attach = True
                
                # Send the email!
                send_result = _send_approval_immediately(current_id, attach_cv=attach)
                
                # Reset wait flag
                _active_approval_session["waiting_for_cv_confirm"] = False
                _active_approval_session["current_index"] += 1
                new_index = _active_approval_session["current_index"]
                
                status_msg = f"🚀 **Sent immediately (CV attached: {'Yes' if attach else 'No'})!** {send_result} *(Please click **Refresh** on the left to reload the table.)*"
                
                if new_index < len(ids):
                    next_id = ids[new_index]
                    next_details = _generate_draft_on_demand(next_id)
                    reply = f"{status_msg}\n\nLet's move to the next one ({new_index + 1}/{len(ids)}):\n\n---\n{next_details}\n---\n\n*Would you like to **approve** this, **edit** it (type feedback), or **skip** it?*"
                else:
                    _active_approval_session["active"] = False
                    reply = f"{status_msg}\n\n🎉 **Interactive Review Completed!** All selected drafts have been sent and processed."
                
                new_history = list(history or []) + [
                    {"role": "user", "content": msg},
                    {"role": "assistant", "content": reply}
                ]
                return new_history, ""
                
            # 1. Skip current draft
            if msg_lower in ("skip", "next", "skip this"):
                _active_approval_session["current_index"] += 1
                new_index = _active_approval_session["current_index"]
                
                status_msg = f"⏭️ Skipped draft `{current_id[:8]}`. *(Draft remains pending. Please click **Refresh** on the left to reload the table.)*"
                
                if new_index < len(ids):
                    next_id = ids[new_index]
                    next_details = _generate_draft_on_demand(next_id)
                    reply = f"{status_msg}\n\nLet's move to the next one ({new_index + 1}/{len(ids)}):\n\n---\n{next_details}\n---\n\n*Would you like to **approve** this, **edit** it (type feedback), or **skip** it?*"
                else:
                    _active_approval_session["active"] = False
                    reply = f"{status_msg}\n\n🎉 **Interactive Review Completed!** All selected drafts have been processed."
                
                new_history = list(history or []) + [
                    {"role": "user", "content": msg},
                    {"role": "assistant", "content": reply}
                ]
                return new_history, ""
                
            # 2. Reject current draft
            elif any(word in msg_lower for word in ("reject", "no", "don't send", "dont send", "delete", "cancel", "disapprove")):
                # Reject the draft!
                _, reject_msg = reject_action(current_id, "Rejected via interactive chatbot")
                
                _active_approval_session["current_index"] += 1
                new_index = _active_approval_session["current_index"]
                
                status_msg = f"❌ **Rejected draft `{current_id[:8]}`!** {reject_msg} *(Please click **Refresh** on the left to reload the table.)*"
                
                if new_index < len(ids):
                    next_id = ids[new_index]
                    next_details = _generate_draft_on_demand(next_id)
                    reply = f"{status_msg}\n\nLet's move to the next one ({new_index + 1}/{len(ids)}):\n\n---\n{next_details}\n---\n\n*Would you like to **approve** this, **edit** it (type feedback), or **skip** it?*"
                else:
                    _active_approval_session["active"] = False
                    reply = f"{status_msg}\n\n🎉 **Interactive Review Completed!** All selected drafts have been processed."
                
                new_history = list(history or []) + [
                    {"role": "user", "content": msg},
                    {"role": "assistant", "content": reply}
                ]
                return new_history, ""
                
            # 3. Approve & Send immediately
            elif any(word in msg_lower for word in ("yes", "approve", "looks good", "send", "ok", "send it", "looks great")):
                # Check if CV exists
                settings = _get_settings()
                resumes_dir = settings.resolve_path(settings.resumes_dir)
                cv_path = resumes_dir / "my_cv.pdf"
                if cv_path.exists():
                    _active_approval_session["waiting_for_cv_confirm"] = True
                    reply = "📎 **Would you like to attach your CV (`my_cv.pdf`) to this reply?** (Type **yes** or **no**)"
                    new_history = list(history or []) + [
                        {"role": "user", "content": msg},
                        {"role": "assistant", "content": reply}
                    ]
                    return new_history, ""
                else:
                    # No CV exists, send immediately without asking
                    send_result = _send_approval_immediately(current_id, attach_cv=False)
                    
                    _active_approval_session["current_index"] += 1
                    new_index = _active_approval_session["current_index"]
                    
                    status_msg = f"🚀 **Sent immediately!** {send_result} *(Please click **Refresh** on the left to reload the table.)*"
                    
                    if new_index < len(ids):
                        next_id = ids[new_index]
                        next_details = _generate_draft_on_demand(next_id)
                        reply = f"{status_msg}\n\nLet's move to the next one ({new_index + 1}/{len(ids)}):\n\n---\n{next_details}\n---\n\n*Would you like to **approve** this, **edit** it (type feedback), or **skip** it?*"
                    else:
                        _active_approval_session["active"] = False
                        reply = f"{status_msg}\n\n🎉 **Interactive Review Completed!** All selected drafts have been sent and processed."
                    
                    new_history = list(history or []) + [
                        {"role": "user", "content": msg},
                        {"role": "assistant", "content": reply}
                    ]
                    return new_history, ""
                
            # 3. Edit draft via LLM feedback
            else:
                rewritten_draft = _rewrite_draft_with_feedback(current_id, msg)
                reply = f"✍️ **Draft Updated with your feedback:**\n\n---\n{rewritten_draft}\n---\n\n*Does this look good now? You can say **yes** to send it, type more feedback to edit, or **skip**.*"
                
                new_history = list(history or []) + [
                    {"role": "user", "content": msg},
                    {"role": "assistant", "content": reply}
                ]
                return new_history, ""

    # ── Load context ─────────────────────────────────────────────────────────
    memory   = _load_chat_memory()
    pending  = _pending_approvals_summary()

    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        profile = UserProfileRepository().get_default()
        if profile:
            import json
            profile_lines = []
            for k, v in profile.items():
                if k in ("id", "created_at", "updated_at", "parsed_files"): continue
                if v:
                    if isinstance(v, (list, dict)):
                        profile_lines.append(f"{k.title()}: {json.dumps(v)}")
                    else:
                        profile_lines.append(f"{k.title()}: {v}")
            profile_str = "\n".join(profile_lines)
        else:
            profile_str = "No profile found."
    except Exception:
        profile_str = "Not set (Error loading profile)"

    memory_str = "\n".join(f"  {k}: {v}" for k, v in memory.items()) or "  (empty)"

    system_prompt = f"""\
You are the AI assistant for Career Tracker — a personal job application manager.

You can:
1. APPROVE or REJECT email drafts — respond with [APPROVE] or [APPROVE: id] / [REJECT] or [REJECT: id]
2. REMEMBER facts the user tells you permanently — respond with [SAVE: {{"key": "value"}}]
   Use this for: name, phone, linkedin, github, skills, preferences, salary expectations, etc.
3. Answer questions about the workflow, applications, and emails
4. Give job-search advice

PENDING DRAFTS AWAITING APPROVAL:
{pending}

USER PROFILE (from DB):
{profile_str}

PERMANENT MEMORY (learned from past conversations):
{memory_str}

RULES:
- "yes" / "approve" / "looks good" / "send it" → [APPROVE] the first pending draft
- "no" / "reject" / "don't send" → [REJECT] the first pending draft
- "approve abc1234" → [APPROVE: abc1234]
- When user tells you their name, LinkedIn, phone etc. → [SAVE: {{"name": "..."}}]
- Commands [APPROVE], [REJECT], [SAVE] are invisible to the user — they are executed silently
- Keep replies concise and friendly
- If no drafts are pending, say so
"""

    # Build messages for LLM — history is [{role, content}, ...]
    llm_msgs = [{"role": "system", "content": system_prompt}]
    for h in (history or [])[-16:]:   # last 8 exchanges = 16 messages
        if isinstance(h, dict) and h.get("role") in ("user", "assistant"):
            llm_msgs.append({"role": h["role"], "content": h.get("content", "")})
    llm_msgs.append({"role": "user", "content": msg})

    try:
        from career_tracker.config import get_settings
        from openai import OpenAI
        settings = get_settings()
        client   = OpenAI(
            api_key  = settings.openai_api_key,
            base_url = settings.openai_api_base or "https://api.openai.com/v1",
        )
        resp  = client.chat.completions.create(
            model       = settings.llm_model or "gpt-4o-mini",
            messages    = llm_msgs,
            max_tokens  = 600,
            temperature = 0.4,
        )
        raw_reply = resp.choices[0].message.content or ""

    except Exception as e:
        raw_reply = f"(LLM error: {str(e)[:120]})"

    # ── Parse and execute commands ────────────────────────────────────────────
    import re
    action_msgs = []

    # APPROVE commands
    for m in re.finditer(r'\[APPROVE(?::\s*([a-f0-9\-]+))?\]', raw_reply, re.IGNORECASE):
        result = _bot_approve(m.group(1))
        action_msgs.append(f"\u2705 {result}")

    # REJECT commands
    for m in re.finditer(r'\[REJECT(?::\s*([a-f0-9\-]+))?\]', raw_reply, re.IGNORECASE):
        result = _bot_reject(m.group(1))
        action_msgs.append(f"\u274c {result}")

    # SAVE memory commands
    for m in re.finditer(r'\[SAVE:\s*(\{.*?\})\]', raw_reply, re.DOTALL):
        try:
            facts = json.loads(m.group(1))
            _save_chat_memory(facts)
            profile_fields = {
                k: v for k, v in facts.items()
                if k in {"name","email","phone","linkedin_url","github_url","portfolio_url"}
            }
            if profile_fields:
                try:
                    import uuid
                    from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
                    repo     = UserProfileRepository()
                    existing = repo.get_default()
                    if existing:
                        repo.update(existing["id"], profile_fields)
                    else:
                        profile_fields["id"] = str(uuid.uuid4())
                        repo.create(profile_fields)
                except Exception:
                    pass
            action_msgs.append(f"\U0001f4be Remembered: {', '.join(facts.keys())}")
        except Exception:
            pass

    # Strip command tags from display
    clean = re.sub(
        r'\[(APPROVE|REJECT|SAVE)(?::[^\]]+)?\]', '', raw_reply, flags=re.IGNORECASE | re.DOTALL
    ).strip()

    if action_msgs:
        clean = clean + ("\n\n" if clean else "") + "\n".join(action_msgs)

    # Gradio 6.x messages format
    new_history = list(history or []) + [
        {"role": "user",      "content": msg},
        {"role": "assistant", "content": clean},
    ]
    return new_history, ""



# ════════════════════════════════════════════════════════════════════════════
# BUILD THE UI
# ════════════════════════════════════════════════════════════════════════════

STATUS_CHOICES = ["ALL", "DISCOVERED", "APPLIED", "SCREENING", "INTERVIEWING", "OFFER", "REJECTED", "WITHDRAWN"]
EMAIL_CATEGORIES = ["ALL", "APPLY_JOB", "REPLY_RECRUITER", "INTERVIEW", "REJECTION", "IGNORE", "HUMAN_REVIEW"]

CSS = """
body { font-family: 'Segoe UI', sans-serif; }
.stat-box { background: #1e293b; border-radius: 12px; padding: 20px; color: white; }
#run-btn     { background: #6366f1 !important; color: white !important; font-weight: bold; }
#approve-btn { background: #22c55e !important; color: white !important; }
#reject-btn  { background: #ef4444 !important; color: white !important; }
#init-btn    { background: #f59e0b !important; color: white !important; }
#save-btn    { background: #3b82f6 !important; color: white !important; }
.tab-nav button { font-size: 15px !important; font-weight: 600 !important; }
/* Chat panel */
#chat-col .label-wrap { display: none; }
.hidden-textbox { display: none !important; }
#chat-send  { background: #6366f1 !important; color: white !important; }

/* Floating AI Assistant Overlay */
#floating-chat-btn {
    position: fixed !important;
    bottom: 30px !important;
    right: 30px !important;
    width: 65px !important;
    height: 65px !important;
    border-radius: 50% !important;
    z-index: 10000 !important;
    font-size: 30px !important;
    box-shadow: 0 4px 15px rgba(0,0,0,0.3) !important;
    background: #6366f1 !important;
    color: white !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    cursor: pointer !important;
    border: none !important;
    transition: transform 0.2s;
}
#floating-chat-btn:hover {
    transform: scale(1.05);
}
#floating-chat-panel {
    position: fixed !important;
    top: 0 !important;
    right: -450px;
    width: 400px !important;
    height: 100vh !important;
    z-index: 9999 !important;
    background: var(--background-fill-primary) !important;
    box-shadow: -4px 0 25px rgba(0,0,0,0.2) !important;
    transition: right 0.3s cubic-bezier(0.4, 0, 0.2, 1) !important;
    padding: 20px !important;
    border-left: 1px solid var(--border-color-primary) !important;
    overflow-y: auto !important;
    display: flex !important;
    flex-direction: column !important;
}
#floating-chat-panel.open {
    right: 0 !important;
}
"""


with gr.Blocks(title="Career Tracker") as app:

    gr.Markdown("# Career Tracker\n*Local-first AI Job Application Assistant*")
    with gr.Tabs():

            # ── DASHBOARD ────────────────────────────────────────────────────
            with gr.Tab("Dashboard"):
                with gr.Row():
                    stats_md   = gr.Markdown("Loading...")
                    activity_md = gr.Markdown("Loading...")

                refresh_dash_btn = gr.Button("Refresh Dashboard", variant="secondary")

                def refresh_dashboard():
                    s, a = load_dashboard()
                    return s, f"### Recent Activity\n\n```\n{a}\n```"

                refresh_dash_btn.click(refresh_dashboard, outputs=[stats_md, activity_md])
                app.load(refresh_dashboard, outputs=[stats_md, activity_md])


            # ── APPROVALS ────────────────────────────────────────────────────
            with gr.Tab("Approvals") as tab_approvals:
                gr.Markdown("### Review AI-Generated Drafts\nPaste an Approval ID below to preview the full draft. No email is sent until you approve it.")

                with gr.Row():
                    approval_draft_filter = gr.Dropdown(["ALL", "DRAFTED", "AWAITING_DRAFTING"], value="ALL", label="Drafting Status")
                    approval_sent_filter = gr.Dropdown(["NOT SENT", "SENT", "ALL"], value="NOT SENT", label="Email Sent")
                    refresh_approvals_btn = gr.Button("Refresh", variant="secondary")

                approvals_status = gr.Markdown("Loading...")
                approvals_table  = gr.HTML("<p style='color:#94a3b8;padding:12px;'>Click this tab or Refresh to load.</p>")

                # Hidden textbox and button that receive the clicked row ID via JS
                approval_id_input = gr.Textbox(value="", elem_id="approval-hidden-id", elem_classes="hidden-textbox")
                approval_selected_ids = gr.Textbox(value="", elem_id="approval-selected-ids", elem_classes="hidden-textbox")
                approval_hidden_btn = gr.Button("Hidden", elem_id="approval-hidden-btn", elem_classes="hidden-textbox")
                approval_detail = gr.HTML("<p style='color:#94a3b8; font-style:italic; padding:12px;'>Click a row in the table above to preview.</p>")

                with gr.Row():
                    interactive_send_btn = gr.Button("🚀 Interactive Send Selected", variant="primary", elem_id="run-btn")
                    reject_btn  = gr.Button("Reject", variant="stop", elem_id="reject-btn")

                def refresh_approvals_fn(draft_f, sent_f):
                    print(f"[DEBUG] refresh_approvals_fn: draft_f={draft_f!r}, sent_f={sent_f!r}")
                    html, msg = load_approvals(draft_f, sent_f)
                    return html, msg

                refresh_approvals_btn.click(refresh_approvals_fn, inputs=[approval_draft_filter, approval_sent_filter], outputs=[approvals_table, approvals_status])
                approval_draft_filter.change(refresh_approvals_fn, inputs=[approval_draft_filter, approval_sent_filter], outputs=[approvals_table, approvals_status])
                approval_sent_filter.change(refresh_approvals_fn, inputs=[approval_draft_filter, approval_sent_filter], outputs=[approvals_table, approvals_status])

                def on_tab_select():
                    print("[DEBUG] on_tab_select: resetting filters to ALL, NOT SENT")
                    html, msg = load_approvals("ALL", "NOT SENT")
                    return html, msg, "ALL", "NOT SENT"

                tab_approvals.select(on_tab_select, outputs=[approvals_table, approvals_status, approval_draft_filter, approval_sent_filter])

                approval_hidden_btn.click(
                    load_approval_detail_by_id,
                    inputs=[approval_id_input],
                    outputs=[approval_detail]
                )

                # Wrap action so table reloads with current filter
                def reject_wrapper(short_id, draft_f, sent_f):
                    _, msg = reject_action(short_id, "")
                    html, tmsg = load_approvals(draft_f, sent_f)
                    return html, f"{msg} | {tmsg}"

                reject_btn.click(
                    reject_wrapper,
                    inputs=[approval_id_input, approval_draft_filter, approval_sent_filter],
                    outputs=[approvals_table, approvals_status]
                )

            # ── APPLICATIONS ─────────────────────────────────────────────────
            with gr.Tab("Applications") as tab_applications:
                gr.Markdown("### All Tracked Job Applications")

                with gr.Row():
                    status_filter = gr.Dropdown(choices=STATUS_CHOICES, value="ALL", label="Filter by Status", scale=1)
                    search_box    = gr.Textbox(label="Search company / role", scale=3)
                    refresh_apps_btn = gr.Button("Search", scale=1)

                apps_status = gr.Markdown("Loading...")
                apps_table  = gr.HTML("<p style='color:#94a3b8;padding:12px;'>Click this tab or Search to load.</p>")

                # Hidden textbox and button that receive the clicked row ID via JS
                app_id_input = gr.Textbox(value="", elem_id="app-hidden-id", elem_classes="hidden-textbox")
                app_hidden_btn = gr.Button("Hidden", elem_id="app-hidden-btn", elem_classes="hidden-textbox")
                app_detail = gr.Markdown("*Click a row in the table above to see full details.*")

                def refresh_apps(status, search):
                    html, msg = load_applications(status, search)
                    return html, msg

                refresh_apps_btn.click(refresh_apps, inputs=[status_filter, search_box], outputs=[apps_table, apps_status])
                status_filter.change(refresh_apps, inputs=[status_filter, search_box], outputs=[apps_table, apps_status])
                tab_applications.select(lambda: load_applications(), outputs=[apps_table, apps_status])

                app_hidden_btn.click(
                    load_app_detail_by_id,
                    inputs=[app_id_input],
                    outputs=[app_detail]
                )

            # ── INBOX ──────────────────────────────────────────────────────────────
            with gr.Tab("Inbox") as tab_emails:
                gr.Markdown("### Inbox (Processed Emails)")

                with gr.Row():
                    inbox_status_filter = gr.Dropdown(choices=["ALL", "REJECTED", "PRE-PROCESSED", "APPROVED"], value="ALL", label="Filter by Status", scale=1)
                    email_limit = gr.Slider(minimum=10, maximum=200, value=50, step=10, label="Max rows", scale=1)
                    lookback_slider = gr.Slider(minimum=1, maximum=720, value=24, step=1, label="Lookback Hours", scale=1)
                    refresh_email_btn = gr.Button("Sync & Refresh", scale=1)
                    run_workflow_btn = gr.Button("🚀 Run Workflow", elem_id="run-btn", scale=1)

                emails_status = gr.Markdown("Loading...")
                emails_table  = gr.HTML("<p style='color:#94a3b8;padding:12px;'>Click this tab or Refresh to load.</p>")

                # Hidden textbox and button that receive the clicked row ID via JS
                email_id_input = gr.Textbox(value="", elem_id="email-hidden-id", elem_classes="hidden-textbox")
                email_hidden_btn = gr.Button("Hidden", elem_id="email-hidden-btn", elem_classes="hidden-textbox")
                
                with gr.Row():
                    manual_status_dropdown = gr.Dropdown(choices=["PRE-PROCESSED", "APPROVED", "REJECTED"], value="PRE-PROCESSED", label="Manually Change Selected Email Status", scale=3)
                    update_status_btn = gr.Button("✏️ Update Status", scale=1, variant="secondary")

                email_detail = gr.HTML("<p style='color:#94a3b8; font-style:italic;'>Click a row in the table above to see full details.</p>")

                def refresh_emails(status, lim):
                    html, msg = load_emails(status, int(lim))
                    return html, msg
                    
                def sync_emails(status, lim, lookback):
                    html, msg = sync_and_load_emails(status, int(lim), lookback_hours=int(lookback))
                    return html, msg

                refresh_email_btn.click(sync_emails, inputs=[inbox_status_filter, email_limit, lookback_slider], outputs=[emails_table, emails_status])
                inbox_status_filter.change(refresh_emails, inputs=[inbox_status_filter, email_limit], outputs=[emails_table, emails_status])
                email_limit.change(refresh_emails, inputs=[inbox_status_filter, email_limit], outputs=[emails_table, emails_status])

                def on_emails_tab_select():
                    html, msg = load_emails("ALL")
                    return html, msg, "ALL"

                tab_emails.select(on_emails_tab_select, outputs=[emails_table, emails_status, inbox_status_filter])

                def manually_update_email_status(email_id, new_status, status_f, lim):
                    if not email_id or not email_id.strip():
                        html, msg = load_emails(status_f, int(lim))
                        return html, "Please select an email row first."
                    try:
                        db = _get_db()
                        db.execute_write("UPDATE emails SET status = ? WHERE id = ?", (new_status, email_id.strip()))
                        html, msg = load_emails(status_f, int(lim))
                        return html, f"Status manually updated to '{new_status}'! " + msg
                    except Exception as e:
                        html, msg = load_emails(status_f, int(lim))
                        return html, f"Error updating status: {e}. " + msg

                update_status_btn.click(
                    manually_update_email_status,
                    inputs=[email_id_input, manual_status_dropdown, inbox_status_filter, email_limit],
                    outputs=[emails_table, emails_status]
                )

                # Use the hidden button click as the primary trigger since Textbox programmatic changes can be ignored
                email_hidden_btn.click(
                    load_email_detail_by_id,
                    inputs=[email_id_input],
                    outputs=[email_detail, manual_status_dropdown]
                )

            # ── SETTINGS ─────────────────────────────────────────────────────
            with gr.Tab("Settings"):
                gr.Markdown("### Application Settings")

                # ── My Profile ───────────────────────────────────────────
                with gr.Accordion("Dynamic User Profile", open=True):
                    gr.Markdown("Upload a resume or LinkedIn dump (PDF, DOCX, TXT) to automatically build your comprehensive AI profile.")
                    
                    with gr.Row():
                        with gr.Column(scale=1):
                            profile_upload = gr.UploadButton("📁 Upload Profile Document", file_types=[".pdf", ".docx", ".doc", ".txt", ".md"], variant="primary")
                            profile_upload_status = gr.Textbox(label="Status", interactive=False)
                            parsed_files_display = gr.HTML(label="Processed Documents")
                            
                            gr.HTML("<hr style='border-color: var(--border-color-accent, #38bdf8); opacity: 0.3; margin: 15px 0;'>")
                            gr.Markdown("### **CV Attachment for Emails**")
                            cv_upload = gr.UploadButton("📄 Upload CV (PDF only)", file_types=[".pdf"], variant="primary")
                            cv_upload_status = gr.Textbox(label="CV Upload Status", interactive=False)
                            
                        with gr.Column(scale=3):
                            profile_display = gr.HTML(label="Your Profile")
                            
                    profile_upload.upload(
                        handle_profile_upload,
                        inputs=[profile_upload],
                        outputs=[profile_display, profile_upload_status, parsed_files_display]
                    )
                    
                    def on_cv_upload(filepath):
                        msg = handle_cv_upload(filepath)
                        status = load_cv_status()
                        return f"{msg}\n{status}"

                    cv_upload.upload(
                        on_cv_upload,
                        inputs=[cv_upload],
                        outputs=[cv_upload_status]
                    )
                    
                    app.load(
                        load_profile,
                        outputs=[profile_display, profile_upload_status, parsed_files_display]
                    )
                    
                    app.load(
                        load_cv_status,
                        outputs=[cv_upload_status]
                    )

                # ── API / Model ──────────────────────────────────────────
                with gr.Accordion("API & Model Settings", open=False):
                    setup_status = gr.Textbox(label="Setup Checklist", lines=8, interactive=False)
                    with gr.Row():
                        check_btn = gr.Button("Check Setup Status", variant="secondary")
                        init_btn  = gr.Button("Initialize System (first run)", elem_id="init-btn")
                    init_status = gr.Textbox(label="Init Result", interactive=False)

                    gr.Markdown("---")

                    with gr.Row():
                        api_key_field  = gr.Textbox(label="OpenAI API Key", type="password", placeholder="sk-...")
                        api_base_field = gr.Textbox(label="API Base URL",   placeholder="https://api.openai.com/v1")

                    with gr.Row():
                        model_field = gr.Textbox(label="LLM Model",                  placeholder="gpt-4o-mini")
                        poll_field  = gr.Textbox(label="Poll Interval (seconds)",     placeholder="300")

                    save_btn    = gr.Button("Save API Settings", elem_id="save-btn")
                    save_status = gr.Textbox(label="Save Result", interactive=False)

                    gr.Markdown("""
    ---
    ### Gmail Setup
    1. Go to [Google Cloud Console](https://console.cloud.google.com)
    2. Create a project → Enable **Gmail API**
    3. Credentials → Create **OAuth 2.0 Client ID** → **Desktop App**
    4. Download JSON → rename to `credentials.json`
    5. Place in `data/credentials.json`

    On next **Run**, your browser will open for Gmail sign-in (one time only).
    """)
                    check_btn.click(check_setup, outputs=[setup_status])
                    app.load(check_setup, outputs=[setup_status])
                    init_btn.click(initialize_system, outputs=[init_status])
                    save_btn.click(
                        save_settings,
                        inputs=[api_key_field, api_base_field, model_field, poll_field],
                        outputs=[save_status]
                    )
                    app.load(load_settings, outputs=[api_key_field, api_base_field, model_field, poll_field, save_status])

                # ── Factory Reset ─────────────────────────────────────────
                def reset_application_data():
                    try:
                        import os
                        import shutil
                        import sqlite3
                        
                        data_dir = os.path.abspath("data")
                        
                        # Files to wipe
                        for f_name in ["chat_memory.json", "token.json", "chroma"]:
                            path = os.path.join(data_dir, f_name)
                            if os.path.exists(path):
                                if os.path.isdir(path):
                                    shutil.rmtree(path)
                                else:
                                    os.remove(path)
                                    
                        # Database wipe
                        db_path = os.path.join(data_dir, "career_tracker.db")
                        if os.path.exists(db_path):
                            try:
                                os.remove(db_path)
                            except Exception:
                                # If locked, clear tables instead
                                try:
                                    conn = sqlite3.connect(db_path)
                                    cur = conn.cursor()
                                    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
                                    tables = cur.fetchall()
                                    for t in tables:
                                        t_name = t[0]
                                        if t_name != "sqlite_sequence":
                                            cur.execute(f"DELETE FROM {t_name}")
                                    conn.commit()
                                    conn.close()
                                except Exception as e2:
                                    return f"Partially reset. Failed to clear database: {e2}"
                        
                        return "Reset successful! Data, cache, and memory have been wiped. Restart the app for a fresh start."
                    except Exception as e:
                        return f"Error during reset: {str(e)}"

                with gr.Accordion("Factory Reset", open=False):
                    gr.Markdown("⚠️ **Warning:** This will delete all your local database records, cached emails, AI memory, and Gmail tokens. It cannot be undone. You will need to re-initialize the app afterwards.")
                    reset_btn = gr.Button("Reset Application Data", variant="stop")
                    reset_status = gr.Textbox(label="Reset Status", interactive=False)
                    
                    reset_btn.click(
                        reset_application_data,
                        inputs=[],
                        outputs=[reset_status],
                        js="() => { if(!confirm('Are you sure you want to completely wipe all application data? This cannot be undone.')) { throw new Error('Reset cancelled by user'); } }"
                    )

    # ── AI Assistant Chatbot Overlay ──────────────────────────────
    floating_btn = gr.Button("🤖", elem_id="floating-chat-btn")
    
    with gr.Column(elem_id="floating-chat-panel"):
        gr.Markdown("""
    ## 🤖 AI Assistant
    *Approve drafts, ask questions, tell me about yourself — I remember everything.*
    """)
        chatbot = gr.Chatbot(
            label="",
            height=560,
            placeholder="*I'm ready — ask anything or type **yes** to approve.*",
            layout="bubble",
        )

        # Quick-action buttons
        with gr.Row():
            quick_yes = gr.Button("✅ Yes / Approve", size="sm", variant="primary")
            quick_no  = gr.Button("❌ No / Reject",  size="sm", variant="stop")
        with gr.Row():
            quick_pending = gr.Button("📋 Show Pending", size="sm")
            quick_profile = gr.Button("👤 My Profile",   size="sm")

        chat_input = gr.Textbox(
            placeholder="Ask anything, or just type 'yes' to approve…",
            show_label=False,
            lines=2,
            max_lines=4,
        )
        with gr.Row():
            chat_send  = gr.Button("Send", variant="primary", elem_id="chat-send", scale=3)
            chat_clear = gr.Button("Clear", scale=1)

        # Invisible triggers for force-opening/closing the sidebar
        open_chat_trigger = gr.Textbox(visible=False, elem_id="open-chat-trigger")
        close_chat_trigger = gr.Textbox(visible=False, elem_id="close-chat-trigger")

        # Javascript toggles
        floating_btn.click(None, None, None, js="() => { document.querySelector('#floating-chat-panel').classList.toggle('open'); }")
        open_chat_trigger.change(None, None, None, js="() => { document.querySelector('#floating-chat-panel').classList.add('open'); }")
        close_chat_trigger.change(None, None, None, js="() => { document.querySelector('#floating-chat-panel').classList.remove('open'); }")

        # Wire send / submit
        chat_send.click(chat_handler,  inputs=[chat_input, chatbot], outputs=[chatbot, chat_input])
        chat_input.submit(chat_handler, inputs=[chat_input, chatbot], outputs=[chatbot, chat_input])
        chat_clear.click(lambda: ([], ""), outputs=[chatbot, chat_input])

        # Quick-action buttons inject preset text then trigger handler
        quick_yes.click(
            lambda h: chat_handler("yes", h),
            inputs=[chatbot], outputs=[chatbot, chat_input]
        ).then(lambda: "close", outputs=[close_chat_trigger]) # Auto-close on quick yes
        
        quick_no.click(
            lambda h: chat_handler("no", h),
            inputs=[chatbot], outputs=[chatbot, chat_input]
        ).then(lambda: "close", outputs=[close_chat_trigger]) # Auto-close on quick no
        
        quick_pending.click(
            lambda h: chat_handler("show me all pending approvals with full details", h),
            inputs=[chatbot], outputs=[chatbot, chat_input]
        )
        quick_profile.click(
            lambda h: chat_handler("what do you know about me? show my profile", h),
            inputs=[chatbot], outputs=[chatbot, chat_input]
        )

        # Wire Run Workflow button in Inbox to our generator
        run_workflow_btn.click(
            run_workflow_from_inbox,
            inputs=[chatbot, inbox_status_filter, email_limit],
            outputs=[chatbot, open_chat_trigger, emails_table, emails_status]
        )

        # Wire Interactive Send Selected button in Approvals to session starter
        interactive_send_btn.click(
            start_interactive_approval_session,
            inputs=[chatbot, approval_selected_ids],
            outputs=[chatbot, open_chat_trigger]
        )

        # Greet user on load with pending count
        def _bot_greet():
            pending = _pending_approvals_summary()
            n = len([l for l in pending.splitlines() if l.strip()]) if pending != "None" else 0
            if n:
                msg = f"\U0001f44b Hi! You have **{n} draft(s)** waiting for approval. Type **yes** to approve the first one, or click **Show Pending** to review all."
            else:
                msg = "\U0001f44b Hi! No drafts pending right now. Run the workflow to scan your inbox. Ask me anything about your applications!"
            return [{"role": "assistant", "content": msg}]

        app.load(_bot_greet, outputs=[chatbot])


# ════════════════════════════════════════════════════════════════════════════
# LAUNCH
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 60)
    print(" Career Tracker UI")
    print(" Opening at http://localhost:7860")
    print("=" * 60)
    app.launch(
        server_name="0.0.0.0",
        server_port=7860,
        inbrowser=True,
        show_error=True,
        theme=gr.themes.Soft(primary_hue="indigo", neutral_hue="slate"),
        css=CSS,
    )
