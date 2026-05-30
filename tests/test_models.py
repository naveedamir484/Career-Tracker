"""Tests for Pydantic data models."""

from __future__ import annotations

from datetime import datetime

import pytest

from career_tracker.models.email import (
    AttachmentInfo,
    DraftReply,
    EmailCategory,
    EmailClassification,
    EmailMessage,
)
from career_tracker.models.application import ApplicationStatus, JobApplication
from career_tracker.models.recruiter import Recruiter
from career_tracker.models.interview import Interview, InterviewStatus, InterviewType
from career_tracker.models.approval import ApprovalAction, ApprovalStatus


class TestEmailMessage:
    """Tests for EmailMessage model."""

    def test_create_minimal(self):
        email = EmailMessage(
            message_id="msg_001",
            thread_id="thread_001",
            sender="test@example.com",
        )
        assert email.message_id == "msg_001"
        assert email.subject == ""
        assert email.is_read is False

    def test_sender_email_extraction(self):
        email = EmailMessage(
            message_id="1",
            thread_id="1",
            sender='Jane Doe <jane@example.com>',
        )
        assert email.sender_email() == "jane@example.com"
        assert email.sender_name() == "Jane Doe"

    def test_sender_plain_email(self):
        email = EmailMessage(
            message_id="1",
            thread_id="1",
            sender="jane@example.com",
        )
        assert email.sender_email() == "jane@example.com"


class TestEmailClassification:
    """Tests for EmailClassification model."""

    def test_valid_classification(self):
        cls = EmailClassification(
            category=EmailCategory.REPLY_RECRUITER,
            confidence=0.95,
            reasoning="Recruiter outreach with job opportunity",
        )
        assert cls.category == EmailCategory.REPLY_RECRUITER
        assert cls.confidence == 0.95

    def test_confidence_bounds(self):
        with pytest.raises(Exception):
            EmailClassification(
                category=EmailCategory.IGNORE,
                confidence=1.5,
                reasoning="test",
            )

    def test_json_serialization(self):
        cls = EmailClassification(
            category=EmailCategory.INTERVIEW,
            confidence=0.88,
            reasoning="Contains scheduling details",
        )
        data = cls.model_dump(mode="json")
        assert data["category"] == "INTERVIEW"
        assert data["confidence"] == 0.88


class TestJobApplication:
    """Tests for JobApplication model."""

    def test_create_with_defaults(self):
        app = JobApplication(company="TechCorp", role="SWE")
        assert app.status == ApplicationStatus.DISCOVERED
        assert app.id  # UUID should be generated

    def test_mark_applied(self):
        app = JobApplication(company="TechCorp", role="SWE")
        app.mark_applied()
        assert app.status == ApplicationStatus.APPLIED
        assert app.applied_at is not None

    def test_mark_rejected(self):
        app = JobApplication(company="TechCorp", role="SWE")
        app.mark_rejected()
        assert app.status == ApplicationStatus.REJECTED


class TestApprovalAction:
    """Tests for ApprovalAction model."""

    def test_create_pending(self):
        action = ApprovalAction(
            action_type="send_email",
            payload={"to": "recruiter@example.com"},
        )
        assert action.status == ApprovalStatus.PENDING_APPROVAL
        assert action.is_pending

    def test_approve(self):
        action = ApprovalAction(
            action_type="send_email",
            payload={"body": "test"},
        )
        action.approve(notes="Looks good")
        assert action.status == ApprovalStatus.APPROVED
        assert action.reviewed_at is not None
        assert not action.is_pending

    def test_reject(self):
        action = ApprovalAction(
            action_type="send_email",
            payload={"body": "test"},
        )
        action.reject(notes="Tone is wrong")
        assert action.status == ApprovalStatus.REJECTED


class TestRecruiter:
    """Tests for Recruiter model."""

    def test_record_interaction(self):
        recruiter = Recruiter(name="Jane", email="jane@co.com")
        recruiter.record_interaction()
        assert recruiter.interaction_count == 1
        assert recruiter.last_contact_date is not None


class TestInterview:
    """Tests for Interview model."""

    def test_mark_completed(self):
        interview = Interview(
            application_id="app_001",
            interview_type=InterviewType.TECHNICAL,
        )
        interview.mark_completed(notes="Went well")
        assert interview.status == InterviewStatus.COMPLETED
        assert interview.notes == "Went well"
