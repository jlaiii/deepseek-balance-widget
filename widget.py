"""Minimal floating DeepSeek balance widget."""

import customtkinter as ctk
import json
import os
import threading
from datetime import datetime, timezone

from api_client import DeepSeekClient, BalanceInfo

DATA_DIR = os.path.join(os.path.expanduser("~"), ".deepseek-widget")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
REFRESH_SECONDS = 30
PADDING = 14
RADIUS = 10

# theme
BG = "#0d1117"
CARD = "#161b22"
BORDER = "#30363d"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
RED = "#f85149"
TEXT = "#e6edf3"
DIM = "#8b949e"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(cfg: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)


def relative_time(dt: datetime) -> str:
    diff = (datetime.now() - dt).total_seconds()
    if diff < 5:
        return "just now"
    if diff < 60:
        return f"{int(diff)}s ago"
    if diff < 3600:
        m = int(diff // 60)
        return f"{m}m ago"
    h = int(diff // 3600)
    return f"{h}h ago"


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, parent, current_key: str, on_save):
        super().__init__(parent)
        self.on_save = on_save
        self.title("Settings")
        self.geometry("400x240")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.after(100, self.lift)
        self.grab_set()

        ctk.CTkLabel(self, text="DeepSeek API Key",
                     font=("Segoe UI", 11), text_color=DIM
                     ).pack(padx=20, pady=(20, 4), anchor="w")

        self.key_entry = ctk.CTkEntry(self, show="*", height=36, font=("Consolas", 10))
        self.key_entry.pack(padx=20, pady=(0, 8), fill="x")
        if current_key:
            self.key_entry.insert(0, current_key)

        ctk.CTkLabel(self, text="Create one at platform.deepseek.com → API Keys",
                     font=("Segoe UI", 9), text_color=DIM
                     ).pack(padx=20, anchor="w")

        ctk.CTkButton(self, text="Save", command=self._save,
                      height=32, font=("Segoe UI", 10),
                      fg_color=ACCENT, hover_color="#4090d0",
                      ).pack(padx=20, pady=(12, 20), anchor="e")

    def _save(self):
        self.on_save(self.key_entry.get())
        self.destroy()


class DeepSeekWidget(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.api_key: str = self.config.get("api_key", "")
        self.client: DeepSeekClient | None = None
        self._drag_offset = (0, 0)
        self._last_fetch: datetime | None = None
        self._refresh_job: str | None = None
        self._tick_job: str | None = None

        if self.api_key:
            self.client = DeepSeekClient(self.api_key)

        self._setup_window()
        self._build_ui()

        if self.api_key:
            self._fetch_balance()
        else:
            self._show_no_key()

    # ── window ─────────────────────────────────────────────────────

    def _setup_window(self):
        self.title("DeepSeek Balance")
        self.geometry("240x200")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.attributes("-topmost", True)
        self.overrideredirect(True)

        self.update_idletasks()
        sw = self.winfo_screenwidth()
        x = sw - 240 - 40
        self.geometry(f"240x200+{x}+40")

        self.bind("<Button-1>", self._drag_start)
        self.bind("<B1-Motion>", self._drag_move)
        self.bind("<Button-3>", lambda e: self._show_context_menu(e))

    def _drag_start(self, event):
        self._drag_offset = (event.x, event.y)

    def _drag_move(self, event):
        x = self.winfo_x() + event.x - self._drag_offset[0]
        y = self.winfo_y() + event.y - self._drag_offset[1]
        self.geometry(f"+{x}+{y}")

    def _show_context_menu(self, event):
        menu = ctk.CTkToplevel(self)
        menu.overrideredirect(True)
        menu.configure(fg_color=CARD)
        menu.geometry(f"120x70+{event.x_root}+{event.y_root}")
        menu.lift()

        ctk.CTkButton(menu, text="Settings",
                      command=lambda: [self._open_settings(), menu.destroy()],
                      height=28, font=("Segoe UI", 9), fg_color="transparent",
                      text_color=TEXT, hover_color=BORDER
                      ).pack(fill="x", padx=4, pady=(4, 0))
        ctk.CTkButton(menu, text="Quit",
                      command=lambda: [self.destroy(), menu.destroy()],
                      height=28, font=("Segoe UI", 9), fg_color="transparent",
                      text_color=RED, hover_color=BORDER
                      ).pack(fill="x", padx=4, pady=(0, 4))
        menu.focus_set()
        menu.bind("<FocusOut>", lambda e: menu.destroy())

    # ── UI ─────────────────────────────────────────────────────────

    def _build_ui(self):
        # title bar
        title = ctk.CTkFrame(self, fg_color="transparent", height=26)
        title.pack(fill="x", padx=PADDING, pady=(10, 0))
        title.pack_propagate(False)

        ctk.CTkLabel(title, text="DeepSeek Balance",
                     font=("Segoe UI", 11, "bold"), text_color=TEXT
                     ).pack(side="left")
        ctk.CTkButton(title, text="×", width=22, height=22,
                      font=("Segoe UI", 12),
                      fg_color="transparent", text_color=DIM,
                      hover_color="#f85149", command=self.destroy,
                      ).pack(side="right")

        # balance card
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=RADIUS,
                            border_width=1, border_color=BORDER)
        card.pack(fill="both", expand=True, padx=PADDING, pady=(6, 0))

        self.bal_label = ctk.CTkLabel(
            card, text="Balance",
            font=("Segoe UI", 11), text_color=DIM)
        self.bal_label.pack(pady=(14, 0))

        self.bal_amount = ctk.CTkLabel(
            card, text="---",
            font=("Segoe UI", 32, "bold"), text_color=GREEN)
        self.bal_amount.pack(pady=(2, 14))

        # bottom bar
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(fill="x", padx=PADDING, pady=(4, 8))

        self.refresh_btn = ctk.CTkButton(
            bottom, text="↻", width=28, height=24,
            font=("Segoe UI", 10), command=self._fetch_balance,
            fg_color=BORDER, hover_color="#475569",
        )
        self.refresh_btn.pack(side="left")

        self.status_lbl = ctk.CTkLabel(
            bottom, text="", font=("Segoe UI", 9), text_color=DIM)
        self.status_lbl.pack(side="right")

        # gear (in title bar, left of close button)
        self.gear_btn = ctk.CTkButton(
            title, text="⚙", width=22, height=22, font=("Segoe UI", 10),
            fg_color="transparent", text_color=DIM,
            hover_color=BORDER, command=self._open_settings,
        )
        self.gear_btn.pack(side="right", padx=(0, 2))

    # ── no key ─────────────────────────────────────────────────────

    def _show_no_key(self):
        self.bal_label.configure(text="Right-click → Settings")
        self.bal_amount.configure(text="No Key",
                                  font=("Segoe UI", 20, "bold"), text_color=DIM)
        self.status_lbl.configure(text="")

    # ── fetch ──────────────────────────────────────────────────────

    def _fetch_balance(self):
        if not self.client:
            return
        self.refresh_btn.configure(state="disabled")
        threading.Thread(target=self._do_fetch, daemon=True).start()

    def _do_fetch(self):
        try:
            balance = self.client.get_balance()
            self._last_fetch = datetime.now()
            self.after(0, self._show_balance, balance, None)
        except Exception as e:
            self.after(0, self._show_balance, None, str(e))

    def _show_balance(self, balance: BalanceInfo | None, error: str | None):
        self.refresh_btn.configure(state="normal")

        if error:
            self.status_lbl.configure(text=f"Error: {error[:35]}")
            self._schedule()
            return

        sym = "¥" if balance.currency == "CNY" else "$"

        self.bal_label.configure(text="Balance")
        self.bal_amount.configure(
            text=f"{sym} {balance.total_balance:,.2f}",
            font=("Segoe UI", 32, "bold"),
            text_color=GREEN if balance.total_balance > 10 else RED,
        )

        self._update_tick()
        self._schedule()

    def _update_tick(self):
        if self._last_fetch:
            self.status_lbl.configure(text=relative_time(self._last_fetch))
        if self._tick_job:
            self.after_cancel(self._tick_job)
        self._tick_job = self.after(1000, self._update_tick)

    def _schedule(self):
        if self._refresh_job:
            self.after_cancel(self._refresh_job)
        self._refresh_job = self.after(REFRESH_SECONDS * 1000, self._fetch_balance)

    # ── settings ───────────────────────────────────────────────────

    def _open_settings(self):
        SettingsDialog(self, self.api_key, self._on_key_saved)

    def _on_key_saved(self, new_key: str):
        self.api_key = new_key.strip()
        self.config["api_key"] = self.api_key
        save_config(self.config)

        if self.api_key:
            self.client = DeepSeekClient(self.api_key)
            self.bal_label.configure(text="Balance")
            self.bal_amount.configure(text="...",
                                      font=("Segoe UI", 32, "bold"), text_color=GREEN)
            self._fetch_balance()
        else:
            self.client = None
            self._show_no_key()
