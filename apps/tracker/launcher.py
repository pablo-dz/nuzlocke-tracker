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
from . import invitations
from .host_service import HostService
from .room_client import RoomClient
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


def choose_invitation_run(parent, run_ids):
    """Choose the local run before consuming an invitation."""
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    class RunDialog(simpledialog.Dialog):
        def body(self, frame):
            ttk.Label(frame, text="Invitación recibida. Elige tu partida para conectarte.",
                      wraplength=400).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            self.action = tk.StringVar(master=frame, value="start")
            self.name = tk.StringVar(master=frame)
            self.profile = tk.StringVar(master=frame, value="classic")
            self.saved = tk.StringVar(master=frame, value=run_ids[0] if run_ids else "")
            ttk.Radiobutton(frame, text="Crear una partida nueva", value="start",
                            variable=self.action, command=self.update_fields).grid(row=1, column=0, columnspan=2, sticky="w")
            self.entry = ttk.Entry(frame, textvariable=self.name, width=28)
            self.entry.grid(row=2, column=0, sticky="ew", padx=(12, 6), pady=4)
            self.rules = ttk.Combobox(frame, textvariable=self.profile, values=("classic", "hardcore", "none"),
                                      state="readonly", width=12)
            self.rules.grid(row=2, column=1, sticky="ew")
            ttk.Radiobutton(frame, text="Retomar una partida guardada", value="resume", variable=self.action,
                            command=self.update_fields, state="normal" if run_ids else "disabled").grid(row=3, column=0, columnspan=2, sticky="w")
            self.existing = ttk.Combobox(frame, textvariable=self.saved, values=run_ids, state="disabled")
            self.existing.grid(row=4, column=0, columnspan=2, sticky="ew", padx=(12, 0), pady=4)
            ttk.Label(frame, text="La invitación se acepta al pulsar Unirse e iniciar.",
                      wraplength=400).grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
            return self.entry

        def buttonbox(self):
            box = ttk.Frame(self)
            ttk.Button(box, text="Unirse e iniciar", command=self.ok).pack(side="left", padx=5, pady=5)
            ttk.Button(box, text="Cancelar", command=self.cancel).pack(side="left", padx=5, pady=5)
            self.bind("<Return>", self.ok)
            self.bind("<Escape>", self.cancel)
            box.pack()

        def update_fields(self):
            new = self.action.get() == "start"
            self.entry.configure(state="normal" if new else "disabled")
            self.rules.configure(state="readonly" if new else "disabled")
            self.existing.configure(state="disabled" if new else "readonly")
            (self.entry if new else self.existing).focus_set()

        def validate(self):
            if self.action.get() == "start":
                name = self.name.get().strip()
                if not name or name in run_ids:
                    messagebox.showerror("Partida", "Introduce un nombre nuevo para tu partida.", parent=self)
                    return False
                self.result = ("start", name, self.profile.get())
            else:
                if self.saved.get() not in run_ids:
                    return False
                self.result = ("resume", self.saved.get(), None)
            return True

    return RunDialog(parent, title="Unirse a una sala · Elige tu partida").result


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
        from tkinter import filedialog, messagebox, simpledialog, ttk

        self.root, self.database = root, database
        self.messagebox, self.filedialog, self.simpledialog = messagebox, filedialog, simpledialog
        self.child = None
        self.host_service = HostService()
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
        self.host_status = tk.StringVar(value="Servidor de anfitrión detenido")
        self.room_status = tk.StringVar(value="Sin sala nueva. Al retomar se recupera la conexión guardada.")
        self.pending_profile = None
        self.pending_invitation = None
        self.local_only = False
        self.last_room_access = None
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

        room = ttk.LabelFrame(page, text="Multijugador (opcional)", padding=8)
        room.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        room.columnconfigure(0, weight=1)
        ttk.Label(room, textvariable=self.room_status, wraplength=540).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Button(room, text="Crear sala / invitar amigos", command=self.admin_rooms).grid(row=1, column=0, sticky="ew", padx=3)
        ttk.Button(room, text="Unirse con invitación", command=self.join_invitation).grid(row=1, column=1, sticky="ew", padx=3)
        ttk.Button(room, text="Jugar sin sala", command=self.choose_local).grid(row=1, column=2, sticky="ew", padx=3)
        self.host_button = ttk.Button(room, text="Iniciar servidor de anfitrión", command=self.start_host)
        self.host_button.grid(row=3, column=0, sticky="w", padx=3, pady=3)
        ttk.Label(room, textvariable=self.host_status, wraplength=300).grid(row=3, column=1, columnspan=2, sticky="w")
        advanced = ttk.LabelFrame(room, text="Conexión avanzada", padding=6)
        advanced.columnconfigure(1, weight=1)
        ttk.Label(advanced, text="Enlace").grid(row=0, column=0, sticky="w")
        ttk.Entry(advanced, textvariable=self.link).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(advanced, text="Abrir panel", command=self.open_room).grid(row=0, column=2, sticky="ew")
        ttk.Label(advanced, text="Token (flujo anterior)").grid(row=1, column=0, sticky="w")
        ttk.Entry(advanced, textvariable=self.token, show="*").grid(row=1, column=1, sticky="ew", padx=6)
        ttk.Checkbutton(advanced, text="Recordar / reemplazar", variable=self.remember).grid(row=1, column=2, sticky="w")
        ttk.Label(advanced, text="CA privada").grid(row=2, column=0, sticky="w")
        ttk.Entry(advanced, textvariable=self.ca).grid(row=2, column=1, sticky="ew", padx=6)
        ttk.Button(advanced, text="Elegir PEM", command=self.choose_ca).grid(row=2, column=2, sticky="ew")
        ttk.Button(advanced, text="Administración manual", command=lambda: self.admin_rooms(manual=True)).grid(row=3, column=0, columnspan=3, sticky="w")
        def toggle_advanced():
            if advanced.winfo_ismapped():
                advanced.grid_remove()
            else:
                advanced.grid(row=4, column=0, columnspan=3, sticky="ew")
        ttk.Button(room, text="Configuración avanzada", command=toggle_advanced).grid(row=2, column=0, sticky="w", pady=4)
        ttk.Button(room, text="Ver sala en navegador", command=self.open_room).grid(row=2, column=1, columnspan=2, sticky="e", pady=4)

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
        try:
            if self.last_room_access and self.last_room_access.get("token"):
                link = invitations.dashboard_access_link({"link": self.last_room_access["room_link"],
                        "token": self.last_room_access["token"], "ca": self.last_room_access.get("ca", "")})
            else:
                link = self.link.get().strip()
                if not link:
                    raise ValueError("Inicia o retoma primero una partida multijugador.")
                parse_room_link(link)
            webbrowser.open(link)
        except ValueError as error:
            self.messagebox.showerror("Sala", str(error), parent=self.root)

    def start_host(self):
        try:
            self.host_service.start()
        except (OSError, ValueError, sqlite3.Error) as error:
            self.messagebox.showerror("Servidor", str(error), parent=self.root)
            return False
        self.host_status.set("Servidor activo en este equipo · conserva esta ventana abierta")
        self.host_button.configure(state="disabled")
        return True

    def admin_rooms(self, *, manual=False):
        if self.child is not None:
            self.messagebox.showerror("Salas", "Detén primero el tracker.", parent=self.root)
            return
        try:
            invitations.vault_required()
        except ValueError as error:
            self.messagebox.showerror("Sala", str(error), parent=self.root)
            return
        from .room_admin import GuestOriginSettings, RoomAdmin
        if manual:
            RoomAdmin(self.root, self.apply_room_credentials)
        elif self.start_host():
            settings = GuestOriginSettings(self.host_service.database)
            try:
                guest_origin = settings.load()
            except (OSError, ValueError) as error:
                self.messagebox.showerror("Acceso remoto", f"No se pudo leer la dirección guardada: {error}", parent=self.root)
                return
            RoomAdmin(self.root, self.apply_room_credentials, database=self.host_service.database, managed=True,
                      origin=f"http://127.0.0.1:{self.host_service.server.server_port}",
                      guest_settings=settings, guest_origin=guest_origin)

    def apply_room_credentials(self, link, token, name):
        self.pending_profile = {"link": link, "token": token, "name": name, "ca": ""}
        self.pending_invitation = None
        self.local_only = False
        self.link.set("")
        self.token.set("")
        self.remember.set(False)
        self.room_status.set(f"Sala preparada para {name}. Crea o retoma tu partida.")

    def join_invitation(self):
        if self.child is not None:
            self.messagebox.showerror("Sala", "Detén primero el tracker.", parent=self.root)
            return
        value = self.simpledialog.askstring("Unirse a una sala", "Pega la invitación privada que te envió el anfitrión.",
                                            show="*", parent=self.root)
        if not value:
            return
        try:
            invitations.parse_invitation(value)
            invitations.vault_required()
        except ValueError as error:
            self.messagebox.showerror("Invitación", str(error), parent=self.root)
            return
        choice = choose_invitation_run(self.root, tuple(self.run_ids))
        if choice is None:
            return
        action, run_id, profile = choice
        self.pending_invitation = value.strip()
        self.pending_profile = None
        self.local_only = False
        self.link.set("")
        self.token.set("")
        self.remember.set(False)
        self.room_status.set("Invitación preparada. Si el inicio falla, reintenta la partida seleccionada.")
        if action == "start":
            self.name.set(run_id)
            self.profile.set(profile)
        else:
            self.runs.selection_set(str(self.run_ids.index(run_id)))
        self.launch(action)

    def choose_local(self):
        if self.child is not None:
            return
        self.pending_invitation = self.pending_profile = None
        self.local_only = True
        self.link.set("")
        self.token.set("")
        self.remember.set(False)
        self.ca.set("")
        self.room_status.set("Modo local para el próximo inicio (no elimina conexiones guardadas).")

    def room_options(self, action, run_id):
        """Resolve a private invitation or saved profile before starting the child."""
        ca = self.ca.get().strip()
        if self.pending_invitation or self.pending_profile:
            vault = invitations.vault_required()
            previous = invitations.load_profile(vault, self.database, run_id)
            if previous and not self.messagebox.askyesno("Cambiar conexión", "Esta partida ya tiene una sala guardada. "
                    "¿Quieres sustituir su conexión?", parent=self.root):
                raise ValueError("No se cambió la conexión guardada.")
            if self.pending_invitation:
                self.pending_profile = invitations.redeem(self.pending_invitation, ca)
                self.pending_invitation = None
            profile = dict(self.pending_profile)
            profile["ca"] = ca or profile["ca"]
            origin, room_id = parse_room_link(profile["link"])
            RoomClient(origin, room_id, profile["token"], cafile=profile["ca"] or None)
            invitations.save_profile(vault, self.database, run_id, profile)
            self.room_status.set(f"Conexión guardada para {profile['name']}.")
            return dict(room_link=profile["link"], token=profile["token"], ca=profile["ca"])
        if self.local_only:
            self.room_status.set("Partida local, sin conexión multijugador.")
            return {}
        if self.link.get().strip():
            return dict(room_link=self.link.get().strip(), token=self.token.get().strip(),
                        remember=self.remember.get(), ca=ca)
        if action == "resume":
            vault = invitations.native_store()
            if vault is not None:
                profile = invitations.load_profile(vault, self.database, run_id)
                if profile:
                    self.room_status.set(f"Retomando la conexión de {profile['name']}.")
                    return dict(room_link=profile["link"], token=profile["token"], ca=profile["ca"])
        self.room_status.set("Partida local, sin conexión multijugador.")
        return {}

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
            if not run_id.strip():
                raise ValueError("Selecciona o introduce una partida.")
            if action == "start" and run_id in self.run_ids:
                raise ValueError("Ya existe una partida con ese nombre. Retómala o elige otro nombre.")
            options = self.room_options(action, run_id)
            args, env = build_launch(self.database, action, run_id, profile=profile, **options)
            self.child = TrackerProcess(args, env)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.messagebox.showerror("No se pudo iniciar", str(error), parent=self.root)
            return
        self.last_room_access = options if options.get("room_link") else None
        self.pending_profile = self.pending_invitation = None
        self.local_only = False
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
                    self.finish_close()
                    return
                self.status.set("Tracker detenido" if result == 0 else f"Error de inicio o ejecución ({result}); revisa el registro")
                self.start_button.configure(state="normal")
                self.resume_button.configure(state="normal")
                self.refresh_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
                self.refresh()
        if not self.host_service.running and str(self.host_button.cget("state")) == "disabled":
            self.host_status.set("Servidor de anfitrión detenido")
            self.host_button.configure(state="normal")
        self.root.after(100, self.tick)

    def stop(self):
        if self.child is not None and not self.stopping:
            self.stopping = True
            self.status.set("Deteniendo tracker…")
            self.stop_button.configure(state="disabled")
            self.child.stop()

    def finish_close(self):
        self.host_service.stop()
        self.root.destroy()

    def close(self):
        if self.closing:
            return
        if self.host_service.running and not self.messagebox.askyesno(
                "Cerrar servidor", "Al cerrar esta ventana tus amigos perderán la conexión al servidor. ¿Cerrar?",
                parent=self.root):
            return
        if self.child is None:
            self.finish_close()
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
    launcher = Launcher(root, args.database)
    try:
        root.mainloop()
    finally:
        launcher.host_service.stop()


if __name__ == "__main__":
    main()
