"""Small desktop front end for the existing Emerald tracker CLI."""

import argparse
from collections import deque
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Lock, Thread
import webbrowser

from .main import DATABASE_PATH, PROJECT_ROOT, parse_room_link
from .storage import TrackerStorage


MAX_LOG_LINES = 500


def build_launch(database, action, run_id, *, profile=None, room_link="", token="",
                 remember=False, ca=""):
    """Build a shell-free command and a private child environment."""
    if action not in ("start", "resume") or not run_id.strip():
        raise ValueError("Selecciona o introduce una partida.")
    if profile is not None and (action != "start" or profile not in ("classic", "hardcore")):
        raise ValueError("El perfil solo se elige al crear una partida.")
    args = [sys.executable, "-u", "-m", "apps.tracker.launcher_worker",
            "--database", str(database.absolute()), f"--{action}={run_id}"]
    env = os.environ.copy()
    env.pop("NUZLOCKE_ROOM_TOKEN", None)
    env["PYTHONIOENCODING"] = "utf-8"
    if profile:
        args.extend(["--rules", profile])
    if room_link:
        origin, _ = parse_room_link(room_link)
        args.extend(["--room-link", room_link])
        if ca:
            if not origin.startswith("https://") or not Path(ca).is_file():
                raise ValueError("Selecciona un certificado CA válido para HTTPS.")
            args.extend(["--room-ca", str(Path(ca).absolute())])
        if remember:
            if not token:
                raise ValueError("Introduce un token nuevo para recordarlo.")
            args.append("--remember-token")
        if token:
            env["NUZLOCKE_ROOM_TOKEN"] = token
    elif token or remember or ca:
        raise ValueError("Introduce primero el enlace de la sala.")
    return args, env


class TrackerProcess:
    """One child process, bounded recent output, graceful stop by closing stdin."""

    def __init__(self, args, env):
        self.process = subprocess.Popen(args, cwd=PROJECT_ROOT, env=env, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace")
        self._lines = deque(maxlen=MAX_LOG_LINES)
        self._lock = Lock()
        self._reader = Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        with self.process.stdout as stream:
            for line in stream:
                with self._lock:
                    self._lines.append(line)

    def drain(self):
        with self._lock:
            lines = list(self._lines)
            self._lines.clear()
        return lines

    def poll(self):
        result = self.process.poll()
        if result is not None:
            if not self.process.stdin.closed:
                self.process.stdin.close()
            # Let the GUI drain final output before clearing the child handle.
            if self._reader.is_alive():
                return None
        return result

    def stop(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()


class Launcher:
    def __init__(self, root, database):
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        self.root, self.database = root, database
        self.messagebox, self.filedialog = messagebox, filedialog
        self.child = None
        self.closing = False
        self.stopping = False
        self.run_ids = []
        self.name = tk.StringVar()
        self.profile = tk.StringVar(value="classic")
        self.link = tk.StringVar()
        self.token = tk.StringVar()
        self.ca = tk.StringVar()
        self.remember = tk.BooleanVar()
        self.status = tk.StringVar(value="Tracker detenido")
        root.title("Nuzlocke Tracker — Emerald")
        root.protocol("WM_DELETE_WINDOW", self.close)
        page = ttk.Frame(root, padding=16)
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(4, weight=1)
        ttk.Label(page, text="Nuzlocke Tracker · Pokémon Emerald", font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 10))

        new = ttk.LabelFrame(page, text="Nueva partida", padding=8)
        new.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        new.columnconfigure(1, weight=1)
        ttk.Label(new, text="Nombre").grid(row=0, column=0, sticky="w")
        ttk.Entry(new, textvariable=self.name).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Combobox(new, textvariable=self.profile, values=("classic", "hardcore", "none"),
                     state="readonly", width=12).grid(row=0, column=2, padx=4)
        self.start_button = ttk.Button(new, text="Crear e iniciar", command=lambda: self.launch("start"))
        self.start_button.grid(row=0, column=3)
        ttk.Label(new, text="Hardcore añade límites de nivel; none desactiva las reglas.", wraplength=540).grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 0))

        saved = ttk.LabelFrame(page, text="Partidas guardadas", padding=8)
        saved.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        saved.columnconfigure(0, weight=1)
        self.runs = ttk.Treeview(saved, columns=("run", "snapshot"), show="headings", height=3, selectmode="browse")
        self.runs.heading("run", text="Partida")
        self.runs.heading("snapshot", text="Última observación (UTC)")
        self.runs.column("run", width=190)
        self.runs.column("snapshot", width=240)
        self.runs.grid(row=0, column=0, rowspan=2, sticky="nsew")
        scroll = ttk.Scrollbar(saved, orient="vertical", command=self.runs.yview)
        scroll.grid(row=0, column=1, rowspan=2, sticky="ns")
        self.runs.configure(yscrollcommand=scroll.set)
        self.resume_button = ttk.Button(saved, text="Retomar", command=lambda: self.launch("resume"))
        self.resume_button.grid(row=0, column=2, padx=(6, 0), sticky="ew")
        self.refresh_button = ttk.Button(saved, text="Actualizar", command=self.refresh)
        self.refresh_button.grid(row=1, column=2, padx=(6, 0), sticky="ew")

        room = ttk.LabelFrame(page, text="Sala opcional (deja vacío para jugar en local)", padding=8)
        room.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        room.columnconfigure(1, weight=1)
        ttk.Label(room, text="Enlace").grid(row=0, column=0, sticky="w")
        ttk.Entry(room, textvariable=self.link).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(room, text="Abrir panel", command=self.open_room).grid(row=0, column=2, sticky="ew")
        ttk.Label(room, text="Token").grid(row=1, column=0, sticky="w")
        ttk.Entry(room, textvariable=self.token, show="*").grid(row=1, column=1, sticky="ew", padx=6)
        ttk.Checkbutton(room, text="Recordar / reemplazar", variable=self.remember).grid(row=1, column=2, sticky="w")
        ttk.Label(room, text="CA privada").grid(row=2, column=0, sticky="w")
        ttk.Entry(room, textvariable=self.ca).grid(row=2, column=1, sticky="ew", padx=6)
        ttk.Button(room, text="Elegir PEM", command=self.choose_ca).grid(row=2, column=2, sticky="ew")
        ttk.Label(room, text="Si ya guardaste el token, deja el campo vacío. Usa solo salas de confianza.", wraplength=540).grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        live = ttk.LabelFrame(page, text="Estado del tracker", padding=8)
        live.grid(row=4, column=0, sticky="nsew")
        live.columnconfigure(0, weight=1)
        live.rowconfigure(2, weight=1)
        ttk.Label(live, textvariable=self.status).grid(row=0, column=0, sticky="w")
        self.stop_button = ttk.Button(live, text="Detener", command=self.stop, state="disabled")
        self.stop_button.grid(row=0, column=1, sticky="e")
        ttk.Label(live, text="En mGBA: Tools → Scripting → cargar connect-mgba.lua").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Button(live, text="Copiar ruta", command=self.copy_script).grid(row=1, column=1, sticky="e")
        self.log = tk.Text(live, height=8, wrap="word", state="disabled")
        self.log.grid(row=2, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(live, orient="vertical", command=self.log.yview)
        log_scroll.grid(row=2, column=1, sticky="nsw")
        self.log.configure(yscrollcommand=log_scroll.set)
        self.refresh()
        root.update_idletasks()
        root.minsize(max(620, root.winfo_reqwidth()), max(590, root.winfo_reqheight()))
        root.after(100, self.tick)

    def refresh(self):
        try:
            runs = TrackerStorage.list_runs(self.database)
        except (OSError, sqlite3.Error) as error:
            self.messagebox.showerror("Partidas", str(error), parent=self.root)
            return
        self.runs.delete(*self.runs.get_children())
        self.run_ids = [run["run_id"] for run in runs if run["game_code"] == "BPEE"]
        for index, run in enumerate(run for run in runs if run["game_code"] == "BPEE"):
            self.runs.insert("", "end", iid=str(index), values=(run["run_id"], run["last_snapshot_at"] or "Sin observación"))

    def choose_ca(self):
        path = self.filedialog.askopenfilename(parent=self.root, filetypes=[("PEM", "*.pem"), ("All", "*")])
        if path:
            self.ca.set(path)

    def open_room(self):
        link = self.link.get().strip()
        try:
            parse_room_link(link)
            webbrowser.open(link)
        except ValueError as error:
            self.messagebox.showerror("Sala", str(error), parent=self.root)

    def copy_script(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(str(self.database.absolute().parent / "connect-mgba.lua"))

    def launch(self, action):
        if self.child is not None:
            return
        try:
            if action == "resume":
                selected = self.runs.selection()
                if not selected:
                    raise ValueError("Selecciona una partida guardada.")
                run_id = self.run_ids[int(selected[0])]
                profile = None
            else:
                run_id = self.name.get().strip()
                profile = self.profile.get()
                if profile == "none":
                    profile = None
            args, env = build_launch(self.database, action, run_id, profile=profile,
                                     room_link=self.link.get().strip(), token=self.token.get().strip(),
                                     remember=self.remember.get(), ca=self.ca.get().strip())
            self.child = TrackerProcess(args, env)
        except (OSError, ValueError) as error:
            self.messagebox.showerror("No se pudo iniciar", str(error), parent=self.root)
            return
        self.token.set("")
        self.remember.set(False)
        self.status.set(f"Iniciando: {run_id}")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.resume_button.configure(state="disabled")
        self.refresh_button.configure(state="disabled")
        self.stop_button.configure(state="normal")

    def append_log(self, lines):
        if not lines:
            return
        self.log.configure(state="normal")
        self.log.insert("end", "".join(lines))
        count = int(self.log.index("end-1c").split(".")[0])
        if count > MAX_LOG_LINES:
            self.log.delete("1.0", f"{count - MAX_LOG_LINES + 1}.0")
        self.log.see("end")
        self.log.configure(state="disabled")
        if not self.stopping:
            for line in lines:
                if line.startswith("[INFO] Waiting for mGBA"):
                    self.status.set("Esperando mGBA")
                elif line.startswith("[INFO] Emulator connected"):
                    self.status.set("mGBA conectado")

    def tick(self):
        if self.child is not None:
            self.append_log(self.child.drain())
            result = self.child.poll()
            if result is not None:
                self.append_log(self.child.drain())
                self.child = None
                self.stopping = False
                if self.closing:
                    self.root.destroy()
                    return
                self.status.set("Tracker detenido" if result == 0 else f"Error de inicio o ejecución ({result}); revisa el registro")
                self.start_button.configure(state="normal")
                self.resume_button.configure(state="normal")
                self.refresh_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
                self.refresh()
        self.root.after(100, self.tick)

    def stop(self):
        if self.child is not None and not self.stopping:
            self.stopping = True
            self.status.set("Deteniendo tracker…")
            self.stop_button.configure(state="disabled")
            self.child.stop()

    def close(self):
        if self.child is None:
            self.root.destroy()
        else:
            self.closing = True
            self.stop()


def main():
    parser = argparse.ArgumentParser(description="Nuzlocke Tracker desktop launcher")
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    try:
        import tkinter as tk
    except ImportError:
        parser.exit(1, "Tkinter unavailable. Install Tk support for this Python interpreter; see README.md.\n")
    try:
        root = tk.Tk()
    except tk.TclError:
        parser.exit(1, "Could not open the desktop window. Run in a graphical session with Tk available.\n")
    Launcher(root, args.database)
    root.mainloop()


if __name__ == "__main__":
    main()
