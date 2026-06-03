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
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent.parent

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
        values.get("UI_CACHE_TTL_SECONDS", "60"),
        "Settings loaded."
    )


def save_settings(api_key, api_base, model, poll_interval, cache_ttl="60"):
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
        "UI_CACHE_TTL_SECONDS": cache_ttl,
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

