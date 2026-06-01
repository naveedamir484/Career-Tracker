"""Browser agent for autonomous web interaction."""

from __future__ import annotations

import os
import asyncio
import structlog
from datetime import datetime

logger = structlog.get_logger(__name__)

# Disable browser-use telemetry to prevent PostHog connection errors
os.environ["ANONYMIZED_TELEMETRY"] = "false"

try:
    from browser_use import Agent, Browser
    from browser_use.llm.openai.chat import ChatOpenAI
    _BROWSER_USE_AVAILABLE = True
except ImportError:
    _BROWSER_USE_AVAILABLE = False


def _build_apply_prompt(apply_url: str, user_profile: dict) -> str:
    """Build the prompt instructing the agent what to do on the web page."""
    
    # Format the profile info neatly
    profile_details = f"""
    First Name: {user_profile.get('name', '').split()[0] if user_profile.get('name') else ''}
    Last Name: {user_profile.get('name', '').split()[-1] if user_profile.get('name') and len(user_profile.get('name').split()) > 1 else ''}
    Full Name: {user_profile.get('name', '')}
    Email: {user_profile.get('email', '')}
    Phone: {user_profile.get('phone', '')}
    LinkedIn URL: {user_profile.get('linkedin_url', '')}
    GitHub/Portfolio: {user_profile.get('portfolio_url', '')}
    """
    
    # Only include resume text if it exists and isn't too huge
    resume_text = user_profile.get('parsed_resume_text', '')
    if len(resume_text) > 3000:
        resume_text = resume_text[:3000] + "\n...[truncated]"

    return f"""You are an autonomous job application assistant. Your goal is to fill out and submit the job application form at this URL: {apply_url}

Follow these rules:
1. Navigate to the URL and find the application form.
2. If you hit a login wall (e.g., LinkedIn login page, Naukri login), do NOT attempt to type credentials. Instead, STOP immediately and return exactly this string: "USER_LOGIN_REQUIRED".
3. Fill out all required fields accurately using the Candidate Profile below.
4. For fields like "Years of Experience" or specific skills, deduce the best answer from the Resume Text if provided, otherwise leave it blank or select a reasonable default if it's a dropdown.
5. If there's an option to upload a resume file instead of pasting text, you CANNOT do this right now. If it forces a file upload and there is no text area fallback, you must stop and report failure.
6. If you encounter a CAPTCHA, STOP and report failure. Do NOT try to solve it.
7. Once the form is filled out, click the Submit Application button.
8. Wait to see the confirmation page. If successful, end the task.

--- CANDIDATE PROFILE ---
{profile_details}

--- RESUME TEXT ---
{resume_text}
"""


async def run_apply_agent_async(apply_url: str, user_profile: dict, headless: bool = False, log_fn=None) -> dict:
    """Run the browser agent asynchronously."""
    if not _BROWSER_USE_AVAILABLE:
        msg = "browser-use package is not installed. Please install it using `pip install browser-use playwright` and `playwright install`."
        if log_fn:
            log_fn(f"[ERROR] {msg}")
        return {"success": False, "error": msg}

    if not apply_url:
        msg = "No apply URL provided."
        if log_fn:
            log_fn(f"[ERROR] {msg}")
        return {"success": False, "error": msg}

    if log_fn:
        log_fn(f"🚀 Initializing browser agent for: {apply_url}")
        log_fn(f"👁️ Browser visibility: {'Headless (Hidden)' if headless else 'Headful (Visible)'}")

    # Set up the LLM (requires OPENAI_API_KEY to be in environment)
    from career_tracker.config import get_settings
    settings = get_settings()
    llm_model = getattr(settings, "llm_model", "gpt-4o")
    
    if not os.getenv("OPENAI_API_KEY"):
        msg = "OPENAI_API_KEY environment variable is missing."
        if log_fn:
            log_fn(f"[ERROR] {msg}")
        return {"success": False, "error": msg}

    llm = ChatOpenAI(model=llm_model)

    # Connect to the user's already running Chrome instance via CDP
    # This requires the user to start Chrome with --remote-debugging-port=9222
    try:
        browser = Browser(
            cdp_url="http://localhost:9222"
        )
    except Exception as e:
        msg = (
            "Could not connect to your main browser. \n\n"
            "To use your existing logins, you MUST start Chrome with remote debugging enabled. \n"
            "1. Close ALL running Chrome windows.\n"
            "2. Open your terminal or run dialog (Win+R) and run:\n"
            '   "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --remote-debugging-port=9222\n'
            "3. Try Automating again!"
        )
        if log_fn:
            log_fn(f"[ERROR] {msg}")
        return {"success": False, "error": msg}

    prompt = _build_apply_prompt(apply_url, user_profile)
    
    if log_fn:
        log_fn("🤖 Agent prompt generated. Starting execution loop...")

    # Initialize the agent
    agent = Agent(
        task=prompt,
        llm=llm,
        browser=browser,
    )

    try:
        # Run the agent
        # The agent returns a History object containing steps, results, and screenshots
        result = await agent.run()
        
        # Check if the final step has an extracted result or indicates success
        # The history object is a list of AgentHistory elements. The last one usually has the final state.
        final_result_text = "Task finished."
        if result.history and len(result.history) > 0:
            last_step = result.history[-1]
            if hasattr(last_step.result, 'extracted_content') and last_step.result.extracted_content:
                final_result_text = last_step.result.extracted_content
            
        if log_fn:
            log_fn(f"✅ Agent completed successfully.\nFinal output: {final_result_text}")
            
        return {
            "success": True,
            "final_result": final_result_text,
            "steps_taken": len(result.history) if result.history else 0
        }
        
    except Exception as e:
        err_msg = str(e)
        logger.error("browser_agent.error", error=err_msg)
        
        # If Playwright failed to connect to localhost:9222, it throws "All connection attempts failed"
        if "All connection attempts failed" in err_msg:
            msg = (
                "Could not connect to your main browser. \n\n"
                "To use your existing logins, you MUST start Chrome with remote debugging enabled. \n"
                "1. Close ALL running Chrome windows.\n"
                "2. Open your terminal or run dialog (Win+R) and run:\n"
                '   "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --remote-debugging-port=9222\n'
                "3. Try Automating again!"
            )
            if log_fn:
                log_fn(f"[ERROR] {msg}")
            return {"success": False, "error": msg}

        if log_fn:
            log_fn(f"❌ Agent execution failed: {err_msg}")
            
        return {
            "success": False,
            "error": err_msg
        }


def run_apply_agent_sync(apply_url: str, user_profile: dict, headless: bool = False, log_fn=None) -> dict:
    """Synchronous wrapper for the browser agent."""
    return asyncio.run(run_apply_agent_async(apply_url, user_profile, headless, log_fn))
