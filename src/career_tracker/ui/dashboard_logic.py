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
from career_tracker.ui.approvals_logic import load_approvals

def load_action_items():
    """Build priority action queue HTML and count."""
    import html as _h
    try:
        db = _get_db()
        items = []

        # Rule 1+2: Recruiter / job emails awaiting reply
        # Broad category match — covers all actionable inbound email types
        RECRUITER_CATS = (
            "JOB_OPPORTUNITY", "RECRUITER_OUTREACH", "INTERVIEW_REQUEST",
            "APPLY_JOB", "INTERVIEW_INVITATION", "OFFER",
        )
        cats_sql = ",".join("'" + c + "'" for c in RECRUITER_CATS)
        unanswered = db.execute(
            "SELECT e.id, e.sender, e.subject, e.date, e.category, e.status, "
            "r.name as recruiter_name, r.company "
            "FROM emails e "
            "LEFT JOIN recruiters r ON e.recruiter_id = r.id "
            "WHERE e.category IN (" + cats_sql + ") "
            "  AND (e.status IS NULL OR e.status NOT IN ('APPROVED','REJECTED')) "
            "ORDER BY e.date ASC"
        )
        for row in unanswered:
            age = _days_old(row.get("date"))
            if age >= 1:
                rule = next(r for r in _URGENCY_RULES if r["id"] == "no_reply_critical")
            elif age >= 0.25:   # 6 hours
                rule = next(r for r in _URGENCY_RULES if r["id"] == "no_reply_high")
            else:
                continue
            items.append({
                "priority": rule["label"], "color": rule["badge_color"],
                "title": "Awaiting reply: " + (row.get("subject") or "(no subject)"),
                "detail": "From " + (row.get("recruiter_name") or row.get("sender","?")) + (" at " + row.get("company") if row.get("company") else "") + " — " + f"{age*24:.0f}h ago" if age < 1 else f"{age:.1f}d ago",
                "action": "Draft a reply via the Approvals tab",
                "age_days": age,
            })

        # Rule 3: Drafts stuck pending > 1 day
        pending_drafts = db.execute(
            "SELECT aq.id, aq.created_at, e.subject "
            "FROM approval_queue aq "
            "LEFT JOIN emails e ON aq.related_email_id = e.id "
            "WHERE aq.status = 'PENDING_APPROVAL' ORDER BY aq.created_at ASC"
        )
        for row in pending_drafts:
            age = _days_old(row.get("created_at"))
            if age >= 0.25:   # trigger after 6 hours
                rule = next(r for r in _URGENCY_RULES if r["id"] == "draft_pending")
                age_label = f"{age*24:.0f}h" if age < 1 else f"{age:.1f}d"
                items.append({
                    "priority": rule["label"], "color": rule["badge_color"],
                    "title": "Pending approval: " + (row.get("subject") or "?"),
                    "detail": f"Draft created {age_label} ago — not yet sent",
                    "action": "Review and send in Approvals tab",
                    "age_days": age,
                })

        # Rule 4: Stale pre-processed emails > 7 days
        stale_pre = db.execute(
            "SELECT id, sender, subject, date FROM emails "
            "WHERE (status='PRE-PROCESSED' OR status IS NULL) AND date IS NOT NULL "
            "ORDER BY date ASC LIMIT 30"
        )
        for row in stale_pre:
            age = _days_old(row.get("date"))
            if age >= 0.5:   # 12 hours
                rule = next(r for r in _URGENCY_RULES if r["id"] == "stale_preprocessed")
                age_label = f"{age*24:.0f}h" if age < 1 else f"{age:.1f}d"
                items.append({
                    "priority": rule["label"], "color": rule["badge_color"],
                    "title": "Unprocessed: " + (row.get("subject") or "(no subject)"),
                    "detail": "From " + (row.get("sender","?")) + " — sitting for " + age_label,
                    "action": "Run workflow or manually review in Inbox",
                    "age_days": age,
                })

        # Rule 5: Silent applications > 14 days
        silent_apps = db.execute(
            "SELECT id, company, role, status, updated_at, created_at "
            "FROM applications "
            "WHERE status NOT IN ('REJECTED','OFFER','WITHDRAWN','HIRED') "
            "ORDER BY COALESCE(updated_at, created_at) ASC LIMIT 30"
        )
        for row in silent_apps:
            age = _days_old(row.get("updated_at") or row.get("created_at"))
            if age >= 3:   # lowered from 14 to 3 days
                rule = next(r for r in _URGENCY_RULES if r["id"] == "silent_application")
                age_label = f"{age:.1f}d"
                items.append({
                    "priority": rule["label"], "color": rule["badge_color"],
                    "title": (row.get("role","?")) + " at " + (row.get("company","?")),
                    "detail": "Status: " + (row.get("status","?")) + " — no activity for " + age_label,
                    "action": "Follow up or update status in Applications",
                    "age_days": age,
                })

        items.sort(key=lambda x: (_PRIORITY_ORDER.get(x["priority"], 9), -x.get("age_days", 0)))

        if not items:
            return "<div style='padding:28px;text-align:center;color:#64748b;font-size:0.95em;'>No action items — you are all caught up.</div>", 0

        cards = ""
        for item in items:
            col = item["color"]
            cards += (
                "<div style='display:flex;align-items:flex-start;gap:14px;padding:13px 16px;"
                "margin-bottom:9px;background:rgba(255,255,255,0.03);"
                "border:1px solid rgba(255,255,255,0.07);border-left:4px solid " + col + ";border-radius:8px;'>"
                "<div style='min-width:76px;padding-top:2px;text-align:center;'>"
                "<span style='display:inline-block;padding:3px 9px;border-radius:20px;font-size:0.7em;"
                "font-weight:700;letter-spacing:0.05em;text-transform:uppercase;"
                "background:" + col + "22;color:" + col + ";border:1px solid " + col + "55;'>"
                + _h.escape(item["priority"]) + "</span></div>"
                "<div style='flex:1;min-width:0;'>"
                "<div style='font-weight:600;font-size:0.92em;color:var(--body-text-color,#e2e8f0);"
                "margin-bottom:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;'>"
                + _h.escape(item["title"]) + "</div>"
                "<div style='font-size:0.8em;color:#94a3b8;margin-bottom:4px;'>" + _h.escape(item["detail"]) + "</div>"
                "<div style='font-size:0.78em;color:#38bdf8;'>" + _h.escape(item["action"]) + "</div>"
                "</div>"
                "<div style='min-width:48px;text-align:right;font-size:0.76em;color:#64748b;white-space:nowrap;'>"
                + f"{item.get('age_days',0):.0f}d ago" + "</div></div>"
            )
        return cards, len(items)

    except Exception as exc:
        import html as _h2
        return "<p style='color:#ef4444;'>Error: " + _h2.escape(str(exc)) + "</p>", 0


def load_recruiter_threads(company_filter: str = "ALL", search_q: str = ""):
    """Return (sidebar_html, companies_list) for recruiter thread sidebar."""
    import html as _h
    try:
        db = _get_db()

        # Primary: linked recruiter records
        linked = db.execute(
            "SELECT r.id as id, r.name as name, r.email as email, r.company as company, "
            "r.sentiment as sentiment, "
            "COUNT(e.id) as email_count, MAX(e.date) as latest_email, "
            "'recruiter' as source_type "
            "FROM recruiters r LEFT JOIN emails e ON e.recruiter_id = r.id "
            "GROUP BY r.id"
        )

        # Fallback: emails with NULL recruiter_id — group by sender
        unlinked = db.execute(
            "SELECT NULL as id, sender as name, sender as email, NULL as company, "
            "NULL as sentiment, "
            "COUNT(*) as email_count, MAX(date) as latest_email, "
            "'sender' as source_type "
            "FROM emails WHERE recruiter_id IS NULL AND sender IS NOT NULL "
            "GROUP BY sender "
            "ORDER BY MAX(date) DESC LIMIT 50"
        )

        # Merge: prefer linked, add unlinked senders not already covered
        linked_emails = set((r.get("email") or "").lower() for r in linked)
        all_threads = list(linked)
        for u in unlinked:
            sender_lc = (u.get("email") or "").lower()
            if sender_lc not in linked_emails:
                all_threads.append(u)

        # Sort by latest email
        all_threads.sort(key=lambda r: r.get("latest_email") or "", reverse=True)

        companies = sorted(set(r.get("company") or "Unknown" for r in all_threads if r.get("company")))
        companies_all = ["ALL"] + companies

        if company_filter and company_filter != "ALL":
            all_threads = [r for r in all_threads if (r.get("company") or "Unknown") == company_filter]
        if search_q and search_q.strip():
            sq = search_q.strip().lower()
            all_threads = [r for r in all_threads
                           if sq in (r.get("name") or "").lower()
                           or sq in (r.get("email") or "").lower()
                           or sq in (r.get("company") or "").lower()]

        recruiters = all_threads

        if not recruiters:
            return "<p style='color:#94a3b8;padding:16px;'>No recruiter threads found.</p>", companies_all


        parts = []
        for rec in recruiters:
            # For linked recruiters use id; for unlinked senders extract pure email
            raw_id = rec.get("id") or ""
            if not raw_id:
                # Extract email address from "Name <email@domain>" format
                sender_raw = rec.get("email") or rec.get("name") or ""
                import re as _re
                m = _re.search(r'[\w.+-]+@[\w.-]+', sender_raw)
                raw_id = m.group(0) if m else sender_raw
            # Escape for safe use in both HTML attributes and JS
            rec_id = _h.escape(raw_id, quote=True)
            name = _h.escape(rec.get("name") or "Unknown")
            company = _h.escape(rec.get("company") or "")
            cnt = rec.get("email_count", 0)
            sentiment = (rec.get("sentiment") or "neutral").lower()
            sent_col = {"positive": "#22c55e", "negative": "#ef4444"}.get(sentiment, "#64748b")
            age = _days_old(rec.get("latest_email"))
            age_str = f"{age:.0f}d ago" if age > 0 else "today"
            parts.append(
                '<div class="recruiter-thread-card" data-rec-id="' + rec_id + '"'

                " onclick=\"(function(el){"
                "try{"
                "document.querySelectorAll('.recruiter-thread-card').forEach(function(c){c.style.borderColor='rgba(255,255,255,0.07)';});"
                "el.style.borderColor='#38bdf8';"
                "var rid=el.getAttribute('data-rec-id');"
                "var inp=document.querySelector('#action-rec-id textarea,#action-rec-id input');"
                "if(inp){inp.value=rid;"
                "inp.dispatchEvent(new Event('input',{bubbles:true}));"
                "inp.dispatchEvent(new Event('change',{bubbles:true}));}"
                "setTimeout(function(){var btn=document.querySelector('#action-rec-btn button');"
                "if(btn) btn.click();},50);"
                "}catch(e){console.error('Thread click err:',e);}"
                "})(this)\""
                " style='padding:13px 15px;margin-bottom:7px;cursor:pointer;"
                "background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.07);"
                "border-radius:8px;transition:border-color 0.15s;'>"
                "<div style='display:flex;justify-content:space-between;align-items:flex-start;'>"
                "<div style='font-weight:600;font-size:0.9em;color:var(--body-text-color,#e2e8f0);'>" + name + "</div>"
                "<span style='font-size:0.73em;color:#64748b;'>" + age_str + "</span></div>"
                "<div style='font-size:0.78em;color:#94a3b8;margin-top:2px;'>" + company + "</div>"
                "<div style='display:flex;gap:7px;align-items:center;margin-top:6px;'>"
                "<span style='font-size:0.73em;background:rgba(56,189,248,0.1);color:#38bdf8;padding:2px 8px;border-radius:12px;'>" + str(cnt) + " emails</span>"
                "<span style='font-size:0.73em;color:" + sent_col + ";'>&#9679; " + sentiment + "</span>"
                "</div></div>"
            )


        return "".join(parts), companies_all
    except Exception as exc:
        import html as _h2
        return "<p style='color:#ef4444;'>Error: " + _h2.escape(str(exc)) + "</p>", ["ALL"]


def load_thread_detail(recruiter_id: str):
    """Load full conversation thread for a recruiter as HTML.
    recruiter_id can be a UUID (from recruiters table) or a sender email address.
    """
    import html as _h
    if not recruiter_id or not recruiter_id.strip():
        return "<p style='color:#94a3b8;padding:20px;'>Select a recruiter on the left to view their thread.</p>"
    try:
        db = _get_db()
        rid = recruiter_id.strip()

        # Try recruiter record lookup first
        rec_rows = db.execute("SELECT * FROM recruiters WHERE id = ?", (rid,))

        if rec_rows:
            rec = rec_rows[0]
            emails = db.execute(
                "SELECT e.id, e.subject, e.sender, e.recipient, e.date, e.body_text, e.body_html, "
                "e.category, e.status, e.classification_reasoning, "
                "aq.id as draft_id, aq.payload as draft_payload, aq.status as draft_status "
                "FROM emails e "
                "LEFT JOIN approval_queue aq ON aq.related_email_id = e.id "
                "WHERE e.recruiter_id = ? ORDER BY e.date ASC",
                (rid,)
            )
            name = _h.escape(rec.get("name") or "Unknown Recruiter")
            company = _h.escape(rec.get("company") or "Unknown Company")
            email_addr = _h.escape(rec.get("email") or "")
            sentiment = (rec.get("sentiment") or "neutral").lower()
            sent_col = {"positive": "#22c55e", "negative": "#ef4444"}.get(sentiment, "#94a3b8")
        else:
            # Fallback: treat rid as a sender email address (may be just email, DB has "Name <email>")
            emails = db.execute(
                "SELECT e.id, e.subject, e.sender, e.recipient, e.date, e.body_text, e.body_html, "
                "e.category, e.status, e.classification_reasoning, "
                "aq.id as draft_id, aq.payload as draft_payload, aq.status as draft_status "
                "FROM emails e "
                "LEFT JOIN approval_queue aq ON aq.related_email_id = e.id "
                "WHERE e.sender LIKE ? ORDER BY e.date ASC",
                ("%" + rid + "%",)

            )
            name = _h.escape(rid)
            company = ""
            email_addr = _h.escape(rid)
            sentiment = "neutral"
            sent_col = "#94a3b8"



        html_out = (
            "<div style='padding-bottom:8px;'>"
            "<div style='padding:16px 18px;margin-bottom:14px;"
            "background:linear-gradient(135deg,rgba(56,189,248,0.07),rgba(139,92,246,0.07));"
            "border:1px solid rgba(56,189,248,0.18);border-radius:10px;'>"
            "<div style='display:flex;justify-content:space-between;align-items:flex-start;'>"
            "<div>"
            "<div style='font-size:1.05em;font-weight:700;color:var(--body-text-color,#e2e8f0);'>" + name + "</div>"
            "<div style='font-size:0.82em;color:#94a3b8;margin-top:3px;'>" + company + " &middot; " + email_addr + "</div>"
            "</div>"
            "<div style='text-align:right;'>"
            "<div style='font-size:0.8em;color:" + sent_col + ";font-weight:600;'>&#9679; " + sentiment + "</div>"
            "<div style='font-size:0.73em;color:#64748b;margin-top:4px;'>" + str(len(emails)) + " messages</div>"
            "</div></div></div>"
        )

        if not emails:
            html_out += "<p style='color:#94a3b8;padding:12px;'>No emails found for this recruiter.</p>"
        else:
            for em in emails:
                # Heuristic direction: if the sender looks like the recruiter's address it's inbound
                sender_lc = (em.get("sender") or "").lower()
                is_inbound = rid.lower() in sender_lc if rid else True
                dir_col = "#38bdf8" if is_inbound else "#a78bfa"
                dir_label = "Received" if is_inbound else "Sent"
                dir_align = "flex-start" if is_inbound else "flex-end"
                dir_bg = "rgba(56,189,248,0.05)" if is_inbound else "rgba(167,139,250,0.05)"
                dir_border = "rgba(56,189,248,0.18)" if is_inbound else "rgba(167,139,250,0.18)"

                subj = _h.escape(em.get("subject") or "(no subject)")
                date_str = _format_ist(em.get("date") or "")
                category = _h.escape(em.get("category") or "")
                body = em.get("body_text") or ""
                # If body_text is useless, extract readable text from body_html
                if not body.strip() or body.strip().lower() in ("please enable html", ""):
                    html_body = em.get("body_html") or ""
                    if html_body:
                        import re as _re
                        # Strip tags, decode entities, collapse whitespace
                        text = _re.sub(r'<style[^>]*>.*?</style>', '', html_body, flags=_re.DOTALL|_re.IGNORECASE)
                        text = _re.sub(r'<script[^>]*>.*?</script>', '', text, flags=_re.DOTALL|_re.IGNORECASE)
                        text = _re.sub(r'<[^>]+>', ' ', text)
                        text = _h.unescape(text)
                        text = _re.sub(r'[ \t]+', ' ', text)
                        text = _re.sub(r'\n\s*\n', '\n\n', text)
                        body = text.strip()
                if len(body) > 900:
                    body = body[:880] + "\n\n[...truncated — see Inbox for full email]"
                body_esc = _h.escape(body) if body.strip() else "<em style='color:#64748b;'>(no body)</em>"

                draft_badge = ""
                if em.get("draft_id"):
                    ds = em.get("draft_status") or "PENDING"
                    dc = "#22c55e" if ds == "APPROVED" else "#f97316"
                    draft_badge = ("<span style='font-size:0.7em;padding:2px 8px;border-radius:12px;"
                                   "background:" + dc + "22;color:" + dc + ";border:1px solid " + dc + "55;margin-left:6px;'>"
                                   + _h.escape(ds) + "</span>")

                draft_preview = ""
                if em.get("draft_payload"):
                    try:
                        dp = json.loads(em.get("draft_payload") or "{}")
                        draft_body = (dp.get("draft") or {}).get("body") or ""
                        if draft_body:
                            db_esc = _h.escape(draft_body[:600])
                            draft_preview = (
                                "<div style='margin-top:10px;padding:10px 13px;"
                                "background:rgba(167,139,250,0.08);border:1px solid rgba(167,139,250,0.2);"
                                "border-radius:6px;'>"
                                "<div style='font-size:0.72em;text-transform:uppercase;letter-spacing:0.05em;"
                                "color:#a78bfa;font-weight:700;margin-bottom:5px;'>Draft Reply</div>"
                                "<pre style='margin:0;white-space:pre-wrap;font-family:inherit;font-size:0.8em;"
                                "color:#c4b5fd;line-height:1.55;'>" + db_esc + "</pre></div>"
                            )
                    except Exception:
                        pass

                html_out += (
                    "<div style='display:flex;justify-content:" + dir_align + ";margin-bottom:10px;'>"
                    "<div style='max-width:90%;background:" + dir_bg + ";border:1px solid " + dir_border + ";"
                    "border-radius:10px;padding:13px 15px;'>"
                    "<div style='display:flex;align-items:center;gap:7px;margin-bottom:6px;flex-wrap:wrap;'>"
                    "<span style='font-size:0.73em;font-weight:700;text-transform:uppercase;color:" + dir_col + ";'>" + dir_label + "</span>"
                    "<span style='font-size:0.73em;color:#64748b;'>" + date_str + "</span>"
                    "<span style='font-size:0.7em;padding:1px 7px;border-radius:10px;"
                    "background:rgba(255,255,255,0.05);color:#94a3b8;'>" + category + "</span>"
                    + draft_badge +
                    "</div>"
                    "<div style='font-weight:600;font-size:0.88em;color:var(--body-text-color,#e2e8f0);margin-bottom:7px;'>" + subj + "</div>"
                    "<pre style='margin:0;white-space:pre-wrap;font-family:inherit;font-size:0.8em;"
                    "line-height:1.6;color:#cbd5e1;max-height:260px;overflow-y:auto;"
                    "background:rgba(0,0,0,0.14);border-radius:6px;padding:9px;'>" + body_esc + "</pre>"
                    + draft_preview +
                    "</div></div>"
                )

        html_out += "</div>"
        return html_out
    except Exception as exc:
        import html as _h2
        return "<p style='color:#ef4444;'>Error: " + _h2.escape(str(exc)) + "</p>"


def load_submission_stats():
    """Return HTML stats panel for submissions and pipeline."""
    import html as _h
    try:
        db = _get_db()
        status_rows = db.execute(
            "SELECT status, COUNT(*) as cnt FROM applications GROUP BY status ORDER BY cnt DESC"
        )
        total = sum(r["cnt"] for r in status_rows)
        sent_rows = db.execute("SELECT COUNT(*) as cnt FROM approval_queue WHERE status='APPROVED'")
        emails_sent = sent_rows[0]["cnt"] if sent_rows else 0
        apps_with_reply = db.execute(
            "SELECT COUNT(DISTINCT application_id) as cnt FROM emails WHERE application_id IS NOT NULL"
        )
        replied = apps_with_reply[0]["cnt"] if apps_with_reply else 0
        response_rate = (replied / total * 100) if total > 0 else 0.0
        active_threads = db.execute(
            "SELECT COUNT(DISTINCT recruiter_id) as cnt FROM emails "
            "WHERE recruiter_id IS NOT NULL AND date >= datetime('now','-30 days')"
        )
        active = active_threads[0]["cnt"] if active_threads else 0

        bar_colors = {
            "APPLIED": "#38bdf8", "INTERVIEWING": "#a78bfa", "OFFER": "#22c55e",
            "REJECTED": "#ef4444", "DISCOVERED": "#64748b", "HIRED": "#10b981", "WITHDRAWN": "#f59e0b",
        }
        status_bars = ""
        for r in status_rows:
            s = r["status"] or "UNKNOWN"
            cnt = r["cnt"]
            pct = (cnt / total * 100) if total > 0 else 0
            col = bar_colors.get(s, "#64748b")
            status_bars += (
                "<div style='margin-bottom:9px;'>"
                "<div style='display:flex;justify-content:space-between;font-size:0.8em;margin-bottom:3px;'>"
                "<span style='color:#94a3b8;'>" + _h.escape(s) + "</span>"
                "<span style='color:var(--body-text-color,#e2e8f0);font-weight:600;'>" + str(cnt) + "</span></div>"
                "<div style='height:5px;background:rgba(255,255,255,0.07);border-radius:3px;overflow:hidden;'>"
                "<div style='height:100%;width:" + f"{pct:.1f}" + "%;background:" + col + ";border-radius:3px;'></div>"
                "</div></div>"
            )

        return (
            "<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin-bottom:18px;'>"
            "<div style='padding:13px;background:rgba(56,189,248,0.07);border:1px solid rgba(56,189,248,0.18);border-radius:10px;text-align:center;'>"
            "<div style='font-size:1.7em;font-weight:800;color:#38bdf8;'>" + str(total) + "</div>"
            "<div style='font-size:0.75em;color:#94a3b8;margin-top:2px;'>Applications</div></div>"
            "<div style='padding:13px;background:rgba(34,197,94,0.07);border:1px solid rgba(34,197,94,0.18);border-radius:10px;text-align:center;'>"
            "<div style='font-size:1.7em;font-weight:800;color:#22c55e;'>" + str(emails_sent) + "</div>"
            "<div style='font-size:0.75em;color:#94a3b8;margin-top:2px;'>Emails Sent</div></div>"
            "<div style='padding:13px;background:rgba(167,139,250,0.07);border:1px solid rgba(167,139,250,0.18);border-radius:10px;text-align:center;'>"
            "<div style='font-size:1.7em;font-weight:800;color:#a78bfa;'>" + f"{response_rate:.0f}%" + "</div>"
            "<div style='font-size:0.75em;color:#94a3b8;margin-top:2px;'>Response Rate</div></div>"
            "<div style='padding:13px;background:rgba(251,191,36,0.07);border:1px solid rgba(251,191,36,0.18);border-radius:10px;text-align:center;'>"
            "<div style='font-size:1.7em;font-weight:800;color:#fbbf24;'>" + str(active) + "</div>"
            "<div style='font-size:0.75em;color:#94a3b8;margin-top:2px;'>Active Threads</div></div>"
            "</div>"
            "<div style='font-size:0.82em;font-weight:600;color:#94a3b8;margin-bottom:10px;"
            "text-transform:uppercase;letter-spacing:0.06em;'>Pipeline Breakdown</div>"
            + status_bars
        )
    except Exception as exc:
        import html as _h2
        return "<p style='color:#ef4444;'>Error: " + _h2.escape(str(exc)) + "</p>"


def load_comm_log(direction_filter: str = "ALL", search_q: str = "", limit: int = 100):
    """Return HTML table of all inbound + outbound communications."""
    import html as _h
    try:
        db = _get_db()
        rows = []
        lim = int(limit)

        emails = db.execute(
            "SELECT e.id, e.date as ts, e.sender as party, e.subject, e.category, e.status, r.company "
            "FROM emails e LEFT JOIN recruiters r ON e.recruiter_id = r.id "
            "ORDER BY e.date DESC LIMIT " + str(lim)
        )
        for em in emails:
            rows.append({
                "dir": "INBOUND", "ts": em.get("ts") or "", "party": em.get("party") or "—",
                "company": em.get("company") or "—", "subject": em.get("subject") or "—",
                "category": em.get("category") or "—", "status": em.get("status") or "—",
            })

        sent = db.execute(
            "SELECT aq.id, aq.created_at as ts, aq.payload, "
            "e.sender as orig_sender, e.subject as orig_subj, r.company "
            "FROM approval_queue aq "
            "LEFT JOIN emails e ON aq.related_email_id = e.id "
            "LEFT JOIN recruiters r ON e.recruiter_id = r.id "
            "WHERE aq.status='APPROVED' ORDER BY aq.created_at DESC LIMIT " + str(lim)
        )
        for s in sent:
            p = {}
            try:
                p = json.loads(s.get("payload") or "{}")
            except Exception:
                pass
            draft = p.get("draft") or {}
            rows.append({
                "dir": "OUTBOUND", "ts": s.get("ts") or "",
                "party": draft.get("to") or s.get("orig_sender") or "—",
                "company": s.get("company") or "—",
                "subject": draft.get("subject") or ("Re: " + (s.get("orig_subj") or "?")),
                "category": "REPLY", "status": "SENT",
            })

        if direction_filter == "INBOUND":
            rows = [r for r in rows if r["dir"] == "INBOUND"]
        elif direction_filter == "OUTBOUND":
            rows = [r for r in rows if r["dir"] == "OUTBOUND"]
        if search_q and search_q.strip():
            sq = search_q.strip().lower()
            rows = [r for r in rows if sq in r["party"].lower() or sq in r["subject"].lower() or sq in r["company"].lower()]
        rows.sort(key=lambda r: r["ts"], reverse=True)

        if not rows:
            return "<p style='color:#94a3b8;padding:16px;'>No communications found.</p>"

        th = "".join(
            "<th style='padding:8px 11px;text-align:left;font-size:0.76em;text-transform:uppercase;"
            "letter-spacing:0.05em;color:#64748b;border-bottom:1px solid rgba(255,255,255,0.07);white-space:nowrap;'>"
            + h + "</th>"
            for h in ["Dir", "Date", "Party", "Company", "Subject", "Category", "Status"]
        )
        trs = ""
        for r in rows:
            dir_col = "#38bdf8" if r["dir"] == "INBOUND" else "#a78bfa"
            arrow = "&#8595;" if r["dir"] == "INBOUND" else "&#8593;"
            cells = [
                "<span style='color:" + dir_col + ";font-weight:700;'>" + arrow + " " + r["dir"] + "</span>",
                _format_ist(r["ts"]),
                _h.escape(r["party"][:40]),
                _h.escape(r["company"][:30]),
                _h.escape(r["subject"][:60]),
                _h.escape(r["category"]),
                _h.escape(r["status"]),
            ]
            tds = ""
            for i, cell in enumerate(cells):
                style = "padding:8px 11px;font-size:0.8em;border-bottom:1px solid rgba(255,255,255,0.04);"
                if i > 0:
                    style += "color:#cbd5e1;white-space:nowrap;"
                tds += "<td style='" + style + "'>" + cell + "</td>"
            trs += "<tr onmouseover=\"this.style.background='rgba(255,255,255,0.04)'\" onmouseout=\"this.style.background=''\"> " + tds + "</tr>"

        return (
            "<div style='overflow-x:auto;'>"
            "<table style='width:100%;border-collapse:collapse;'>"
            "<thead><tr>" + th + "</tr></thead>"
            "<tbody>" + trs + "</tbody>"
            "</table></div>"
            "<div style='padding:6px 11px;font-size:0.76em;color:#64748b;'>" + str(len(rows)) + " record(s)</div>"
        )
    except Exception as exc:
        import html as _h2
        return "<p style='color:#ef4444;'>Error: " + _h2.escape(str(exc)) + "</p>"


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

