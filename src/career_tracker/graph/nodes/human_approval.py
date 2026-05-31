"""HumanApprovalNode — queues actions for human review.

This node creates approval queue entries and triggers a workflow
interrupt so the graph pauses until the human reviews the action.
No email is ever sent without explicit approval.
"""

from __future__ import annotations

import json

import structlog

from career_tracker.db.database import get_database
from career_tracker.db.repositories.event_repo import EventRepository
from career_tracker.models.approval import ApprovalAction, ApprovalStatus
from career_tracker.models.state import WorkflowState

logger = structlog.get_logger(__name__)


def human_approval_node(state: WorkflowState) -> dict:
    """Create an approval queue entry for the current draft.

    This node:
    1. Packages the draft reply (or other action) into an ApprovalAction.
    2. Persists it to the approval_queue table.
    3. Returns the approval as a pending item.

    The workflow is configured with ``interrupt_before=["human_approval"]``
    so LangGraph will pause execution here, allowing the human to review
    and approve/reject before the graph continues.
    """
    current_email = state.get("current_email")
    draft_reply = state.get("draft_reply")
    classification = state.get("classification")

    logger.info("node.human_approval.start")

    category = classification.get("category") if classification else None

    # Determine what action needs approval
    if draft_reply:
        action_type = "send_email"
        payload = {
            "draft": draft_reply,
            "classification": classification,
            "suggested_resume": state.get("suggested_resume"),
            "suggested_cover_letter": state.get("suggested_cover_letter"),
        }
    elif category in ("APPLY_JOB", "REPLY_RECRUITER") and not draft_reply:
        action_type = "send_email"
        payload = {
            "draft": None,
            "classification": classification,
            "suggested_resume": None,
            "suggested_cover_letter": None,
            "email_subject": current_email.get("subject", "") if current_email else "",
            "email_sender": current_email.get("sender", "") if current_email else "",
            "email_body": current_email.get("body_text", "") if current_email else "",
        }
    elif classification and category == "HUMAN_REVIEW":
        action_type = "review_classification"
        payload = {
            "email_subject": current_email.get("subject", "") if current_email else "",
            "email_sender": current_email.get("sender", "") if current_email else "",
            "email_body_preview": (current_email.get("body_text", "")[:500] if current_email else ""),
            "classification": classification,
        }
    else:
        action_type = "review_action"
        payload = {
            "classification": classification,
            "job_info": state.get("job_info"),
            "recruiter_info": state.get("recruiter_info"),
        }

    # Create the approval action
    action = ApprovalAction(
        action_type=action_type,
        payload=payload,
        related_email_id=current_email.get("message_id") if current_email else None,
    )

    # Persist to database
    try:
        db = get_database()
        db.execute_write(
            """INSERT INTO approval_queue
                (id, action_type, payload, status, related_email_id,
                 related_application_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                action.id,
                action.action_type,
                json.dumps(action.payload, default=str),
                action.status.value,
                action.related_email_id,
                action.related_application_id,
                action.created_at.isoformat(),
            ),
        )

        EventRepository().log(
            event_type="approval_queued",
            entity_type="approval",
            entity_id=action.id,
            data={"action_type": action_type, "email_id": action.related_email_id},
        )

        logger.info(
            "node.human_approval.queued",
            approval_id=action.id,
            action_type=action_type,
        )

    except Exception as e:
        logger.error("node.human_approval.db_error", error=str(e))

    return {
        "pending_approvals": [action.model_dump(mode="json")],
        "current_node": "human_approval",
    }
