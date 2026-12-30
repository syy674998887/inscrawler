"""Download and patrol result payloads and messages."""

from __future__ import annotations

import inscrawler.diagnostics.console as diagnostics_console
import inscrawler.downloads.models as downloads_models


def _content_result(
    status,
    message,
    downloaded_count=0,
    *,
    patrol_mode=False,
    checked_count=0,
    already_downloaded_count=0,
    updates_found_count=0,
    download_failed_count=0,
    scope_completed_count=0,
    completion_reason=None,
    blocking_failure=False,
):
    result = {
        "status": status,
        "message": message,
        "downloaded_count": downloaded_count,
        "download_failed_count": download_failed_count,
    }
    if patrol_mode:
        unresolved_count = max(
            0,
            checked_count - already_downloaded_count - updates_found_count,
        )
        result.update(
            {
                "checked_count": checked_count,
                "already_downloaded_count": already_downloaded_count,
                "updates_found_count": updates_found_count,
                "unresolved_count": unresolved_count,
                "no_updates_confirmed": (
                    status == downloads_models.status_code.SUCCESS
                    and updates_found_count == 0
                    and unresolved_count == 0
                ),
            }
        )
    else:
        result["scope_completed_count"] = scope_completed_count
    if completion_reason:
        result["completion_reason"] = completion_reason
    if blocking_failure:
        result["blocking_failure"] = True
    return result


def _limit_reached(downloaded, media_request_cap):
    """The optional limit counts items: a post with all its files, or one story."""
    return media_request_cap is not None and downloaded >= media_request_cap


def _limit_result(target_username, downloaded, **details):
    message = f"Download limit reached for @{target_username}"
    diagnostics_console.print(message)
    return _content_result(
        downloads_models.status_code.SUCCESS,
        message,
        downloaded,
        completion_reason="media_request_cap",
        **details,
    )


def _patrol_content_message(
    target_username,
    kind,
    checked_count,
    already_downloaded_count,
    updates_found_count,
    downloaded_count,
    download_failed_count=0,
):
    if checked_count <= 0:
        return f"Patrol found no {kind} for @{target_username}"
    unresolved_count = max(0, checked_count - already_downloaded_count)
    if updates_found_count > 0:
        outcome = (
            f"found {updates_found_count} update(s), downloaded {downloaded_count}, "
            f"download failures {download_failed_count}"
        )
    elif unresolved_count:
        outcome = (
            f"{already_downloaded_count} already downloaded, "
            f"{unresolved_count} unresolved"
        )
    else:
        outcome = "no updates"
    return f"Patrol checked {checked_count} {kind} for @{target_username}: {outcome}"
