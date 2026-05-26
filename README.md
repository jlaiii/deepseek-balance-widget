# DeepSeek Balance Widget

Minimal floating desktop widget that shows your [DeepSeek](https://platform.deepseek.com) API balance in real time. Built with Python and CustomTkinter.

![screenshot](https://img.shields.io/badge/platform-Windows-blue)

## Features

- **Live balance** — auto-refreshes every 30 seconds
- **Relative timestamp** — "just now", "3s ago", "2m ago" ticks live every second
- **Always on top** — frameless floating window, draggable
- **Dark theme** — GitHub-dark inspired color scheme
- **Zero dependencies for basic use** — only `customtkinter` and `requests`

## Install

```bash
pip install customtkinter requests
```

## Run

Double-click `run.vbs` — no console window, just the widget.

Or from terminal:

```bash
pythonw main.py
```

## Setup

1. Right-click the widget → **Settings**
2. Paste your DeepSeek API key (from [platform.deepseek.com/api_keys](https://platform.deepseek.com/api_keys))
3. Click **Save**

The widget will appear in the top-right corner of your screen.

## Files

| File | Purpose |
|------|---------|
| `main.py` | Entry point |
| `widget.py` | CustomTkinter GUI |
| `api_client.py` | DeepSeek API client |
| `usage_tracker.py` | Local SQLite balance history (optional) |
| `run.vbs` | Silent launcher (no console) |
| `run.bat` | Alternative batch launcher |

## API

Uses the official DeepSeek endpoint `GET https://api.deepseek.com/user/balance` with your API key. No other endpoints are called.
