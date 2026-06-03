from __future__ import annotations
import json
import os
import shutil
from pathlib import Path
import time
import threading
from career_tracker.db.database import get_database
from career_tracker.config import get_settings
from career_tracker.db.repositories.email_repo import EmailRepository
from career_tracker.db.repositories.event_repo import EventRepository
from career_tracker.db.repositories.application_repo import ApplicationRepository
from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
from datetime import datetime

ROOT = Path(os.getcwd())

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
def _get_draft_details_for_bot(approval_id: str) -> str:
    """Load draft payload from database and format as a clean markdown card for the bot."""
    try:
        db = _get_db()
        rows = db.execute('SELECT id, payload FROM approval_queue WHERE id = ?', (approval_id,))
        if not rows:
            return '*(Draft not found in database)*'
        p = json.loads(rows[0]['payload'] or '{}') if isinstance(rows[0]['payload'], str) else rows[0]['payload']
        draft = p.get('draft', {}) if isinstance(p, dict) else {}
        to = draft.get('to') or '—'
        subject = draft.get('subject') or '—'
        body = draft.get('body') or ''
        reasoning = draft.get('generation_reasoning') or p.get('generation_reasoning')
        if not reasoning or not str(reasoning).strip():
            if 'noreply' in str(to).lower() or 'donotreply' in str(to).lower():
                reasoning = 'The recipient is an automated no-reply address.'
            else:
                reasoning = 'The AI determined that a response is not necessary or appropriate for this specific email.'
        display_body = body.strip() if body.strip() else f'*(No email body generated. Reason: {reasoning})*'
        suggested_resume = draft.get('suggested_resume') or p.get('suggested_resume')
        if suggested_resume:
            prompt_footer = "*Would you like to **approve** this (type 'yes' - 📎 CV will be attached automatically), **edit** it (type feedback), or **skip** (type 'skip')?*"
        else:
            prompt_footer = "*Would you like to **approve** this (type 'yes' or 'yes with cv' to attach CV), **edit** it (type feedback), or **skip** (type 'skip')?*"
        return f'**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{display_body}\n```\n\n{prompt_footer}'
    except Exception as e:
        return f'*(Error loading draft details: {e})*'
def _generate_draft_on_demand(approval_id: str) -> str:
    """Generate draft reply on-demand for a pending approval queue entry."""
    try:
        db = _get_db()
        rows = db.execute('SELECT id, payload, related_email_id FROM approval_queue WHERE id = ?', (approval_id,))
        if not rows:
            return '*(Draft not found in database)*'
        payload = json.loads(rows[0]['payload'] or '{}') if isinstance(rows[0]['payload'], str) else rows[0]['payload']
        related_email_id = rows[0]['related_email_id']
        if payload.get('draft'):
            return _get_draft_details_for_bot(approval_id)
        classification = payload.get('classification') or {}
        category = classification.get('category', 'APPLY_JOB')
        email_rows = db.execute('SELECT * FROM emails WHERE id = ?', (related_email_id,))
        if not email_rows:
            return '*(Associated email not found in database)*'
        r = email_rows[0]
        try:
            labels = json.loads(r['labels']) if r.get('labels') else []
        except:
            labels = []
        email_dict = {'message_id': r['id'], 'thread_id': r.get('thread_id', ''), 'subject': r.get('subject', ''), 'sender': r.get('sender', ''), 'recipient': r.get('recipient', ''), 'date': r.get('date', ''), 'body_text': r.get('body_text', ''), 'body_html': r.get('body_html'), 'labels': labels, 'is_read': bool(r.get('is_read'))}
        state = {'current_email': email_dict, 'emails': [email_dict], 'classification': classification, 'job_info': None, 'recruiter_info': None, 'draft_reply': None, 'suggested_resume': None, 'suggested_cover_letter': None, 'pending_approvals': [], 'processed_email_ids': [], 'errors': [], 'fetch_stats': None, 'current_node': 'start', 'should_continue': True}
        if category == 'APPLY_JOB':
            from career_tracker.graph.nodes.extract_job_info import extract_job_info_node
            try:
                res = extract_job_info_node(state)
                state.update(res)
            except Exception as e:
                print(f'Error in extract_job_info_node: {e}')
        elif category == 'REPLY_RECRUITER':
            from career_tracker.graph.nodes.extract_recruiter_info import extract_recruiter_info_node
            try:
                res = extract_recruiter_info_node(state)
                state.update(res)
            except Exception as e:
                print(f'Error in extract_recruiter_info_node: {e}')
        from career_tracker.graph.nodes.draft_reply import draft_reply_node
        res = draft_reply_node(state)
        state.update(res)
        draft = state.get('draft_reply')
        if not draft:
            return '*(Agent failed to generate draft professional reply)*'
        payload['draft'] = draft
        payload['job_info'] = state.get('job_info')
        payload['recruiter_info'] = state.get('recruiter_info')
        payload['suggested_resume'] = state.get('suggested_resume')
        payload['suggested_cover_letter'] = state.get('suggested_cover_letter')
        db.execute_write('UPDATE approval_queue SET payload = ? WHERE id = ?', (json.dumps(payload), approval_id))
        to = draft.get('to', '—')
        subject = draft.get('subject', '—')
        body = draft.get('body', '—')
        suggested_resume = draft.get('suggested_resume') or payload.get('suggested_resume')
        if suggested_resume:
            prompt_footer = "*Would you like to **approve** this (type 'yes' - 📎 CV will be attached automatically), **edit** it (type feedback), or **skip** (type 'skip')?*"
        else:
            prompt_footer = "*Would you like to **approve** this (type 'yes' or 'yes with cv' to attach CV), **edit** it (type feedback), or **skip** (type 'skip')?*"
        return f'**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{body}\n```\n\n{prompt_footer}'
    except Exception as e:
        import traceback
        return f'*(Error generating draft reply: {e}\n{traceback.format_exc()})*'
def _send_approval_immediately(approval_id: str, attach_cv: bool=False) -> str:
    """Immediately dispatch the approved draft via Gmail API, record memory and events."""
    try:
        db = _get_db()
        rows = db.execute('SELECT id, payload, action_type FROM approval_queue WHERE id = ?', (approval_id,))
        if not rows:
            return 'Error: Draft not found.'
        full_id = rows[0]['id']
        action_type = rows[0]['action_type']
        payload = rows[0]['payload']
        p = json.loads(payload or '{}') if isinstance(payload, str) else payload
        draft = p.get('draft', {}) if isinstance(p, dict) else {}
        if not draft:
            return 'Error: Draft payload is empty.'
        to = draft.get('to')
        subject = draft.get('subject')
        body = draft.get('body')
        reply_to = draft.get('reply_to_message_id')
        if not to or not subject or (not body):
            return 'Error: Draft is missing required fields (To, Subject, or Body).'
        attachment_path = None
        if attach_cv:
            settings = _get_settings()
            resumes_dir = settings.resolve_path(settings.resumes_dir)
            cv_path = resumes_dir / 'my_cv.pdf'
            if cv_path.exists():
                attachment_path = str(cv_path)
        sender_email = p.get('receiver_email')
        if not sender_email:
            sender_email = p.get('email_recipient')
        from career_tracker.mcp_servers.gmail_server import send_email
        send_result = send_email(to=to, subject=subject, body=body, reply_to_message_id=reply_to, attachment_path=attachment_path, sender_email=sender_email)
        try:
            from career_tracker.memory.store import APPROVED_RESPONSES, get_memory_store
            store = get_memory_store()
            store.save(collection=APPROVED_RESPONSES, doc_id=send_result.get('message_id', reply_to or ''), content=body, metadata={'company': p.get('job_info', {}).get('company', '') if isinstance(p, dict) else '', 'role': p.get('job_info', {}).get('role', '') if isinstance(p, dict) else '', 'to': to, 'subject': subject, 'outcome': 'sent'})
        except Exception:
            pass
        from career_tracker.db.repositories.event_repo import EventRepository
        EventRepository().log(event_type='email_sent', entity_type='email', entity_id=send_result.get('message_id', ''), data={'to': to, 'subject': subject, 'reply_to': reply_to, 'via': 'interactive_chatbot'})
        now = datetime.utcnow().isoformat()
        db.execute_write("UPDATE approval_queue SET status='APPROVED', reviewed_at=?, reviewer_notes='Sent immediately via interactive chatbot' WHERE id=?", (now, full_id))
        db.execute_write("UPDATE emails SET status='APPROVED' WHERE id = (SELECT related_email_id FROM approval_queue WHERE id = ?)", (full_id,))
        return f'Email successfully sent to `{to}`!'
    except Exception as e:
        return f'Failed to send email immediately: {e}'
def _rewrite_draft_with_feedback(approval_id: str, feedback: str) -> str:
    """Call LLM to update the draft body based on user feedback, updating database payload."""
    try:
        db = _get_db()
        rows = db.execute('SELECT id, payload FROM approval_queue WHERE id = ?', (approval_id,))
        if not rows:
            return 'Error: Draft not found.'
        payload = rows[0]['payload']
        p = json.loads(payload or '{}') if isinstance(payload, str) else payload
        draft = p.get('draft', {}) if isinstance(p, dict) else {}
        to = draft.get('to', '—')
        subject = draft.get('subject', '—')
        body = draft.get('body', '—')
        original_email_body = p.get('email_body', '')
        user_profile_str = ''
        try:
            from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
            profile = UserProfileRepository().get_default()
            if profile:
                user_profile_str = json.dumps(profile, indent=2, default=str)
        except Exception:
            pass
        settings = _get_settings()
        system_prompt = f"You are an expert career assistant. The user wants to edit an email drafted to a recruiter/employer, or generate one from scratch if the current draft is empty.\nRewrite or generate the email body based strictly on their feedback. Maintain a highly professional, polite, and engaging tone.\nIf you need to sign off the email, USE the user's actual name and contact details from the user profile. Do NOT use placeholders like [Your Name] or [Your Phone Number].\n\nUSER PROFILE (Use this for your signature/contact details):\n{user_profile_str or 'No profile available. Try to infer name from context or leave minimal.'}\n\nORIGINAL RECEIVED EMAIL:\n{original_email_body}\n\nCURRENT DRAFT DETAILS:\nTo: {to}\nSubject: {subject}\n\nCURRENT DRAFT BODY:\n{body}\n\nUSER FEEDBACK:\n{feedback}\n\nOutput ONLY the final email body. Do not include any introductory or concluding text, no subject line, no markdown backticks around the text unless it is part of the email body itself.\n"
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_api_base or 'https://api.openai.com/v1')
        resp = client.chat.completions.create(model=settings.llm_model or 'gpt-4o-mini', messages=[{'role': 'system', 'content': system_prompt}, {'role': 'user', 'content': feedback}], max_tokens=600, temperature=0.3)
        new_body = resp.choices[0].message.content or ''
        new_body = new_body.strip()
        if new_body.startswith('```') and new_body.endswith('```'):
            lines = new_body.splitlines()
            if len(lines) > 2:
                new_body = '\n'.join(lines[1:-1]).strip()
        draft['body'] = new_body
        p['draft'] = draft
        db.execute_write('UPDATE approval_queue SET payload=? WHERE id=?', (json.dumps(p), approval_id))
        suggested_resume = draft.get('suggested_resume') or p.get('suggested_resume')
        if suggested_resume:
            prompt_footer = "*Type 'yes' to approve (📎 CV will be attached automatically).*"
        else:
            prompt_footer = "*Type 'yes' to approve (or 'yes with cv' to attach CV).*"
        return f'**Draft ID:** `{approval_id[:8]}`\n**To:** {to}\n**Subject:** {subject}\n\n**Email Body:**\n```\n{new_body}\n```\n\n{prompt_footer}'
    except Exception as e:
        return f'*(Failed to rewrite draft: {e})*\n\n**Email Body:**\n```\n{body}\n```'
def load_settings():
    """Read current .env values."""
    env_path = ROOT / '.env'
    if not env_path.exists():
        return ('', '', '', '', 'No .env file found. Copy .env.example to .env first.')
    values = {}
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and (not line.startswith('#')) and ('=' in line):
            k, _, v = line.partition('=')
            values[k.strip()] = v.strip()
    return (values.get('OPENAI_API_KEY', ''), values.get('OPENAI_API_BASE', 'https://api.openai.com/v1'), values.get('LLM_MODEL', 'gpt-4o-mini'), values.get('EMAIL_POLL_INTERVAL_SECONDS', '300'), values.get('UI_CACHE_TTL_SECONDS', '60'), 'Settings loaded.')
def save_settings(api_key, api_base, model, poll_interval, cache_ttl='60'):
    """Write updated settings to .env."""
    env_path = ROOT / '.env'
    if not env_path.exists():
        example = ROOT / '.env.example'
        if example.exists():
            import shutil
            shutil.copy(example, env_path)
        else:
            env_path.write_text('')
    lines = env_path.read_text().splitlines()
    updates = {'OPENAI_API_KEY': api_key, 'OPENAI_API_BASE': api_base, 'LLM_MODEL': model, 'EMAIL_POLL_INTERVAL_SECONDS': poll_interval, 'UI_CACHE_TTL_SECONDS': cache_ttl}
    new_lines = []
    updated_keys = set()
    for line in lines:
        stripped = line.strip()
        if stripped and (not stripped.startswith('#')) and ('=' in stripped):
            k, _, _ = stripped.partition('=')
            k = k.strip()
            if k in updates:
                new_lines.append(f'{k}={updates[k]}')
                updated_keys.add(k)
                continue
        new_lines.append(line)
    for k, v in updates.items():
        if k not in updated_keys:
            new_lines.append(f'{k}={v}')
    env_path.write_text('\n'.join(new_lines) + '\n')
    return 'Settings saved to .env'
def check_setup():
    """Check which setup steps are complete."""
    lines = []
    env_path = ROOT / '.env'
    creds_path = ROOT / 'data' / 'credentials.json'
    token_path = ROOT / 'data' / 'token.json'
    db_path = ROOT / 'data' / 'career_tracker.db'
    chroma_path = ROOT / 'data' / 'chroma'
    lines.append(f"{('[OK]' if env_path.exists() else '[!!]')} .env file: {('found' if env_path.exists() else 'MISSING')}")
    lines.append(f"{('[OK]' if creds_path.exists() else '[!!]')} Gmail credentials: {('found' if creds_path.exists() else 'MISSING')}")
    lines.append(f"{('[OK]' if token_path.exists() else '[ ]')} Gmail token: {('found (authenticated)' if token_path.exists() else 'not yet')}")
    lines.append(f"{('[OK]' if db_path.exists() else '[!!]')} Database: {('found' if db_path.exists() else 'MISSING')}")
    lines.append(f"{('[OK]' if chroma_path.exists() else '[!!]')} ChromaDB: {('found' if chroma_path.exists() else 'MISSING')}")
    api_key = ''
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith('OPENAI_API_KEY='):
                api_key = line.split('=', 1)[1].strip()
    lines.append(f"{('[OK]' if api_key and api_key != 'your-api-key-here' else '[!!]')} OpenAI API Key: {('configured' if api_key and api_key != 'your-api-key-here' else 'NOT SET')}")
    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        profile = UserProfileRepository().get_default()
        has_name = profile and profile.get('name')
        lines.append(f"{('[OK]' if has_name else '[!!]')} User profile: {('configured' if has_name else 'NOT SET — go to Settings > My Profile')}")
    except Exception:
        lines.append('[!!] User profile: could not check')
    return '\n'.join(lines)
def handle_profile_upload(filepath):
    if not filepath:
        p_html, _, f_html = load_profile()
        return (p_html, 'No file uploaded.', f_html)
    try:
        from career_tracker.graph.profile_builder import build_profile_workflow
        wf = build_profile_workflow()
        state = {'file_path': filepath, 'raw_text': None, 'extracted_profile': None, 'status': '', 'error': None}
        final_state = wf.invoke(state)
        p_html, _, f_html = load_profile()
        if final_state.get('error'):
            return (p_html, f"Error: {final_state['error']}", f_html)
        return (p_html, 'Profile updated successfully from document!', f_html)
    except Exception as e:
        import traceback
        p_html, _, f_html = load_profile()
        return (p_html, f'Error parsing document: {e}\n{traceback.format_exc()}', f_html)
def handle_cv_upload(filepath):
    """Save the uploaded PDF file as my_cv.pdf inside the resumes directory."""
    if not filepath:
        return 'No file uploaded.'
    try:
        import shutil
        settings = _get_settings()
        resumes_dir = settings.resolve_path(settings.resumes_dir)
        resumes_dir.mkdir(parents=True, exist_ok=True)
        dest_path = resumes_dir / 'my_cv.pdf'
        shutil.copy(filepath, dest_path)
        return "CV successfully uploaded and saved as 'my_cv.pdf'!"
    except Exception as e:
        return f'Error saving CV: {e}'
def load_cv_status():
    """Check if the CV PDF exists and return status text."""
    try:
        settings = _get_settings()
        resumes_dir = settings.resolve_path(settings.resumes_dir)
        cv_path = resumes_dir / 'my_cv.pdf'
        if cv_path.exists():
            size_kb = cv_path.stat().st_size / 1024
            return f'Active CV: my_cv.pdf ({size_kb:.1f} KB)'
        return 'No CV uploaded yet.'
    except Exception as e:
        return f'Error checking CV status: {e}'
def save_profile(name, email, phone, linkedin, github, portfolio, skills_str, roles_str):
    """Save the user profile to the database."""
    try:
        from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
        import uuid
        repo = UserProfileRepository()
        existing = repo.get_default()
        skills = [s.strip() for s in skills_str.split(',') if s.strip()]
        roles = [r.strip() for r in roles_str.split(',') if r.strip()]
        profile_data = {'name': name.strip(), 'email': email.strip(), 'phone': phone.strip(), 'linkedin_url': linkedin.strip(), 'github_url': github.strip(), 'portfolio_url': portfolio.strip(), 'skills': skills, 'target_roles': roles}
        if existing:
            repo.update(existing['id'], profile_data)
            return f'Profile updated for {name}. Drafts will now use your real name and contact info.'
        else:
            profile_data['id'] = str(uuid.uuid4())
            repo.create(profile_data)
            return f'Profile created for {name}. Drafts will now use your real name and contact info.'
    except Exception as e:
        return f'Error saving profile: {e}'
