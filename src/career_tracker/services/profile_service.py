"""Service for managing user profile and CV uploads."""

import shutil
import traceback
import uuid
from typing import Tuple

from career_tracker.config import get_settings
from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
from career_tracker.graph.profile_builder import build_profile_workflow


def handle_profile_upload(filepath: str) -> Tuple[str, str, str]:
    """
    Handle the uploading and parsing of a user's CV to extract profile data.
    
    Args:
        filepath: Path to the uploaded CV file.
        
    Returns:
        Tuple of (profile_html, status_message, file_html).
    """
    # Inline import to avoid circular dependency if load_profile is in api.py
    # Refactoring: we can return status text and let the caller handle HTML rendering.
    # However, to preserve functionality identically to the original script, we mock the load_profile logic.
    from api import load_profile
    
    if not filepath:
        p_html, _, f_html = load_profile()
        return (p_html, 'No file uploaded.', f_html)
        
    try:
        wf = build_profile_workflow()
        state = {'file_path': filepath, 'raw_text': None, 'extracted_profile': None, 'status': '', 'error': None}
        final_state = wf.invoke(state)
        
        p_html, _, f_html = load_profile()
        if final_state.get('error'):
            return (p_html, f"Error: {final_state['error']}", f_html)
            
        return (p_html, 'Profile updated successfully from document!', f_html)
    except Exception as e:
        p_html, _, f_html = load_profile()
        return (p_html, f'Error parsing document: {e}\n{traceback.format_exc()}', f_html)


def handle_cv_upload(filepath: str) -> str:
    """
    Save the uploaded PDF file as my_cv.pdf inside the resumes directory.
    
    Args:
        filepath: Original path of the uploaded file.
        
    Returns:
        Status message.
    """
    if not filepath:
        return 'No file uploaded.'
    try:
        settings = get_settings()
        resumes_dir = settings.resolve_path(settings.resumes_dir)
        resumes_dir.mkdir(parents=True, exist_ok=True)
        dest_path = resumes_dir / 'my_cv.pdf'
        shutil.copy(filepath, dest_path)
        return "CV successfully uploaded and saved as 'my_cv.pdf'!"
    except Exception as e:
        return f'Error saving CV: {e}'


def load_cv_status() -> str:
    """
    Check if the CV PDF exists and return its status text.
    
    Returns:
        String representing the CV status and size.
    """
    try:
        settings = get_settings()
        resumes_dir = settings.resolve_path(settings.resumes_dir)
        cv_path = resumes_dir / 'my_cv.pdf'
        if cv_path.exists():
            size_kb = cv_path.stat().st_size / 1024
            return f'Active CV: my_cv.pdf ({size_kb:.1f} KB)'
        return 'No CV uploaded yet.'
    except Exception as e:
        return f'Error checking CV status: {e}'


def save_profile(name: str, email: str, phone: str, linkedin: str, github: str, portfolio: str, skills_str: str, roles_str: str) -> str:
    """
    Save the user profile data to the database.
    """
    try:
        repo = UserProfileRepository()
        existing = repo.get_default()
        
        skills = [s.strip() for s in skills_str.split(',') if s.strip()]
        roles = [r.strip() for r in roles_str.split(',') if r.strip()]
        
        profile_data = {
            'name': name.strip(),
            'email': email.strip(),
            'phone': phone.strip(),
            'linkedin_url': linkedin.strip(),
            'github_url': github.strip(),
            'portfolio_url': portfolio.strip(),
            'skills': skills,
            'target_roles': roles
        }
        
        if existing:
            repo.update(existing['id'], profile_data)
            return f'Profile updated for {name}. Drafts will now use your real name and contact info.'
        else:
            profile_data['id'] = str(uuid.uuid4())
            repo.create(profile_data)
            return f'Profile created for {name}. Drafts will now use your real name and contact info.'
    except Exception as e:
        return f'Error saving profile: {e}'
