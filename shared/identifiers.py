"""Independent value factories shared by services, not database models."""

import uuid
from datetime import UTC, datetime


def new_id():
    return str(uuid.uuid4())


def utcnow():
    return datetime.now(UTC)
