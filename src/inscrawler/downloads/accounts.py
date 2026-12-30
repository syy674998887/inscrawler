"""Open a target account before its media is read."""

from __future__ import annotations

import inscrawler.downloads.avatar as downloads_avatar
import inscrawler.downloads.models as downloads_models
import inscrawler.instagram.profile as instagram_profile


def open_account(L, target_username):
    """Return (profile, None), or (None, (status, message)) without access.

    The optional profile-picture check reuses the profile fetched here.
    """
    profile = instagram_profile.resolve_profile(L, target_username)
    if profile is None:
        return None, (
            downloads_models.status_code.USER_NOT_FOUND,
            f"Account @{target_username} does not exist",
        )
    denied = instagram_profile._ensure_accessible(L, profile)
    if denied:
        return None, (
            denied,
            f"Cannot access @{target_username}: "
            "the account is private or has blocked you",
        )
    downloads_avatar.sync_profile_picture_best_effort(L, profile, target_username)
    return profile, None
