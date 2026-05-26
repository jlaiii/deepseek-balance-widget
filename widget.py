"""Minimal floating DeepSeek balance widget."""

import customtkinter as ctk
import json
import os
import threading
import winsound
from datetime import datetime

from api_client import DeepSeekClient, BalanceInfo
from usage_tracker import UsageTracker, BalanceSnapshot, DaySummary, DATA_DIR

CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
REFRESH_SECONDS = 30
PADDING = 14
RADIUS = 10

STARTUP_DIR = os.path.join(
    os.environ.get("APPDATA", ""),
    r"Microsoft\Windows\Start Menu\Programs\Startup"
)
STARTUP_VBS = os.path.join(STARTUP_DIR, "DeepSeekBalance.vbs")
APP_DIR = os.path.dirname(os.path.abspath(__file__))


def startup_enabled() -> bool:
    return os.path.exists(STARTUP_VBS)


def startup_set(enable: bool):
    if enable:
        vbs = (f'Set WshShell = CreateObject("WScript.Shell")\n'
               f'WshShell.CurrentDirectory = "{APP_DIR}"\n'
               f'WshShell.Run "pythonw main.py", 0, False\n')
        with open(STARTUP_VBS, "w") as f:
            f.write(vbs)
    else:
        if os.path.exists(STARTUP_VBS):
            os.remove(STARTUP_VBS)


# theme
BG = "#0d1117"
CARD = "#161b22"
BORDER = "#30363d"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
YELLOW = "#d2991d"
RED = "#f85149"
TEXT = "#e6edf3"
DIM = "#8b949e"

# defaults
DEFAULT_RED_BELOW = 2.0
DEFAULT_YELLOW_BELOW = 10.0
DEFAULT_ALERT_BELOW = 1.0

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


def fmt_money(amount: float, sym: str) -> str:
    if abs(amount) < 0.01:
        return f"{sym}0.00"
    return f"{sym}{amount:,.2f}"


def balance_color(balance: float, red_below: float, yellow_below: float) -> str:
    if balance <= red_below:
        return RED
    if balance <= yellow_below:
        return YELLOW
    return GREEN


# ── settings dialog ────────────────────────────────────────────────

SECTION_PAD = (16, 0)

class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, parent, cfg: dict, current_key: str, on_save,
                 start_with_windows: bool, always_on_top: bool):
        super().__init__(parent)
        self.on_save = on_save
        self.title("Settings")
        self.geometry("400x530")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.after(100, self.lift)
        self.grab_set()

        # -- API Key --
        ctk.CTkLabel(self, text="API Key",
                     font=("Segoe UI", 11, "bold"), text_color=TEXT
                     ).pack(padx=20, pady=(20, 4), anchor="w")

        self.key_entry = ctk.CTkEntry(self, show="*", height=34, font=("Consolas", 10))
        self.key_entry.pack(padx=20, pady=(0, 2), fill="x")
        if current_key:
            self.key_entry.insert(0, current_key)

        ctk.CTkLabel(self, text="From platform.deepseek.com  /  API Keys",
                     font=("Segoe UI", 9), text_color=DIM
                     ).pack(padx=20, anchor="w")

        # -- Appearance --
        ctk.CTkLabel(self, text="Appearance",
                     font=("Segoe UI", 11, "bold"), text_color=TEXT
                     ).pack(padx=20, pady=(18, 6), anchor="w")

        colors_frame = ctk.CTkFrame(self, fg_color="transparent")
        colors_frame.pack(fill="x", padx=20)

        # red below
        red_frame = ctk.CTkFrame(colors_frame, fg_color="transparent")
        red_frame.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(red_frame, text="Red below", font=("Segoe UI", 10),
                     text_color=RED).pack(anchor="w")
        self.red_entry = ctk.CTkEntry(red_frame, width=80, height=28,
                                       font=("Segoe UI", 10))
        self.red_entry.pack(pady=(2, 0))
        self.red_entry.insert(0, str(cfg.get("red_below", DEFAULT_RED_BELOW)))

        # yellow below
        yel_frame = ctk.CTkFrame(colors_frame, fg_color="transparent")
        yel_frame.pack(side="left")
        ctk.CTkLabel(yel_frame, text="Yellow below", font=("Segoe UI", 10),
                     text_color=YELLOW).pack(anchor="w")
        self.yel_entry = ctk.CTkEntry(yel_frame, width=80, height=28,
                                       font=("Segoe UI", 10))
        self.yel_entry.pack(pady=(2, 0))
        self.yel_entry.insert(0, str(cfg.get("yellow_below", DEFAULT_YELLOW_BELOW)))

        ctk.CTkLabel(self, text="Balance color: green above yellow, red at or below red",
                     font=("Segoe UI", 9), text_color=DIM
                     ).pack(padx=20, pady=(4, 0), anchor="w")

        # -- Behavior --
        ctk.CTkLabel(self, text="Behavior",
                     font=("Segoe UI", 11, "bold"), text_color=TEXT
                     ).pack(padx=20, pady=(18, 6), anchor="w")

        self.topmost_var = ctk.BooleanVar(value=always_on_top)
        ctk.CTkCheckBox(
            self, text="Always on top", variable=self.topmost_var,
            font=("Segoe UI", 11), text_color=TEXT,
            fg_color=ACCENT, hover_color="#4090d0",
            border_color=BORDER, checkmark_color=BG,
        ).pack(padx=20, pady=(0, 0), anchor="w")

        self.startup_var = ctk.BooleanVar(value=start_with_windows)
        ctk.CTkCheckBox(
            self, text="Start with Windows", variable=self.startup_var,
            font=("Segoe UI", 11), text_color=TEXT,
            fg_color=ACCENT, hover_color="#4090d0",
            border_color=BORDER, checkmark_color=BG,
        ).pack(padx=20, pady=(10, 0), anchor="w")

        # -- Alerts --
        ctk.CTkLabel(self, text="Alerts",
                     font=("Segoe UI", 11, "bold"), text_color=TEXT
                     ).pack(padx=20, pady=(18, 6), anchor="w")

        self.alert_var = ctk.BooleanVar(value=cfg.get("alert_enabled", False))
        ctk.CTkCheckBox(
            self, text="Sound alert when balance drops below", variable=self.alert_var,
            font=("Segoe UI", 11), text_color=TEXT,
            fg_color=ACCENT, hover_color="#4090d0",
            border_color=BORDER, checkmark_color=BG,
        ).pack(padx=20, anchor="w")

        alert_row = ctk.CTkFrame(self, fg_color="transparent")
        alert_row.pack(fill="x", padx=20, pady=(4, 0))
        self.alert_entry = ctk.CTkEntry(alert_row, width=80, height=28,
                                         font=("Segoe UI", 10))
        self.alert_entry.pack(side="left")
        self.alert_entry.insert(0, str(cfg.get("alert_below", DEFAULT_ALERT_BELOW)))
        ctk.CTkLabel(alert_row, text="  balance triggers a system beep",
                     font=("Segoe UI", 9), text_color=DIM
                     ).pack(side="left")

        # -- Save --
        ctk.CTkButton(self, text="Save", command=self._save,
                      height=32, font=("Segoe UI", 10),
                      fg_color=ACCENT, hover_color="#4090d0",
                      ).pack(padx=20, pady=(20, 20), anchor="e")

    def _save(self):
        self.on_save(
            key=self.key_entry.get(),
            start_with_windows=self.startup_var.get(),
            always_on_top=self.topmost_var.get(),
            red_below=float(self.red_entry.get() or DEFAULT_RED_BELOW),
            yellow_below=float(self.yel_entry.get() or DEFAULT_YELLOW_BELOW),
            alert_enabled=self.alert_var.get(),
            alert_below=float(self.alert_entry.get() or DEFAULT_ALERT_BELOW),
        )
        self.destroy()


# ── stats dialog ───────────────────────────────────────────────────

class StatsDialog(ctk.CTkToplevel):
    def __init__(self, parent, tracker: UsageTracker):
        super().__init__(parent)
        self.tracker = tracker
        self.title("Balance History")
        self.geometry("440x520")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.after(100, self.lift)
        self.grab_set()

        self.stats = tracker.get_stats()
        self.sym = "$" if self.stats.currency == "USD" else "¥"

        if self.stats.total_records == 0:
            self._empty_state()
            return

        self._build_tabs()
        self._show_overview()

    # ── tabs ───────────────────────────────────────────────────

    def _build_tabs(self):
        bar = ctk.CTkFrame(self, fg_color=CARD, corner_radius=RADIUS,
                           border_width=1, border_color=BORDER)
        bar.pack(fill="x", padx=20, pady=(20, 12))

        self._tab_btn(bar, "Overview", 0, self._show_overview)
        self._tab_btn(bar, "Daily", 1, self._show_daily)

        self.tab_indicators: list[ctk.CTkLabel] = []
        for i in range(2):
            ind = ctk.CTkLabel(bar, text="", width=50, height=2, fg_color="transparent")
            ind.place(x=16 + i * 110, y=36)
            self.tab_indicators.append(ind)

        # scrollable content area
        self.content = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                               width=400, height=380)
        self.content.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        # close button
        ctk.CTkButton(self, text="Close", command=self.destroy,
                      height=30, font=("Segoe UI", 10),
                      fg_color=BORDER, hover_color="#475569",
                      ).pack(padx=20, pady=(0, 20))

    def _tab_btn(self, parent, text, idx, cmd):
        btn = ctk.CTkButton(parent, text=text, command=cmd,
                            height=32, width=100, font=("Segoe UI", 11),
                            fg_color="transparent", text_color=DIM,
                            hover_color=BORDER)
        btn.pack(side="left", padx=(4, 0), pady=4)
        setattr(self, f"_tab{idx}", btn)

    def _switch_tab(self, active: int):
        for i, ind in enumerate(self.tab_indicators):
            ind.configure(fg_color=ACCENT if i == active else "transparent")

    def _clear_content(self):
        for w in self.content.winfo_children():
            w.destroy()

    # ── overview tab ───────────────────────────────────────────

    def _show_overview(self):
        self._switch_tab(0)
        self._clear_content()
        s = self.stats
        sym = self.sym

        # summary cards
        cards = ctk.CTkFrame(self.content, fg_color="transparent")
        cards.pack(fill="x", pady=(0, 10))

        self._mini_card(cards, "Current", s.current_balance, sym,
                        color=GREEN if (s.current_balance or 0) > 0 else RED)
        self._mini_card(cards, "Burn / hr",
                        f"-{sym}{s.hourly_burn:,.4f}" if s.hourly_burn > 0 else f"{sym}0",
                        sym, dim=True)
        self._mini_card(cards, "Burn / day",
                        f"-{sym}{s.daily_burn:,.2f}" if s.daily_burn > 0 else f"{sym}0",
                        sym, dim=True)

        # high / low
        rng = ctk.CTkFrame(self.content, fg_color="transparent")
        rng.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(rng, text="High", font=("Segoe UI", 10),
                     text_color=DIM).pack(side="left")
        ctk.CTkLabel(rng, text=fmt_money(s.high_balance or 0, sym),
                     font=("Segoe UI", 12), text_color=TEXT
                     ).pack(side="left", padx=(6, 20))
        ctk.CTkLabel(rng, text="Low", font=("Segoe UI", 10),
                     text_color=DIM).pack(side="left")
        ctk.CTkLabel(rng, text=fmt_money(s.low_balance or 0, sym),
                     font=("Segoe UI", 12), text_color=TEXT
                     ).pack(side="left", padx=(6, 0))

        # snapshot table
        table = ctk.CTkFrame(self.content, fg_color=CARD, corner_radius=RADIUS,
                             border_width=1, border_color=BORDER)
        table.pack(fill="x")

        hdr = ctk.CTkFrame(table, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(hdr, text="", width=70).pack(side="left")
        ctk.CTkLabel(hdr, text="Balance", font=("Segoe UI", 9), text_color=DIM,
                     width=80, anchor="e").pack(side="right")
        ctk.CTkLabel(hdr, text="Change", font=("Segoe UI", 9), text_color=DIM,
                     width=70, anchor="e").pack(side="right")
        _sep(table)

        for snap in s.snapshots:
            self._snap_row(table, snap, sym, bold=(snap.hours_ago == 0))

    # ── daily tab ──────────────────────────────────────────────

    def _show_daily(self):
        self._switch_tab(1)
        self._clear_content()
        sym = self.sym

        days = self.tracker.get_daily_breakdown(30)

        if not days:
            ctk.CTkLabel(self.content, text="No daily data yet",
                         font=("Segoe UI", 12), text_color=DIM
                         ).pack(pady=20)
            return

        table = ctk.CTkFrame(self.content, fg_color=CARD, corner_radius=RADIUS,
                             border_width=1, border_color=BORDER)
        table.pack(fill="x")

        hdr = ctk.CTkFrame(table, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(hdr, text="Day", font=("Segoe UI", 9), text_color=DIM,
                     width=90, anchor="w").pack(side="left")
        ctk.CTkLabel(hdr, text="Start", font=("Segoe UI", 9), text_color=DIM,
                     width=70, anchor="e").pack(side="right")
        ctk.CTkLabel(hdr, text="End", font=("Segoe UI", 9), text_color=DIM,
                     width=70, anchor="e").pack(side="right")
        ctk.CTkLabel(hdr, text="Spend", font=("Segoe UI", 9), text_color=DIM,
                     width=70, anchor="e").pack(side="right")
        _sep(table)

        for day in days:
            row = ctk.CTkFrame(table, fg_color="transparent")
            row.pack(fill="x", padx=14)

            is_today = (day.label == "Today")
            font = ("Segoe UI", 12, "bold") if is_today else ("Segoe UI", 11)
            color = TEXT if is_today else DIM

            ctk.CTkLabel(row, text=day.label, font=font, text_color=color,
                         width=90, anchor="w").pack(side="left", pady=8)

            start_t = f"{sym}{day.start_balance:,.2f}" if day.start_balance is not None else "--"
            end_t = f"{sym}{day.end_balance:,.2f}" if day.end_balance is not None else "--"

            ctk.CTkLabel(row, text=start_t, font=font, text_color=TEXT,
                         width=70, anchor="e").pack(side="right", pady=8)
            ctk.CTkLabel(row, text=end_t, font=font, text_color=TEXT,
                         width=70, anchor="e").pack(side="right", pady=8)

            if day.spend > 0:
                spend_text = f"-{sym}{day.spend:,.2f}"
                spend_color = RED
            else:
                spend_text = f"{sym}0.00"
                spend_color = DIM
            ctk.CTkLabel(row, text=spend_text, font=font, text_color=spend_color,
                         width=70, anchor="e").pack(side="right", pady=8)

            _sep(table)

    # ── shared widgets ─────────────────────────────────────────

    def _empty_state(self):
        ctk.CTkLabel(self, text="No data yet",
                     font=("Segoe UI", 18, "bold"), text_color=DIM
                     ).pack(pady=(60, 4))
        ctk.CTkLabel(self, text="Balance history builds as the widget runs.\nCheck back after a few refreshes.",
                     font=("Segoe UI", 11), text_color=DIM, justify="center"
                     ).pack(pady=(0, 20))
        ctk.CTkButton(self, text="Close", command=self.destroy,
                      height=30, font=("Segoe UI", 10),
                      fg_color=BORDER, hover_color="#475569",
                      ).pack(pady=(0, 20))

    def _mini_card(self, parent, label, value, sym, color=TEXT, dim=False):
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=8,
                            border_width=1, border_color=BORDER)
        card.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkLabel(card, text=label, font=("Segoe UI", 9),
                     text_color=DIM).pack(pady=(8, 0))
        val_color = DIM if dim else color
        ctk.CTkLabel(card, text=str(value),
                     font=("Segoe UI", 14, "bold"),
                     text_color=val_color).pack(pady=(0, 8))

    def _snap_row(self, parent, snap: BalanceSnapshot, sym, bold=False):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=14)

        font = ("Segoe UI", 12, "bold") if bold else ("Segoe UI", 12)
        color = TEXT if bold else DIM

        ctk.CTkLabel(row, text=snap.label, font=font, text_color=color,
                     width=70, anchor="w").pack(side="left", pady=9)

        if snap.balance is not None:
            ctk.CTkLabel(row, text=f"{sym}{snap.balance:,.2f}",
                         font=font, text_color=TEXT, width=80, anchor="e"
                         ).pack(side="right", pady=9)
        else:
            ctk.CTkLabel(row, text="--", font=font, text_color=DIM,
                         width=80, anchor="e").pack(side="right", pady=9)

        if snap.change is not None and snap.hours_ago > 0:
            if snap.change > 0.0001:
                chg_text = f"+{sym}{snap.change:,.2f}"
                chg_color = RED
            elif snap.change < -0.0001:
                chg_text = f"{sym}{snap.change:,.2f}"
                chg_color = GREEN
            else:
                chg_text = f"{sym}0.00"
                chg_color = DIM
            ctk.CTkLabel(row, text=chg_text, font=("Segoe UI", 10),
                         text_color=chg_color, width=70, anchor="e"
                         ).pack(side="right", pady=9, padx=(0, 4))
        else:
            ctk.CTkLabel(row, text="", font=("Segoe UI", 10),
                         width=70, anchor="e").pack(side="right", pady=9, padx=(0, 4))

        _sep(parent)


def _sep(parent):
    ctk.CTkFrame(parent, fg_color=BORDER, height=1).pack(fill="x", padx=14)


# ── main widget ────────────────────────────────────────────────────

class DeepSeekWidget(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.api_key: str = self.config.get("api_key", "")
        self.always_on_top: bool = self.config.get("always_on_top", True)
        self.red_below: float = self.config.get("red_below", DEFAULT_RED_BELOW)
        self.yellow_below: float = self.config.get("yellow_below", DEFAULT_YELLOW_BELOW)
        self.alert_enabled: bool = self.config.get("alert_enabled", False)
        self.alert_below: float = self.config.get("alert_below", DEFAULT_ALERT_BELOW)

        self.client: DeepSeekClient | None = None
        self.tracker = UsageTracker()
        self._drag_offset = (0, 0)
        self._last_fetch: datetime | None = None
        self._refresh_job: str | None = None
        self._tick_job: str | None = None
        self._alert_quiet: bool = False  # suppress repeat alerts until balance recovers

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
        self.attributes("-topmost", self.always_on_top)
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
        menu.geometry(f"120x90+{event.x_root}+{event.y_root}")
        menu.lift()

        ctk.CTkButton(menu, text="History",
                      command=lambda: [self._open_stats(), menu.destroy()],
                      height=28, font=("Segoe UI", 9), fg_color="transparent",
                      text_color=TEXT, hover_color=BORDER
                      ).pack(fill="x", padx=4, pady=(4, 0))
        ctk.CTkButton(menu, text="Settings",
                      command=lambda: [self._open_settings(), menu.destroy()],
                      height=28, font=("Segoe UI", 9), fg_color="transparent",
                      text_color=TEXT, hover_color=BORDER
                      ).pack(fill="x", padx=4, pady=(0, 0))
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

        self.stats_btn = ctk.CTkButton(
            bottom, text="H", width=28, height=24,
            font=("Segoe UI", 10, "bold"), command=self._open_stats,
            fg_color=BORDER, hover_color="#475569",
        )
        self.stats_btn.pack(side="left", padx=(4, 0))

        self.status_lbl = ctk.CTkLabel(
            bottom, text="", font=("Segoe UI", 9), text_color=DIM)
        self.status_lbl.pack(side="right")

        # settings gear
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
            self.tracker.record_balance(balance.total_balance, balance.currency)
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
        color = balance_color(balance.total_balance, self.red_below, self.yellow_below)

        self.bal_label.configure(text="Balance")
        self.bal_amount.configure(
            text=f"{sym} {balance.total_balance:,.2f}",
            font=("Segoe UI", 32, "bold"),
            text_color=color,
        )

        # Sound alert
        self._check_alert(balance.total_balance)

        self._update_tick()
        self._schedule()

    def _check_alert(self, balance: float):
        if not self.alert_enabled:
            return
        if balance > self.alert_below:
            # Balance recovered above threshold — re-arm alert
            self._alert_quiet = False
            return
        if balance <= self.alert_below and not self._alert_quiet:
            self._alert_quiet = True
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)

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

    # ── dialogs ────────────────────────────────────────────────────

    def _open_settings(self):
        SettingsDialog(self, self.config, self.api_key, self._on_settings_save,
                       startup_enabled(), self.always_on_top)

    def _on_settings_save(self, *, key: str, start_with_windows: bool,
                          always_on_top: bool, red_below: float,
                          yellow_below: float, alert_enabled: bool,
                          alert_below: float):
        self.api_key = key.strip()
        self.config.update({
            "api_key": self.api_key,
            "always_on_top": always_on_top,
            "red_below": red_below,
            "yellow_below": yellow_below,
            "alert_enabled": alert_enabled,
            "alert_below": alert_below,
        })
        save_config(self.config)

        self.always_on_top = always_on_top
        self.red_below = red_below
        self.yellow_below = yellow_below
        self.alert_enabled = alert_enabled
        self.alert_below = alert_below
        self.attributes("-topmost", always_on_top)

        startup_set(start_with_windows)

        if self.api_key:
            self.client = DeepSeekClient(self.api_key)
            self.bal_label.configure(text="Balance")
            self.bal_amount.configure(text="...",
                                      font=("Segoe UI", 32, "bold"), text_color=GREEN)
            self._fetch_balance()
        else:
            self.client = None
            self._show_no_key()

    def _open_stats(self):
        StatsDialog(self, self.tracker)
