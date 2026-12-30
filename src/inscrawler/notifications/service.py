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
        payload = {"username": "inscrawler", "content": message}
        send = partial(_post, "Discord", webhook, payload)
    elif channel == "telegram" and token and chat_id:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {"chat_id": chat_id, "text": f"[inscrawler] {message}"}
        send = partial(_post, "Telegram", url, payload)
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
        diagnostics_console.print(f"Failed to send notification: {type(e).__name__}")
        return None


def _notify_system(message, callback):
    if not callable(callback):
        diagnostics_console.print("System notifications are not available")
        return
    try:
        callback(str(message))
    except Exception as e:
        diagnostics_console.print(f"Failed to send System notification: {e}")


def _post(channel, url, payload):
    """Send one message; never log the URL, which holds the recipient's secret."""
    try:
        response = requests.post(url, json=payload, timeout=10)
        response.raise_for_status()
        diagnostics_console.print(f"{channel} notification sent")
    except Exception as e:
        error = type(e).__name__
        if isinstance(e, requests.HTTPError) and e.response is not None:
            error += f" (HTTP {e.response.status_code})"
        diagnostics_console.print(f"Failed to send {channel} notification: {error}")
