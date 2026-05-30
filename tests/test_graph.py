"""Tests for the LangGraph workflow edges (routing logic)."""

from __future__ import annotations

import pytest

from career_tracker.graph.edges import (
    route_after_fetch,
    route_approval_decision,
    route_by_category,
)


class TestRouteByCategory:
    """Tests for the email classification routing edge."""

    def test_apply_job(self):
        state = {
            "classification": {"category": "APPLY_JOB", "confidence": 0.9},
            "should_continue": True,
        }
        assert route_by_category(state) == "extract_job_info"

    def test_reply_recruiter(self):
        state = {
            "classification": {"category": "REPLY_RECRUITER", "confidence": 0.85},
            "should_continue": True,
        }
        assert route_by_category(state) == "extract_recruiter_info"

    def test_interview(self):
        state = {
            "classification": {"category": "INTERVIEW", "confidence": 0.92},
            "should_continue": True,
        }
        assert route_by_category(state) == "interview"

    def test_rejection(self):
        state = {
            "classification": {"category": "REJECTION", "confidence": 0.88},
            "should_continue": True,
        }
        assert route_by_category(state) == "rejection"

    def test_ignore(self):
        state = {
            "classification": {"category": "IGNORE", "confidence": 0.95},
            "should_continue": True,
        }
        assert route_by_category(state) == "ignore"

    def test_human_review(self):
        state = {
            "classification": {"category": "HUMAN_REVIEW", "confidence": 0.4},
            "should_continue": True,
        }
        assert route_by_category(state) == "human_approval"

    def test_no_classification(self):
        state = {"classification": None, "should_continue": True}
        assert route_by_category(state) == "error_recovery"


class TestRouteAfterFetch:
    """Tests for the post-fetch routing edge."""

    def test_has_emails(self):
        state = {"emails": [{"message_id": "1"}], "should_continue": True}
        assert route_after_fetch(state) == "classify_email"

    def test_no_emails(self):
        state = {"emails": [], "should_continue": True}
        assert route_after_fetch(state) == "__end__"

    def test_should_not_continue(self):
        state = {"emails": [{"id": "1"}], "should_continue": False}
        assert route_after_fetch(state) == "__end__"


class TestRouteApprovalDecision:
    """Tests for the approval routing edge."""

    def test_approved_send_email(self):
        state = {
            "pending_approvals": [{
                "status": "APPROVED",
                "action_type": "send_email",
            }],
        }
        assert route_approval_decision(state) == "send_reply"

    def test_rejected(self):
        state = {
            "pending_approvals": [{
                "status": "REJECTED",
                "action_type": "send_email",
            }],
        }
        assert route_approval_decision(state) == "__end__"

    def test_no_approvals(self):
        state = {"pending_approvals": []}
        assert route_approval_decision(state) == "__end__"
