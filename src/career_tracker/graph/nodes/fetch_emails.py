"""FetchEmailsNode — fetches recent emails from Gmail via MCP.

This is the entry point of the workflow. It calls the Gmail MCP server
to fetch emails from the last N hours, deduplicates against the DB,
and reports a full funnel: total in window → new → recruitment-related.
"""

from __future__ import annotations

from datetime import datetime, timezone

import structlog

from career_tracker.config import get_settings
from career_tracker.models.state import WorkflowState
from career_tracker.mcp_servers.gmail_server import fetch_recent_emails
from career_tracker.db.repositories.email_repo import EmailRepository

logger = structlog.get_logger(__name__)


# Keywords that suggest a recruitment / job email
_RECRUITMENT_KEYWORDS = [
    "job", "role", "position", "opportunity", "recruiter", "hiring",
    "interview", "application", "applied", "candidate", "career",
    "opening", "vacancy", "offer", "resume", "cv", "talent",
    "engineer", "developer", "analyst", "manager", "intern",
]


def _looks_like_recruitment(email: dict) -> bool:
    """Quick keyword heuristic — true if email looks job-related."""
    text = (
        (email.get("subject") or "") + " " + (email.get("body_text") or "")
    ).lower()
    return any(kw in text for kw in _RECRUITMENT_KEYWORDS)


def fetch_emails_node(state: WorkflowState) -> dict:
    """Fetch recent emails from Gmail and add new unseen ones to state.

    Returns detailed funnel counts:
      total_in_window → already_seen (skip) → new → recruitment-related
    """
    logger.info("node.fetch_emails.start")

    settings = get_settings()
    hours = getattr(settings, "email_lookback_hours", 24)

    try:
        result = fetch_recent_emails(hours=hours, max_results=50)
    except FileNotFoundError as e:
        logger.error("node.fetch_emails.no_credentials", error=str(e))
        return {
            "errors": [{
                "node": "fetch_emails",
                "error_type": "FileNotFoundError",
                "message": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "retryable": False,
            }],
            "fetch_stats": {
                "total_in_window": 0, "already_seen": 0,
                "new_emails": 0, "recruitment_emails": 0,
                "hours": hours,
            },
            "current_node": "fetch_emails",
            "should_continue": False,
        }
    except Exception as e:
        logger.error("node.fetch_emails.error", error=str(e), error_type=type(e).__name__)
        return {
            "errors": [{
                "node": "fetch_emails",
                "error_type": type(e).__name__,
                "message": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "retryable": True,
            }],
            "fetch_stats": {
                "total_in_window": 0, "already_seen": 0,
                "new_emails": 0, "recruitment_emails": 0,
                "hours": hours,
            },
            "current_node": "fetch_emails",
            "should_continue": False,
        }

    all_emails        = result.get("emails", [])
    total_in_window   = result.get("total_in_window", len(all_emails))
    unread_count      = result.get("unread_count", 0)

    # Deduplicate against the database
    email_repo  = EmailRepository()
    new_emails  = []
    already_seen = 0

    for email_data in all_emails:
        if email_repo.exists(email_data["message_id"]):
            already_seen += 1
            logger.debug(
                "node.fetch_emails.skipping_known",
                message_id=email_data["message_id"],
            )
        else:
            new_emails.append(email_data)

    # Quick recruitment heuristic on new emails
    recruitment_emails = [e for e in new_emails if _looks_like_recruitment(e)]

    fetch_stats = {
        "total_in_window":   total_in_window,
        "unread_count":      unread_count,
        "already_seen":      already_seen,
        "new_emails":        len(new_emails),
        "recruitment_emails": len(recruitment_emails),
        "hours":             hours,
    }

    logger.info("node.fetch_emails.complete", **fetch_stats)

    if not new_emails:
        return {
            "emails": [],
            "fetch_stats": fetch_stats,
            "current_node": "fetch_emails",
            "should_continue": False,
        }

    # Set the first email as current for processing
    current = new_emails[0]

    return {
        "emails": new_emails,
        "current_email": current,
        "fetch_stats": fetch_stats,
        "current_node": "fetch_emails",
        "should_continue": True,
    }
