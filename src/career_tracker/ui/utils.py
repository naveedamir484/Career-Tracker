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
from typing import Any
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo
from pathlib import Path
import html as _html

__all__ = [
    '_format_ist', '_get_db', '_get_app_repo', '_get_email_repo',
    '_get_event_repo', '_get_settings', '_days_old', '_build_html_table',
    '_html', '_wrap_modal', 'build_progress_html'
]

def build_progress_html(pct: float, msg: str) -> str:
    if pct <= 0 and not msg:
        return """
        <div id="global-progress-bar-container" style="position: fixed; top: 0; left: 0; width: 100%; height: 8px; background: rgba(30, 41, 59, 0.5); z-index: 100000; overflow: hidden; border-radius: 0; pointer-events: none;">
            <div style="width: 0%; height: 100%; background: linear-gradient(90deg, #ef4444, #fca5a5, #ef4444); transition: width 0.3s ease;"></div>
        </div>
        """
    return f"""
    <div id="global-progress-bar-container" style="position: fixed; top: 0; left: 0; width: 100%; height: 8px; background: rgba(30, 41, 59, 0.8); z-index: 100000; overflow: hidden; border-radius: 0; pointer-events: none;">
        <div style="width: {pct*100}%; height: 100%; background: linear-gradient(90deg, #ef4444, #fca5a5, #ef4444); background-size: 200% 100%; animation: rgb-shift 2s linear infinite; transition: width 0.3s ease;"></div>
    </div>
    <div style="position: fixed; top: 14px; left: 50%; transform: translateX(-50%); font-size: 13px; color: #fca5a5; font-weight: 600; background: rgba(15, 23, 42, 0.95); padding: 6px 16px; border-radius: 12px; backdrop-filter: blur(8px); border: 1px solid rgba(239, 68, 68, 0.4); box-shadow: 0 4px 12px rgba(0,0,0,0.5); z-index: 100001; text-align: center; max-width: 80%; pointer-events: none;">
        {msg}
    </div>
    """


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


def _wrap_modal(title: str, content: str) -> str:
    """Wrap HTML content in a standard modal popup overlay."""
    return f"""
    <div id="global-modal-overlay" style="display:flex;" onclick="if(event.target.id === 'global-modal-overlay') this.style.display='none';">
        <div class="global-modal-content">
            <div class="modal-header">
                <span class="modal-title">{_html.escape(title)}</span>
                <button class="modal-close-btn" onclick="document.getElementById('global-modal-overlay').style.display='none'">✖</button>
            </div>
            <div class="modal-body">
                {content}
            </div>
        </div>
    </div>
    """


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


def _days_old(date_str) -> float:
    """Return how many days ago a date string was."""
    if not date_str:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(date_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 86400
    except Exception:
        return 0.0


def _build_html_table(headers: list[str], rows: list[list[Any]], row_ids: list[Any] = None, target_elem_id: str = None, checkboxes: bool = False, raw_html_cols: list[int] = None) -> str:
    """Build a styled HTML table string from headers and rows.
    
    If row_ids and target_elem_id are provided, rows become clickable.
    Clicking a row sets the value of the hidden Gradio Textbox (identified
    by target_elem_id) and dispatches an 'input' event so Gradio picks it up.
    """
    if not rows or (len(rows) == 1 and all(c == "" for c in rows[0])):
        return "<p style='color:#94a3b8; padding:12px;'>No data to display.</p>"

    clickable = row_ids is not None and target_elem_id is not None
    if raw_html_cols is None:
        raw_html_cols = []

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
            
        for j, cell in enumerate(row):
            cell_content = str(cell) if raw_html_cols and j in raw_html_cols else _html.escape(str(cell))
            lines.append(f'<td style="padding:6px 10px;color:#cbd5e1;border-bottom:1px solid #334155;max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{cell_content}</td>')
        lines.append('</tr>')

    lines.append('</tbody></table></div>')
    
    # Add CSS for selected row highlight
    if clickable:
        lines.append(f"""<style>
        tr.row-selected {{ background: #1d4ed8 !important; }}
        tr.row-selected td {{ color: #ffffff !important; }}
        </style>""")
    
    return "\n".join(lines)

