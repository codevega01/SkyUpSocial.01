"""Worker integration tests use a disposable, migrated PostgreSQL database."""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import AuthIdentity
from app.models import Post, Publication, Tenant
from app.routes.posts import confirm_manual_publication
from app.services import publishing


@pytest.mark.skipif(not os.getenv("PILOT_TEST_URL"), reason="requires disposable PostgreSQL")
def test_manual_delivery(monkeypatch):
    engine = create_engine(os.environ["PILOT_TEST_URL"])
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(publishing, "SessionLocal", sessions)
    with sessions() as db:
        tenant = Tenant(name="Test", slug=str(uuid4()))
        db.add(tenant)
        db.flush()
        owner = AuthIdentity(user_id=uuid4(), tenant_id=tenant.id, role="owner")
        post = Post(tenant_id=tenant.id, platforms=["WhatsApp Business", "TikTok"])
        db.add(post)
        db.flush()
        wa = Publication(post_id=post.id, platform="WhatsApp Business")
        draft = Publication(post_id=post.id, platform="TikTok", status="draft_sent")
        db.add_all([wa, draft])
        db.commit()

        monkeypatch.setenv("PUBLISHING_ENABLED", "true")
        asyncio.run(publishing.publish_delivery(wa.id))
        post.status = "approved"
        post.scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)
        db.commit()
        asyncio.run(publishing.publish_delivery(wa.id))
        post.scheduled_at = None
        db.commit()
        monkeypatch.setenv("PUBLISHING_ENABLED", "false")
        assert publishing.run_due_posts() == 0
        asyncio.run(publishing.publish_delivery(wa.id))
        db.refresh(wa)
        assert wa.attempts == 0
        monkeypatch.setenv("PUBLISHING_ENABLED", "true")
        assert publishing.run_due_posts() == 1
        assert publishing.run_due_posts() == 0
        db.refresh(wa)
        assert wa.status == "manual_required" and wa.attempts == 1
        for role, workspace, code in [("member", tenant.id, 403), ("owner", uuid4(), 404)]:
            with pytest.raises(HTTPException) as exc:
                confirm_manual_publication(post.id, wa.id, db, AuthIdentity(uuid4(), workspace, role))
            assert exc.value.status_code == code
        confirm_manual_publication(post.id, wa.id, db, owner)
        db.refresh(post)
        assert post.status == "approved"
        with pytest.raises(HTTPException) as exc:
            confirm_manual_publication(post.id, wa.id, db, owner)
        assert exc.value.status_code == 409
        confirm_manual_publication(post.id, draft.id, db, owner)
        db.refresh(post)
        assert post.status == "posted"
    engine.dispose()
