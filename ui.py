import os
import sys
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)

import gradio as gr
from career_tracker.ui.logic import *
from career_tracker.ui.utils import _format_ist, _days_old, _get_db, _get_app_repo, _get_email_repo, _get_event_repo, _get_settings, _build_html_table, _html, _wrap_modal
from career_tracker.ui.chat_logic import _pending_approvals_summary, _bot_approve, _bot_reject, _load_chat_memory, _save_chat_memory
from career_tracker.ui.workflow_logic import _batch_worker
from career_tracker.ui.approvals_logic import _review_action

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap');

body { 
    font-family: 'Outfit', sans-serif; 
    background-color: #0b0f19 !important;
    color: #e2e8f0;
}

/* Fix for position:fixed inside Gradio containers breaking out of viewport */
body, .gradio-container, .contain {
    transform: none !important;
    contain: none !important;
}

/* Glassmorphism for internal blocks and panels, but NOT the root container */
.gr-box, .gr-panel, .wrap {
    background: rgba(15, 23, 42, 0.6) !important;
    backdrop-filter: blur(12px) !important;
    -webkit-backdrop-filter: blur(12px) !important;
    border: 1px solid rgba(255, 255, 255, 0.05) !important;
    box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.3) !important;
    border-radius: 16px !important;
}

/* Professional, sleek buttons */
button, .gr-button {
    transition: all 0.2s ease !important;
    border-radius: 6px !important;
    font-weight: 500 !important;
}
button:hover, .gr-button:hover {
    filter: brightness(1.1) !important;
}

/* Inline dropdowns */
.inline-dropdown {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}
.inline-dropdown label {
    display: flex !important;
    flex-direction: row !important;
    align-items: center !important;
    gap: 8px !important;
}
.inline-dropdown label > span:first-child {
    margin-bottom: 0 !important;
    white-space: nowrap !important;
    color: #94a3b8 !important;
    font-size: 13px !important;
}

#run-btn     { background: #4f46e5 !important; color: white !important; border: 1px solid #4338ca !important; box-shadow: 0 1px 2px rgba(0,0,0,0.1) !important;}
#approve-btn { background: #059669 !important; color: white !important; border: 1px solid #047857 !important; box-shadow: 0 1px 2px rgba(0,0,0,0.1) !important;}
#reject-btn  { background: #dc2626 !important; color: white !important; border: 1px solid #b91c1c !important; box-shadow: 0 1px 2px rgba(0,0,0,0.1) !important;}
#init-btn    { background: #d97706 !important; color: white !important; border: 1px solid #b45309 !important; box-shadow: 0 1px 2px rgba(0,0,0,0.1) !important;}
#save-btn    { background: #2563eb !important; color: white !important; border: 1px solid #1d4ed8 !important; box-shadow: 0 1px 2px rgba(0,0,0,0.1) !important;}
#chat-send   { background: #4f46e5 !important; color: white !important; border: 1px solid #4338ca !important; }

/* Tabs */
.tab-nav button { 
    font-size: 15px !important; 
    font-weight: 600 !important; 
    transition: all 0.3s ease !important;
    border-bottom: 2px solid transparent !important;
}
.tab-nav button.selected {
    border-bottom: 2px solid #8b5cf6 !important;
    color: #c4b5fd !important;
    background: transparent !important;
}
.tab-nav button:hover {
    color: #a78bfa !important;
}

/* Chat panel utilities */
#chat-col .label-wrap { display: none; }
.hidden-textbox { display: none !important; }

/* Floating AI Assistant Button */
#floating-chat-btn {
    position: fixed !important;
    top: 19px !important;
    right: 22px !important;
    width: 65px !important;
    height: 65px !important;
    border-radius: 50% !important;
    z-index: 10000 !important;
    font-size: 30px !important;
    box-shadow: 0 4px 20px rgba(99, 102, 241, 0.5) !important;
    background: linear-gradient(135deg, #6366f1, #8b5cf6) !important;
    color: white !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    cursor: pointer !important;
    border: none !important;
    transition: transform 0.2s ease, box-shadow 0.2s ease !important;
    text-transform: none !important;
}
#floating-chat-btn:hover {
    transform: scale(1.1) translateY(0) !important;
    box-shadow: 0 6px 25px rgba(99, 102, 241, 0.7) !important;
}

/* Floating Chat Slide-Out Panel */
#floating-chat-panel {
    position: fixed !important;
    top: 0 !important;
    bottom: 0 !important;
    height: auto !important;
    right: -450px !important;
    width: 400px !important;
    box-sizing: border-box !important;
    background: rgba(10, 10, 10, 0.95) !important;
    backdrop-filter: blur(16px) !important;
    -webkit-backdrop-filter: blur(16px) !important;
    box-shadow: -10px 0 40px rgba(0, 0, 0, 0.5) !important;
    border-left: 1px solid rgba(255, 255, 255, 0.05) !important;
    border-radius: 19px 0 0 19px !important;
    z-index: 9999 !important;
    transition: right 0.4s cubic-bezier(0.25, 0.8, 0.25, 1) !important;
    padding: 20px !important;
    display: flex !important;
    flex-direction: column !important;
}
#floating-chat-panel.open {
    right: 0 !important;
}

/* Global Preview Modal Overrides */
#global-modal-overlay {
    position: fixed !important;
    top: 0; left: 0; right: 0; bottom: 0;
    background: rgba(0, 0, 0, 0.75);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    z-index: 100000 !important;
    align-items: center;
    justify-content: center;
    padding: 20px;
}
.global-modal-content {
    background: #0f172a;
    border: 1px solid rgba(255, 255, 255, 0.1);
    box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5);
    border-radius: 16px;
    width: 100%;
    max-width: 800px;
    max-height: 90vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    position: relative;
    animation: modalSlideIn 0.3s cubic-bezier(0.16, 1, 0.3, 1) forwards;
}
@keyframes modalSlideIn {
    from { opacity: 0; transform: translateY(20px) scale(0.98); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}
.modal-header {
    padding: 16px 24px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: rgba(15, 23, 42, 0.95);
}
.modal-title {
    font-size: 16px;
    font-weight: 600;
    color: #f1f5f9;
}
.modal-close-btn {
    background: transparent;
    border: none;
    color: #94a3b8;
    font-size: 20px;
    cursor: pointer;
    padding: 4px;
    transition: color 0.2s;
}
.modal-close-btn:hover {
    color: #f8fafc;
}
.modal-body {
    padding: 24px;
    overflow-y: auto;
    color: #e2e8f0;
    line-height: 1.6;
}

/* Chat bubble styling - Elegant Black/Light Grey Theme */
#floating-chat-panel .message-wrap { gap: 16px !important; }
#floating-chat-panel .bot { 
    background: rgba(255, 255, 255, 0.03) !important; 
    color: #e5e7eb !important; 
    border: 1px solid rgba(255, 255, 255, 0.1) !important; 
    border-radius: 16px 16px 16px 4px !important; 
    font-size: 14px !important; 
    line-height: 1.6 !important;
    box-shadow: 0 4px 12px rgba(0,0,0,0.2) !important;
}
#floating-chat-panel .user { 
    background: #e5e7eb !important; 
    color: #111827 !important; 
    border: 1px solid #d1d5db !important; 
    border-radius: 16px 16px 4px 16px !important; 
    font-size: 14px !important; 
    line-height: 1.6 !important;
    box-shadow: 0 4px 12px rgba(0,0,0,0.1) !important;
}

/* Hide all scrollbars in the chat panel but keep scroll functionality */
#floating-chat-panel ::-webkit-scrollbar {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
}
#floating-chat-panel * {
    -ms-overflow-style: none !important;
    scrollbar-width: none !important;
}

/* ==================================================== */
/* 🚀 Custom Global Progress UI (Python Controlled)    */
/* ==================================================== */

/* Hide default Gradio progress completely so it doesn't overlap our global one */
.wrap.progress, .progress-container {
    display: none !important;
}

@keyframes rgb-shift {
    0% { background-position: 100% 0; }
    100% { background-position: -100% 0; }
}

/* Ensure the pending hack is disabled */
.pending::after {
    display: none !important;
}
"""

def build_progress_html(pct: float, msg: str) -> str:
    if pct <= 0 and not msg:
        # Mostly empty, no message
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

with gr.Blocks(title="Career Tracker") as app:
    # ── Global UI Overlays ──
    global_progress_ui = gr.HTML(value=build_progress_html(0, ""))
    global_preview_modal = gr.HTML(value="")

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

                refresh_dash_btn.click(refresh_dashboard, outputs=[stats_md, activity_md], show_progress="minimal")
                app.load(refresh_dashboard, outputs=[stats_md, activity_md])


            # ── INBOX ──────────────────────────────────────────────────────────────
            with gr.Tab("Inbox") as tab_emails:
                # ── Concise Migration Top Row ────────────────────────────────────────
                with gr.Row(equal_height=True):
                    fix_status_btn = gr.Button("🔀 Fix Old Emails (Run Once)", variant="secondary", size="sm", scale=1)
                    fix_status_status = gr.Textbox(value="", show_label=False, interactive=False, scale=6, container=False)
                fix_status_btn.click(fix_old_emails_status, inputs=[], outputs=[fix_status_status], show_progress="minimal")

                # ── SECTION 1: Emails ───────────────────────────────
                emails_heading = gr.HTML("<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#7dd3fc;'>Loading...</span></div>")

                with gr.Group():
                    with gr.Row(equal_height=True):
                        inbox_status_filter = gr.Dropdown(
                            ["ALL", "REJECTED", "PRE-PROCESSED", "APPROVED"], 
                            value="ALL", label="Status:", scale=2,
                            elem_classes="inline-dropdown", container=False
                        )
                        email_limit = gr.Dropdown(
                            [10, 20, 50, 100, 200], value=50, label="Limit:", scale=1,
                            elem_classes="inline-dropdown", container=False
                        )
                        lookback_slider = gr.Dropdown(
                            [1, 6, 12, 24, 48, 168, 720], value=24, label="Hours:", scale=1,
                            elem_classes="inline-dropdown", container=False
                        )
                        refresh_email_btn = gr.Button("🔄 Sync & Refresh", variant="secondary", scale=1)
                        run_workflow_btn = gr.Button("🚀 Run Workflow", elem_id="run-btn", variant="primary", scale=2)

                    emails_table = gr.HTML("<p style='color:#94a3b8;padding:8px;font-size:13px;'>Loading emails...</p>")

                # Hidden textbox and button that receive the clicked row ID via JS
                email_id_input = gr.Textbox(value="", elem_id="email-hidden-id", elem_classes="hidden-textbox")
                email_hidden_btn = gr.Button("Hidden", elem_id="email-hidden-btn", elem_classes="hidden-textbox")
                
                # Hidden elements for inline row status updates
                manual_status_hidden_dropdown = gr.Textbox(value="", elem_id="manual-status-hidden-dropdown", elem_classes="hidden-textbox")
                email_inline_update_btn = gr.Button("Hidden Update", elem_id="email-inline-update-btn", elem_classes="hidden-textbox")

                def refresh_emails(status, lim):
                    html, msg = load_emails(status, int(lim))
                    heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#7dd3fc;'>{msg}</span></div>"
                    return html, heading
                    
                def sync_emails(status, lim, lookback):
                    yield gr.skip(), gr.skip(), build_progress_html(0.1, "Starting email sync...")
                    for update in sync_and_load_emails(status, int(lim), lookback_hours=int(lookback)):
                        if isinstance(update, tuple) and len(update) == 2 and isinstance(update[0], float):
                            pct, msg = update
                            yield gr.skip(), gr.skip(), build_progress_html(pct, msg)
                        else:
                            html, msg = update
                            heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#7dd3fc;'>{msg}</span></div>"
                            yield html, heading, build_progress_html(0, "")

                refresh_email_btn.click(sync_emails, inputs=[inbox_status_filter, email_limit, lookback_slider], outputs=[emails_table, emails_heading, global_progress_ui])
                inbox_status_filter.change(refresh_emails, inputs=[inbox_status_filter, email_limit], outputs=[emails_table, emails_heading], show_progress="minimal")
                email_limit.change(refresh_emails, inputs=[inbox_status_filter, email_limit], outputs=[emails_table, emails_heading], show_progress="minimal")

                def on_emails_tab_select():
                    html, msg = load_emails("ALL")
                    heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#7dd3fc;'>{msg}</span></div>"
                    return html, heading, "ALL"

                tab_emails.select(on_emails_tab_select, outputs=[emails_table, emails_heading, inbox_status_filter])

                def manually_update_email_status(email_id, new_status, status_f, lim):
                    if not email_id or not email_id.strip():
                        html, msg = load_emails(status_f, int(lim))
                        return html, "Please select an email row first."
                    try:
                        db = _get_db()
                        db.execute_write("UPDATE emails SET status = ? WHERE id = ?", (new_status, email_id.strip()))
                        
                        if new_status == "APPROVED":
                            rows = db.execute("SELECT id FROM approval_queue WHERE related_email_id = ?", (email_id.strip(),))
                            if not rows:
                                import uuid, json
                                from datetime import datetime, timezone
                                now = datetime.now(timezone.utc).isoformat()
                                e_rows = db.execute("SELECT sender, subject FROM emails WHERE id = ?", (email_id.strip(),))
                                sender = e_rows[0]["sender"] if e_rows else ""
                                subj = e_rows[0]["subject"] if e_rows else ""
                                draft_payload = json.dumps({"draft": {"to": sender or "", "subject": "Re: " + (subj or ""), "body": ""}})
                                db.execute_write(
                                    "INSERT INTO approval_queue (id, related_email_id, action_type, status, payload, created_at) "
                                    "VALUES (?, ?, 'send_email', 'PENDING_APPROVAL', ?, ?)",
                                    (str(uuid.uuid4()), email_id.strip(), draft_payload, now)
                                )
                                
                        html, msg = load_emails(status_f, int(lim))
                        heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#7dd3fc;'>Status manually updated to '{new_status}'! {msg}</span></div>"
                        return html, heading
                    except Exception as e:
                        html, msg = load_emails(status_f, int(lim))
                        heading = f"<div style='font-size:14px;font-weight:600;color:#ef4444;margin:16px 0 4px;border-bottom:1px solid rgba(239,68,68,0.2);padding-bottom:4px;'>📬 Inbox: <span style='font-weight:normal;color:#f87171;'>Error updating status: {e}. {msg}</span></div>"
                        return html, heading

                email_inline_update_btn.click(
                    manually_update_email_status,
                    inputs=[email_id_input, manual_status_hidden_dropdown, inbox_status_filter, email_limit],
                    outputs=[emails_table, emails_heading],
                    show_progress="minimal"
                )

                # Use the hidden button click as the primary trigger since Textbox programmatic changes can be ignored
                email_hidden_btn.click(
                    load_email_detail_by_id,
                    inputs=[email_id_input],
                    outputs=[global_preview_modal, manual_status_hidden_dropdown]
                )

            # ── APPROVALS ────────────────────────────────────────────────────
            with gr.Tab("Approvals") as tab_approvals:

                # Hidden elements for JS row-click (must be at top, shared)
                approval_id_input     = gr.Textbox(value="", elem_id="approval-hidden-id",    elem_classes="hidden-textbox")
                approval_selected_ids = gr.Textbox(value="", elem_id="approval-selected-ids", elem_classes="hidden-textbox")
                approval_hidden_btn   = gr.Button("Hidden", elem_id="approval-hidden-btn",   elem_classes="hidden-textbox")
                agent_apply_id_input   = gr.Textbox(value="", elem_id="agent-apply-hidden-id",  elem_classes="hidden-textbox")
                agent_apply_hidden_btn = gr.Button("Hidden", elem_id="agent-apply-hidden-btn",  elem_classes="hidden-textbox")

                # ── Concise Migration Top Row ────────────────────────────────────────
                with gr.Row(equal_height=True):
                    reclassify_btn = gr.Button("⚙️ Migrate Data", variant="secondary", size="sm", scale=1)
                    reclassify_status = gr.Textbox(value="", show_label=False, interactive=False, scale=6, container=False)
                reclassify_btn.click(reclassify_existing_approvals, inputs=[], outputs=[reclassify_status], show_progress="minimal")

                # ── SECTION 1: Email Drafts ───────────────────────────────
                sm_heading = gr.HTML("<div style='font-size:14px;font-weight:600;color:#c4b5fd;margin:8px 0 4px;border-bottom:1px solid rgba(139,92,246,0.2);padding-bottom:4px;'>✉️ Email Drafts: <span style='font-weight:normal;color:#a78bfa;'>Loading...</span></div>")

                with gr.Group():
                    with gr.Row(equal_height=True):
                        sm_draft_filter = gr.Dropdown(
                            ["ALL", "DRAFTED", "AWAITING_DRAFTING"],
                            value="ALL", label="Draft:", scale=2,
                            elem_classes="inline-dropdown", container=False
                        )
                        sm_sent_filter = gr.Dropdown(
                            ["ALL", "NOT SENT", "SENT"],
                            value="ALL", label="Sent:", scale=2,
                            elem_classes="inline-dropdown", container=False
                        )
                        sm_refresh_btn = gr.Button("🔄 Refresh", variant="secondary", scale=1)
                        interactive_send_btn = gr.Button("⚡ Send Selected", variant="primary", elem_id="run-btn", scale=2)
                        sm_reject_btn = gr.Button("✖ Reject", variant="stop", elem_id="reject-btn", scale=1)

                    sm_table  = gr.HTML("<p style='color:#94a3b8;padding:8px;font-size:13px;'>Loading drafts...</p>")

                def refresh_sm(draft_f, sent_f):
                    html, msg = load_sent_mail_approvals(draft_f, sent_f)
                    heading = f"<div style='font-size:14px;font-weight:600;color:#c4b5fd;margin:8px 0 4px;border-bottom:1px solid rgba(139,92,246,0.2);padding-bottom:4px;'>✉️ Email Drafts: <span style='font-weight:normal;color:#a78bfa;'>{msg}</span></div>"
                    return html, heading

                sm_refresh_btn.click(refresh_sm, inputs=[sm_draft_filter, sm_sent_filter], outputs=[sm_table, sm_heading])
                sm_draft_filter.change(refresh_sm, inputs=[sm_draft_filter, sm_sent_filter], outputs=[sm_table, sm_heading])
                sm_sent_filter.change(refresh_sm, inputs=[sm_draft_filter, sm_sent_filter], outputs=[sm_table, sm_heading])

                approval_hidden_btn.click(
                    load_approval_detail_by_id,
                    inputs=[approval_id_input],
                    outputs=[global_preview_modal],
                )

                def sm_reject_wrapper(short_id, draft_f, sent_f):
                    _, msg = reject_action(short_id, "")
                    html, tmsg = load_sent_mail_approvals(draft_f, sent_f)
                    heading = f"<div style='font-size:14px;font-weight:600;color:#c4b5fd;margin:8px 0 4px;border-bottom:1px solid rgba(139,92,246,0.2);padding-bottom:4px;'>✉️ Email Drafts: <span style='font-weight:normal;color:#a78bfa;'>{msg} | {tmsg}</span></div>"
                    return html, heading

                sm_reject_btn.click(
                    sm_reject_wrapper,
                    inputs=[approval_id_input, sm_draft_filter, sm_sent_filter],
                    outputs=[sm_table, sm_heading],
                )

                # ── SECTION 2: Portal Applications ────────────────────────
                aa_heading = gr.HTML("<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>🌐 Portal Applications: <span style='font-weight:normal;color:#7dd3fc;'>Loading...</span></div>")

                with gr.Group():
                    with gr.Row(equal_height=True):
                        aa_sent_filter = gr.Dropdown(
                            ["ALL", "NOT APPLIED", "APPLIED"],
                            value="ALL", label="Status:", scale=2,
                            elem_classes="inline-dropdown", container=False
                        )
                        # Added empty columns/elements to keep button sizes uniform with the section above
                        gr.HTML("", scale=1) 
                        aa_refresh_btn = gr.Button("🔄 Refresh", variant="secondary", scale=1)
                        aa_automate_btn = gr.Button("🤖 Automate", variant="primary", scale=2)
                        aa_reject_btn = gr.Button("✖ Skip", variant="stop", scale=1)

                    aa_table  = gr.HTML("<p style='color:#94a3b8;padding:8px;font-size:13px;'>Loading applications...</p>")

                def refresh_aa(sent_f):
                    html, msg = load_agent_apply_approvals(sent_f)
                    heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>🌐 Portal Applications: <span style='font-weight:normal;color:#7dd3fc;'>{msg}</span></div>"
                    return html, heading

                aa_refresh_btn.click(refresh_aa, inputs=[aa_sent_filter], outputs=[aa_table, aa_heading])
                aa_sent_filter.change(refresh_aa, inputs=[aa_sent_filter], outputs=[aa_table, aa_heading])

                def load_aa_detail(short_id):
                    """Show the email body and apply link for an agent_apply entry."""
                    if not short_id or not short_id.strip():
                        return "<p style='color:#64748b;font-size:12px;'>Click a row to see details</p>"
                    sid = short_id.strip().rstrip("...")
                    try:
                        db = _get_db()
                        rows = db.execute(
                            "SELECT id, payload, status, created_at FROM approval_queue WHERE id LIKE ?",
                            (f"{sid}%",)
                        )
                        if not rows:
                            return f"<p style='color:#ef4444;'>No entry found for ID '{sid}'.</p>"
                        r = rows[0]
                        p = json.loads(r.get("payload", "{}"))
                        apply_url  = p.get("apply_url") or ""
                        email_body = p.get("email_body") or ""
                        email_subj = p.get("email_subject") or "—"
                        email_from = p.get("email_sender") or "—"
                        status_val = r.get("status", "")
                        status_badge = (
                            "<span style='background:#064e3b;color:#34d399;border:1px solid #047857;"
                            "padding:2px 8px;border-radius:4px;font-size:11px;font-weight:600;'>✅ Applied</span>"
                            if status_val == "APPROVED"
                            else "<span style='background:#172554;color:#93c5fd;border:1px solid #1e40af;"
                            "padding:2px 8px;border-radius:4px;font-size:11px;font-weight:600;'>⏳ Pending</span>"
                        )
                        url_section = (
                            f"<a href='{_html.escape(apply_url)}' target='_blank' "
                            f"style='display:inline-block;background:linear-gradient(135deg,#0ea5e9,#0284c7);color:white;"
                            f"padding:6px 14px;border-radius:6px;text-decoration:none;"
                            f"font-weight:600;font-size:13px;margin:6px 0;'>"
                            f"🔗 Open Apply Link</a>"
                            if apply_url
                            else "<span style='color:#64748b;font-size:12px;'>No apply URL found</span>"
                        )
                        body_escaped = _html.escape(email_body)
                        inner_html = f"""
                        <div style='color:#f8fafc;'>
                          <div style='background:#1e293b;border:1px solid #334155;border-radius:8px;padding:14px;'>
                            <div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;'>
                              <span style='font-size:13px;font-weight:600;color:#f1f5f9;'>{_html.escape(email_subj)}</span>
                              {status_badge}
                            </div>
                            <div style='font-size:12px;color:#94a3b8;margin-bottom:8px;'>From: {_html.escape(email_from)}</div>
                            <div style='margin-bottom:10px;'>{url_section}</div>
                            <div style='background:#0f172a;border:1px solid #334155;border-radius:6px;padding:10px;
                                        font-family:monospace;font-size:11px;color:#e2e8f0;white-space:pre-wrap;
                                        word-break:break-word;max-height:250px;overflow-y:auto;line-height:1.5;'>{body_escaped}</div>
                          </div>
                        </div>
                        """
                        return _wrap_modal(f"Portal Application (ID: {sid})", inner_html)
                    except Exception as e:
                        return f"<p style='color:#ef4444;'>Error: {_html.escape(str(e))}</p>"

                agent_apply_hidden_btn.click(
                    load_aa_detail,
                    inputs=[agent_apply_id_input],
                    outputs=[global_preview_modal],
                )

                def aa_automate_application(history, short_id, sent_f):
                    import time
                    history = list(history or [])
                    if not short_id or not short_id.strip():
                        history.append({"role": "assistant", "content": "⚠️ Please select a row first."})
                        yield history, str(time.time()), gr.skip(), gr.skip()
                        return

                    sid = short_id.strip().rstrip("...")
                    try:
                        db = _get_db()
                        rows = db.execute("SELECT id, payload FROM approval_queue WHERE id LIKE ? AND action_type='agent_apply'", (f"{sid}%",))
                        if not rows:
                            history.append({"role": "assistant", "content": f"⚠️ No portal application found for ID '{sid}'."})
                            yield history, str(time.time()), gr.skip(), gr.skip()
                            return
                            
                        full_id = rows[0]["id"]
                        p = json.loads(rows[0]["payload"] or "{}")
                        apply_url = p.get("apply_url")
                        
                        if not apply_url:
                            history.append({"role": "assistant", "content": "⚠️ No apply URL found in this entry."})
                            yield history, str(time.time()), gr.skip(), gr.skip()
                            return

                        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
                        profile = UserProfileRepository().get_default()

                        log_msg_index = len(history)
                        history.append({"role": "assistant", "content": f"🤖 **Starting Browser Agent**\n\n```bash\nLaunching browser for {apply_url}...\n```"})
                        yield history, str(time.time()), gr.skip(), gr.skip()

                        import queue as Q
                        import threading
                        from career_tracker.agents.browser_agent import run_apply_agent_sync
                        
                        log_q = Q.Queue()
                        def _log_fn(msg):
                            log_q.put(msg)
                            
                        result_dict = {}
                        
                        def _worker():
                            try:
                                res = run_apply_agent_sync(apply_url, profile, headless=False, log_fn=_log_fn, app_id=full_id)
                                result_dict["res"] = res
                            except Exception as e:
                                result_dict["res"] = {"success": False, "error": str(e)}
                            finally:
                                log_q.put(None)
                                
                        t = threading.Thread(target=_worker, daemon=True)
                        t.start()
                        
                        lines = []
                        while True:
                            new_msgs = False
                            while True:
                                try:
                                    msg = log_q.get(timeout=0.1 if not new_msgs else 0)
                                except Q.Empty:
                                    break
                                    
                                if msg is None:
                                    res = result_dict.get("res", {})
                                    
                                    if res.get("success") and "USER_LOGIN_REQUIRED" in str(res.get("final_result", "")):
                                        history[log_msg_index] = {
                                            "role": "assistant", 
                                            "content": f"⚠️ **Login Required**\n\nPlease log into the portal, then click **🤖 Automate** again!"
                                        }
                                        yield history, gr.skip(), gr.skip(), gr.skip()
                                        return
                                        
                                    if res.get("success"):
                                        now = datetime.utcnow().isoformat()
                                        db.execute_write("UPDATE approval_queue SET status='APPROVED', reviewed_at=? WHERE id=?", (now, full_id))
                                        _get_event_repo().log("portal_applied", "approval", full_id, {"via": "browser_agent"})
                                        
                                        history[log_msg_index] = {
                                            "role": "assistant", 
                                            "content": f"🤖 **Browser Agent Finished**\n\n```bash\n" + "\\n".join(lines) + f"\n```\n\n✅ **Application submitted!**"
                                        }
                                        html, tmsg = load_agent_apply_approvals(sent_f)
                                        heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>🌐 Portal Applications: <span style='font-weight:normal;color:#7dd3fc;'>✅ Automate complete! {tmsg}</span></div>"
                                        yield history, gr.skip(), html, heading
                                    else:
                                        history[log_msg_index] = {
                                            "role": "assistant", 
                                            "content": f"🤖 **Browser Agent Failed**\n\n```bash\n" + "\\n".join(lines) + f"\n```\n\n❌ **Error:** {res.get('error')}"
                                        }
                                        yield history, gr.skip(), gr.skip(), gr.skip()
                                    return
                                    
                                lines.append(msg)
                                new_msgs = True
                                
                            if new_msgs:
                                history[log_msg_index] = {
                                    "role": "assistant",
                                    "content": f"🤖 **Running Browser Agent...**\n\n```bash\n" + "\\n".join(lines) + "\n```"
                                }
                                yield history, gr.skip(), gr.skip(), gr.skip()
                                
                            if not t.is_alive() and log_q.empty():
                                break

                    except Exception as e:
                        history.append({"role": "assistant", "content": f"❌ Error: {e}"})
                        yield history, str(time.time()), gr.skip(), gr.skip()

                def aa_reject_wrapper(short_id, sent_f):
                    _, msg = reject_action(short_id, "Skipped via portal tab")
                    html, tmsg = load_agent_apply_approvals(sent_f)
                    heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>🌐 Portal Applications: <span style='font-weight:normal;color:#7dd3fc;'>{msg} | {tmsg}</span></div>"
                    return html, heading

                aa_reject_btn.click(
                    aa_reject_wrapper,
                    inputs=[agent_apply_id_input, aa_sent_filter],
                    outputs=[aa_table, aa_heading],
                )

                # Auto-load both sections on tab select
                def on_approvals_tab_select():
                    sm_html, sm_msg = load_sent_mail_approvals("ALL", "ALL")
                    aa_html, aa_msg = load_agent_apply_approvals("ALL")
                    
                    sm_heading = f"<div style='font-size:14px;font-weight:600;color:#c4b5fd;margin:8px 0 4px;border-bottom:1px solid rgba(139,92,246,0.2);padding-bottom:4px;'>✉️ Email Drafts: <span style='font-weight:normal;color:#a78bfa;'>{sm_msg}</span></div>"
                    aa_heading = f"<div style='font-size:14px;font-weight:600;color:#38bdf8;margin:16px 0 4px;border-bottom:1px solid rgba(56,189,248,0.2);padding-bottom:4px;'>🌐 Portal Applications: <span style='font-weight:normal;color:#7dd3fc;'>{aa_msg}</span></div>"
                    
                    return sm_html, sm_heading, aa_html, aa_heading

                tab_approvals.select(
                    on_approvals_tab_select,
                    outputs=[sm_table, sm_heading, aa_table, aa_heading]
                )







            # ── MEMORY EXPLORER ─────────────────────────────────────────────
            with gr.Tab("Memory (ChromaDB)"):
                gr.Markdown("### Vector Memory Explorer\nView and search the semantic memory collections used by the AI agent.")
                with gr.Row():
                    mem_collection = gr.Dropdown(
                        choices=["approved_responses", "successful_applications", "recruiter_conversations", "interview_invitations"],
                        value="approved_responses",
                        label="Memory Collection",
                        scale=1
                    )
                    mem_search = gr.Textbox(label="Semantic Search Query (Leave blank to load all)", placeholder="e.g. 'Software Engineer role at Google'", scale=2)
                with gr.Row():
                    mem_btn = gr.Button("🔍 Search / Load", variant="primary")
                
                mem_output = gr.HTML(label="Results", value="<p style='color:#94a3b8;padding:16px;'>Select a collection and click Search.</p>")
                
                mem_btn.click(explore_memory, inputs=[mem_collection, mem_search], outputs=[mem_output])
                mem_collection.change(explore_memory, inputs=[mem_collection, mem_search], outputs=[mem_output])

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


                # ── Connected Accounts ────────────────────────────────────────

                def _get_all_token_paths():
                    """Return list of (token_path, source_label) for all token files."""
                    import os
                    data_dir = os.path.abspath("data")
                    paths = []

                    # Legacy single token
                    legacy = os.path.join(data_dir, "token.json")
                    if os.path.exists(legacy):
                        paths.append((legacy, "primary"))

                    # Multi-account tokens
                    tokens_dir = os.path.join(data_dir, "tokens")
                    if os.path.isdir(tokens_dir):
                        for fname in sorted(os.listdir(tokens_dir)):
                            if fname.endswith(".json"):
                                paths.append((os.path.join(tokens_dir, fname), "multi"))
                    return paths

                def _read_account_info(token_path):
                    """Read a single token file and return account info dict."""
                    import os, json
                    from datetime import datetime, timezone

                    with open(token_path, "r") as f:
                        token_data = json.load(f)

                    # Get email address
                    email_addr = ""
                    try:
                        from google.oauth2.credentials import Credentials
                        creds = Credentials.from_authorized_user_file(token_path)
                        if creds and creds.valid:
                            from googleapiclient.discovery import build
                            service = build("gmail", "v1", credentials=creds)
                            profile = service.users().getProfile(userId="me").execute()
                            email_addr = profile.get("emailAddress", "")
                        elif creds and creds.expired and creds.refresh_token:
                            # Try to refresh first
                            from google.auth.transport.requests import Request
                            creds.refresh(Request())
                            # Save refreshed token
                            with open(token_path, "w") as f:
                                f.write(creds.to_json())
                            from googleapiclient.discovery import build
                            service = build("gmail", "v1", credentials=creds)
                            profile = service.users().getProfile(userId="me").execute()
                            email_addr = profile.get("emailAddress", "")
                        else:
                            email_addr = "(re-authentication required)"
                    except Exception:
                        email_addr = token_data.get("client_id", "Unknown")

                    # Token age
                    token_mtime = os.path.getmtime(token_path)
                    token_age = datetime.now(timezone.utc) - datetime.fromtimestamp(token_mtime, tz=timezone.utc)
                    age_str = f"{token_age.days}d ago" if token_age.days > 0 else f"{token_age.seconds // 3600}h ago"

                    # Scopes
                    scopes = token_data.get("scopes", [])
                    has_send = any("send" in s for s in scopes)
                    has_read = any("readonly" in s or "modify" in s for s in scopes)

                    # Status
                    try:
                        from google.oauth2.credentials import Credentials as _C
                        _c = _C.from_authorized_user_file(token_path)
                        if _c.valid:
                            status_label, status_color = "Active", "#22c55e"
                        elif _c.expired and _c.refresh_token:
                            status_label, status_color = "Expired (auto-refresh)", "#f59e0b"
                        else:
                            status_label, status_color = "Re-auth needed", "#ef4444"
                    except Exception:
                        status_label, status_color = "Unknown", "#64748b"

                    return {
                        "email": email_addr,
                        "provider": "Gmail",
                        "status_label": status_label,
                        "status_color": status_color,
                        "age_str": age_str,
                        "has_send": has_send,
                        "has_read": has_read,
                        "token_path": token_path,
                    }

                def _load_connected_accounts():
                    """Build HTML showing all connected Gmail accounts."""
                    import os
                    import html as _h

                    data_dir = os.path.abspath("data")
                    creds_path = os.path.join(data_dir, "credentials.json")
                    token_paths = _get_all_token_paths()

                    accounts = []
                    seen_emails = set()
                    for tpath, source in token_paths:
                        try:
                            info = _read_account_info(tpath)
                            # Dedup by email
                            if info["email"] in seen_emails:
                                continue
                            seen_emails.add(info["email"])
                            info["source"] = source
                            accounts.append(info)
                        except Exception as e:
                            accounts.append({
                                "email": f"Error: {e}",
                                "provider": "Gmail",
                                "status_label": "Error",
                                "status_color": "#ef4444",
                                "age_str": "",
                                "has_send": False,
                                "has_read": False,
                                "token_path": tpath,
                                "source": source,
                            })

                    if not accounts:
                        has_creds = os.path.exists(creds_path)
                        if has_creds:
                            return (
                                "<div style='text-align:center;padding:28px;'>"
                                "<div style='color:#94a3b8;font-size:0.95em;margin-bottom:12px;'>"
                                "No accounts connected yet.</div>"
                                "<div style='color:#64748b;font-size:0.82em;'>"
                                "Click <b>Add Gmail Account</b> below to authenticate.</div>"
                                "</div>"
                            )
                        else:
                            return (
                                "<div style='text-align:center;padding:28px;'>"
                                "<div style='color:#ef4444;font-size:0.95em;margin-bottom:8px;'>"
                                "No Gmail credentials found.</div>"
                                "<div style='color:#64748b;font-size:0.82em;'>"
                                "Download <b>credentials.json</b> from Google Cloud Console "
                                "and place it in <code>data/</code> first.</div>"
                                "</div>"
                            )

                    cards = []
                    for acc in accounts:
                        email_esc = _h.escape(acc["email"])
                        s_label = _h.escape(acc["status_label"])
                        s_color = acc["status_color"]
                        age = _h.escape(acc["age_str"])
                        tpath_esc = _h.escape(os.path.basename(acc.get("token_path", "")))
                        source_tag = ""
                        if acc.get("source") == "primary":
                            source_tag = (
                                "<span style='font-size:0.68em;background:rgba(99,102,241,0.12);"
                                "color:#818cf8;padding:1px 7px;border-radius:10px;margin-left:6px;'>Primary</span>"
                            )

                        perm_badges = ""
                        if acc["has_read"]:
                            perm_badges += (
                                "<span style='font-size:0.73em;background:rgba(56,189,248,0.1);"
                                "color:#38bdf8;padding:2px 8px;border-radius:12px;margin-right:5px;'>Read</span>"
                            )
                        if acc["has_send"]:
                            perm_badges += (
                                "<span style='font-size:0.73em;background:rgba(139,92,246,0.1);"
                                "color:#a78bfa;padding:2px 8px;border-radius:12px;margin-right:5px;'>Send</span>"
                            )

                        cards.append(
                            "<div style='padding:16px 18px;margin-bottom:10px;"
                            "background:linear-gradient(135deg,rgba(56,189,248,0.04),rgba(139,92,246,0.04));"
                            "border:1px solid rgba(56,189,248,0.15);border-radius:10px;'>"
                            # Top row: icon + email + status
                            "<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;'>"
                            "<div style='display:flex;align-items:center;gap:10px;'>"
                            "<div style='width:36px;height:36px;border-radius:8px;"
                            "background:rgba(234,67,53,0.1);display:flex;align-items:center;"
                            "justify-content:center;font-size:1.1em;color:#ea4335;font-weight:700;'>G</div>"
                            "<div>"
                            "<div style='font-weight:600;font-size:0.95em;"
                            "color:var(--body-text-color,#e2e8f0);'>"
                            + email_esc + source_tag + "</div>"
                            "<div style='font-size:0.78em;color:#64748b;margin-top:1px;'>Gmail Account</div>"
                            "</div></div>"
                            "<div style='display:flex;align-items:center;gap:6px;'>"
                            "<span style='width:8px;height:8px;border-radius:50%;"
                            "background:" + s_color + ";display:inline-block;'></span>"
                            "<span style='font-size:0.8em;color:" + s_color + ";"
                            "font-weight:600;'>" + s_label + "</span>"
                            "</div></div>"
                            # Bottom row: badges + token age
                            "<div style='display:flex;gap:12px;align-items:center;flex-wrap:wrap;'>"
                            + perm_badges +
                            "<span style='font-size:0.73em;color:#64748b;'>Token refreshed " + age + "</span>"
                            "<span style='font-size:0.68em;color:#475569;'>" + tpath_esc + "</span>"
                            "</div></div>"
                        )

                    return "<div style='margin-top:4px;'>" + "".join(cards) + "</div>"

                def _add_gmail_account():
                    """Run OAuth flow for a new Gmail account, save token, return updated HTML."""
                    import os, json

                    data_dir = os.path.abspath("data")
                    creds_path = os.path.join(data_dir, "credentials.json")

                    if not os.path.exists(creds_path):
                        return (
                            _load_connected_accounts(),
                            "credentials.json not found in data/. Download it from Google Cloud Console first."
                        )

                    try:
                        from google_auth_oauthlib.flow import InstalledAppFlow
                        from googleapiclient.discovery import build

                        scopes = [
                            "https://www.googleapis.com/auth/gmail.readonly",
                            "https://www.googleapis.com/auth/gmail.send",
                            "https://www.googleapis.com/auth/gmail.modify",
                        ]

                        flow = InstalledAppFlow.from_client_secrets_file(creds_path, scopes)
                        creds = flow.run_local_server(port=0, open_browser=True)

                        # Get account email
                        service = build("gmail", "v1", credentials=creds)
                        profile = service.users().getProfile(userId="me").execute()
                        email_addr = profile.get("emailAddress", "unknown")

                        # Save to tokens directory
                        tokens_dir = os.path.join(data_dir, "tokens")
                        os.makedirs(tokens_dir, exist_ok=True)

                        # Sanitize email for filename
                        safe_name = email_addr.replace("@", "_at_").replace(".", "_")
                        token_file = os.path.join(tokens_dir, f"{safe_name}.json")
                        with open(token_file, "w") as f:
                            f.write(creds.to_json())

                        return (
                            _load_connected_accounts(),
                            f"Successfully connected: {email_addr}"
                        )
                    except Exception as e:
                        return (
                            _load_connected_accounts(),
                            f"Authentication failed: {e}"
                        )

                def _remove_gmail_account(email_to_remove):
                    """Remove a connected account's token file."""
                    import os, re as _re

                    if not email_to_remove or not email_to_remove.strip():
                        return _load_connected_accounts(), "Select an account to remove."

                    email = email_to_remove.strip()
                    data_dir = os.path.abspath("data")
                    removed = False

                    # Check tokens directory
                    tokens_dir = os.path.join(data_dir, "tokens")
                    if os.path.isdir(tokens_dir):
                        for fname in os.listdir(tokens_dir):
                            if fname.endswith(".json"):
                                fpath = os.path.join(tokens_dir, fname)
                                try:
                                    info = _read_account_info(fpath)
                                    if info["email"] == email:
                                        os.remove(fpath)
                                        removed = True
                                        break
                                except Exception:
                                    continue

                    # Check legacy token
                    if not removed:
                        legacy = os.path.join(data_dir, "token.json")
                        if os.path.exists(legacy):
                            try:
                                info = _read_account_info(legacy)
                                if info["email"] == email:
                                    os.remove(legacy)
                                    removed = True
                            except Exception:
                                pass

                    if removed:
                        return _load_connected_accounts(), f"Removed account: {email}"
                    else:
                        return _load_connected_accounts(), f"Account not found: {email}"

                with gr.Accordion("Connected Accounts", open=True):
                    accounts_html = gr.HTML(
                        "<p style='color:#94a3b8;padding:12px;'>Loading account info...</p>"
                    )
                    with gr.Row():
                        add_account_btn = gr.Button(
                            "Add Gmail Account", variant="primary", scale=2
                        )
                        refresh_accounts_btn = gr.Button(
                            "Refresh Status", variant="secondary", scale=1
                        )
                    add_account_status = gr.Textbox(
                        label="Status", interactive=False, lines=1
                    )

                    gr.Markdown("---")
                    with gr.Row():
                        remove_account_email = gr.Dropdown(
                            choices=[], value=None,
                            label="Remove Account",
                            allow_custom_value=True, scale=3
                        )
                        remove_account_btn = gr.Button(
                            "Remove", variant="stop", scale=1
                        )

                    # Wire events
                    def _refresh_and_choices():
                        """Refresh account list and populate remove dropdown."""
                        html = _load_connected_accounts()
                        # Build email choices for remove dropdown
                        paths = _get_all_token_paths()
                        emails = []
                        seen = set()
                        for tpath, _ in paths:
                            try:
                                info = _read_account_info(tpath)
                                if info["email"] not in seen and "@" in info["email"]:
                                    emails.append(info["email"])
                                    seen.add(info["email"])
                            except Exception:
                                continue
                        return html, gr.update(choices=emails, value=None)

                    refresh_accounts_btn.click(
                        _refresh_and_choices,
                        outputs=[accounts_html, remove_account_email]
                    )
                    app.load(
                        _refresh_and_choices,
                        outputs=[accounts_html, remove_account_email]
                    )

                    def _on_add_account():
                        html, msg = _add_gmail_account()
                        paths = _get_all_token_paths()
                        emails = []
                        seen = set()
                        for tpath, _ in paths:
                            try:
                                info = _read_account_info(tpath)
                                if info["email"] not in seen and "@" in info["email"]:
                                    emails.append(info["email"])
                                    seen.add(info["email"])
                            except Exception:
                                continue
                        return html, msg, gr.update(choices=emails, value=None)

                    add_account_btn.click(
                        _on_add_account,
                        outputs=[accounts_html, add_account_status, remove_account_email]
                    )

                    def _on_remove_account(email):
                        html, msg = _remove_gmail_account(email)
                        paths = _get_all_token_paths()
                        emails = []
                        seen = set()
                        for tpath, _ in paths:
                            try:
                                info = _read_account_info(tpath)
                                if info["email"] not in seen and "@" in info["email"]:
                                    emails.append(info["email"])
                                    seen.add(info["email"])
                            except Exception:
                                continue
                        return html, msg, gr.update(choices=emails, value=None)

                    remove_account_btn.click(
                        _on_remove_account,
                        inputs=[remove_account_email],
                        outputs=[accounts_html, add_account_status, remove_account_email]
                    )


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
                    gr.Markdown("Warning: This will delete all your local database records, cached emails, AI memory, and Gmail tokens. It cannot be undone. You will need to re-initialize the app afterwards.")
                    reset_btn = gr.Button("Reset Application Data", variant="stop")
                    reset_status = gr.Textbox(label="Reset Status", interactive=False)
                    
                    reset_btn.click(
                        reset_application_data,
                        inputs=[],
                        outputs=[reset_status],
                        js="() => { if(!confirm('Are you sure you want to completely wipe all application data? This cannot be undone.')) { throw new Error('Reset cancelled by user'); } }"
                    )


            # ── ACTION ITEMS ──────────────────────────────────────────────────────
            with gr.Tab("Action Items") as tab_action_items:

                # ── Top stats strip ───────────────────────────────────────────
                action_stats_html = gr.HTML("<p style='color:#94a3b8;padding:12px;'>Loading stats...</p>")

                # ── Section 1: Priority Action Queue ─────────────────────────
                with gr.Accordion("Priority Action Queue", open=True):
                    action_queue_status = gr.Markdown("")
                    action_queue_html = gr.HTML("<p style='color:#94a3b8;padding:12px;'>Click Refresh to load action items.</p>")
                    refresh_actions_btn = gr.Button("Refresh Action Items", variant="secondary")

                # ── Section 2: Recruiter Threads ──────────────────────────────
                with gr.Accordion("Recruiter Threads", open=True):
                    with gr.Row():
                        thread_recruiter_select = gr.Dropdown(
                            choices=[], value=None,
                            label="Select Recruiter / Sender",
                            scale=3, allow_custom_value=True
                        )
                        refresh_threads_btn = gr.Button("Refresh List", variant="secondary", scale=1)

                    thread_detail_html = gr.HTML(
                        "<p style='color:#94a3b8;padding:20px;'>Select a recruiter above to view their email thread.</p>",
                        elem_id="thread-detail"
                    )

                # ── Section 3: Communication Log ──────────────────────────────
                with gr.Accordion("Communication Log", open=False):
                    with gr.Row():
                        comm_dir_filter = gr.Dropdown(choices=["ALL", "INBOUND", "OUTBOUND"], value="ALL", label="Direction", scale=1)
                        comm_search = gr.Textbox(label="Search party / subject / company", placeholder="Type to filter...", scale=3)
                        comm_limit = gr.Slider(minimum=20, maximum=500, value=100, step=20, label="Max rows", scale=1)
                        refresh_comm_btn = gr.Button("Refresh", variant="secondary", scale=1)
                    comm_log_html = gr.HTML("<p style='color:#94a3b8;padding:12px;'>Click Refresh to load.</p>")

                # ── Event wiring ──────────────────────────────────────────────

                def _build_recruiter_choices():
                    """Build dropdown choices: 'Name (email) — N emails'."""
                    import re as _re
                    sidebar_html, companies = load_recruiter_threads()
                    db = _get_db()
                    # Re-fetch the merged thread list directly
                    linked = db.execute(
                        "SELECT r.id as id, r.name as name, r.email as email, "
                        "COUNT(e.id) as email_count "
                        "FROM recruiters r LEFT JOIN emails e ON e.recruiter_id = r.id "
                        "GROUP BY r.id"
                    )
                    unlinked = db.execute(
                        "SELECT NULL as id, sender as name, sender as email, "
                        "COUNT(*) as email_count "
                        "FROM emails WHERE recruiter_id IS NULL AND sender IS NOT NULL "
                        "GROUP BY sender ORDER BY MAX(date) DESC LIMIT 50"
                    )
                    linked_emails = set((r.get("email") or "").lower() for r in linked)
                    all_items = list(linked)
                    for u in unlinked:
                        sender_lc = (u.get("email") or "").lower()
                        if sender_lc not in linked_emails:
                            all_items.append(u)

                    choices = []
                    for item in all_items:
                        raw_id = item.get("id") or ""
                        if not raw_id:
                            sender_raw = item.get("email") or item.get("name") or ""
                            m = _re.search(r'[\w.+-]+@[\w.-]+', sender_raw)
                            raw_id = m.group(0) if m else sender_raw
                        display_name = item.get("name") or raw_id
                        # Clean display: remove angle brackets for readability
                        display_name = display_name.replace("<", "").replace(">", "").strip()
                        cnt = item.get("email_count", 0)
                        label = f"{display_name} ({cnt} emails)"
                        # Value format: id_or_email|||label  (we'll split on |||)
                        choices.append(label + "|||" + raw_id)
                    return choices

                def _load_action_tab():
                    """Load all sections on tab open."""
                    stats_html = load_submission_stats()
                    queue_html, cnt = load_action_items()
                    status_msg = f"**{cnt} action item(s) need attention.**" if cnt else "**All caught up.**"
                    choices = _build_recruiter_choices()
                    return (
                        stats_html, queue_html, status_msg,
                        gr.update(choices=choices, value=None)
                    )

                tab_action_items.select(
                    _load_action_tab,
                    outputs=[action_stats_html, action_queue_html, action_queue_status, thread_recruiter_select]
                )

                def _refresh_actions():
                    html, cnt = load_action_items()
                    stats = load_submission_stats()
                    msg = f"**{cnt} action item(s) need attention.**" if cnt else "**All caught up.**"
                    return html, msg, stats

                refresh_actions_btn.click(
                    _refresh_actions,
                    outputs=[action_queue_html, action_queue_status, action_stats_html]
                )

                def _refresh_thread_list():
                    choices = _build_recruiter_choices()
                    return gr.update(choices=choices, value=None)

                refresh_threads_btn.click(
                    _refresh_thread_list,
                    outputs=[thread_recruiter_select]
                )

                def _on_recruiter_selected(selection):
                    """When a recruiter is selected from dropdown, load their thread."""
                    if not selection:
                        return "<p style='color:#94a3b8;padding:20px;'>Select a recruiter above to view their email thread.</p>"
                    # Parse the value: "label|||id_or_email"
                    if "|||" in selection:
                        rec_id = selection.split("|||", 1)[1]
                    else:
                        rec_id = selection
                    return load_thread_detail(rec_id.strip())

                thread_recruiter_select.change(
                    _on_recruiter_selected,
                    inputs=[thread_recruiter_select],
                    outputs=[thread_detail_html]
                )


                # Communication log
                def _refresh_comm(dir_f, search_q, lim):
                    return load_comm_log(dir_f, search_q, int(lim))

                refresh_comm_btn.click(
                    _refresh_comm,
                    inputs=[comm_dir_filter, comm_search, comm_limit],
                    outputs=[comm_log_html]
                )
                comm_dir_filter.change(
                    _refresh_comm,
                    inputs=[comm_dir_filter, comm_search, comm_limit],
                    outputs=[comm_log_html]
                )



    # ── AI Assistant Chatbot Overlay ──────────────────────────────
    floating_btn = gr.Button("🤖", elem_id="floating-chat-btn")
    
    with gr.Column(elem_id="floating-chat-panel"):
        gr.Markdown("""
    ## 🤖 AI Assistant
    """)
        chatbot = gr.Chatbot(
            label="",
            scale=1,
            placeholder="*I'm ready — ask anything or type **yes** to approve.*",
            layout="bubble",
        )

        # Quick-action buttons
        with gr.Row():
            quick_yes = gr.Button("✅ Yes / Approve", size="sm", variant="primary")
            quick_no  = gr.Button("❌ No / Reject",  size="sm", variant="stop")

        chat_input = gr.Textbox(
            placeholder="Ask anything, or just type 'yes' to approve…",
            show_label=False,
            lines=2,
            max_lines=4,
        )
        chat_send  = gr.Button("Send", variant="primary", elem_id="chat-send")

        # Invisible triggers for force-opening/closing the sidebar
        open_chat_trigger = gr.Textbox(visible=False, elem_id="open-chat-trigger")
        close_chat_trigger = gr.Textbox(visible=False, elem_id="close-chat-trigger")

        # Javascript toggles
        floating_btn.click(None, None, None, js="() => { document.querySelector('#floating-chat-panel').classList.toggle('open'); }")
        open_chat_trigger.change(None, None, None, js="() => { document.querySelector('#floating-chat-panel').classList.add('open'); }")
        close_chat_trigger.change(None, None, None, js="() => { document.querySelector('#floating-chat-panel').classList.remove('open'); }")

        # Wire send / submit
        chat_send.click(chat_handler,  inputs=[chat_input, chatbot], outputs=[chatbot, chat_input], show_progress="minimal")
        chat_input.submit(chat_handler, inputs=[chat_input, chatbot], outputs=[chatbot, chat_input], show_progress="minimal")

        # Quick-action buttons inject preset text then trigger handler
        quick_yes.click(
            lambda h: chat_handler("yes", h),
            inputs=[chatbot], outputs=[chatbot, chat_input], show_progress="minimal"
        ).then(lambda: "close", outputs=[close_chat_trigger]) # Auto-close on quick yes
        
        quick_no.click(
            lambda h: chat_handler("no", h),
            inputs=[chatbot], outputs=[chatbot, chat_input], show_progress="minimal"
        ).then(lambda: "close", outputs=[close_chat_trigger]) # Auto-close on quick no

        # Wire Run Workflow button in Inbox to our generator
        run_workflow_btn.click(
            run_workflow_from_inbox,
            inputs=[chatbot, inbox_status_filter, email_limit],
            outputs=[chatbot, open_chat_trigger, emails_table, emails_heading],
            show_progress="minimal"
        )

        # Wire Interactive Send Selected button in Approvals to session starter
        interactive_send_btn.click(
            start_interactive_approval_session,
            inputs=[chatbot, approval_selected_ids],
            outputs=[chatbot, open_chat_trigger],
            show_progress="minimal"
        )

        # Wire Automate Application button in Approvals
        aa_automate_btn.click(
            aa_automate_application,
            inputs=[chatbot, agent_apply_id_input, aa_sent_filter],
            outputs=[chatbot, open_chat_trigger, aa_table, aa_heading],
            show_progress="minimal"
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

        _js_move_chat = """
        () => {
            setTimeout(() => {
                const btn = document.querySelector('#floating-chat-btn');
                const panel = document.querySelector('#floating-chat-panel');
                
                if(btn && btn.parentElement !== document.body) document.body.appendChild(btn);
                
                if(panel && panel.parentElement !== document.body) {
                    document.body.appendChild(panel);
                    
                    // Add a hidden drag handle to the left edge of the panel
                    const resizer = document.createElement('div');
                    resizer.style.position = 'absolute';
                    resizer.style.top = '0';
                    resizer.style.bottom = '0';
                    resizer.style.left = '0';
                    resizer.style.width = '8px';
                    resizer.style.cursor = 'ew-resize';
                    resizer.style.zIndex = '100000';
                    resizer.title = 'Drag to resize chat';
                    panel.appendChild(resizer);
                    
                    let isResizing = false;
                    resizer.addEventListener('mousedown', (e) => {
                        isResizing = true;
                        document.body.style.cursor = 'ew-resize';
                        document.body.style.userSelect = 'none'; 
                        e.preventDefault();
                    });
                    
                    window.addEventListener('mousemove', (e) => {
                        if (!isResizing) return;
                        const newWidth = window.innerWidth - e.clientX;
                        if (newWidth > 300 && newWidth < window.innerWidth - 50) {
                            panel.style.setProperty('width', newWidth + 'px', 'important');
                        }
                    });
                    
                    window.addEventListener('mouseup', () => {
                        if (isResizing) {
                            isResizing = false;
                            document.body.style.cursor = '';
                            document.body.style.userSelect = '';
                        }
                    });
                }
            }, 800);
        }
        """
        app.load(_bot_greet, outputs=[chatbot], js=_js_move_chat)


# ════════════════════════════════════════════════════════════════════════════
# LAUNCH
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 60)
    print(" Career Tracker UI")
    print(" Opening at http://localhost:7860")
    print(" Database UI: http://127.0.0.1:8081 (via sqlite-web)")
    print("=" * 60)
    app.launch(
        server_name="0.0.0.0",
        server_port=7860,
        inbrowser=True,
        show_error=True,
        allowed_paths=[os.path.abspath("data/screenshots")],
        theme=gr.themes.Base(
            primary_hue="violet",
            neutral_hue="slate",
            font=(gr.themes.GoogleFont("Outfit"), "sans-serif"),
        ).set(
            body_background_fill="#0b0f19",
            body_text_color="#e2e8f0",
            background_fill_primary="#0f172a",
            background_fill_secondary="#1e293b",
            border_color_primary="rgba(255,255,255,0.05)",
            border_color_accent="#8b5cf6",
            block_background_fill="rgba(15, 23, 42, 0.4)",
            block_border_width="1px",
            block_label_text_color="#c4b5fd",
            input_background_fill="rgba(15, 23, 42, 0.6)",
        ),
        css=CSS,
    )
