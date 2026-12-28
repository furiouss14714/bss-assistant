import os
import ctypes
import subprocess
import shutil
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

import win32com.client
import winreg


APP_NAME = "BSS AI Companion"
INSTALL_DIR = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Programs" / APP_NAME
START_MENU = Path(os.getenv("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\BSSAICompanion"


def resource_path(relative):
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return root / relative


def installer_version():
    try:
        return resource_path(Path("version") / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "1.0.0"


VERSION = installer_version()


def apply_update(wait_pid):
    if wait_pid:
        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, int(wait_pid))
        if handle:
            ctypes.windll.kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
            ctypes.windll.kernel32.CloseHandle(handle)
    source = resource_path(Path("app") / "BSS AI Companion.exe")
    if not source.exists():
        raise FileNotFoundError("The update installer does not contain the app file.")
    install_dir = INSTALL_DIR
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            saved_path, _ = winreg.QueryValueEx(key, "InstallLocation")
            if saved_path:
                install_dir = Path(saved_path)
    except OSError:
        pass
    install_dir.mkdir(parents=True, exist_ok=True)
    app_path = install_dir / "BSS AI Companion.exe"
    shutil.copy2(source, app_path)
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, VERSION)
    except OSError:
        pass
    os.startfile(app_path)


def ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


class Setup(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Install " + APP_NAME)
        self.geometry("620x500")
        self.minsize(620, 500)
        self.resizable(False, False)
        self.configure(bg="#111821")
        self.install_dir = INSTALL_DIR
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        tk.Label(self, text="Install BSS AI Companion", bg="#111821", fg="#f1f5fa", font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=28, pady=(26, 6))
        tk.Label(self, text="A desktop sidekick for Bee Swarm Simulator", bg="#111821", fg="#a7b5c5", font=("Segoe UI", 10)).pack(anchor="w", padx=30)
        card = tk.Frame(self, bg="#1a2531", padx=18, pady=16)
        card.pack(fill="x", padx=28, pady=24)
        tk.Label(card, text="Installs for your Windows account", bg="#1a2531", fg="#f1f5fa", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(card, text="Install folder", bg="#1a2531", fg="#a7b5c5").pack(anchor="w", pady=(8, 5))
        path_row = tk.Frame(card, bg="#1a2531")
        path_row.pack(fill="x", pady=(0, 12))
        self.install_path = tk.StringVar(value=str(self.install_dir))
        tk.Entry(path_row, textvariable=self.install_path, bg="#101821", fg="#f1f5fa", insertbackground="#f1f5fa", relief="flat").pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
        tk.Button(path_row, text="Browse…", command=self.browse_install_dir, bg="#263545", fg="#f1f5fa", relief="flat", padx=10, pady=5).pack(side="right")
        self.desktop = tk.BooleanVar(value=True)
        tk.Checkbutton(card, text="Add a desktop shortcut", variable=self.desktop, bg="#1a2531", fg="#f1f5fa", activebackground="#1a2531", activeforeground="#f1f5fa", selectcolor="#263545").pack(anchor="w")
        self.progress = ttk.Progressbar(self, mode="indeterminate", length=560)
        self.status = tk.Label(self, text="Ready to install — click Install to continue", bg="#111821", fg="#a7b5c5", anchor="w")
        self.status.pack(fill="x", padx=30)
        row = tk.Frame(self, bg="#111821")
        row.pack(fill="x", padx=28, pady=18)
        tk.Button(row, text="Cancel", command=self.destroy, bg="#263545", fg="#f1f5fa", relief="flat", padx=16, pady=9).pack(side="right")
        self.install_button = tk.Button(row, text="Install", command=self.install, bg="#267e63", fg="white", relief="flat", padx=22, pady=9, font=("Segoe UI", 10, "bold"))
        self.install_button.pack(side="right", padx=(0, 8))

    def browse_install_dir(self):
        selected = filedialog.askdirectory(parent=self, title="Choose installation folder", initialdir=self.install_path.get() or str(INSTALL_DIR), mustexist=False)
        if selected:
            self.install_path.set(selected)

    def shortcut(self, path, target, args="", icon=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        shortcut = win32com.client.Dispatch("WScript.Shell").CreateShortCut(str(path))
        shortcut.Targetpath = str(target)
        shortcut.Arguments = args
        shortcut.WorkingDirectory = str(Path(target).parent)
        if icon:
            shortcut.IconLocation = str(icon)
        shortcut.save()

    def install(self):
        self.install_button.configure(state="disabled")
        self.progress.pack(padx=28, pady=(10, 7))
        self.progress.start(10)
        self.status.configure(text="Installing…")
        self.update_idletasks()
        try:
            source = resource_path(Path("app") / "BSS AI Companion.exe")
            if not source.exists():
                raise FileNotFoundError("The app payload is missing from this installer.")
            path_value = self.install_path.get().strip()
            if not path_value:
                raise ValueError("Choose an installation folder first.")
            self.install_dir = Path(path_value).expanduser()
            self.install_dir.mkdir(parents=True, exist_ok=True)
            app_path = self.install_dir / "BSS AI Companion.exe"
            shutil.copy2(source, app_path)
            self.shortcut(START_MENU / "BSS AI Companion.lnk", app_path, icon=app_path)
            if self.desktop.get():
                desktop = Path(os.getenv("USERPROFILE", str(Path.home()))) / "Desktop"
                self.shortcut(desktop / "BSS AI Companion.lnk", app_path, icon=app_path)
            self.create_uninstaller()
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
                values = {"DisplayName": APP_NAME, "DisplayVersion": VERSION, "Publisher": "BSS AI Companion", "InstallLocation": str(self.install_dir), "DisplayIcon": str(app_path), "UninstallString": f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{self.install_dir / "uninstall.ps1"}"', "NoModify": 1, "NoRepair": 1}
                for name, value in values.items():
                    winreg.SetValueEx(key, name, 0, winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ, value)
            self.progress.stop()
            self.status.configure(text="Installation complete")
            if messagebox.askyesno("Installed", "BSS AI Companion is installed. Launch it now?", parent=self):
                os.startfile(app_path)
            self.destroy()
        except Exception as exc:
            self.progress.stop()
            self.install_button.configure(state="normal")
            self.status.configure(text="Setup could not finish")
            messagebox.showerror("Install failed", str(exc), parent=self)

    def create_uninstaller(self):
        uninstaller = self.install_dir / "uninstall.ps1"
        install_ps = ps_quote(self.install_dir)
        start_menu_ps = ps_quote(START_MENU)
        desktop_ps = ps_quote(Path(os.getenv("USERPROFILE", str(Path.home()))) / "Desktop" / "BSS AI Companion.lnk")
        key_ps = ps_quote("HKCU:\\" + UNINSTALL_KEY)
        script = f"""$ErrorActionPreference = 'SilentlyContinue'
$install = {install_ps}
Get-Process -Name 'BSS AI Companion' | Stop-Process -Force
Remove-Item -LiteralPath {start_menu_ps} -Recurse -Force
Remove-Item -LiteralPath {desktop_ps} -Force
Remove-Item -LiteralPath {key_ps} -Recurse -Force
$cleanup = 'Start-Sleep -Seconds 2; Remove-Item -LiteralPath ' + {install_ps} + ' -Recurse -Force'
Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -ArgumentList @('-NoProfile', '-Command', $cleanup)
"""
        uninstaller.write_text(script, encoding="utf-8")
        self.shortcut(START_MENU / "Uninstall BSS AI Companion.lnk", "powershell.exe", f'-NoProfile -ExecutionPolicy Bypass -File "{uninstaller}"')


if __name__ == "__main__":
    if "--apply-update" in sys.argv:
        pid = None
        if "--wait-for" in sys.argv:
            try:
                pid = sys.argv[sys.argv.index("--wait-for") + 1]
            except IndexError:
                pass
        apply_update(pid)
    else:
        Setup().mainloop()

