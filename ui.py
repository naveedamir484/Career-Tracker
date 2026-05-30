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
from datetime import datetime
from pathlib import Path

# ── Make sure src/ is on the path ───────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)  # Ensure relative paths resolve correctly

import gradio as gr

# ── Lazy imports from career_tracker (avoids slow startup for non-used tabs) ─

def _get_db():
    from career_tracker.db.database import get_database
    return get_database()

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
            ts = e.get("created_at", "")[:16].replace("T", " ")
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


def _batch_worker(hours: int, log_q):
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

    os.environ["EMAIL_LOOKBACK_HOURS"] = str(hours)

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
        log(f"Scanning inbox for last {hours} hours...")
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

            # Track email IDs we've seen to detect infinite loops
            new_ids = {e.get("message_id") for e in emails if e.get("message_id")}
            if new_ids and new_ids.issubset(attempted_ids):
                log("  [no progress — all emails already attempted, stopping]")
                break
            attempted_ids.update(new_ids)

            # Stop when inbox is clear
            if not result.get("should_continue") or not stats.get("new_emails"):
                break

            log("")  # blank line between emails

        # ── Final summary ─────────────────────────────────────────────────
        log("")
        log("=" * 47)
        log("SUMMARY")
        log("=" * 47)
        log(f"  Total in inbox (last {hours}h) : {first_stats.get('total_in_window', 0)}")
        log(f"  Unread                         : {first_stats.get('unread_count', 0)}")
        log(f"  Already processed (skipped)    : {first_stats.get('already_seen', 0)}")
        log(f"  New (never seen before)        : {first_stats.get('new_emails', 0)}")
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


def do_run(hours):
    """Gradio generator: starts batch worker thread, streams log lines to UI."""
    global _workflow_running
    if _workflow_running:
        yield "Busy", "Already running — please wait until the current run finishes."
        return

    _workflow_running = True
    import queue as Q
    import threading

    log_q = Q.Queue()
    t = threading.Thread(target=_batch_worker, args=(int(hours), log_q), daemon=True)
    t.start()

    lines = []
    try:
        while True:
            try:
                msg = log_q.get(timeout=0.3)
            except Q.Empty:
                # No new message yet — yield current state to keep UI alive
                yield "Running...", "\n".join(lines)
                continue

            if msg is None:   # sentinel — worker finished
                break

            lines.append(msg)
            yield "Running...", "\n".join(lines)
    finally:
        _workflow_running = False

    yield "Done", "\n".join(lines)






# ════════════════════════════════════════════════════════════════════════════
# APPROVALS
# ════════════════════════════════════════════════════════════════════════════

def load_approvals():
    """Load pending approvals as a table."""
    try:
        db = _get_db()
        rows = db.execute(
            "SELECT id, action_type, status, related_email_id, created_at, payload FROM approval_queue "
            "WHERE status='PENDING_APPROVAL' ORDER BY created_at ASC"
        )
        if not rows:
            return [], "No pending approvals."

        table = []
        for r in rows:
            payload = r.get("payload", "{}")
            try:
                p = json.loads(payload) if isinstance(payload, str) else payload
            except Exception:
                p = {}

            draft = p.get("draft", {}) if isinstance(p, dict) else {}
            to      = draft.get("to", "—")
            subject = draft.get("subject", p.get("classification", {}).get("category", "—"))
            body_preview = draft.get("body", "")[:80] + "..." if draft.get("body") else "—"

            table.append([
                r["id"][:8] + "...",
                r["action_type"],
                to,
                subject,
                body_preview,
                r["created_at"][:16].replace("T", " "),
                r["id"],   # hidden full ID
            ])

        return table, f"{len(table)} pending approval(s)"
    except Exception as e:
        return [], f"Error: {e}"


def approve_action(approval_id_short: str, notes: str, table_data):
    """Approve an action by matching its short ID prefix."""
    return _review_action(approval_id_short, "APPROVED", notes, table_data)

def reject_action(approval_id_short: str, notes: str, table_data):
    """Reject an action by matching its short ID prefix."""
    return _review_action(approval_id_short, "REJECTED", notes, table_data)

def _review_action(short_id: str, decision: str, notes: str, table_data):
    """Find full ID from short prefix and update approval status."""
    if not short_id or not short_id.strip():
        return load_approvals()[0], "Please enter an Approval ID first."

    short_id = short_id.strip().rstrip("...")
    try:
        db = _get_db()
        # Find the full ID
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

        # Log audit event
        _get_event_repo().log(
            event_type=f"approval_{decision.lower()}",
            entity_type="approval",
            entity_id=full_id,
            data={"decision": decision, "notes": notes},
        )

        msg = f"[{decision}] Approval {full_id[:8]}... reviewed."

        # If approved send_email, attempt to send
        if decision == "APPROVED" and rows[0].get("action_type") == "send_email":
            msg += "\n[INFO] Email approved — run the workflow to send it."

        new_table, _ = load_approvals()
        return new_table, msg

    except Exception as e:
        return load_approvals()[0], f"Error: {e}"


def load_approval_detail(evt: gr.SelectData, table_data):
    """Show full draft body when a row is selected."""
    # table_data may be a pandas DataFrame (Gradio wraps it)
    import pandas as pd
    if table_data is None:
        return ""
    if isinstance(table_data, pd.DataFrame):
        if table_data.empty or evt.index[0] >= len(table_data):
            return ""
        rows_list = table_data.values.tolist()
        row = rows_list[evt.index[0]]
    else:
        if not table_data or evt.index[0] >= len(table_data):
            return ""
        row = table_data[evt.index[0]]
    full_id = row[-1]  # Last column is the full hidden ID

    try:
        db = _get_db()
        rows = db.execute("SELECT payload FROM approval_queue WHERE id=?", (full_id,))
        if not rows:
            return "Not found."
        payload = rows[0].get("payload", "{}")
        p = json.loads(payload) if isinstance(payload, str) else payload
        draft = p.get("draft", {}) if isinstance(p, dict) else {}

        lines = [f"**Full ID:** `{full_id}`", ""]
        if draft:
            lines.append(f"**To:** {draft.get('to','—')}")
            lines.append(f"**Subject:** {draft.get('subject','—')}")
            lines.append("")
            lines.append("**Body:**")
            lines.append("```")
            lines.append(draft.get("body", "—"))
            lines.append("```")
            if draft.get("suggested_resume"):
                lines.append(f"**Resume:** {draft['suggested_resume']}")
        else:
            lines.append("```json")
            lines.append(json.dumps(p, indent=2, default=str)[:2000])
            lines.append("```")

        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


# ════════════════════════════════════════════════════════════════════════════
# APPLICATIONS
# ════════════════════════════════════════════════════════════════════════════

def load_applications(status_filter: str = "ALL", search: str = ""):
    """Load applications as a table with optional filtering."""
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

        table = []
        for r in rows:
            table.append([
                r.get("company", "—"),
                r.get("role", "—"),
                r.get("status", "—"),
                r.get("location", "—"),
                r.get("salary_range", "—"),
                (r.get("applied_at") or "—")[:10],
                (r.get("updated_at") or "—")[:10],
                r.get("id", ""),
            ])

        return table, f"{len(table)} application(s)"
    except Exception as e:
        return [], f"Error: {e}"


def load_app_detail(evt: gr.SelectData, table_data):
    """Show full application details when a row is selected."""
    import pandas as pd
    if table_data is None:
        return ""
    if isinstance(table_data, pd.DataFrame):
        if table_data.empty or evt.index[0] >= len(table_data):
            return ""
        rows_list = table_data.values.tolist()
        row = rows_list[evt.index[0]]
    else:
        if not table_data or evt.index[0] >= len(table_data):
            return ""
        row = table_data[evt.index[0]]
    app_id = row[-1]

    try:
        db = _get_db()
        rows = db.execute("SELECT * FROM applications WHERE id=?", (app_id,))
        if not rows:
            return "Not found."
        r = rows[0]

        # Get associated events
        events = _get_event_repo().get_timeline("application", app_id)

        lines = [
            f"## {r['company']} — {r['role']}",
            "",
            f"**Status:** `{r['status']}`",
            f"**Location:** {r.get('location') or '—'}",
            f"**Salary:** {r.get('salary_range') or '—'}",
            f"**URL:** {r.get('url') or '—'}",
            f"**Applied:** {(r.get('applied_at') or '—')[:10]}",
            f"**Notes:** {r.get('notes') or '—'}",
            "",
            "### Job Description",
            r.get("job_description") or "—",
            "",
            f"### Timeline ({len(events)} events)",
        ]
        for e in events[-10:]:
            ts = str(e.get("created_at", ""))[:16].replace("T", " ")
            lines.append(f"- `[{ts}]` **{e['event_type']}**")

        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


# ════════════════════════════════════════════════════════════════════════════
# EMAILS
# ════════════════════════════════════════════════════════════════════════════

def load_emails(category_filter: str = "ALL", limit: int = 50):
    """Load processed emails as a table."""
    try:
        db = _get_db()

        if category_filter and category_filter != "ALL":
            rows = db.execute(
                "SELECT * FROM emails WHERE category=? ORDER BY date DESC LIMIT ?",
                (category_filter, limit)
            )
        else:
            rows = db.execute(
                "SELECT * FROM emails ORDER BY date DESC LIMIT ?",
                (limit,)
            )

        table = []
        for r in rows:
            table.append([
                (r.get("date") or "")[:16].replace("T", " "),
                r.get("sender", "—")[:40],
                r.get("subject", "—")[:60],
                r.get("category") or "—",
                f"{(r.get('classification_confidence') or 0):.0%}",
            ])

        return table, f"{len(table)} email(s)"
    except Exception as e:
        return [], f"Error: {e}"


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

    lines.append(f"{'[OK]' if env_path.exists() else '[!!]'} .env file: {'found' if env_path.exists() else 'MISSING — copy .env.example'}")
    lines.append(f"{'[OK]' if creds_path.exists() else '[!!]'} Gmail credentials: {'found' if creds_path.exists() else 'MISSING — download from Google Cloud Console'}")
    lines.append(f"{'[OK]' if token_path.exists() else '[ ]'} Gmail token: {'found (authenticated)' if token_path.exists() else 'not yet — will be created on first Run'}")
    lines.append(f"{'[OK]' if db_path.exists() else '[!!]'} Database: {'found' if db_path.exists() else 'MISSING — click Initialize'}")
    lines.append(f"{'[OK]' if chroma_path.exists() else '[!!]'} ChromaDB: {'found' if chroma_path.exists() else 'MISSING — click Initialize'}")

    # Check API key
    api_key = ""
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("OPENAI_API_KEY="):
                api_key = line.split("=", 1)[1].strip()
    lines.append(f"{'[OK]' if api_key and api_key != 'your-api-key-here' else '[!!]'} OpenAI API Key: {'configured' if api_key and api_key != 'your-api-key-here' else 'NOT SET'}")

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
# BUILD THE UI
# ════════════════════════════════════════════════════════════════════════════

STATUS_CHOICES = ["ALL", "DISCOVERED", "APPLIED", "SCREENING", "INTERVIEWING", "OFFER", "REJECTED", "WITHDRAWN"]
EMAIL_CATEGORIES = ["ALL", "APPLY_JOB", "REPLY_RECRUITER", "INTERVIEW", "REJECTION", "IGNORE", "HUMAN_REVIEW"]

CSS = """
body { font-family: 'Segoe UI', sans-serif; }
.stat-box { background: #1e293b; border-radius: 12px; padding: 20px; color: white; }
#run-btn { background: #6366f1 !important; color: white !important; font-weight: bold; }
#approve-btn { background: #22c55e !important; color: white !important; }
#reject-btn  { background: #ef4444 !important; color: white !important; }
#init-btn    { background: #f59e0b !important; color: white !important; }
#save-btn    { background: #3b82f6 !important; color: white !important; }
.tab-nav button { font-size: 15px !important; font-weight: 600 !important; }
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

        # ── RUN WORKFLOW ─────────────────────────────────────────────────
        with gr.Tab("Run Workflow"):
            gr.Markdown("""
### Process your Gmail inbox

Scans your inbox for the chosen time window, skips already-processed emails,
and queues recruitment emails for classification -> draft reply -> your approval.
Live log updates as each email is processed.
""")
            with gr.Row():
                hours_slider = gr.Slider(
                    minimum=1, maximum=168, value=24, step=1,
                    label="Look-back window (hours)", scale=3,
                    info="Emails from the last N hours will be scanned"
                )
                run_btn = gr.Button("Run Now", variant="primary", elem_id="run-btn", scale=1)

            watch_status = gr.Textbox(label="Status", value="Idle", interactive=False)

            workflow_log = gr.Textbox(
                label="Live Log",
                lines=28,
                max_lines=60,
                interactive=False,
                placeholder="Click 'Run Now' to start — logs will stream here in real time...",
            )

            run_btn.click(do_run, inputs=[hours_slider], outputs=[watch_status, workflow_log])




        # ── APPROVALS ────────────────────────────────────────────────────
        with gr.Tab("Approvals"):
            gr.Markdown("### Review AI-Generated Drafts\nSelect a row to preview the full draft. No email is sent until you approve it.")

            approvals_status = gr.Markdown("Loading...")
            approvals_table  = gr.Dataframe(
                headers=["ID", "Type", "To", "Subject", "Preview", "Created", "Full ID"],
                datatype=["str","str","str","str","str","str","str"],
                interactive=False,
                wrap=True,
                column_widths=["10%","12%","18%","20%","25%","10%","0%"],
            )
            approval_detail = gr.Markdown("*Click a row to see the full draft.*")

            with gr.Row():
                approval_id_input = gr.Textbox(label="Approval ID (paste from table)", placeholder="e.g. abc12345")
                notes_input       = gr.Textbox(label="Notes (optional)")

            with gr.Row():
                approve_btn = gr.Button("Approve & Queue Send", variant="primary", elem_id="approve-btn")
                reject_btn  = gr.Button("Reject", variant="stop", elem_id="reject-btn")
                refresh_approvals_btn = gr.Button("Refresh", variant="secondary")

            action_status = gr.Textbox(label="Result", interactive=False)

            def refresh_approvals_fn():
                table, msg = load_approvals()
                return table, msg

            refresh_approvals_btn.click(refresh_approvals_fn, outputs=[approvals_table, approvals_status])
            app.load(refresh_approvals_fn, outputs=[approvals_table, approvals_status])

            approvals_table.select(
                load_approval_detail,
                inputs=[approvals_table],
                outputs=[approval_detail]
            )

            approve_btn.click(
                approve_action,
                inputs=[approval_id_input, notes_input, approvals_table],
                outputs=[approvals_table, action_status]
            )
            reject_btn.click(
                reject_action,
                inputs=[approval_id_input, notes_input, approvals_table],
                outputs=[approvals_table, action_status]
            )

        # ── APPLICATIONS ─────────────────────────────────────────────────
        with gr.Tab("Applications"):
            gr.Markdown("### All Tracked Job Applications")

            with gr.Row():
                status_filter = gr.Dropdown(choices=STATUS_CHOICES, value="ALL", label="Filter by Status", scale=1)
                search_box    = gr.Textbox(label="Search company / role", scale=3)
                refresh_apps_btn = gr.Button("Search", scale=1)

            apps_status = gr.Markdown("Loading...")
            apps_table  = gr.Dataframe(
                headers=["Company", "Role", "Status", "Location", "Salary", "Applied", "Updated", "ID"],
                datatype=["str","str","str","str","str","str","str","str"],
                interactive=False,
                wrap=True,
                column_widths=["16%","16%","12%","12%","10%","8%","8%","0%"],
            )
            app_detail = gr.Markdown("*Click a row to see full details.*")

            def refresh_apps(status, search):
                table, msg = load_applications(status, search)
                return table, msg

            refresh_apps_btn.click(refresh_apps, inputs=[status_filter, search_box], outputs=[apps_table, apps_status])
            status_filter.change(refresh_apps, inputs=[status_filter, search_box], outputs=[apps_table, apps_status])
            app.load(lambda: load_applications(), outputs=[apps_table, apps_status])

            apps_table.select(load_app_detail, inputs=[apps_table], outputs=[app_detail])

        # ── EMAILS ───────────────────────────────────────────────────────
        with gr.Tab("Emails"):
            gr.Markdown("### Processed Emails")

            with gr.Row():
                cat_filter  = gr.Dropdown(choices=EMAIL_CATEGORIES, value="ALL", label="Category", scale=1)
                email_limit = gr.Slider(minimum=10, maximum=200, value=50, step=10, label="Max rows", scale=2)
                refresh_email_btn = gr.Button("Refresh", scale=1)

            emails_status = gr.Markdown("Loading...")
            emails_table  = gr.Dataframe(
                headers=["Date", "From", "Subject", "Category", "Confidence"],
                datatype=["str","str","str","str","str"],
                interactive=False,
                wrap=True,
            )

            def refresh_emails(cat, lim):
                table, msg = load_emails(cat, int(lim))
                return table, msg

            refresh_email_btn.click(refresh_emails, inputs=[cat_filter, email_limit], outputs=[emails_table, emails_status])
            cat_filter.change(refresh_emails, inputs=[cat_filter, email_limit], outputs=[emails_table, emails_status])
            app.load(lambda: load_emails(), outputs=[emails_table, emails_status])

        # ── SETTINGS ─────────────────────────────────────────────────────
        with gr.Tab("Settings"):
            gr.Markdown("### Configuration")

            setup_status = gr.Textbox(label="Setup Checklist", lines=7, interactive=False)
            check_btn  = gr.Button("Check Setup Status", variant="secondary")
            init_btn   = gr.Button("Initialize System (first run)", elem_id="init-btn")
            init_status = gr.Textbox(label="Init Result", interactive=False)

            gr.Markdown("---")
            gr.Markdown("### API & Model Settings")

            with gr.Row():
                api_key_field  = gr.Textbox(label="OpenAI API Key", type="password", placeholder="sk-...")
                api_base_field = gr.Textbox(label="API Base URL", placeholder="https://api.openai.com/v1")

            with gr.Row():
                model_field  = gr.Textbox(label="LLM Model", placeholder="gpt-4o-mini")
                poll_field   = gr.Textbox(label="Poll Interval (seconds)", placeholder="300")

            save_btn   = gr.Button("Save Settings", elem_id="save-btn")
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
