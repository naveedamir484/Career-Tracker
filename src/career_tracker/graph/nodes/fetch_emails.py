"""FetchEmailsNode — fetches unread emails from Gmail via MCP.

This is the entry point of the workflow. It calls the Gmail MCP server
to list unread emails and hydrates them into the workflow state.
"""

from __future__ import annotations

from datetime import datetime

import structlog

from career_tracker.models.state import WorkflowState
from career_tracker.mcp_servers.gmail_server import list_unread_emails
from career_tracker.db.repositories.email_repo import EmailRepository

logger = structlog.get_logger(__name__)


def fetch_emails_node(state: WorkflowState) -> dict:
    """Fetch unread emails from Gmail and add new ones to state.

    Skips emails that have already been processed (exist in DB).
    Sets up the processing pipeline for new emails.
    """
    logger.info("node.fetch_emails.start")

    try:
        raw_emails = list_unread_emails(max_results=20)
    except FileNotFoundError as e:
        logger.error("node.fetch_emails.no_credentials", error=str(e))
        return {
            "errors": [{
                "node": "fetch_emails",
                "error_type": "FileNotFoundError",
                "message": str(e),
                "timestamp": datetime.utcnow().isoformat(),
                "retryable": False,
            }],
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
                "timestamp": datetime.utcnow().isoformat(),
                "retryable": True,
            }],
            "current_node": "fetch_emails",
            "should_continue": False,
        }

    if not raw_emails:
        logger.info("node.fetch_emails.no_new_emails")
        return {
            "emails": [],
            "current_node": "fetch_emails",
            "should_continue": False,
        }

    # Filter out already-processed emails
    email_repo = EmailRepository()
    new_emails = []
    for email_data in raw_emails:
        if not email_repo.exists(email_data["message_id"]):
            new_emails.append(email_data)
        else:
            logger.debug(
                "node.fetch_emails.skipping_known",
                message_id=email_data["message_id"],
            )

    if not new_emails:
        logger.info("node.fetch_emails.all_known")
        return {
            "emails": [],
            "current_node": "fetch_emails",
            "should_continue": False,
        }

    # Set the first email as current for processing
    current = new_emails[0]

    logger.info(
        "node.fetch_emails.complete",
        total_fetched=len(raw_emails),
        new_emails=len(new_emails),
    )

    return {
        "emails": new_emails,
        "current_email": current,
        "current_node": "fetch_emails",
        "should_continue": True,
    }
