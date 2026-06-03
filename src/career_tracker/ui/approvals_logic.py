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
import html as _html
import gradio as gr
import traceback

from career_tracker.ui.utils import *

_active_approval_session = {}

def _get_draft_details_for_bot(approval_id: str) -> str:
    """Load draft payload from database and format as a clean markdown card for the bot."""
    try:
        db = _get_db()
        rows = db.execute("SELECT id, payload FROM approval_queue WHERE id = ?", (approval_id,))
        if not rows:
            return "*(Draft not found in database)*"
        
        p = json.loads(rows[0]["payload"] or "{}") if isinstance(rows[0]["payload"], str) else rows[0]["payload"]
        draft = p.get("draft", {}) if isinstance(p, dict) else {}
        to = draft.get("to") or "—"
        subject = draft.get("subject") or "—"
        body = draft.get("body") or ""
        
        reasoning = draft.get("generation_reasoning") or p.get("generation_reasoning")
        if not reasoning or not str(reasoning).strip():
            if "noreply" in str(to).lower() or "donotreply" in str(to).lower():
                reasoning = "The recipient is an automated no-reply address."
            else:
                reasoning = "The AI determined that a response is not necessary or appropriate for this specific email."
                
        display_body = body.strip() if body.strip() else f"*(No email body generated. Reason: {reasoning})*"
        
        # Check if AI suggested a resume
        suggested_resume = draft.get("suggested_resume") or p.get("suggested_resume")
        if suggested_resume:
            prompt_footer = "*Would you like to **approve** this (type 'yes' - 📎 CV will be attached automatically), **edit** it (type feedback), or **skip** (type 'skip')?*"
        else:
            prompt_footer = "*Would you like to **approve** this (type 'yes' or 'yes with cv' to attach CV), **edit** it (type feedback), or **skip** (type 'skip')?*"
            
        return f"**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{display_body}\n```\n\n{prompt_footer}"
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
        
        # Check if AI suggested a resume
        suggested_resume = draft.get("suggested_resume") or payload.get("suggested_resume")
        if suggested_resume:
            prompt_footer = "*Would you like to **approve** this (type 'yes' - 📎 CV will be attached automatically), **edit** it (type feedback), or **skip** (type 'skip')?*"
        else:
            prompt_footer = "*Would you like to **approve** this (type 'yes' or 'yes with cv' to attach CV), **edit** it (type feedback), or **skip** (type 'skip')?*"
            
        return f"**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{body}\n```\n\n{prompt_footer}"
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

        # Determine sender_email
        sender_email = p.get("receiver_email")
        if not sender_email:
            sender_email = p.get("email_recipient")

        # Send immediately via Gmail
        from career_tracker.mcp_servers.gmail_server import send_email
        send_result = send_email(
            to=to,
            subject=subject,
            body=body,
            reply_to_message_id=reply_to,
            attachment_path=attachment_path,
            sender_email=sender_email,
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
        
        original_email_body = p.get("email_body", "")
        
        # Fetch user profile to populate details instead of placeholders
        user_profile_str = ""
        try:
            from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
            profile = UserProfileRepository().get_default()
            if profile:
                user_profile_str = json.dumps(profile, indent=2, default=str)
        except Exception:
            pass
            
        settings = _get_settings()
        system_prompt = f"""\
You are an expert career assistant. The user wants to edit an email drafted to a recruiter/employer, or generate one from scratch if the current draft is empty.
Rewrite or generate the email body based strictly on their feedback. Maintain a highly professional, polite, and engaging tone.
If you need to sign off the email, USE the user's actual name and contact details from the user profile. Do NOT use placeholders like [Your Name] or [Your Phone Number].

USER PROFILE (Use this for your signature/contact details):
{user_profile_str or "No profile available. Try to infer name from context or leave minimal."}

ORIGINAL RECEIVED EMAIL:
{original_email_body}

CURRENT DRAFT DETAILS:
To: {to}
Subject: {subject}

CURRENT DRAFT BODY:
{body}

USER FEEDBACK:
{feedback}

Output ONLY the final email body. Do not include any introductory or concluding text, no subject line, no markdown backticks around the text unless it is part of the email body itself.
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
        
        # Check if AI suggested a resume
        suggested_resume = draft.get("suggested_resume") or p.get("suggested_resume")
        if suggested_resume:
            prompt_footer = "*Type 'yes' to approve (📎 CV will be attached automatically).*"
        else:
            prompt_footer = "*Type 'yes' to approve (or 'yes with cv' to attach CV).*"
            
        return f"**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{new_body}\n```\n\n{prompt_footer}"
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


def reclassify_existing_approvals() -> str:
    """One-time migration: re-classify old 'send_email' entries into
    'sent_mail' or 'agent_apply' based on their stored payload.

    Rules:
    - Has a draft with body content            → sent_mail
    - classification.category == APPLY_JOB
      AND no draft body                         → agent_apply (extract URL)
    - Everything else                           → sent_mail

    Returns a human-readable summary string.
    """
    import re as _re_local

    _URL_RE = _re_local.compile(r"https?://[^\s<>\"'\]\)]+", _re_local.IGNORECASE)
    _PORTAL_RE = _re_local.compile(
        r"(apply|application|naukri|linkedin|indeed|glassdoor|unstop"
        r"|internshala|hirist|iimjobs|monster|shine|portal|careers|job)",
        _re_local.IGNORECASE,
    )

    def _pick_url(text: str) -> str:
        urls = _URL_RE.findall(text or "")
        if not urls:
            return ""
        for u in urls:
            if _PORTAL_RE.search(u):
                return u.rstrip(".,;)")
        return urls[0].rstrip(".,;)")

    try:
        db = _get_db()
        rows = db.execute(
            "SELECT id, action_type, payload FROM approval_queue "
            "WHERE action_type = 'send_email' ORDER BY created_at DESC"
        )
        if not rows:
            return "✅ Nothing to reclassify — no legacy `send_email` entries found."

        sent_mail_count = 0
        agent_apply_count = 0
        errors = []

        for r in rows:
            rid = r["id"]
            try:
                p = json.loads(r.get("payload", "{}"))
            except Exception:
                p = {}

            draft = p.get("draft") or {}
            if not isinstance(draft, dict):
                draft = {}

            body_val = draft.get("body", "")
            classification = p.get("classification") or {}
            category = classification.get("category", "") if isinstance(classification, dict) else ""
            email_body = p.get("email_body") or p.get("email_sender") or ""

            if category == "APPLY_JOB" and not body_val:
                # → agent_apply
                apply_url = _pick_url(email_body)
                new_payload = dict(p)
                new_payload["apply_url"] = apply_url
                try:
                    db.execute_write(
                        "UPDATE approval_queue SET action_type='agent_apply', payload=? WHERE id=?",
                        (json.dumps(new_payload, default=str), rid)
                    )
                    agent_apply_count += 1
                except Exception as e:
                    errors.append(f"{rid[:8]}: {e}")
            else:
                # → sent_mail
                try:
                    db.execute_write(
                        "UPDATE approval_queue SET action_type='sent_mail' WHERE id=?",
                        (rid,)
                    )
                    sent_mail_count += 1
                except Exception as e:
                    errors.append(f"{rid[:8]}: {e}")

        summary = (
            f"✅ Reclassified {len(rows)} entries:\n"
            f"  • ✉️  sent_mail   → {sent_mail_count}\n"
            f"  • 🌐  agent_apply → {agent_apply_count}"
        )
        if errors:
            summary += f"\n⚠️ Errors on {len(errors)} rows: {'; '.join(errors[:3])}"
        return summary

    except Exception as e:
        return f"❌ Migration failed: {e}"


def load_sent_mail_approvals(draft_filter: str = "ALL", sent_filter: str = "NOT SENT"):
    """Load sent_mail (and legacy send_email) approval entries.

    These are emails that were AI-drafted and need to be sent (or have been sent).
    Returns (html_str, status_msg).
    """
    try:
        db = _get_db()
        # sent_mail = new type; send_email = legacy type (backward compat)
        base_where = "action_type IN ('sent_mail', 'send_email')"

        if sent_filter == "SENT":
            where = f"{base_where} AND status = 'APPROVED'"
        elif sent_filter == "NOT SENT":
            where = f"{base_where} AND status != 'APPROVED'"
        else:
            where = base_where

        rows = db.execute(
            f"SELECT id, action_type, status, related_email_id, created_at, payload FROM approval_queue "
            f"WHERE {where} ORDER BY created_at DESC"
        )

        if not rows:
            return (
                "<p style='color:#94a3b8;padding:12px;'>No send-mail drafts found.</p>",
                "No send-mail drafts found.",
            )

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
            subject = (
                draft.get("subject")
                or p.get("email_subject")
                or p.get("classification", {}).get("category", "—")
            )

            if body_val:
                body_preview = body_val[:80] + "..."
            else:
                body_preview = "*(Awaiting AI draft)*"

            short_id = r["id"][:8]
            sent_str = "✅ Sent" if r["status"] == "APPROVED" else "⏳ Pending"
            table_rows.append([
                short_id + "...",
                sent_str,
                to,
                subject,
                body_preview,
                _format_ist(r["created_at"]),
            ])
            row_ids.append(r["id"][:8])

        if not table_rows:
            return (
                "<p style='color:#94a3b8;padding:12px;'>No send-mail drafts matching current filters.</p>",
                "No send-mail drafts matching current filters.",
            )

        html = _build_html_table(
            ["ID", "Status", "To", "Subject", "Preview", "Created"],
            table_rows,
            row_ids=row_ids,
            target_elem_id="approval-hidden-id",
            checkboxes=True,
        )
        return html, f"{len(table_rows)} send-mail draft(s) found"
    except Exception as e:
        import html as _h
        return f"<p style='color:#ef4444;'>Error: {_h.escape(str(e))}</p>", f"Error: {e}"


def load_agent_apply_approvals(sent_filter: str = "NOT SENT"):
    """Load agent_apply approval entries — portal / manual-link job applications.

    These require the user to click a link and apply on the job portal.
    The apply_url is rendered as a clickable anchor in the table.
    Returns (html_str, status_msg).
    """
    import os
    try:
        db = _get_db()
        base_where = "action_type = 'agent_apply'"

        if sent_filter == "APPLIED":
            where = f"{base_where} AND status = 'APPROVED'"
        elif sent_filter == "NOT APPLIED":
            where = f"{base_where} AND status != 'APPROVED'"
        else:
            where = base_where

        rows = db.execute(
            f"SELECT * FROM approval_queue "
            f"WHERE {where} ORDER BY created_at DESC"
        )
        
        table_rows = []
        row_ids = []
        apply_urls = []
        screenshots = []

        for r in rows:
            full_id = r["id"]
            payload = r.get("payload", "{}")
            try:
                p = json.loads(payload) if isinstance(payload, str) else payload
            except Exception:
                p = {}

            short_id = full_id[:8]
            status_str = "✅ Applied" if r["status"] == "APPROVED" else "⏳ Pending"
            sender = p.get("email_sender") or "—"
            subject = p.get("email_subject") or p.get("classification", {}).get("category", "—")
            apply_url = p.get("apply_url") or ""
            raw_body = p.get("email_body") or ""
            
            # Strip HTML tags for a clean text preview
            import re
            clean_body = re.sub(r'<[^>]+>', ' ', raw_body).strip()
            # Collapse multiple spaces
            clean_body = re.sub(r'\s+', ' ', clean_body)
            
            body_preview = clean_body[:80] + ("..." if len(clean_body) > 80 else "")

            table_rows.append([
                short_id + "...",
                status_str,
                sender,
                subject,
                apply_url,        # will be rendered as link below
                body_preview,
                _format_ist(r["created_at"]),
            ])
            row_ids.append(full_id)
            apply_urls.append(apply_url)
            
            # Check for screenshot
            screenshot_path = os.path.abspath(os.path.join(os.getcwd(), "data", "screenshots", f"{full_id}.png"))
            if os.path.exists(screenshot_path):
                try:
                    import base64
                    with open(screenshot_path, "rb") as f:
                        b64_data = base64.b64encode(f.read()).decode("utf-8")
                    screenshots.append(f"data:image/png;base64,{b64_data}")
                except Exception:
                    screenshots.append(None)
            else:
                screenshots.append(None)

        if not table_rows:
            return (
                "<p style='color:#94a3b8;padding:12px;'>No portal applications matching current filters.</p>",
                "No portal applications matching current filters.",
            )

        # Build custom table with clickable Apply URL column (column index 4)
        html_str = _build_agent_apply_table(
            ["ID", "Status", "From", "Subject", "Apply Link", "Preview", "Body Preview", "Created"],
            table_rows,
            row_ids=row_ids,
            apply_urls=apply_urls,
            screenshots=screenshots,
        )
        return html_str, f"{len(table_rows)} portal application(s) found"
    except Exception as e:
        import html as _h
        return f"<p style='color:#ef4444;'>Error: {_h.escape(str(e))}</p>", f"Error: {e}"


def _build_agent_apply_table(
    headers: list,
    rows: list,
    row_ids: list,
    apply_urls: list,
    screenshots: list,
) -> str:
    """Like _build_html_table but renders the Apply Link column as a real <a href>."""
    if not rows:
        return "<p style='color:#94a3b8; padding:12px;'>No data to display.</p>"

    APPLY_COL = 4  # zero-indexed column that holds the URL

    lines = [
        '<div style="max-height:420px; overflow:auto; border:1px solid #334155; border-radius:8px;">',
        '<table style="width:100%; border-collapse:collapse; font-size:13px;">',
        '<thead><tr>',
        '<th style="position:sticky;top:0;background:#1e293b;color:#e2e8f0;padding:8px 10px;text-align:center;border-bottom:2px solid #475569;width:30px;">'
        '<input type="checkbox" onclick="event.stopPropagation();'
        '(function(m){var cbs=document.querySelectorAll(\'.agent-apply-row-checkbox\');'
        'cbs.forEach(function(cb){cb.checked=m.checked;});'
        '(function(){var checked=Array.from(document.querySelectorAll(\'.agent-apply-row-checkbox:checked\')).map(cb=>cb.value);'
        'var el=document.querySelector(\'#agent-apply-hidden-id textarea,#agent-apply-hidden-id input\');'
        'if(el){el.value=checked.join(\',\');el.dispatchEvent(new Event(\'input\',{bubbles:true}));}})();'
        '})(this)" style="cursor:pointer;"/></th>',
    ]

    for h in headers:
        lines.append(
            f'<th style="position:sticky;top:0;background:#1e293b;color:#e2e8f0;'
            f'padding:8px 10px;text-align:left;border-bottom:2px solid #475569;white-space:nowrap;">'
            f'{_html.escape(str(h))}</th>'
        )
    lines.append('</tr></thead><tbody>')

    for i, row in enumerate(rows):
        bg = "#0f172a" if i % 2 == 0 else "#1e293b"
        rid = _html.escape(str(row_ids[i])) if i < len(row_ids) else ""
        onclick = (
            f'onclick="(function(row){{'
            f'try{{'
            f'var el=document.querySelector(\'#agent-apply-hidden-id textarea,#agent-apply-hidden-id input\');'
            f'if(el){{el.value=\'{rid}\';el.dispatchEvent(new Event(\'input\',{{bubbles:true}}));'
            f'el.dispatchEvent(new Event(\'change\',{{bubbles:true}}))}}'
            f'var btn=document.querySelector(\'#agent-apply-hidden-btn\');'
            f'if(btn)btn.click();'
            f'document.querySelectorAll(\'[data-aatable]\').forEach(function(r){{r.classList.remove(\'row-selected\');}});'
            f'row.classList.add(\'row-selected\');'
            f'}}catch(e){{console.error(e);}}'
            f'}})(this)"'
        )
        lines.append(f'<tr data-aatable style="background:{bg};cursor:pointer;" '
                     f'onmouseover="this.style.background=\'#334155\'" '
                     f'onmouseout="this.style.background=\'{bg}\'" {onclick}>')

        # Checkbox cell
        lines.append(
            f'<td style="padding:6px 10px;color:#cbd5e1;border-bottom:1px solid #334155;width:30px;text-align:center;">'
            f'<input type="checkbox" class="agent-apply-row-checkbox" value="{rid}" '
            f'onclick="event.stopPropagation();'
            f'(function(){{var checked=Array.from(document.querySelectorAll(\'.agent-apply-row-checkbox:checked\')).map(cb=>cb.value);'
            f'var el=document.querySelector(\'#agent-apply-hidden-id textarea,#agent-apply-hidden-id input\');'
            f'if(el){{el.value=checked.join(\',\');el.dispatchEvent(new Event(\'input\',{{bubbles:true}}))}}}})();" '
            f'style="cursor:pointer;"/></td>'
        )

        for col_idx, cell in enumerate(row):
            if col_idx == APPLY_COL:
                # Render Apply Link column as a clickable button-link
                url = apply_urls[i] if i < len(apply_urls) else ""
                if url:
                    cell_html = (
                        f'<a href="{_html.escape(url)}" target="_blank" '
                        f'onclick="event.stopPropagation();" '
                        f'style="color:#38bdf8;text-decoration:underline;font-size:12px;white-space:nowrap;" '
                        f'title="{_html.escape(url)}">🔗 Open Apply Link</a>'
                    )
                else:
                    cell_html = '<span style="color:#64748b;font-size:12px;">No URL found</span>'
                lines.append(
                    f'<td style="padding:6px 10px;border-bottom:1px solid #334155;">{cell_html}</td>'
                )
                
                # Add the Preview column right after Apply Link
                screenshot_url = screenshots[i] if i < len(screenshots) else None
                if screenshot_url:
                    # Using raw JS to update the global modal wrapper's inner HTML and show it.
                    # We inject the base64 image tag directly.
                    modal_title = "Screenshot Preview"
                    inner_img = f"<img src='{screenshot_url}' style='max-width:100%;max-height:80vh;object-fit:contain;border-radius:4px;'/>"
                    
                    # We can use the existing global-modal-overlay
                    # Use backticks for the innerHTML to avoid breaking the onclick double-quotes
                    js_onclick = (
                        "event.stopPropagation();"
                        "const overlay = document.getElementById('global-modal-overlay');"
                        "if(overlay) {"
                        "   const titleEl = overlay.querySelector('.modal-title');"
                        "   const bodyEl = overlay.querySelector('.modal-body');"
                        "   if(titleEl) titleEl.innerHTML = 'Screenshot Preview';"
                        f"  if(bodyEl) bodyEl.innerHTML = `{inner_img}`;"
                        "   overlay.style.display = 'flex';"
                        "}"
                    )
                    # Convert any accidental double quotes inside js_onclick to single quotes just to be completely safe
                    js_onclick = js_onclick.replace('"', "'")
                    
                    preview_html = (
                        f'<button onclick="{js_onclick}" '
                        f'style="background:#38bdf8;color:#0f172a;border:none;padding:2px 8px;border-radius:4px;font-size:12px;cursor:pointer;">'
                        f'🖼️ View</button>'
                    )
                else:
                    preview_html = '<span style="color:#64748b;font-size:12px;">None</span>'
                    
                lines.append(
                    f'<td style="padding:6px 10px;border-bottom:1px solid #334155;text-align:center;">{preview_html}</td>'
                )
            else:
                lines.append(
                    f'<td style="padding:6px 10px;color:#cbd5e1;border-bottom:1px solid #334155;'
                    f'max-width:250px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                    f'{_html.escape(str(cell))}</td>'
                )

        lines.append('</tr>')

    lines.append('</tbody></table></div>')
    lines.append("""<style>
    tr.row-selected { background: #1d4ed8 !important; }
    tr.row-selected td { color: #ffffff !important; }
    </style>""")

    return "\n".join(lines)


def load_approvals(draft_filter: str = "ALL", sent_filter: str = "NOT SENT"):
    """Generic fallback: load ALL approval types combined. Used by the chat bot summary."""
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

            if draft_filter == "DRAFTED" and not body_val:
                continue
            if draft_filter == "AWAITING_DRAFTING" and body_val:
                continue

            to = draft.get("to") or p.get("email_sender") or "—"
            subject = (
                draft.get("subject")
                or p.get("email_subject")
                or p.get("classification", {}).get("category", "—")
            )

            if body_val:
                body_preview = body_val[:80] + "..."
            else:
                body_preview = "*(Awaiting draft)*"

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
            return (
                "<p style='color:#94a3b8;padding:12px;'>No approvals found matching the active filters.</p>",
                "No approvals found matching the active filters.",
            )

        html = _build_html_table(
            ["ID", "Email Sent", "Type", "To", "Subject", "Preview", "Created"],
            table_rows,
            row_ids=row_ids,
            target_elem_id="approval-hidden-id",
            checkboxes=True,
        )
        return html, f"{len(table_rows)} approval(s) found"
    except Exception as e:
        import html as _h
        return f"<p style='color:#ef4444;'>Error: {_h.escape(str(e))}</p>", f"Error: {e}"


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
            
            # Show email body if it exists (for agent_apply and others without draft body)
            # Try to fetch the rich HTML directly from the emails table if we have the ID
            email_body_rich = None
            related_email_id = email_id
            if related_email_id:
                try:
                    email_row = db.execute_read("SELECT body_html, body_text FROM emails WHERE id=?", (related_email_id,))
                    if email_row:
                        row_dict = dict(email_row[0])
                        email_body_rich = row_dict.get("body_html") or row_dict.get("body_text")
                except Exception as e:
                    pass
                    
            # Fallback to payload if DB fetch fails
            if not email_body_rich:
                email_body_rich = p.get("email_body")
                
            if email_body_rich:
                # Escape quotes so it doesn't break the srcdoc attribute
                safe_body = _html.escape(email_body_rich).replace('"', '&quot;').replace("'", "&#39;")
                html_out.append(f"""
                <div class='preview-card'>
                    <div class='preview-card-title'>Email Content</div>
                    <div style="background:#fff; padding:8px; border-radius:4px; margin-top:8px;">
                        <iframe srcdoc="{safe_body}" style="width:100%; height:400px; border:none; border-radius:4px;"></iframe>
                    </div>
                </div>
                """)

        html_out.append("</div>")
        
        final_inner_html = "".join(html_out)
        from career_tracker.ui.utils import _wrap_modal
        modal_title = f"Approval Detail (ID: {short_id})"
        return _wrap_modal(modal_title, final_inner_html)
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

