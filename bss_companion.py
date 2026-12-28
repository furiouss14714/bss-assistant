import base64
import ctypes
import ctypes.wintypes
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from html.parser import HTMLParser
from tkinter import ttk, messagebox
from pathlib import Path
from urllib.parse import urlencode

import requests
from PIL import ImageGrab, ImageTk
from windows_speech import WindowsSpeechListener, list_audio_devices


APP_NAME = "BSS AI Companion"
GITHUB_REPO = "furiouss14714/bss-assistant"
SETTINGS_PATH = Path(os.getenv("APPDATA", str(Path.home()))) / "BSS AI Companion" / "settings.json"
BG = "#10151f"
PANEL = "#171f2d"
FG = "#edf2fa"
MUTED = "#9eacc1"
ACCENT = "#72d7b3"
THEMES = {
    "Midnight": {"bg": "#10151f", "panel": "#171f2d", "text": "#edf2fa", "muted": "#9eacc1", "screen": "#0e131c", "entry": "#222c3c", "accent": "#286b5a"},
    "Honey": {"bg": "#17130c", "panel": "#292113", "text": "#fff4d6", "muted": "#cbbd94", "screen": "#100e08", "entry": "#3a2d18", "accent": "#a16a17"},
    "Sky": {"bg": "#0c1720", "panel": "#142635", "text": "#e9f7ff", "muted": "#a5bdcc", "screen": "#09131a", "entry": "#203849", "accent": "#2875a1"},
    "Light": {"bg": "#eaf0f5", "panel": "#ffffff", "text": "#172332", "muted": "#5b6b7d", "screen": "#f4f7fa", "entry": "#e4ebf2", "accent": "#28795f"},
    "Forest": {"bg": "#0e1b16", "panel": "#172a20", "text": "#edf7ed", "muted": "#a8c2ac", "screen": "#0a120e", "entry": "#20382a", "accent": "#52a66f"},
    "Ocean": {"bg": "#0b1724", "panel": "#14283b", "text": "#e7f4ff", "muted": "#a6bfd1", "screen": "#07111b", "entry": "#1b344a", "accent": "#36a9d6"},
    "Lavender": {"bg": "#171428", "panel": "#27213f", "text": "#f4efff", "muted": "#c0b4db", "screen": "#100e1c", "entry": "#372f55", "accent": "#a88ae8"},
    "Sunset": {"bg": "#24140f", "panel": "#382018", "text": "#fff1e8", "muted": "#d9ac95", "screen": "#180d0b", "entry": "#4b2b20", "accent": "#ee8050"},
    "Rose": {"bg": "#24131c", "panel": "#392030", "text": "#fff0f6", "muted": "#d3aabd", "screen": "#190d14", "entry": "#4b2b3d", "accent": "#df7198"},
    "Neon": {"bg": "#10121d", "panel": "#1c2031", "text": "#f1f4ff", "muted": "#a9b2d0", "screen": "#090b12", "entry": "#282d44", "accent": "#56f2c2"},
}


def load_settings():
    defaults = {"provider": "Ollama (local)", "ollama_url": "http://localhost:11434", "ollama_model": "qwen3-vl:8b-instruct", "openai_model": "gpt-5.4-mini", "openai_key": "", "gemini_model": "gemini-3.8-flash", "gemini_key": "", "chat_memory_enabled": True, "chat_memory": [], "speech_input_enabled": False, "speech_input_device": "", "screen_always_allow": False, "screen_fps": 30, "coach_interval_seconds": 15, "speech_enabled": False, "theme": "Midnight", "buddy_type": "Bee", "buddy_name": "Honey", "buddy_visible": True}
    try:
        saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        defaults.update(saved)
        # Move users who were still on the original built-in defaults to the
        # stronger vision models; preserve any model they chose themselves.
        upgrades = {"ollama_model": {"llava:7b": "qwen3-vl:8b-instruct"}, "openai_model": {"gpt-4o-mini": "gpt-5.4-mini"}, "gemini_model": {"gemini-3.5-flash-lite": "gemini-3.8-flash"}}
        for setting, choices in upgrades.items():
            if saved.get(setting) in choices:
                defaults[setting] = choices[saved[setting]]
    except Exception:
        pass
    return defaults


class SearchResultParser(HTMLParser):
    """Collect a few public DuckDuckGo HTML result titles, links, and snippets."""
    def __init__(self):
        super().__init__()
        self.results = []
        self.current = None
        self.mode = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "a" and "result__a" in classes:
            self.finish_result()
            self.current = {"title": "", "url": attrs.get("href", "")}
            self.mode = "title"
        elif self.current is not None and "result__snippet" in classes:
            self.mode = "snippet"

    def handle_data(self, data):
        if self.current is not None and self.mode in ("title", "snippet"):
            self.current[self.mode] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.mode == "title" and self.current is not None:
            self.mode = None
        elif tag == "a" and self.mode == "snippet" and self.current is not None:
            self.mode = None

    def finish_result(self):
        if self.current is not None:
            if self.current["title"].strip() and self.current["url"].startswith("http"):
                self.results.append({key: value.strip() for key, value in self.current.items()})
            self.current = None
            self.mode = None


def app_version():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    for candidate in (root / "version" / "version.txt", root / "version.txt"):
        try:
            return candidate.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return "1.0.0"


APP_VERSION = app_version()


class Companion(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("820x700")
        self.minsize(650, 560)
        self.configure(bg=BG)
        self.settings = load_settings()
        self.history = []
        self.screenshot = None
        self.preview_ref = None
        self.current_question = ""
        self.coach_active = False
        self.coach_inflight = False
        self.pending_coach = False
        self.capture_after_id = None
        self.coach_after_id = None
        self.speech_enabled = bool(self.settings.get("speech_enabled", False))
        self.speech_input_enabled = bool(self.settings.get("speech_input_enabled", False))
        self.speech_listener = None
        self.speech_retry_count = 0
        self.speech_retry_after_id = None
        self.speech_submit_after_id = None
        self.speech_lock = threading.Lock()
        self.buddy_window = None
        self.buddy_canvas = None
        self.buddy_drag_offset = None
        self.buddy_animation_id = None
        self.buddy_bob = 0
        self.capture_active = bool(self.settings.get("screen_always_allow", False))
        self._set_palette(self.settings.get("theme", "Midnight"))
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        if self.speech_input_enabled:
            self.after(500, self._start_speech_listener)
        if self.capture_active:
            self.after(300, self._capture_tick)
        else:
            self.after(400, self.permission_dialog)
        if self.settings.get("buddy_visible", True):
            self.after(700, self.show_buddy)
        self.after(2500, self.check_for_updates)

    def _build(self):
        self.configure(bg=BG)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG, arrowcolor=FG)
        top = tk.Frame(self, bg=BG, padx=22, pady=18)
        top.pack(fill="x")
        tk.Label(top, text="BSS AI Companion", bg=BG, fg=FG, font=("Segoe UI", 20, "bold")).pack(side="left")
        self.buddy_label = tk.Label(top, text=self._buddy_text(), bg=BG, fg=ACCENT, font=("Segoe UI", 11, "bold"))
        self.buddy_label.pack(side="left", padx=16)
        tk.Button(top, text="AI settings", command=self.settings_dialog, bg=PANEL, fg=FG, relief="flat", padx=12, pady=7, activebackground="#243044").pack(side="right")
        self.buddy_button = tk.Button(top, text="Hide buddy" if self.settings.get("buddy_visible", True) else "Show buddy", command=self.toggle_buddy, bg=PANEL, fg=FG, relief="flat", padx=12, pady=7, activebackground="#243044")
        self.buddy_button.pack(side="right", padx=(0, 8))
        tk.Label(self, text="Your BSS sidekick for live screen tips and game questions.", bg=BG, fg=MUTED, wraplength=760, justify="left", padx=24).pack(anchor="w")

        body = tk.Frame(self, bg=BG, padx=22, pady=14)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=PANEL, width=280)
        left.pack(side="left", fill="y", padx=(0, 14))
        left.pack_propagate(False)
        tk.Label(left, text="SCREEN SNAPSHOT", bg=PANEL, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=14, pady=(14, 8))
        self.preview = tk.Label(left, text="Screen access is off\n\nTurn it on to show\nthe Roblox window here.", bg="#0e131c", fg=MUTED, justify="center")
        self.preview.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.access_button = tk.Button(left, text="Stop screen access" if self.capture_active else "Allow screen access", command=self.capture, bg="#236b59", fg="white", relief="flat", font=("Segoe UI", 10, "bold"), pady=10)
        self.access_button.pack(fill="x", padx=12, pady=(0, 12))
        self.coach_button = tk.Button(left, text="Turn AI coach on", command=self.toggle_coach, bg=PANEL, fg=FG, relief="flat", font=("Segoe UI", 10, "bold"), pady=9)
        self.coach_button.pack(fill="x", padx=12, pady=(0, 10))
        self.suggestion = tk.Label(left, text="AI coach is off. Set its check interval in AI settings. OpenAI mode may use API credits.", bg=PANEL, fg=MUTED, wraplength=240, justify="left", padx=12, pady=10)
        self.suggestion.pack(fill="x", padx=12, pady=(0, 12))

        right = tk.Frame(body, bg=PANEL)
        right.pack(side="left", fill="both", expand=True)
        chat_header = tk.Frame(right, bg=PANEL)
        chat_header.pack(fill="x", padx=14, pady=(14, 8))
        tk.Label(chat_header, text="CHAT", bg=PANEL, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.voice_button = tk.Button(chat_header, text="Read aloud: " + ("On" if self.speech_enabled else "Off"), command=self.toggle_speech, bg=PANEL, fg=FG, relief="flat", padx=8, pady=3)
        self.voice_button.pack(side="right")
        self.speech_input_button = tk.Button(chat_header, text="Voice: " + ("On" if self.speech_input_enabled else "Off"), command=self.toggle_speech_input, bg=PANEL, fg=FG, relief="flat", padx=8, pady=3)
        self.speech_input_button.pack(side="right", padx=(0, 6))
        self.memory_button = tk.Button(chat_header, text="Memory: " + ("On" if self.settings.get("chat_memory_enabled", True) else "Off"), command=self.toggle_memory, bg=PANEL, fg=FG, relief="flat", padx=8, pady=3)
        self.memory_button.pack(side="right", padx=(0, 6))
        self.clear_memory_button = tk.Button(chat_header, text="Clear memory", command=self.clear_memory, bg=PANEL, fg=FG, relief="flat", padx=8, pady=3)
        self.clear_memory_button.pack(side="right", padx=(0, 6))
        self.chat = tk.Text(right, bg="#0e131c", fg=FG, insertbackground=FG, relief="flat", wrap="word", padx=12, pady=10, font=("Segoe UI", 10), state="disabled")
        self.chat.pack(fill="both", expand=True, padx=12)
        self.chat.tag_configure("you", foreground=ACCENT, font=("Segoe UI", 10, "bold"))
        self.chat.tag_configure("ai", foreground="#8bc7ff", font=("Segoe UI", 10, "bold"))
        self.chat.tag_configure("body", foreground=FG, spacing3=9)
        self.chat.tag_configure("md_bold", foreground=FG, font=("Segoe UI", 10, "bold"))
        self.chat.tag_configure("md_italic", foreground=FG, font=("Segoe UI", 10, "italic"))
        self.chat.tag_configure("md_code", foreground="#c6f0dc", background="#202a35", font=("Consolas", 9))
        self.chat.tag_configure("md_heading", foreground=ACCENT, font=("Segoe UI", 11, "bold"), spacing1=5, spacing3=3)
        self.chat.tag_configure("md_strike", foreground=MUTED, overstrike=True)
        self._append("AI", "Ask anything about BSS, with or without screen access. Turn on AI coach for automatic suggestions from your live game screen.")
        entryrow = tk.Frame(right, bg=PANEL)
        entryrow.pack(fill="x", padx=12, pady=12)
        self.entry = tk.Entry(entryrow, bg="#222c3c", fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 10))
        self.entry.pack(side="left", fill="x", expand=True, ipady=10, padx=(0, 8))
        self.entry.bind("<Return>", lambda _e: self.ask())
        self.send = tk.Button(entryrow, text="Ask AI", command=self.ask, bg="#266e5b", fg="white", relief="flat", padx=16, pady=8)
        self.send.pack(side="right")
        self.status = tk.Label(self, text="Screen access off · AI coach off", bg=BG, fg=MUTED, anchor="w", padx=24, pady=8)
        self.status.pack(fill="x", side="bottom")

    def _set_palette(self, theme):
        global BG, PANEL, FG, MUTED, ACCENT
        palette = THEMES.get(theme, THEMES["Midnight"])
        BG, PANEL, FG, MUTED, ACCENT = palette["bg"], palette["panel"], palette["text"], palette["muted"], palette["accent"]
        self.palette = palette

    def _buddy_text(self):
        icon = {"Bee": "🐝", "Firefly": "✨", "Bot": "🤖"}.get(self.settings.get("buddy_type", "Bee"), "🐝")
        return icon + "  " + self.settings.get("buddy_name", "Honey")

    def toggle_buddy(self):
        if self.buddy_window is not None and self.buddy_window.winfo_exists():
            if self.buddy_animation_id is not None:
                try:
                    self.after_cancel(self.buddy_animation_id)
                except tk.TclError:
                    pass
                self.buddy_animation_id = None
            self.buddy_window.destroy()
            self.buddy_window = None
            self.buddy_canvas = None
            self.settings["buddy_visible"] = False
            self.buddy_button.configure(text="Show buddy")
        else:
            self.settings["buddy_visible"] = True
            self.show_buddy()
            self.buddy_button.configure(text="Hide buddy")
        self._save_settings()

    def show_buddy(self):
        if self.buddy_window is not None and self.buddy_window.winfo_exists():
            return
        self.settings["buddy_visible"] = True
        self.buddy_window = tk.Toplevel(self)
        win = self.buddy_window
        win.title(self._buddy_text())
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        transparent = "#ff00ff"
        try:
            win.configure(bg=transparent)
            win.attributes("-transparentcolor", transparent)
        except tk.TclError:
            transparent = BG
            win.configure(bg=BG)
        self.buddy_canvas = tk.Canvas(win, width=150, height=166, bg=transparent, highlightthickness=0, borderwidth=0)
        self.buddy_canvas.pack()
        x = int(self.settings.get("buddy_x", max(10, self.winfo_screenwidth() - 185)))
        y = int(self.settings.get("buddy_y", 90))
        win.geometry(f"150x166+{x}+{y}")
        self.buddy_canvas.bind("<ButtonPress-1>", self._buddy_drag_start)
        self.buddy_canvas.bind("<B1-Motion>", self._buddy_drag_move)
        self.buddy_canvas.bind("<ButtonRelease-1>", self._buddy_drag_end)
        self._draw_buddy()
        self._animate_buddy()

    def _draw_buddy(self):
        c = self.buddy_canvas
        if c is None or not c.winfo_exists():
            return
        c.delete("all")
        bob = self.buddy_bob
        kind = self.settings.get("buddy_type", "Bee")
        if kind == "Bee":
            c.create_oval(28, 47+bob, 68, 79+bob, fill="#dff7ff", outline="#9fcbdc", width=2, stipple="gray50")
            c.create_oval(80, 44+bob, 122, 78+bob, fill="#e8f9ff", outline="#9fcbdc", width=2, stipple="gray50")
            c.create_oval(45, 54+bob, 106, 117+bob, fill="#f2aa32", outline="#5d3b1e", width=3)
            c.create_arc(47, 57+bob, 104, 111+bob, start=198, extent=44, style=tk.ARC, outline="#322a25", width=7)
            c.create_arc(47, 71+bob, 104, 125+bob, start=198, extent=44, style=tk.ARC, outline="#322a25", width=7)
            c.create_polygon(48, 88+bob, 37, 95+bob, 48, 99+bob, fill="#3a2d26", outline="#3a2d26")
            c.create_oval(48, 24+bob, 99, 75+bob, fill="#ffc94e", outline="#6c431b", width=3)
            c.create_line(61, 30+bob, 57, 15+bob, 48, 10+bob, fill="#54351c", width=3, smooth=True)
            c.create_line(85, 30+bob, 90, 14+bob, 99, 10+bob, fill="#54351c", width=3, smooth=True)
            c.create_oval(44, 6+bob, 52, 14+bob, fill="#49321d", outline="#49321d")
            c.create_oval(96, 6+bob, 104, 14+bob, fill="#49321d", outline="#49321d")
            for ex in (61, 82):
                c.create_oval(ex, 43+bob, ex+10, 55+bob, fill="#fffdf8", outline="#49321d", width=1)
                c.create_oval(ex+4, 46+bob, ex+9, 53+bob, fill="#28333a", outline="")
            c.create_arc(65, 48+bob, 83, 65+bob, start=205, extent=130, style=tk.ARC, outline="#79401c", width=2)
            c.create_oval(52, 57+bob, 61, 62+bob, fill="#f08b79", outline="")
            c.create_oval(85, 57+bob, 94, 62+bob, fill="#f08b79", outline="")
            c.create_line(57, 110+bob, 53, 121+bob, 47, 123+bob, fill="#4a3423", width=3, smooth=True)
            c.create_line(92, 110+bob, 96, 121+bob, 103, 123+bob, fill="#4a3423", width=3, smooth=True)
            c.create_oval(60, 80+bob, 75, 94+bob, fill="#ffe47c", outline="#df9e30", width=1)
        elif kind == "Firefly":
            c.create_oval(40, 65+bob, 110, 123+bob, fill="#9fffc8", outline="#53bd8d", width=2, stipple="gray50")
            c.create_oval(49, 75+bob, 101, 119+bob, fill="#b8ff7a", outline="#5caf68", width=2)
            c.create_oval(33, 43+bob, 74, 76+bob, fill="#d9faff", outline="#83c9db", width=2, stipple="gray50")
            c.create_oval(77, 41+bob, 118, 76+bob, fill="#e6ffff", outline="#83c9db", width=2, stipple="gray50")
            c.create_oval(45, 22+bob, 101, 78+bob, fill="#74dca8", outline="#2f855f", width=3)
            c.create_line(61, 31+bob, 53, 17+bob, 45, 15+bob, fill="#366744", width=2, smooth=True)
            c.create_line(84, 31+bob, 93, 16+bob, 102, 15+bob, fill="#366744", width=2, smooth=True)
            c.create_oval(41, 10+bob, 49, 18+bob, fill="#d9ff79", outline="#a0cb58", width=2)
            c.create_oval(99, 10+bob, 107, 18+bob, fill="#d9ff79", outline="#a0cb58", width=2)
            for ex in (59, 82):
                c.create_oval(ex, 43+bob, ex+10, 56+bob, fill="#ffffff", outline="#276147", width=1)
                c.create_oval(ex+4, 47+bob, ex+8, 54+bob, fill="#244c4a", outline="")
            c.create_arc(67, 51+bob, 82, 66+bob, start=205, extent=130, style=tk.ARC, outline="#285b48", width=2)
            c.create_oval(63, 90+bob, 88, 114+bob, fill="#eaff91", outline="#a6d55d", width=2)
            c.create_oval(68, 95+bob, 83, 109+bob, fill="#fff8a9", outline="", stipple="gray50")
        else:
            c.create_line(40, 84+bob, 26, 101+bob, 35, 111+bob, fill="#5b87a3", width=6, smooth=True)
            c.create_oval(20, 98+bob, 37, 115+bob, fill="#73a7c6", outline="#355c78", width=2)
            c.create_line(105, 84+bob, 121, 101+bob, 112, 111+bob, fill="#5b87a3", width=6, smooth=True)
            c.create_oval(113, 98+bob, 130, 115+bob, fill="#73a7c6", outline="#355c78", width=2)
            c.create_oval(37, 23+bob, 112, 100+bob, fill="#9fc5dc", outline="#42677e", width=3)
            c.create_oval(46, 34+bob, 103, 87+bob, fill="#203346", outline="#d3eefc", width=2)
            c.create_oval(55, 47+bob, 72, 64+bob, fill="#68f3dc", outline="")
            c.create_oval(78, 47+bob, 95, 64+bob, fill="#68f3dc", outline="")
            c.create_oval(60, 50+bob, 67, 61+bob, fill="#ffffff", outline="")
            c.create_oval(83, 50+bob, 90, 61+bob, fill="#ffffff", outline="")
            c.create_arc(64, 59+bob, 87, 78+bob, start=205, extent=130, style=tk.ARC, outline="#b8d9e9", width=2)
            c.create_line(74, 24+bob, 74, 10+bob, fill="#5b87a3", width=3)
            c.create_oval(67, 3+bob, 81, 17+bob, fill="#ffca65", outline="#946e30", width=2)
            c.create_oval(48, 91+bob, 65, 108+bob, fill="#759db4", outline="#42677e", width=2)
            c.create_oval(85, 91+bob, 102, 108+bob, fill="#759db4", outline="#42677e", width=2)
        c.create_text(75, 151, text=self.settings.get("buddy_name", "Honey"), fill=FG, font=("Segoe UI", 10, "bold"))

    def _animate_buddy(self):
        if self.buddy_window is None or not self.buddy_window.winfo_exists():
            return
        self.buddy_bob = 1 - self.buddy_bob
        self._draw_buddy()
        self.buddy_animation_id = self.after(850, self._animate_buddy)

    def _buddy_drag_start(self, event):
        if self.buddy_window is not None:
            self.buddy_drag_offset = (event.x_root - self.buddy_window.winfo_x(), event.y_root - self.buddy_window.winfo_y())

    def _buddy_drag_move(self, event):
        if self.buddy_window is not None and self.buddy_drag_offset:
            x = event.x_root - self.buddy_drag_offset[0]
            y = event.y_root - self.buddy_drag_offset[1]
            self.buddy_window.geometry(f"+{x}+{y}")

    def _buddy_drag_end(self, _event):
        if self.buddy_window is not None:
            self.settings["buddy_x"] = self.buddy_window.winfo_x()
            self.settings["buddy_y"] = self.buddy_window.winfo_y()
            self._save_settings()
        self.buddy_drag_offset = None

    def _save_settings(self):
        try:
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        except OSError:
            pass

    def check_for_updates(self):
        if not getattr(sys, "frozen", False):
            return
        threading.Thread(target=self._check_for_updates_worker, daemon=True).start()

    def _check_for_updates_worker(self):
        try:
            response = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest", headers={"Accept": "application/vnd.github+json"}, timeout=20)
            response.raise_for_status()
            release = response.json()
            latest_version = str(release.get("tag_name", "")).removeprefix("v")
            def version_parts(value):
                return tuple(int(part) for part in value.split(".") if part.isdigit())
            if not latest_version or version_parts(latest_version) <= version_parts(APP_VERSION):
                self.after(0, lambda: self.status.configure(text=f"BSS AI Companion v{APP_VERSION} · up to date"))
                return
            asset = next((item for item in release.get("assets", []) if item.get("name", "").lower().endswith("setup.exe")), None)
            if not asset:
                return
            temp_installer = Path(tempfile.gettempdir()) / f"BSS-AI-Companion-Setup-{latest_version}.exe"
            self.after(0, lambda: self.status.configure(text=f"Update v{latest_version} found · downloading automatically…"))
            with requests.get(asset["browser_download_url"], stream=True, timeout=(20, 180)) as download:
                download.raise_for_status()
                with temp_installer.open("wb") as target:
                    for block in download.iter_content(chunk_size=1024 * 256):
                        if block:
                            target.write(block)
            digest = asset.get("digest", "")
            if digest.startswith("sha256:"):
                actual = hashlib.sha256(temp_installer.read_bytes()).hexdigest()
                if actual.lower() != digest.split(":", 1)[1].lower():
                    temp_installer.unlink(missing_ok=True)
                    raise RuntimeError("The downloaded update failed its SHA-256 check.")
            self.after(0, lambda: self._launch_update(temp_installer, latest_version))
        except Exception:
            self.after(0, lambda: self.status.configure(text=f"BSS AI Companion v{APP_VERSION} · update check unavailable"))

    def _launch_update(self, installer, latest_version):
        try:
            self.status.configure(text=f"Installing v{latest_version} and restarting…")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([str(installer), "--apply-update", "--wait-for", str(os.getpid())], close_fds=True, creationflags=flags)
            self.destroy()
        except Exception as exc:
            self.status.configure(text=f"Update could not start: {exc}")

    def toggle_speech(self):
        self.speech_enabled = not self.speech_enabled
        self.settings["speech_enabled"] = self.speech_enabled
        self.voice_button.configure(text="Read aloud: " + ("On" if self.speech_enabled else "Off"))
        try:
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _speak(self, text):
        if self.speech_enabled and text:
            threading.Thread(target=self._speak_worker, args=(text,), daemon=True).start()

    def toggle_speech_input(self):
        if self.speech_input_enabled and self.speech_listener is None:
            # Voice may have hit a temporary device or model startup error.
            # Keep the user's enabled preference and let this button retry.
            self.speech_retry_count = 0
            self._start_speech_listener()
            return
        self.speech_input_enabled = not self.speech_input_enabled
        self.settings["speech_input_enabled"] = self.speech_input_enabled
        self.speech_input_button.configure(text="Voice: " + ("Starting…" if self.speech_input_enabled else "Off"))
        self._save_settings()
        if self.speech_input_enabled:
            self.speech_retry_count = 0
            self._start_speech_listener()
        else:
            for attr in ("speech_retry_after_id", "speech_submit_after_id"):
                timer_id = getattr(self, attr, None)
                if timer_id is not None:
                    try:
                        self.after_cancel(timer_id)
                    except tk.TclError:
                        pass
                    setattr(self, attr, None)
            if self.speech_listener is not None:
                self.speech_listener.stop()
                self.speech_listener = None
            self.status.configure(text="Voice input off · microphone is not being listened to")

    def _start_speech_listener(self):
        if not self.speech_input_enabled or self.speech_listener is not None:
            return
        self.speech_input_button.configure(text="Voice: Starting…")
        self.status.configure(text="Starting offline voice input…")
        self.speech_listener = WindowsSpeechListener(
            self.settings.get("speech_input_device", ""),
            Path(os.getenv("APPDATA", str(Path.home()))) / "BSS AI Companion" / "speech-models",
            self._speech_text,
            self._speech_status,
            self._speech_error,
        )

    def _speech_status(self, text):
        try:
            self.after(0, lambda: self._apply_speech_status(text))
        except tk.TclError:
            pass

    def _apply_speech_status(self, text):
        if text.startswith("Voice input is on"):
            self.speech_retry_count = 0
            self.speech_input_button.configure(text="Voice: On")
        if self.speech_input_enabled:
            self.status.configure(text=text)

    def _speech_text(self, phrase):
        try:
            self.after(0, lambda: self._insert_dictation(phrase))
        except tk.TclError:
            pass

    def _insert_dictation(self, phrase):
        phrase = phrase.strip()
        if not phrase:
            return
        current = self.entry.get()
        if current and not current[-1].isspace():
            self.entry.insert("end", " ")
        self.entry.insert("end", phrase)
        self.entry.icursor("end")
        if self.speech_submit_after_id is not None:
            try:
                self.after_cancel(self.speech_submit_after_id)
            except tk.TclError:
                pass
        self.status.configure(text="Heard you · sending after a short pause…")
        self.speech_submit_after_id = self.after(1400, self._submit_dictation)

    def _submit_dictation(self):
        self.speech_submit_after_id = None
        if self.speech_input_enabled and self.entry.get().strip() and str(self.send["state"]) != "disabled":
            self.ask()

    def _speech_error(self, error):
        try:
            self.after(0, lambda: self._speech_failed(error))
        except tk.TclError:
            pass

    def _speech_failed(self, error):
        self.speech_listener = None
        if not self.speech_input_enabled:
            return
        if self.speech_retry_count < 3:
            self.speech_retry_count += 1
            delay = 2000 * self.speech_retry_count
            self.speech_input_button.configure(text="Voice: On")
            self.status.configure(text=f"Voice input had a startup issue; retrying in {delay // 1000}s: {error[:140]}")
            self.speech_retry_after_id = self.after(delay, self._retry_speech_listener)
        else:
            self.speech_input_button.configure(text="Voice: Retry")
            self.status.configure(text="Voice input could not start: " + error[:180] + " · click Voice: Retry after checking your mic")

    def _retry_speech_listener(self):
        self.speech_retry_after_id = None
        if self.speech_input_enabled and self.speech_listener is None:
            self._start_speech_listener()

    def _speak_worker(self, text):
        try:
            import pythoncom
            import win32com.client
            with self.speech_lock:
                pythoncom.CoInitialize()
                try:
                    voice = win32com.client.Dispatch("SAPI.SpVoice")
                    voice.Speak(text, 0)
                finally:
                    pythoncom.CoUninitialize()
        except Exception:
            self.after(0, lambda: self.status.configure(text="Windows speech is unavailable on this device"))

    def _restyle_tree(self, widget, old, new):
        color_map = {old["bg"]: new["bg"], old["panel"]: new["panel"], old["text"]: new["text"], old["muted"]: new["muted"], old["screen"]: new["screen"], old["entry"]: new["entry"], old["accent"]: new["accent"]}
        for option in ("background", "foreground", "insertbackground", "activebackground"):
            try:
                value = widget.cget(option)
                if value in color_map:
                    widget.configure(**{option: color_map[value]})
            except tk.TclError:
                pass
        for child in widget.winfo_children():
            self._restyle_tree(child, old, new)
        try:
            if widget is self.chat:
                widget.tag_configure("you", foreground=new["accent"])
                widget.tag_configure("body", foreground=new["text"])
                widget.tag_configure("md_bold", foreground=new["text"])
                widget.tag_configure("md_italic", foreground=new["text"])
                widget.tag_configure("md_heading", foreground=new["accent"])
        except (AttributeError, tk.TclError):
            pass

    def _append(self, who, text):
        was_at_bottom = self.chat.yview()[1] >= 0.999
        self.chat.configure(state="normal")
        self.chat.insert("end", who + "\n", "ai" if who == "AI" else "you")
        self._insert_markdown(text)
        self.chat.insert("end", "\n\n", "body")
        if was_at_bottom:
            self.chat.see("end")
        self.chat.configure(state="disabled")

    def _insert_markdown(self, text):
        inline = re.compile(r"(\*\*.+?\*\*|__.+?__|~~.+?~~|`[^`]+`|\*[^*\n]+\*|_[^_\n]+_)")
        for line in str(text).splitlines() or [""]:
            heading = re.match(r"^\s{0,3}(#{1,4})\s+(.*)$", line)
            if heading:
                self.chat.insert("end", heading.group(2) + "\n", "md_heading")
                continue
            bullet = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
            if bullet:
                self.chat.insert("end", bullet.group(1) + "• ", "body")
                line = bullet.group(2)
            cursor = 0
            for match in inline.finditer(line):
                if match.start() > cursor:
                    self.chat.insert("end", line[cursor:match.start()], "body")
                token = match.group(0)
                if token.startswith("**") or token.startswith("__"):
                    self.chat.insert("end", token[2:-2], "md_bold")
                elif token.startswith("~~"):
                    self.chat.insert("end", token[2:-2], "md_strike")
                elif token.startswith("`"):
                    self.chat.insert("end", token[1:-1], "md_code")
                else:
                    self.chat.insert("end", token[1:-1], "md_italic")
                cursor = match.end()
            if cursor < len(line):
                self.chat.insert("end", line[cursor:], "body")
            self.chat.insert("end", "\n", "body")

    def _save_settings(self):
        try:
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        except OSError:
            pass

    def toggle_memory(self):
        self.settings["chat_memory_enabled"] = not self.settings.get("chat_memory_enabled", True)
        self.memory_button.configure(text="Memory: " + ("On" if self.settings["chat_memory_enabled"] else "Off"))
        self._save_settings()
        self.status.configure(text="Chat memory " + ("on · recent chat context is saved locally" if self.settings["chat_memory_enabled"] else "off · saved memory is not sent to the AI"))

    def clear_memory(self):
        if not self.settings.get("chat_memory"):
            self.status.configure(text="Chat memory is already empty")
            return
        if messagebox.askyesno("Clear chat memory", "Clear the saved chat context on this device?", parent=self):
            self.settings["chat_memory"] = []
            self._save_settings()
            self.status.configure(text="Saved chat memory cleared")

    def _remember_turn(self, question, answer):
        if not self.settings.get("chat_memory_enabled", True):
            return
        memory = self.settings.setdefault("chat_memory", [])
        memory.append({"user": question[:600], "assistant": answer[:900]})
        self.settings["chat_memory"] = memory[-12:]
        self._save_settings()

    def _memory_context(self):
        if not self.settings.get("chat_memory_enabled", True):
            return ""
        turns = self.settings.get("chat_memory", [])[-6:]
        if not turns:
            return ""
        lines = ["Relevant recent conversation memory saved by this app (shared across Ollama, OpenAI, and Gemini; use it only when useful; the newest user message is the current request):"]
        for turn in turns:
            if isinstance(turn, dict):
                lines.append("User: " + str(turn.get("user", ""))[:500])
                lines.append("Assistant: " + str(turn.get("assistant", ""))[:700])
        return "\n" + "\n".join(lines)

    def close_app(self):
        if self.speech_listener is not None:
            self.speech_listener.stop()
        self.destroy()

    def capture(self):
        if self.capture_active:
            self.capture_active = False
            if self.capture_after_id is not None:
                try:
                    self.after_cancel(self.capture_after_id)
                except tk.TclError:
                    pass
                self.capture_after_id = None
            self.settings["screen_always_allow"] = False
            try:
                SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
                SETTINGS_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
            except OSError:
                pass
            self.access_button.configure(text="Allow screen access")
            self.status.configure(text="Screen access stopped · no game controls")
        else:
            self.permission_dialog()

    def toggle_coach(self):
        if self.coach_active:
            self.coach_active = False
            if self.coach_after_id is not None:
                try:
                    self.after_cancel(self.coach_after_id)
                except tk.TclError:
                    pass
                self.coach_after_id = None
            self.coach_button.configure(text="Turn AI coach on")
            self.suggestion.configure(text="AI coach is off. It checks at your chosen interval when on. OpenAI mode may use API credits.")
            self.status.configure(text="AI coach off · screen access " + ("on" if self.capture_active else "off"))
            return
        if not self.capture_active:
            self.pending_coach = True
            self.permission_dialog()
            return
        self._start_coach()

    def _start_coach(self):
        self.pending_coach = False
        self.coach_active = True
        self.coach_button.configure(text="Turn AI coach off")
        self.suggestion.configure(text="Coach is watching the live preview and will suggest a next step automatically.")
        self.status.configure(text=f"AI coach on · checking every {self._coach_interval_seconds()} seconds")
        self._schedule_coach(1000)

    def _coach_tick(self):
        self.coach_after_id = None
        if not self.coach_active:
            return
        if self.coach_inflight:
            self._schedule_coach(self._coach_interval_ms())
            return
        image = self.screenshot.copy() if self.screenshot is not None else None
        if image is None:
            self.status.configure(text="AI coach on · waiting for the Roblox window")
            self._schedule_coach(self._coach_interval_ms())
            return
        question = "Give one short, useful next-step suggestion for my current Bee Swarm Simulator situation based on this screen. If the screen does not show enough, ask one brief follow-up question."
        self.coach_inflight = True
        threading.Thread(target=self._request_ai, args=(question, image, "coach"), daemon=True).start()
        self._schedule_coach(self._coach_interval_ms())

    def _coach_interval_seconds(self):
        try:
            return max(5, min(3600, int(self.settings.get("coach_interval_seconds", 15))))
        except (TypeError, ValueError):
            return 15

    def _coach_interval_ms(self):
        return self._coach_interval_seconds() * 1000

    def _schedule_coach(self, delay):
        if self.coach_active:
            self.coach_after_id = self.after(delay, self._coach_tick)

    def permission_dialog(self):
        win = tk.Toplevel(self)
        win.title("Screen access")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        tk.Label(win, text="Allow screen access?", bg=BG, fg=FG, font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=20, pady=(18, 8))
        tk.Label(win, text="The companion keeps a local live view while access is on. When you ask a question, the selected AI receives the latest screen image. You can stop screen access any time.", bg=BG, fg=MUTED, wraplength=430, justify="left").pack(anchor="w", padx=20, pady=(0, 16))
        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x", padx=20, pady=(0, 18))
        def allow(always=False):
            self.capture_active = True
            if always:
                self.settings["screen_always_allow"] = True
                SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
                SETTINGS_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
            self.access_button.configure(text="Stop screen access")
            self.status.configure(text=f"Live screen access on · {self._screen_fps()} FPS")
            win.destroy()
            self._capture_tick()
            if self.pending_coach:
                self._start_coach()
        tk.Button(buttons, text="Not now", command=win.destroy, bg=PANEL, fg=FG, relief="flat", padx=12, pady=8).pack(side="left")
        tk.Button(buttons, text="Allow this session", command=lambda: allow(False), bg="#286b5a", fg="white", relief="flat", padx=12, pady=8).pack(side="right", padx=(8, 0))
        tk.Button(buttons, text="Always allow", command=lambda: allow(True), bg="#286b5a", fg="white", relief="flat", padx=12, pady=8).pack(side="right")

    def _find_roblox_window(self):
        user32 = ctypes.windll.user32
        found = []
        enum_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
        def visit(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, title, 512)
                if "roblox" in title.value.lower():
                    found.append((hwnd, title.value))
                    return False
            return True
        user32.EnumWindows(enum_type(visit), 0)
        return found[0] if found else (None, "")

    def _capture_tick(self):
        self.capture_after_id = None
        if not self.capture_active:
            return
        try:
            user32 = ctypes.windll.user32
            hwnd, title = self._find_roblox_window()
            if not hwnd:
                self.status.configure(text="Waiting for the Roblox window · screen access is on")
                self.capture_after_id = self.after(1000, self._capture_tick)
                return
            rect = ctypes.wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                self.status.configure(text="Could not read Roblox window · screen access is on")
                self.capture_after_id = self.after(1000, self._capture_tick)
                return
            self.screenshot = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom), all_screens=True)
            preview = self.screenshot.copy()
            preview.thumbnail((250, 390))
            self.preview_ref = ImageTk.PhotoImage(preview)
            self.preview.configure(image=self.preview_ref, text="")
            self.status.configure(text=f"Live screen access on · {self._screen_fps()} FPS")
        except Exception as e:
            self.status.configure(text=f"Screen capture issue: {e}")
        if self.capture_active:
            interval = max(1, round(1000 / self._screen_fps()))
            self.capture_after_id = self.after(interval, self._capture_tick)

    def _screen_fps(self):
        try:
            return max(1, min(120, int(self.settings.get("screen_fps", 30))))
        except (TypeError, ValueError):
            return 30

    def ask(self):
        if self.speech_submit_after_id is not None:
            try:
                self.after_cancel(self.speech_submit_after_id)
            except tk.TclError:
                pass
            self.speech_submit_after_id = None
        question = self.entry.get().strip()
        if not question:
            return
        self.entry.delete(0, "end")
        self._append("You", question)
        self.current_question = question
        self.send.configure(state="disabled")
        self.status.configure(text="Thinking…")
        image = self.screenshot.copy() if self.screenshot is not None and self.capture_active else None
        threading.Thread(target=self._request_ai, args=(question, image, "chat"), daemon=True).start()

    def _request_ai(self, question, image=None, source="chat"):
        try:
            search_context = ""
            if source == "chat":
                try:
                    search_url = "https://html.duckduckgo.com/html/?" + urlencode({"q": "Bee Swarm Simulator Roblox " + question})
                    search_response = requests.get(search_url, headers={"User-Agent": "Mozilla/5.0 BSSAICompanion/1.0"}, timeout=12)
                    search_response.raise_for_status()
                    parser = SearchResultParser()
                    parser.feed(search_response.text)
                    parser.finish_result()
                    results = parser.results[:5]
                    if results:
                        search_context = "\n\nFresh web search results (use only when relevant; distinguish community advice from official game information):\n" + "\n".join(f"- {result['title']} — {result['snippet']} ({result['url']})" for result in results)
                except Exception:
                    search_context = "\n\nWeb search was unavailable for this question. Be clear when relying on general knowledge and avoid inventing current details."
            system_prompt = "You are a friendly, practical Bee Swarm Simulator (BSS) companion. Answer directly and keep replies to 2 or 3 short sentences, about 60 words maximum unless the user asks for more. Use web results only when relevant, distinguish official game information from community advice, and include useful source links. State uncertainty when evidence is insufficient. Never claim to control Roblox."
            if image is not None:
                system_prompt += "\n\nVISUAL EVIDENCE RULES: Analyze the attached current Roblox game frame, not remembered or assumed game state. Describe only details you can actually see. Never infer a mob from the field name, flower color, tokens, or the user's wording. A rose field is not a mob. Name a mob only when its actual character/model is clearly visible; if none is clearly visible, say 'No mob clearly visible.' If the mob area is obscured, tiny, or cropped, say 'Can't tell from this frame.' Never invent a mob, location, attack, or event. Separate what is visible from advice based on BSS knowledge. Do not mistake the companion window or overlays for game content."
            prompt = "User: " + question + search_context + self._memory_context()
            encoded = None
            if image is not None:
                image.thumbnail((1280, 1280))
                buff = io.BytesIO()
                image.save(buff, format="JPEG", quality=82)
                encoded = base64.b64encode(buff.getvalue()).decode("ascii")
            if self.settings["provider"] == "OpenAI API":
                key = self.settings.get("openai_key", "").strip()
                if not key:
                    raise RuntimeError("Add an OpenAI API key in AI settings, or switch to Ollama (local).")
                content = [{"type": "text", "text": prompt}]
                if encoded:
                    content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}})
                r = requests.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"}, json={"model": self.settings.get("openai_model", "gpt-5.4-mini"), "max_completion_tokens": 400, "temperature": 0.1, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": content}]}, timeout=90)
                r.raise_for_status()
                answer = r.json()["choices"][0]["message"]["content"]
            elif self.settings["provider"] == "Gemini API":
                key = self.settings.get("gemini_key", "").strip()
                if not key:
                    raise RuntimeError("Add a Gemini API key in AI settings, or choose another provider.")
                parts = [{"text": prompt}]
                if encoded:
                    parts.append({"inline_data": {"mime_type": "image/jpeg", "data": encoded}})
                model = self.settings.get("gemini_model", "gemini-3.8-flash").strip()
                r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent", headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json={"systemInstruction": {"parts": [{"text": system_prompt}]}, "contents": [{"role": "user", "parts": parts}], "generationConfig": {"maxOutputTokens": 400, "temperature": 0.1}}, timeout=90)
                r.raise_for_status()
                candidates = r.json().get("candidates", [])
                answer = "".join(part.get("text", "") for part in candidates[0].get("content", {}).get("parts", [])) if candidates else "Gemini did not return an answer. Try again or check the key and model in AI settings."
            else:
                base = self.settings.get("ollama_url", "http://localhost:11434").rstrip("/")
                msg = {"role": "user", "content": prompt}
                if encoded:
                    msg["images"] = [encoded]
                r = requests.post(base + "/api/chat", json={"model": self.settings.get("ollama_model", "qwen3-vl:8b-instruct"), "stream": False, "options": {"num_predict": 400, "temperature": 0.1}, "messages": [{"role": "system", "content": system_prompt}, msg]}, timeout=180)
                r.raise_for_status()
                answer = r.json()["message"]["content"]
        except requests.exceptions.ConnectionError:
            answer = "I couldn't connect to the selected AI. For Ollama, start Ollama and install the selected vision model; for OpenAI or Gemini, check your internet connection and API key."
        except requests.exceptions.HTTPError as e:
            details = e.response.text[:500] if e.response is not None else str(e)
            answer = "The AI service returned an error: " + details
        except Exception as e:
            answer = str(e)
        self.after(0, lambda: self._finish(answer, source))

    def _finish(self, answer, source="chat"):
        if source == "coach":
            self.coach_inflight = False
            self.suggestion.configure(text=answer)
            self._append("Coach", answer)
            self._speak(answer)
        else:
            self._append("AI", answer)
            self._remember_turn(self.current_question, answer)
            self.send.configure(state="normal")
            self._speak(answer)
        self.status.configure(text=(f"AI coach on · next check in {self._coach_interval_seconds()} seconds" if self.coach_active else "Ready · " + ("screen access on" if self.capture_active else "text questions work without screen access")))

    def settings_dialog(self):
        win = tk.Toplevel(self)
        win.title("AI settings")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        vals = {}
        audio_devices = list_audio_devices()
        device_labels = {label: device_id for label, device_id in audio_devices}
        selected_device = next((label for label, device_id in audio_devices if device_id == self.settings.get("speech_input_device", "")), "Windows default")
        rows = [("provider", "AI provider", self.settings["provider"]), ("ollama_url", "Ollama URL", self.settings["ollama_url"]), ("ollama_model", "Ollama model", self.settings["ollama_model"]), ("openai_model", "OpenAI model", self.settings["openai_model"]), ("openai_key", "OpenAI API key", self.settings["openai_key"]), ("gemini_model", "Gemini model", self.settings.get("gemini_model", "gemini-3.8-flash")), ("gemini_key", "Gemini API key", self.settings.get("gemini_key", "")), ("speech_input_device", "Voice input device", selected_device), ("screen_fps", "Screen refresh (FPS)", self.settings.get("screen_fps", 30)), ("coach_interval_seconds", "AI coach interval (seconds)", self.settings.get("coach_interval_seconds", 15)), ("theme", "Theme", self.settings.get("theme", "Midnight")), ("buddy_type", "Buddy", self.settings.get("buddy_type", "Bee")), ("buddy_name", "Buddy name", self.settings.get("buddy_name", "Honey"))]
        for i, (key, label, value) in enumerate(rows):
            tk.Label(win, text=label, bg=BG, fg=FG).grid(row=i, column=0, sticky="w", padx=14, pady=8)
            if key == "provider":
                v = tk.StringVar(value=value)
                w = ttk.Combobox(win, textvariable=v, values=["Ollama (local)", "OpenAI API", "Gemini API"], state="readonly", width=34)
            elif key == "speech_input_device":
                v = tk.StringVar(value=value)
                w = ttk.Combobox(win, textvariable=v, values=list(device_labels), state="readonly", width=34)
            elif key == "theme":
                v = tk.StringVar(value=value)
                w = ttk.Combobox(win, textvariable=v, values=list(THEMES), state="readonly", width=34)
            elif key == "buddy_type":
                v = tk.StringVar(value=value)
                w = ttk.Combobox(win, textvariable=v, values=["Bee", "Firefly", "Bot"], state="readonly", width=34)
            elif key in ("screen_fps", "coach_interval_seconds"):
                v = tk.StringVar(value=str(value))
                low, high = (1, 120) if key == "screen_fps" else (5, 3600)
                w = ttk.Spinbox(win, textvariable=v, from_=low, to=high, increment=1, width=34)
            else:
                v = tk.StringVar(value=value)
                w = tk.Entry(win, textvariable=v, width=38, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", show="•" if key in ("openai_key", "gemini_key") else "")
            w.grid(row=i, column=1, padx=14, pady=8)
            vals[key] = v
        tk.Label(win, text="Voice input listens continuously when Voice is On and automatically sends your recognized words after a short pause. Choose Windows default or a microphone. First use downloads a free 40 MB speech model; recognition then runs locally. Recent chat memory stays on this device and is shared across Ollama, OpenAI, and Gemini; turn Memory off or clear it any time.", bg=BG, fg=MUTED, wraplength=470, justify="left").grid(row=len(rows), column=0, columnspan=2, sticky="w", padx=14, pady=8)
        def save():
            try:
                new_fps = max(1, min(120, int(vals["screen_fps"].get())))
                new_coach_interval = max(5, min(3600, int(vals["coach_interval_seconds"].get())))
            except ValueError:
                messagebox.showerror("Invalid interval", "Screen refresh must be 1–120 FPS and AI coach interval must be 5–3600 seconds.", parent=win)
                return
            old_palette = self.palette.copy()
            old_speech_device = self.settings.get("speech_input_device", "")
            self.settings.update({key: var.get().strip() for key, var in vals.items() if key not in ("screen_fps", "coach_interval_seconds", "speech_input_device")})
            self.settings["speech_input_device"] = device_labels.get(vals["speech_input_device"].get(), "")
            self.settings["screen_fps"] = new_fps
            self.settings["coach_interval_seconds"] = new_coach_interval
            self._set_palette(self.settings.get("theme", "Midnight"))
            self._restyle_tree(self, old_palette, self.palette)
            self.buddy_label.configure(text=self._buddy_text())
            self.buddy_button.configure(text="Hide buddy" if self.settings.get("buddy_visible", True) else "Show buddy")
            if self.buddy_window is not None and self.buddy_window.winfo_exists():
                self._draw_buddy()
            style = ttk.Style(self)
            style.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG, arrowcolor=FG)
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
            if self.speech_input_enabled and old_speech_device != self.settings["speech_input_device"]:
                if self.speech_listener is not None:
                    self.speech_listener.stop()
                    self.speech_listener = None
                self.after(250, self._start_speech_listener)
            win.destroy()
            if self.capture_active:
                if self.capture_after_id is not None:
                    try:
                        self.after_cancel(self.capture_after_id)
                    except tk.TclError:
                        pass
                self.capture_after_id = self.after(0, self._capture_tick)
            if self.coach_active:
                if self.coach_after_id is not None:
                    try:
                        self.after_cancel(self.coach_after_id)
                    except tk.TclError:
                        pass
                self._schedule_coach(self._coach_interval_ms())
        tk.Button(win, text="Save settings", command=save, bg="#266e5b", fg="white", relief="flat", padx=16, pady=8).grid(row=len(rows)+1, column=1, sticky="e", padx=14, pady=14)


if __name__ == "__main__":
    Companion().mainloop()

