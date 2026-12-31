"""Serial Story scopes, strict quality, and resume-free patrol checks."""

from __future__ import annotations

import os

import inscrawler.diagnostics.console as diagnostics_console
import inscrawler.diagnostics.risk as diagnostics_risk
import inscrawler.downloads.accounts as downloads_accounts
import inscrawler.downloads.control as downloads_control
import inscrawler.downloads.errors as downloads_errors
import inscrawler.downloads.events as downloads_events
import inscrawler.downloads.files as downloads_files
import inscrawler.downloads.models as downloads_models
import inscrawler.downloads.results as downloads_results
import inscrawler.downloads.runtime as downloads_runtime
import inscrawler.downloads.transfer as downloads_transfer
import inscrawler.instagram.hotfixes as instagram_hotfixes
import inscrawler.instagram.media as instagram_media
import inscrawler.instagram.session as instagram_session


def download_stories(
    target_username,
    *,
    patrol_mode=False,
    media_request_cap=None,
):
    patrol_mode = bool(patrol_mode)
    downloaded = checked = already_downloaded = updates_found = 0
    download_failed = 0
    expired_web_only_count = 0
    iphone_media_ids = None
    L = instagram_session.get_loader()
    if L is None:
        return downloads_results._content_result(
            **downloads_errors._err_for_unavailable_client(), patrol_mode=patrol_mode
        )

    try:
        profile, failure = downloads_accounts.open_account(L, target_username)
        if failure is not None:
            return downloads_results._content_result(*failure, patrol_mode=patrol_mode)

        save_folder = downloads_files.build_save_path(target_username, "stories")
        os.makedirs(save_folder, exist_ok=True)

        try:
            with downloads_runtime.runtime.api_lock:
                downloads_events.emit_content_phase_status("stories", "fetch")
                downloads_control.delay("request")
                diagnostics_risk._risk_api("story_web")
                stories = instagram_hotfixes.get_target_stories(L, profile)
                try:
                    if not stories:
                        items = ()
                    elif patrol_mode:
                        # Stories have one current reel rather than a pageable
                        # detection window.  Patrol consumes this iterator to
                        # exhaustion and applies no item/page depth.
                        items = iter(stories[0].get_items())
                    else:
                        # Ordinary downloads build an eager snapshot. Check
                        # the iPhone reel first to distinguish expired Web items.
                        iphone_reel_absent = False
                        if downloads_runtime.runtime.iphone_support_enabled:
                            diagnostics_risk._risk_api("story_iphone")
                            iphone_reel_absent = (
                                instagram_media._load_story_iphone_reel(stories[0])
                            )
                        items = list(stories[0].get_items())
                        if downloads_runtime.runtime.iphone_support_enabled:
                            iphone_media_ids = instagram_media._story_iphone_media_ids(
                                stories[0]
                            )
                        if iphone_reel_absent:
                            unexpired = (
                                instagram_media._story_items_not_confirmed_expired(
                                    items
                                )
                            )
                            if unexpired:
                                raise downloads_models.IPhoneQualityUnavailable(
                                    f"iPhone reels_media returned no Story reel; "
                                    f"{unexpired} of {len(items)} Web item(s) are "
                                    f"not confirmed expired"
                                )
                            with diagnostics_console._log_as("fetch"):
                                diagnostics_console.print(
                                    f"No current iPhone Story reel for "
                                    f"@{target_username}; all {len(items)} Web "
                                    f"item(s) have expired"
                                )
                except downloads_models.DownloadStopRequested:
                    raise
                except Exception as e:
                    if downloads_runtime.runtime.iphone_support_enabled:
                        raise downloads_models.IPhoneQualityUnavailable(
                            f"iPhone quality unavailable: {e}"
                        ) from e
                    raise
        except downloads_models.DownloadStopRequested:
            raise
        except Exception as e:
            s = downloads_errors.handle_error(e)
            return downloads_results._content_result(
                s,
                f"Error fetching stories for @{target_username}: {e}",
                patrol_mode=patrol_mode,
            )

        download_error = None
        item_index = 0
        while stories and (patrol_mode or item_index < len(items)):
            downloads_control.wait_if_paused()
            try:
                if patrol_mode:
                    with downloads_runtime.runtime.api_lock:
                        item = next(items)
                else:
                    item = items[item_index]
                    item_index += 1
            except StopIteration:
                break
            except downloads_models.DownloadStopRequested:
                raise
            except Exception as e:
                diagnostics_console.print(f"Fetch aborted by {type(e).__name__}")
                if downloads_runtime.runtime.iphone_support_enabled:
                    # Keep the cause: a checkpoint or logout is not a quality failure.
                    cause = e
                    e = downloads_models.IPhoneQualityUnavailable(
                        f"iPhone quality unavailable: {cause}"
                    )
                    e.__cause__ = cause
                s = downloads_errors.handle_error(e)
                download_error = (
                    s,
                    f"Error fetching stories for @{target_username}: {e}",
                )
                break
            if not patrol_mode and downloads_runtime.runtime.iphone_support_enabled:
                web_only = instagram_media._storyitem_web_only_info(
                    item, iphone_media_ids
                )
                if web_only is not None:
                    desc = instagram_media._media_desc(item, "story item")
                    source_counts = (
                        f"Web items={len(items)}, iPhone items={len(iphone_media_ids)}"
                    )
                    expires_at = instagram_media._utc_log_timestamp(
                        web_only["expires_at"]
                    )
                    observed_at = instagram_media._utc_log_timestamp(
                        web_only["observed_at"]
                    )
                    if web_only["is_expired"]:
                        expired_web_only_count += 1
                        with diagnostics_console._log_as("fetch"):
                            diagnostics_console.print(
                                f"Skipping expired Web-only story {desc} for "
                                f"@{target_username}: media_id={web_only['media_id']}; "
                                f"expired_at={expires_at}; observed_at={observed_at}; "
                                f"no matching iPhone media ({source_counts})"
                            )
                        continue
                    with diagnostics_console._log_as("fetch"):
                        diagnostics_console.print(
                            f"Story Web/iPhone mismatch for {desc} at "
                            f"@{target_username}: media_id={web_only['media_id']}; "
                            f"expired_at={expires_at}; observed_at={observed_at}; "
                            f"item is not confirmed expired, so strict iPhone "
                            f"quality handling remains enabled ({source_counts})"
                        )
            checked += 1
            downloads_events.emit_content_phase_status("stories", "prepare")
            paths = downloads_files.generate_filenames_storyitem(item, save_folder)
            if not paths:
                if not patrol_mode:
                    download_failed += 1
                    download_error = (
                        downloads_models.status_code.FAILED,
                        f"Failed to generate a filename for a story item from "
                        f"@{target_username}",
                    )
                    break
                continue
            if downloads_files.is_already_downloaded(paths):
                if patrol_mode:
                    already_downloaded += 1
                continue
            if patrol_mode:
                updates_found += 1
            downloads_control.wait_if_paused()
            with (
                downloads_runtime.runtime.api_lock,
                diagnostics_console._log_as("download"),
            ):
                try:
                    if downloads_transfer.download_storyitem_to_paths(
                        L,
                        item,
                        paths,
                        download_category="stories",
                    ):
                        downloaded += 1
                        downloads_events._emit_item_completed(
                            downloads_events._item_completed_detail(item, "stories")
                        )
                    else:
                        download_failed += 1
                        if not patrol_mode:
                            download_error = (
                                downloads_models.status_code.FAILED,
                                f"Failed to download a story item for @{target_username}",
                            )
                except downloads_models.DownloadStopRequested:
                    raise
                except Exception as e:
                    download_failed += 1
                    s = downloads_errors.handle_error(e)
                    download_error = (
                        s,
                        f"Error downloading stories for @{target_username}: {e}",
                    )
                    diagnostics_console.print(f"Download aborted by {type(e).__name__}")

                if patrol_mode or item_index < len(items):
                    if (
                        not patrol_mode
                        and download_error is None
                        and downloads_results._limit_reached(
                            downloaded, media_request_cap
                        )
                    ):
                        return downloads_results._limit_result(
                            target_username, downloaded
                        )
                    if (
                        download_error is None
                        or download_error[0]
                        not in downloads_models._QUEUE_BLOCKING_STATUSES
                    ):
                        downloads_control.delay("request")
            if download_error is not None:
                break

        if expired_web_only_count:
            with diagnostics_console._log_as("fetch"):
                diagnostics_console.print(
                    f"Skipped {expired_web_only_count} expired Web-only "
                    f"story item(s) for @{target_username}; these items were "
                    f"not counted as failures"
                )
        if download_error is not None:
            return downloads_results._content_result(
                download_error[0],
                download_error[1],
                downloaded,
                patrol_mode=patrol_mode,
                checked_count=checked,
                already_downloaded_count=already_downloaded,
                updates_found_count=updates_found,
                download_failed_count=download_failed,
            )

        if patrol_mode:
            message = downloads_results._patrol_content_message(
                target_username,
                "stories",
                checked,
                already_downloaded,
                updates_found,
                downloaded,
                download_failed,
            )
        else:
            downloads_events._emit_scope_completed(
                {
                    "scope_unit": "full",
                    "download_category": "stories",
                    "item_count": checked,
                    "scope_completed_count": 1,
                }
            )
            message = (
                f"Downloaded {downloaded} new stories for @{target_username}"
                if stories
                else f"No stories found for @{target_username}"
            )
        return downloads_results._content_result(
            downloads_models.status_code.FAILED
            if download_failed
            else downloads_models.status_code.SUCCESS,
            message,
            downloaded,
            patrol_mode=patrol_mode,
            checked_count=checked,
            already_downloaded_count=already_downloaded,
            updates_found_count=updates_found,
            download_failed_count=download_failed,
            scope_completed_count=1,
        )
    except downloads_models.DownloadStopRequested as e:
        if patrol_mode:
            return downloads_results._content_result(
                downloads_models.status_code.STOPPED,
                f"Patrol stopped while checking @{target_username}",
                downloaded,
                patrol_mode=True,
                checked_count=checked,
                already_downloaded_count=already_downloaded,
                updates_found_count=updates_found,
                download_failed_count=download_failed,
            )
        e.downloaded_count = downloaded
        e.scope_completed_count = 0
        raise
    finally:
        downloads_events.emit_download_status("idle")
