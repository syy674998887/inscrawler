"""Download outcomes, control exceptions, and immutable prepared media."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime


class status_code:
    SUCCESS = "success"
    FAILED = "failed"
    AUTHORIZATION_REQUIRED = "authorization_required"
    RATE_LIMITED = "rate_limited"
    USER_NOT_FOUND = "user_not_found"
    IPHONE_QUALITY_UNAVAILABLE = "iphone_quality_unavailable"
    STOPPED = "stopped"


# The next task would fail the same way, so these results pause the whole queue.
_QUEUE_BLOCKING_STATUSES = (
    status_code.AUTHORIZATION_REQUIRED,
    status_code.RATE_LIMITED,
    status_code.IPHONE_QUALITY_UNAVAILABLE,
)


class DownloadStopRequested(Exception):
    pass


class IPhoneQualityUnavailable(Exception):
    pass


_PROFILE_PICTURE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


_RESUMABLE_MEDIA_TYPES = ("posts", "reels", "tagged")


_PATROL_MEDIA_TYPES = (
    "posts",
    "reels",
    "tagged",
    "stories",
    "highlights",
)


@dataclass(frozen=True, slots=True)
class PreparedFile:
    """Immutable input for a complete media-file transfer."""

    url: str
    path: str | os.PathLike
    mtime: datetime
    source: str = "standard"
    media_kind: str | None = None
    desc: str = "media"
