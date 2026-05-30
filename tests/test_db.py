"""Tests for database repositories."""

from __future__ import annotations

import pytest

from career_tracker.db.database import DatabaseManager
from career_tracker.db.repositories import (
    ApplicationRepository,
    EmailRepository,
    EventRepository,
    RecruiterRepository,
)
from career_tracker.models.application import ApplicationStatus, JobApplication
from career_tracker.models.email import EmailCategory, EmailClassification, EmailMessage
from career_tracker.models.recruiter import Recruiter


class TestApplicationRepository:
    """Tests for ApplicationRepository CRUD operations."""

    def test_create_and_get(self, initialized_db):
        repo = ApplicationRepository(db=initialized_db)
        app = JobApplication(company="TestCorp", role="Engineer")
        created = repo.create(app)

        fetched = repo.get_by_id(created.id)
        assert fetched is not None
        assert fetched.company == "TestCorp"
        assert fetched.role == "Engineer"
        assert fetched.status == ApplicationStatus.DISCOVERED

    def test_update_status(self, initialized_db):
        repo = ApplicationRepository(db=initialized_db)
        app = repo.create(JobApplication(company="Co", role="Dev"))

        repo.update_status(app.id, ApplicationStatus.APPLIED)
        updated = repo.get_by_id(app.id)
        assert updated.status == ApplicationStatus.APPLIED

    def test_get_by_company(self, initialized_db):
        repo = ApplicationRepository(db=initialized_db)
        repo.create(JobApplication(company="Google", role="SWE"))
        repo.create(JobApplication(company="Google", role="PM"))
        repo.create(JobApplication(company="Meta", role="SWE"))

        results = repo.get_by_company("Google")
        assert len(results) == 2

    def test_get_by_status(self, initialized_db):
        repo = ApplicationRepository(db=initialized_db)
        repo.create(JobApplication(company="A", role="R", status=ApplicationStatus.APPLIED))
        repo.create(JobApplication(company="B", role="R", status=ApplicationStatus.REJECTED))
        repo.create(JobApplication(company="C", role="R", status=ApplicationStatus.APPLIED))

        applied = repo.get_by_status(ApplicationStatus.APPLIED)
        assert len(applied) == 2

    def test_delete(self, initialized_db):
        repo = ApplicationRepository(db=initialized_db)
        app = repo.create(JobApplication(company="Del", role="X"))
        repo.delete(app.id)
        assert repo.get_by_id(app.id) is None


class TestRecruiterRepository:
    """Tests for RecruiterRepository with upsert logic."""

    def test_create_and_get(self, initialized_db):
        repo = RecruiterRepository(db=initialized_db)
        recruiter = Recruiter(name="Jane", email="jane@co.com", company="Co")
        created = repo.create(recruiter)

        fetched = repo.get_by_email("jane@co.com")
        assert fetched is not None
        assert fetched.name == "Jane"

    def test_upsert_updates_existing(self, initialized_db):
        repo = RecruiterRepository(db=initialized_db)
        r1 = Recruiter(name="Jane", email="jane@co.com", company="OldCo")
        repo.create(r1)

        r2 = Recruiter(name="Jane Doe", email="jane@co.com", company="NewCo")
        result = repo.upsert_by_email(r2)

        assert result.company == "NewCo"
        assert result.interaction_count >= 1  # Incremented


class TestEmailRepository:
    """Tests for EmailRepository."""

    def test_create_and_exists(self, initialized_db):
        repo = EmailRepository(db=initialized_db)
        email = EmailMessage(
            message_id="msg_001",
            thread_id="thread_001",
            sender="test@example.com",
            subject="Test",
        )
        repo.create(email)
        assert repo.exists("msg_001")
        assert not repo.exists("msg_999")


class TestEventRepository:
    """Tests for EventRepository (audit logging)."""

    def test_log_and_retrieve(self, initialized_db):
        repo = EventRepository(db=initialized_db)
        event_id = repo.log(
            event_type="test_event",
            entity_type="test",
            entity_id="test_001",
            data={"key": "value"},
        )
        assert event_id > 0

        events = repo.get_by_entity("test", "test_001")
        assert len(events) == 1
        assert events[0]["event_type"] == "test_event"

    def test_timeline(self, initialized_db):
        repo = EventRepository(db=initialized_db)
        repo.log("event_1", "app", "app_001", {"step": 1})
        repo.log("event_2", "app", "app_001", {"step": 2})
        repo.log("event_3", "app", "app_001", {"step": 3})

        timeline = repo.get_timeline("app", "app_001")
        assert len(timeline) == 3
        # Should be in chronological order
        assert timeline[0]["event_type"] == "event_1"
        assert timeline[2]["event_type"] == "event_3"
