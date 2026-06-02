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

from career_tracker.ui.utils import *

def fix_old_emails_status() -> str:
    """One-time migration: fix the status of old emails in the emails table
    that were stuck in 'PRE-PROCESSED' but have actually been processed.
    """
    try:
        db = _get_db()
        
        # 1. Update emails that have an approval queue entry to APPROVED
        approved_count = db.execute_write(
            "UPDATE emails SET status = 'APPROVED' WHERE id IN "
            "(SELECT related_email_id FROM approval_queue WHERE related_email_id IS NOT NULL) "
            "AND (status IS NULL OR status = 'PRE-PROCESSED')"
        )
        
        # 2. Update emails that were ignored or rejected
        rejected_count = db.execute_write(
            "UPDATE emails SET status = 'REJECTED' WHERE id IN "
            "(SELECT entity_id FROM events WHERE event_type IN ('email_ignored', 'rejection_received')) "
            "AND (status IS NULL OR status = 'PRE-PROCESSED')"
        )
        
        return f"✅ Fixed {approved_count} emails to APPROVED and {rejected_count} to REJECTED."
    except Exception as e:
        return f"❌ Migration failed: {e}"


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
            category = r.get("category") or "—"

            status_opts = ["PRE-PROCESSED", "APPROVED", "REJECTED"]
            options_html = "".join([f'<option value="{opt}" {"selected" if status == opt else ""}>{opt}</option>' for opt in status_opts])
            
            # The JS uses standard hidden Gradio textbox interaction trick to trigger Python
            select_html = f"""<select onclick="event.stopPropagation()" onchange="
                var hid = document.querySelector('#email-hidden-id input, #email-hidden-id textarea');
                var stat = document.querySelector('#manual-status-hidden-dropdown input, #manual-status-hidden-dropdown textarea');
                if(hid && stat) {{
                    hid.value = '{full_id}'; hid.dispatchEvent(new Event('input', {{bubbles:true}}));
                    stat.value = this.value; stat.dispatchEvent(new Event('input', {{bubbles:true}}));
                    var btn = document.getElementById('email-inline-update-btn');
                    if(btn) btn.click();
                }}
            " style="background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:4px; padding:2px 4px; font-size:11px; cursor:pointer; font-weight:600;">
                {options_html}
            </select>"""

            table_rows.append([
                _format_ist(r.get("date") or ""),
                r.get("sender", "—")[:40],
                r.get("subject", "—")[:60],
                category,
                f"{(r.get('classification_confidence') or 0):.0%}",
                select_html,
            ])
            row_ids.append(full_id)

        html = _build_html_table(["Date", "From", "Subject", "Classification", "Confidence", "Status"], table_rows, row_ids=row_ids, target_elem_id="email-hidden-id", raw_html_cols=[5])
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
        
        remark = r.get("classification_reasoning") or ""
        category = r.get("category") or "UNPROCESSED"
        confidence = r.get("classification_confidence")
        confidence_str = f"{confidence:.0%}" if confidence else "—"

        html_str = f"""
        <!-- ts={unique_ts} -->
        <div style="padding: 16px; border: 1px solid var(--border-color-primary, #e2e8f0); border-radius: 8px; background: var(--background-fill-primary, transparent);">
            <div style="margin-bottom: 16px; color: var(--body-text-color-subdued, #64748b); font-size: 0.9em; line-height: 1.5;">
                <div><strong style="color: var(--body-text-color, inherit);">From:</strong> {_html_lib.escape(r.get('sender', '—'))}</div>
                <div><strong style="color: var(--body-text-color, inherit);">To:</strong> {_html_lib.escape(r.get('recipient', '—'))}</div>
                <div><strong style="color: var(--body-text-color, inherit);">Date:</strong> {_format_ist(r.get('date') or '')}</div>
                <div><strong style="color: var(--body-text-color, inherit);">Category:</strong> {_html_lib.escape(category)}&nbsp;&nbsp;<span style="color:#94a3b8;font-size:0.85em;">({confidence_str} confidence)</span></div>
            </div>
            {f'''<div style="background:#1e293b;border:1px solid #334155;border-radius:6px;padding:12px 16px;margin-bottom:16px;">
                <div style="color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px;">LLM Reasoning</div>
                <div style="color:#e2e8f0;font-size:13px;line-height:1.6;">{_html_lib.escape(remark)}</div>
            </div>''' if remark else ''}
            <hr style="border: 0; border-top: 1px solid var(--border-color-primary, #e2e8f0); margin: 16px 0;" />
            <iframe srcdoc="{iframe_src}" style="width: 100%; height: 600px; border: none; background: #ffffff; border-radius: 4px;"></iframe>
        </div>
        """
        
        from career_tracker.ui.utils import _wrap_modal
        modal_title = r.get('subject') or '(No Subject)'
        final_html = _wrap_modal(modal_title, html_str)
        
        return final_html, r.get("status") or "PRE-PROCESSED"
    except Exception as e:
        return f"<p style='color:red;'>Error loading email: {e}</p>", gr.skip()


def sync_and_load_emails(status_filter: str = "ALL", limit: int = 50, lookback_hours: int = None):
    """Sync emails from Gmail to local DB, then load them. Yields progress updates then returns final HTML."""
    try:
        from career_tracker.mcp_servers.gmail_server import fetch_recent_emails
        from career_tracker.models.email import EmailMessage
        from email.utils import parsedate_to_datetime
        
        settings = _get_settings()
        hours = lookback_hours if lookback_hours is not None else getattr(settings, "email_lookback_hours", 24)
        
        yield (0.2, f"Connecting to Gmail (fetching last {hours} hours)...")
        # Fetch from Gmail (increased max_results to ensure we don't truncate the time window)
        result = fetch_recent_emails(hours=hours, max_results=1000)
        emails = result.get("emails", [])
        
        yield (0.5, f"Found {len(emails)} emails. Syncing to local database...")
        # Save to DB
        repo = _get_email_repo()
        new_count = 0
        total = len(emails)
        for i, email_data in enumerate(emails):
            if i % max(1, total // 10) == 0:
                yield (0.5 + (0.3 * (i / total)), f"Processing email {i+1} of {total}...")
                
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
                
        yield (0.9, "Reloading inbox view...")
        # Load table
        html, msg = load_emails(status_filter, limit)
        yield (html, f"Synced {new_count} new emails. " + msg)
        
    except Exception as e:
        html, msg = load_emails(status_filter, limit)
        yield (html, f"Sync Error: {e}. " + msg)

