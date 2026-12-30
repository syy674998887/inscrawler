"""Dispatch task-result notifications to configured channels."""

from __future__ import annotations

import threading
from functools import partial

import requests

import inscrawler.diagnostics.console as diagnostics_console
import inscrawler.downloads.runtime as downloads_runtime


def notify(message, *, background=False, task=None):
    # Capture recipients before dispatch: the GUI may start another task while
    # a background notification is still waiting to run.
    runtime = downloads_runtime.runtime
    if task is None:
        channel, webhook = runtime.notification_type, runtime.webhook
        token, chat_id = runtime.telegram_bot_token, runtime.telegram_chat_id
    else:
        channel, webhook = task["notification"], task.get("webhook")
        token, chat_id = task.get("telegram_bot_token"), task.get("telegram_chat_id")

    if channel == "system":
        send = partial(_notify_system, message, runtime.system_notification_callback)
    elif channel == "discord" and webhook:
        send = partial(_notify_discord, message, webhook)
    elif channel == "telegram" and token and chat_id:
        send = partial(_notify_telegram, message, token, chat_id)
    else:
        # A channel whose recipient is not filled in counts as no channel.
        return None

    if not background:
        return send()
    try:
        worker = threading.Thread(target=send, name="inscrawler-notify", daemon=True)
        worker.start()
        return worker
    except RuntimeError as e:
        diagnostics_console.print(f"Failed to start notification: {type(e).__name__}")
        return None


def _notify_system(message, callback):
    if not callable(callback):
        diagnostics_console.print("System notification callback not configured")
        return
    try:
        callback(str(message))
    except Exception as e:
        diagnostics_console.print(f"Failed to request system notification: {e}")


def _notify_discord(message, webhook):
    try:
        response = requests.post(
            webhook,
            json={"username": "inscrawler", "content": message},
            timeout=10,
        )
        response.raise_for_status()
        diagnostics_console.print("Discord notification sent successfully")
    except Exception as e:
        error = type(e).__name__
        if isinstance(e, requests.HTTPError) and e.response is not None:
            error += f" (HTTP {e.response.status_code})"
        diagnostics_console.print(f"Failed to send Discord notification: {error}")


def _notify_telegram(message, bot_token, chat_id):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        response = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": f"[inscrawler] {message}",
            },
            timeout=10,
        )
        response.raise_for_status()
        diagnostics_console.print("Telegram notification sent successfully")
    except Exception as e:
        error = type(e).__name__
        if isinstance(e, requests.HTTPError) and e.response is not None:
            error += f" (HTTP {e.response.status_code})"
        diagnostics_console.print(f"Failed to send Telegram notification: {error}")
