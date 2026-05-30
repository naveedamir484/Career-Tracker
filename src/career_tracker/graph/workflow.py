"""LangGraph workflow definition and compilation.

Assembles all nodes and edges into a compiled StateGraph with
SQLite-backed checkpointing and human-in-the-loop interrupts.

Usage::

    from career_tracker.graph.workflow import build_workflow, run_workflow

    # Build the graph once
    workflow = build_workflow()

    # Run a processing cycle
    result = run_workflow(workflow, thread_id="main")
"""

from __future__ import annotations

from pathlib import Path

import structlog
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from career_tracker.config import get_settings
from career_tracker.graph.edges import (
    route_after_fetch,
    route_approval_decision,
    route_by_category,
)
from career_tracker.graph.nodes.classify_email import classify_email_node
from career_tracker.graph.nodes.draft_reply import draft_reply_node
from career_tracker.graph.nodes.error_recovery import error_recovery_node
from career_tracker.graph.nodes.extract_job_info import extract_job_info_node
from career_tracker.graph.nodes.extract_recruiter_info import extract_recruiter_info_node
from career_tracker.graph.nodes.fetch_emails import fetch_emails_node
from career_tracker.graph.nodes.human_approval import human_approval_node
from career_tracker.graph.nodes.ignore import ignore_node
from career_tracker.graph.nodes.interview import interview_node
from career_tracker.graph.nodes.rejection import rejection_node
from career_tracker.graph.nodes.send_reply import send_reply_node
from career_tracker.graph.nodes.store_application import store_application_node
from career_tracker.models.state import WorkflowState

logger = structlog.get_logger(__name__)


def build_workflow() -> CompiledStateGraph:
    """Build and compile the full Career Tracker workflow graph.

    Returns a compiled graph with:
    - SQLite checkpointing for persistence across restarts
    - interrupt_before on human_approval for human-in-the-loop
    - All 12 nodes wired with conditional routing
    """
    graph = StateGraph(WorkflowState)

    # ── Register all nodes ───────────────────────────────────────────────
    graph.add_node("fetch_emails", fetch_emails_node)
    graph.add_node("classify_email", classify_email_node)
    graph.add_node("extract_job_info", extract_job_info_node)
    graph.add_node("extract_recruiter_info", extract_recruiter_info_node)
    graph.add_node("draft_reply", draft_reply_node)
    graph.add_node("store_application", store_application_node)
    graph.add_node("human_approval", human_approval_node)
    graph.add_node("send_reply", send_reply_node)
    graph.add_node("interview", interview_node)
    graph.add_node("rejection", rejection_node)
    graph.add_node("ignore", ignore_node)
    graph.add_node("error_recovery", error_recovery_node)

    # ── Entry point ──────────────────────────────────────────────────────
    graph.set_entry_point("fetch_emails")

    # ── Edge: fetch_emails → classify or end ─────────────────────────────
    graph.add_conditional_edges(
        "fetch_emails",
        route_after_fetch,
        {
            "classify_email": "classify_email",
            "__end__": END,
        },
    )

    # ── Edge: classify → route by category ───────────────────────────────
    graph.add_conditional_edges(
        "classify_email",
        route_by_category,
        {
            "extract_job_info": "extract_job_info",
            "extract_recruiter_info": "extract_recruiter_info",
            "interview": "interview",
            "rejection": "rejection",
            "ignore": "ignore",
            "human_approval": "human_approval",
            "error_recovery": "error_recovery",
        },
    )

    # ── Extraction → Draft Reply ─────────────────────────────────────────
    graph.add_edge("extract_job_info", "draft_reply")
    graph.add_edge("extract_recruiter_info", "draft_reply")

    # ── Draft Reply → Store Application → Human Approval ─────────────────
    graph.add_edge("draft_reply", "store_application")
    graph.add_edge("store_application", "human_approval")

    # ── Interview / Rejection → Store Application ────────────────────────
    graph.add_edge("interview", "store_application")
    graph.add_edge("rejection", END)

    # ── Ignore → End ─────────────────────────────────────────────────────
    graph.add_edge("ignore", END)

    # ── Human Approval → route to send or end ────────────────────────────
    graph.add_conditional_edges(
        "human_approval",
        route_approval_decision,
        {
            "send_reply": "send_reply",
            "__end__": END,
        },
    )

    # ── Send Reply → End ─────────────────────────────────────────────────
    graph.add_edge("send_reply", END)

    # ── Error Recovery → End ─────────────────────────────────────────────
    graph.add_edge("error_recovery", END)

    # ── Compile with checkpointing ───────────────────────────────────────
    settings = get_settings()
    checkpoint_path = settings.resolve_path(settings.db_path)
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    checkpointer = SqliteSaver.from_conn_string(str(checkpoint_path))

    compiled = graph.compile(
        checkpointer=checkpointer,
        interrupt_before=["human_approval"],  # Pause for human review
    )

    logger.info(
        "workflow.compiled",
        nodes=list(graph.nodes.keys()),
        checkpoint_path=str(checkpoint_path),
    )

    return compiled


def run_workflow(
    workflow: CompiledStateGraph,
    thread_id: str = "main",
    initial_state: dict | None = None,
) -> dict:
    """Execute a single cycle of the workflow.

    Args:
        workflow: The compiled LangGraph workflow.
        thread_id: Thread ID for checkpointing (allows multiple parallel sessions).
        initial_state: Optional initial state overrides.

    Returns:
        The final workflow state after execution (or interruption).
    """
    config = {"configurable": {"thread_id": thread_id}}

    state = initial_state or {
        "emails": [],
        "current_email": None,
        "classification": None,
        "job_info": None,
        "recruiter_info": None,
        "interview_info": None,
        "draft_reply": None,
        "suggested_resume": None,
        "suggested_cover_letter": None,
        "pending_approvals": [],
        "processed_email_ids": [],
        "errors": [],
        "current_node": "start",
        "retry_count": 0,
        "should_continue": True,
    }

    logger.info("workflow.run.start", thread_id=thread_id)

    result = None
    for event in workflow.stream(state, config):
        # Each event is a dict of {node_name: state_update}
        for node_name, update in event.items():
            logger.debug("workflow.run.node_complete", node=node_name)
            result = update

    logger.info("workflow.run.complete", thread_id=thread_id)
    return result or state


def resume_workflow(
    workflow: CompiledStateGraph,
    thread_id: str = "main",
    approval_update: dict | None = None,
) -> dict:
    """Resume a workflow that was interrupted at human_approval.

    Args:
        workflow: The compiled LangGraph workflow.
        thread_id: The same thread_id used in the original run.
        approval_update: State update with the approval decision.

    Returns:
        The final workflow state after resumption.
    """
    config = {"configurable": {"thread_id": thread_id}}

    logger.info("workflow.resume", thread_id=thread_id)

    # Pass None to resume from the checkpoint
    result = None
    for event in workflow.stream(approval_update, config):
        for node_name, update in event.items():
            logger.debug("workflow.resume.node_complete", node=node_name)
            result = update

    logger.info("workflow.resume.complete", thread_id=thread_id)
    return result or {}
