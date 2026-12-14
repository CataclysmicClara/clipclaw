"""Tkinter window. Tkinter ships with Python, so the app has no GUI dependency."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional

from . import __version__, feedback, paths, selfupdate, settings as settings_mod, tools as tools_mod
from .downloader import Cancelled, Job, Tools, find_tools
from .settings import QUALITY_BEST, QUALITY_MP4, VERTICAL_PILLARBOX, VERTICAL_ROTATE

POLL_MS = 80


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.settings = settings_mod.load()
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.tools: Optional[Tools] = None
        self.job: Optional[Job] = None
        self.worker: Optional[threading.Thread] = None
        self.busy = False
        self.pending_update: Optional[tuple] = None

        root.title(f"ClipClaw {__version__}")
        self._set_icon()
        root.minsize(620, 520)
        self._build()
        self._apply_option_states()
        self.root.after(POLL_MS, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.update_tools()
        self.check_for_app_update()

    def _set_icon(self) -> None:
        assets = Path(__file__).with_name("assets")
        try:
            # Keep references so Tk doesn't garbage-collect the images.
            self._icons = [tk.PhotoImage(file=str(assets / f"icon-{s}.png")) for s in (256, 48, 32, 16)]
            self.root.iconphoto(True, *self._icons)
        except (tk.TclError, OSError):
            pass

    # ------------------------------------------------------------------ UI

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 4}
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)

        # Tools
        tools_box = ttk.LabelFrame(main, text="Tools", padding=8)
        tools_box.grid(row=0, column=0, sticky="ew", **pad)
        tools_box.columnconfigure(1, weight=1)
        self.tool_labels = {}
        for i, name in enumerate(tools_mod.TOOLS):
            ttk.Label(tools_box, text=name, width=9).grid(row=i, column=0, sticky="w")
            lbl = ttk.Label(tools_box, text="Checking...", foreground="#666")
            lbl.grid(row=i, column=1, sticky="w")
            self.tool_labels[name] = lbl
        self.update_btn = ttk.Button(tools_box, text="Check for updates", command=self.update_tools)
        self.update_btn.grid(row=0, column=2, rowspan=2, sticky="ne")

        # URLs
        url_box = ttk.LabelFrame(main, text="Video links (one per line)", padding=8)
        url_box.grid(row=1, column=0, sticky="ew", **pad)
        url_box.columnconfigure(0, weight=1)
        self.url_text = tk.Text(url_box, height=3, wrap="none", undo=True)
        self.url_text.grid(row=0, column=0, sticky="ew")
        ttk.Button(url_box, text="Paste", command=self._paste).grid(row=0, column=1, sticky="n", padx=(6, 0))

        # Output folder
        out_box = ttk.LabelFrame(main, text="Save to", padding=8)
        out_box.grid(row=2, column=0, sticky="ew", **pad)
        out_box.columnconfigure(0, weight=1)
        self.out_var = tk.StringVar(value=self.settings.output_dir)
        ttk.Entry(out_box, textvariable=self.out_var).grid(row=0, column=0, sticky="ew")
        ttk.Button(out_box, text="Browse...", command=self._browse).grid(row=0, column=1, padx=(6, 0))
        ttk.Button(out_box, text="Open", command=self._open_folder).grid(row=0, column=2, padx=(6, 0))

        # Options
        opt_box = ttk.LabelFrame(main, text="Options", padding=8)
        opt_box.grid(row=3, column=0, sticky="ew", **pad)
        self.convert_var = tk.BooleanVar(value=self.settings.convert_1080p50)
        self.quality_var = tk.StringVar(value=self.settings.quality)
        self.vertical_var = tk.StringVar(value=self.settings.vertical)

        ttk.Checkbutton(
            opt_box,
            text="Convert to 1080p50 (MP4)",
            variable=self.convert_var,
            command=self._on_option_change,
        ).grid(row=0, column=0, columnspan=3, sticky="w")

        ttk.Label(opt_box, text="Vertical videos:").grid(row=1, column=0, sticky="w", padx=(22, 8))
        self.rotate_rb = ttk.Radiobutton(
            opt_box, text="Rotate to fill the frame", value=VERTICAL_ROTATE,
            variable=self.vertical_var, command=self._on_option_change,
        )
        self.rotate_rb.grid(row=1, column=1, sticky="w")
        self.pillar_rb = ttk.Radiobutton(
            opt_box, text="Pillarbox (black bars)", value=VERTICAL_PILLARBOX,
            variable=self.vertical_var, command=self._on_option_change,
        )
        self.pillar_rb.grid(row=1, column=2, sticky="w", padx=(10, 0))

        ttk.Label(opt_box, text="Without conversion:").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.best_rb = ttk.Radiobutton(
            opt_box, text="Highest quality available", value=QUALITY_BEST,
            variable=self.quality_var, command=self._on_option_change,
        )
        self.best_rb.grid(row=2, column=1, sticky="w", pady=(6, 0))
        self.mp4_rb = ttk.Radiobutton(
            opt_box, text="Highest available MP4", value=QUALITY_MP4,
            variable=self.quality_var, command=self._on_option_change,
        )
        self.mp4_rb.grid(row=2, column=2, sticky="w", padx=(10, 0), pady=(6, 0))

        # Actions and progress
        act = ttk.Frame(main)
        act.grid(row=4, column=0, sticky="ew", **pad)
        act.columnconfigure(2, weight=1)
        self.download_btn = ttk.Button(act, text="Download", command=self.start_download, state="disabled")
        self.download_btn.grid(row=0, column=0)
        self.cancel_btn = ttk.Button(act, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.grid(row=0, column=1, padx=(6, 0))
        self.progress = ttk.Progressbar(act, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=2, sticky="ew", padx=(10, 0))
        self.status_var = tk.StringVar(value="Updating tools...")
        ttk.Label(main, textvariable=self.status_var).grid(row=5, column=0, sticky="w", padx=10)

        # Log
        log_box = ttk.Frame(main)
        log_box.grid(row=6, column=0, sticky="nsew", **pad)
        main.rowconfigure(6, weight=1)
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.log_text = tk.Text(log_box, height=8, state="disabled", wrap="word", font="TkFixedFont")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log_box, command=self.log_text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_text["yscrollcommand"] = scroll.set

        # Bottom bar
        bottom = ttk.Frame(main)
        bottom.grid(row=7, column=0, sticky="ew", padx=10, pady=(2, 0))
        ttk.Button(bottom, text="Bugs / feature requests", command=self.open_feedback).pack(side="right")

    def _apply_option_states(self) -> None:
        converting = self.convert_var.get()
        for rb in (self.rotate_rb, self.pillar_rb):
            rb.state(["!disabled"] if converting else ["disabled"])
        for rb in (self.best_rb, self.mp4_rb):
            rb.state(["disabled"] if converting else ["!disabled"])

    def _on_option_change(self) -> None:
        self._apply_option_states()
        self._save_settings()

    def _save_settings(self) -> None:
        self.settings.output_dir = self.out_var.get().strip() or str(paths.default_download_dir())
        self.settings.convert_1080p50 = self.convert_var.get()
        self.settings.quality = self.quality_var.get()
        self.settings.vertical = self.vertical_var.get()
        try:
            settings_mod.save(self.settings)
        except OSError as exc:
            self._log(f"Could not save settings: {exc}")

    # -------------------------------------------------------------- helpers

    def _log(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _paste(self) -> None:
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return
        current = self.url_text.get("1.0", "end").strip()
        self.url_text.insert("end", ("\n" if current else "") + text.strip())

    def _browse(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.out_var.get() or str(Path.home()))
        if folder:
            self.out_var.set(folder)
            self._save_settings()

    def _open_folder(self) -> None:
        folder = Path(self.out_var.get()).expanduser()
        if not folder.is_dir():
            return
        sysname = paths.system()
        if sysname == "windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sysname == "macos":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        if not busy and self.pending_update:
            # Wait until the tool check or a download has finished.
            self.root.after(200, self._offer_app_update)
        ready = self.tools is not None
        self.download_btn.configure(state="disabled" if busy or not ready else "normal")
        self.cancel_btn.configure(state="normal" if busy and self.job else "disabled")
        self.update_btn.configure(state="disabled" if busy else "normal")

    # ------------------------------------------------------------ feedback

    def open_feedback(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Bugs / feature requests")
        dlg.transient(self.root)
        dlg.minsize(420, 300)
        frame = ttk.Frame(dlg, padding=14)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        kind = tk.StringVar(value="bug")
        kinds = ttk.Frame(frame)
        kinds.grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(kinds, text="Bug", value="bug", variable=kind).pack(side="left")
        ttk.Radiobutton(kinds, text="Feature request", value="feature", variable=kind).pack(side="left", padx=(12, 0))

        ttk.Label(
            frame,
            text="What happened, or what would you like? Include the video link if it's about a download.",
            wraplength=440,
        ).grid(row=1, column=0, sticky="w", pady=(8, 4))
        text = tk.Text(frame, height=10, wrap="word", undo=True)
        text.grid(row=2, column=0, sticky="nsew")
        text.focus_set()

        name_row = ttk.Frame(frame)
        name_row.grid(row=3, column=0, sticky="ew", pady=(8, 0))

        include_log = tk.BooleanVar(value=True)
        has_log = bool(self.log_text.get("1.0", "end").strip())
        log_cb = ttk.Checkbutton(
            frame,
            text="Include the log of this session (video links and file names)",
            variable=include_log,
        )
        log_cb.grid(row=4, column=0, sticky="w", pady=(6, 0))
        if not has_log:
            log_cb.state(["disabled"])
        name_row.columnconfigure(1, weight=1)
        ttk.Label(name_row, text="Your name (optional):").grid(row=0, column=0, sticky="w")
        name_var = tk.StringVar(value=self.settings.feedback_name)
        ttk.Entry(name_row, textvariable=name_var).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(
            frame,
            text=(
                "Only the developer can read your report. The title and your name are public."
                if feedback.REPORT_PUBLIC_KEY
                else "Reports are public, and they include your username. Don't add other personal info."
            ),
            wraplength=440,
            foreground="#9a3412",
        ).grid(row=6, column=0, sticky="w", pady=(6, 0))
        ttk.Label(
            frame,
            text=f"Sent with: {feedback.system_info()}",
            foreground="#666",
            wraplength=440,
        ).grid(row=5, column=0, sticky="w", pady=(6, 0))

        buttons = ttk.Frame(frame)
        buttons.grid(row=7, column=0, sticky="e", pady=(10, 0))
        send_btn = ttk.Button(buttons, text="Send")
        cancel_btn = ttk.Button(buttons, text="Cancel", command=dlg.destroy)
        cancel_btn.pack(side="right")
        send_btn.pack(side="right", padx=(0, 8))

        def done(error: Optional[str]) -> None:
            if not dlg.winfo_exists():
                return
            if error:
                send_btn.configure(state="normal", text="Send")
                messagebox.showerror("ClipClaw", f"Couldn't send your message: {error}", parent=dlg)
            else:
                messagebox.showinfo("ClipClaw", "Thanks! Your message was sent.", parent=dlg)
                dlg.destroy()

        def send() -> None:
            body = text.get("1.0", "end").strip()
            if not body:
                messagebox.showinfo("ClipClaw", "Type a message first.", parent=dlg)
                return
            send_btn.configure(state="disabled", text="Sending...")
            chosen = kind.get()
            log = self.log_text.get("1.0", "end") if include_log.get() else ""
            name = name_var.get().strip()
            if name != self.settings.feedback_name:
                self.settings.feedback_name = name
                self._save_settings()

            # Tk may only be touched from the main thread, so the worker
            # reports back through the event queue.
            def work() -> None:
                try:
                    feedback.send(kind=chosen, text=body, name=name, log=log)
                    err = None
                except Exception as exc:
                    err = str(exc) or exc.__class__.__name__
                self.events.put(("feedback_done", done, err))

            threading.Thread(target=work, daemon=True).start()

        send_btn.configure(command=send)
        dlg.bind("<Escape>", lambda e: dlg.destroy())

    # ----------------------------------------------------- ClipClaw update

    def check_for_app_update(self) -> None:
        def work() -> None:
            found = selfupdate.check()
            if found:
                self.events.put(("app_update", found))

        threading.Thread(target=work, daemon=True).start()

    def _offer_app_update(self) -> None:
        if not self.pending_update or self.busy:
            return
        version, wheel = self.pending_update
        self.pending_update = None

        dlg = tk.Toplevel(self.root)
        dlg.title("ClipClaw update")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        frame = ttk.Frame(dlg, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"ClipClaw {version} is available.", font="TkHeadingFont").pack(anchor="w")
        ttk.Label(frame, text=f"You have version {__version__}.").pack(anchor="w", pady=(4, 0))
        if selfupdate.update_method() == "installer":
            note = "Updating closes ClipClaw and runs the installer in a new window."
        else:
            note = "Updating installs the new version and restarts ClipClaw."
        ttk.Label(frame, text=note, foreground="#555").pack(anchor="w", pady=(8, 12))
        buttons = ttk.Frame(frame)
        buttons.pack(anchor="e")

        def update() -> None:
            dlg.destroy()
            self._run_app_update(version, wheel)

        ttk.Button(buttons, text=f"Stay on {__version__}", command=dlg.destroy).pack(side="right")
        ttk.Button(buttons, text="Update", command=update).pack(side="right", padx=(0, 8))
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dlg.winfo_width()) // 2
        y = self.root.winfo_rooty() + 120
        dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        dlg.grab_set()

    def _run_app_update(self, version: str, wheel: str) -> None:
        if selfupdate.update_method() == "installer":
            try:
                selfupdate.launch_windows_installer()
            except Exception as exc:
                messagebox.showerror("ClipClaw", f"Could not start the installer: {exc}")
                return
            self._on_close()
            return

        self._set_busy(True)
        self.status_var.set(f"Updating ClipClaw to {version}...")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)

        def work() -> None:
            try:
                selfupdate.pip_upgrade(wheel, log=lambda m: self.events.put(("log", m)))
                self.events.put(("app_updated", version, None))
            except Exception as exc:
                self.events.put(("app_updated", version, str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _after_app_update(self, version: str, error: Optional[str]) -> None:
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self._set_busy(False)
        if error:
            self.status_var.set("Update failed")
            self._log(error)
            messagebox.showerror("ClipClaw", error)
            return
        self.status_var.set(f"Updated to {version}")
        if messagebox.askyesno("ClipClaw", f"ClipClaw {version} is installed. Restart now to use it?"):
            self._save_settings()
            self.root.destroy()
            selfupdate.restart()

    # ---------------------------------------------------------- tool update

    def update_tools(self) -> None:
        self._set_busy(True)
        self.status_var.set("Checking for tool updates...")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        for lbl in self.tool_labels.values():
            lbl.configure(text="Checking...", foreground="#666")

        def work() -> None:
            def prog(label: str, done: int, total: int) -> None:
                self.events.put(("tool_progress", label, done, total))

            try:
                result = tools_mod.update_all(log=lambda m: self.events.put(("log", m)), progress=prog)
                self.events.put(("tools_done", result))
            except Exception as exc:  # defensive: never leave the UI stuck
                self.events.put(("log", f"Tool update failed: {exc}"))
                self.events.put(("tools_done", None))

        threading.Thread(target=work, daemon=True).start()

    def _show_tools(self, result: Optional[tools_mod.UpdateResult]) -> None:
        colours = {"ok": "#1a7f37", "updated": "#1a7f37", "system": "#9a6700", "error": "#9a6700", "missing": "#cf222e"}
        if result:
            for name, lbl in self.tool_labels.items():
                st = result.tools.get(name)
                if not st:
                    lbl.configure(text="Unknown", foreground="#cf222e")
                    continue
                text = f"{st.version or 'version unknown'}  ({st.message})" if st.path else st.message
                lbl.configure(text=text, foreground=colours.get(st.state, "#000"))
        self.tools = find_tools()
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        if self.tools:
            self.status_var.set("Ready")
        else:
            self.status_var.set("yt-dlp, ffmpeg or ffprobe is missing. Check your connection and try again.")
        self._set_busy(False)

    # ------------------------------------------------------------- download

    def start_download(self) -> None:
        urls = [u.strip() for u in self.url_text.get("1.0", "end").splitlines() if u.strip()]
        if not urls:
            messagebox.showinfo("ClipClaw", "Paste a video link first.")
            return
        if not self.tools:
            return
        self._save_settings()
        snapshot = settings_mod.Settings(**vars(self.settings))
        self.job = Job(
            self.tools,
            snapshot,
            log=lambda m: self.events.put(("log", m)),
            progress=lambda label, pct: self.events.put(("progress", label, pct)),
        )
        self._set_busy(True)
        self.progress.configure(value=0)
        job = self.job

        def work() -> None:
            done: List[Path] = []
            failed = 0
            for i, url in enumerate(urls, 1):
                self.events.put(("status", f"[{i}/{len(urls)}] Starting..."))
                try:
                    done += job.run(url)
                except Cancelled:
                    self.events.put(("log", "Cancelled."))
                    break
                except Exception as exc:
                    failed += 1
                    self.events.put(("log", f"Failed: {exc}"))
            self.events.put(("download_done", done, failed))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def cancel(self) -> None:
        if self.job:
            # Stopping the processes can take a moment on Windows
            # (taskkill), so keep the window responsive.
            threading.Thread(target=self.job.cancel, daemon=True).start()
            self.status_var.set("Cancelling...")

    # ------------------------------------------------------------ event loop

    def _poll(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._log(event[1])
                elif kind == "status":
                    self.status_var.set(event[1])
                elif kind == "progress":
                    _, label, pct = event
                    self.progress.configure(value=pct)
                    self.status_var.set(f"{label}  {pct:.0f}%")
                elif kind == "tool_progress":
                    _, label, done, total = event
                    mb = done / 1_048_576
                    if total:
                        self.status_var.set(f"Downloading {label}: {mb:.1f} of {total / 1_048_576:.1f} MB")
                    else:
                        self.status_var.set(f"Downloading {label}: {mb:.1f} MB")
                elif kind == "tools_done":
                    self._show_tools(event[1])
                elif kind == "app_update":
                    self.pending_update = event[1]
                    self._offer_app_update()
                elif kind == "app_updated":
                    self._after_app_update(event[1], event[2])
                elif kind == "feedback_done":
                    _, callback, error = event
                    callback(error)
                elif kind == "download_done":
                    _, done, failed = event
                    for f in done:
                        self._log(f"Saved {f}")
                    msg = f"Finished: {len(done)} saved"
                    if failed:
                        msg += f", {failed} failed (see log)"
                    self.status_var.set(msg)
                    self.job = None
                    self._set_busy(False)
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self._poll)

    def _on_close(self) -> None:
        if self.job:
            self.job.cancel()
            # Give the worker a moment to stop and delete its temp folder,
            # so closing mid-download doesn't leave .clipclaw-* folders in
            # the output folder.
            if self.worker and self.worker.is_alive():
                self.status_var.set("Stopping...")
                self.root.update_idletasks()
                self.worker.join(timeout=10)
        self._save_settings()
        self.root.destroy()


def main() -> None:
    if sys.platform.startswith("win"):
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            # Without this the taskbar groups the window under python.exe
            # and shows Python's icon instead of ours.
            from ctypes import windll

            windll.shell32.SetCurrentProcessExplicitAppUserModelID("ClipClaw.ClipClaw")
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
