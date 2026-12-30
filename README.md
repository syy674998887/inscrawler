# inscrawler

[![Python 3.13+](https://img.shields.io/badge/Python-3.13%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Windows 10 1809+](https://img.shields.io/badge/Windows-10%201809%2B-0078D6)](#quick-start)
[![MIT License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

**English** · [简体中文](README.zh-CN.md)

inscrawler is a Windows desktop app for downloading Instagram posts, Reels, tagged posts, Stories, and Highlights. **Auto Patrol** checks selected accounts in one pass and downloads media missing from your collection.

## Quick start

On Windows x64, download and run `inscrawler-<version>-win64-setup.exe`, then open **inscrawler** from the Start menu. Setup includes Python and Qt and installs for your Windows account. [GitHub Releases](https://github.com/syy674998887/inscrawler/releases)

To run from source, open PowerShell in the project folder. These commands use Python 3.13+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```powershell
uv sync --locked
uv run --no-sync inscrawler
```

Run `uv sync --locked` for initial setup or when updating dependencies. For everyday use, `uv run --no-sync inscrawler` or `.\.venv\Scripts\python.exe -m inscrawler` keeps the existing environment.

1. In **Login Settings**, enter your Instagram username. Paste the `Cookie` header value from a logged-in browser or the contents of a Netscape `cookies.txt` export, then click **Save Settings**. **User-Agent** is optional.
2. Under **Download Task**, enter the target account, choose a media type, and click **Add Task**.
3. Click **Start Task**. After the first download, **Local Files** opens the selected account's folder.

If you use pip, run `python -m pip install -e .` in an active Python 3.13+ virtual environment and launch with `python -m inscrawler`.

## Downloads and settings

These instructions describe the source version. For an installed build, check its release notes.

- One instance runs per Windows user. Launching again restores the existing window, even when minimized or hidden in the system tray. Exit the app before switching data folders.
- With **Download Limit** on, a task ends after downloading the set number of items (1 by default). A post counts as 1, even with several files. A Story counts as 1. Items you already have do not count. Queued tasks keep the limit they were added with. Auto Patrol ignores this setting.
- **Pages to Check** sets how many of the newest pages Auto Patrol checks first. If anything is missing, it continues to the last page and downloads everything missing. Stories and Highlights are always checked in full.
- Pause or resume the queue and drag pending tasks to reorder them. When you switch tasks or exit, the app finishes the current file first.
- Turn on **iPhone Quality** to download native iPhone media. You can preview photos in the app. For video thumbnails, add `ffmpeg` to your `PATH`. [Download FFmpeg](https://ffmpeg.org/download.html)
- Receive system, Discord, or Telegram notifications. Each task reads the notification settings when it starts. Discord needs a webhook, and Telegram needs a bot token and chat ID. Without them, no notification is sent. The end-of-queue summary counts successful and deferred regular downloads and uses the notification settings of the last regular download that ran. Auto Patrol reports downloaded updates separately.
- If you turn on **Shut Down After Queue**, you have 60 seconds to cancel before Windows force-closes open apps and shuts down. If saving tasks fails, inscrawler cancels shutdown and shows an error. Otherwise, unsaved changes in other apps may be lost.

The Windows installer keeps settings, logins, tasks, and downloads in `%LOCALAPPDATA%\inscrawler`, separate from the program files. Upgrading or uninstalling preserves this data. Source checkouts use the project folder and wheel installs use the launch folder. Downloads default to `data/` under that location. Set `INSCRAWLER_HOME` before launch to choose another data folder. [Settings template](.env.example)

## Development

Application code lives in `src/inscrawler/`, offline tests in `tests/`, and maintenance scripts in `tools/`. Windows CI runs the same checks.

```powershell
uv run --no-sync ruff check --no-cache src tests tools gui.py
uv run --no-sync ruff format --check --no-cache src tests tools gui.py
$env:QT_QPA_PLATFORM = 'offscreen'
uv run --no-sync python -m unittest discover -s tests -v
uv build
uv run --no-sync python tools/check_distribution.py
```

To publish a release, commit the version in `pyproject.toml` and `src/inscrawler/__init__.py` with the updated `uv.lock`, then push the matching tag. GitHub Actions tests the app, verifies installation and removal, and publishes the setup executable to GitHub Releases. For a local build on Windows x64, run `uv run --python 3.13 --locked --group installer python tools/build_windows_installer.py`.

Built with [Instaloader](https://github.com/instaloader/instaloader) and [PySide6](https://doc.qt.io/qtforpython-6/). Released under the [MIT License](LICENSE).
