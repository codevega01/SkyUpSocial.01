from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import PostRecord, PostSubmission


def test_elapsed_schedule_is_readable_but_cannot_be_submitted():
    now = datetime.now(timezone.utc)
    data = dict(caption="Hello", platforms=["Facebook"], scheduled_at=now - timedelta(hours=1))
    with pytest.raises(ValidationError, match="future"):
        PostSubmission(**data)
    record = PostRecord(**data, id=uuid4(), status="posted", created_at=now - timedelta(days=1))
    assert record.scheduled_at == data["scheduled_at"]
