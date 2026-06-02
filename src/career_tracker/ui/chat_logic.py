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

from career_tracker.ui.utils import *
from career_tracker.ui.dashboard_logic import *
from career_tracker.ui.approvals_logic import *
from career_tracker.ui.approvals_logic import _active_approval_session, _get_draft_details_for_bot, _generate_draft_on_demand, _send_approval_immediately, _rewrite_draft_with_feedback

CHAT_MEMORY_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "chat_memory.json"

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

