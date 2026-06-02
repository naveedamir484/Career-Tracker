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
import gradio as gr

from career_tracker.ui.utils import *
from career_tracker.ui.dashboard_logic import *
from career_tracker.ui.approvals_logic import *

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
        yield history, gr.skip(), gr.skip(), gr.skip(), build_progress_html(0, "")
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
    yield history, str(time.time()), gr.skip(), gr.skip(), build_progress_html(1.0, "Initializing batch run...")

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
                        heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#7dd3fc;'>{status}</span></div>"
                    except Exception as e:
                        html, status = f"<p style='color:red;'>Error reloading emails: {e}</p>", f"Error: {e}"
                        heading = f"<div style='font-size:14px;font-weight:600;color:#ef4444;margin:16px 0 4px;border-bottom:1px solid rgba(239,68,68,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#f87171;'>{status}</span></div>"
                        
                    yield history, gr.skip(), html, heading, build_progress_html(0, "")
                    return
                
                lines.append(msg)
                new_msgs = True
                
            if new_msgs:
                history[log_msg_index] = {
                    "role": "assistant",
                    "content": "⚙️ **Running Workflow...**\n\n```bash\n" + "\n".join(lines) + "\n```"
                }
                last_msg = lines[-1][:80] + "..." if lines and len(lines[-1]) > 80 else (lines[-1] if lines else "Running...")
                yield history, gr.skip(), gr.skip(), gr.skip(), build_progress_html(1.0, last_msg)
                
            # If thread died for some reason, break
            if not t.is_alive() and log_q.empty():
                break

    except Exception as e:
        history[log_msg_index] = {
            "role": "assistant",
            "content": f"⚙️ **Workflow Error**\n\n```bash\n" + "\n".join(lines) + f"\n\n[CRITICAL ERROR] {e}\n```"
        }
        yield history, gr.skip(), gr.skip(), gr.skip(), build_progress_html(0, "")
    finally:
        _workflow_running = False

