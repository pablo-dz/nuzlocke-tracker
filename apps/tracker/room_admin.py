"""Local host administration; players receive a private, one-use invitation."""
from contextlib import closing
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit
from uuid import UUID

from apps.rooms.server import DEFAULT_DATABASE
from apps.rooms.storage import RoomStore
from .invitations import invitation_link
from .main import parse_room_link

DEFAULT_ORIGIN = "http://127.0.0.1:8770"


def room_link(origin, room_id):
    """Generate a credential-free link with the existing transport restrictions."""
    if not isinstance(origin, str) or any(c.isspace() or ord(c) < 32 for c in origin):
        raise ValueError("Invalid server origin")
    endpoint = urlsplit(origin)
    if (endpoint.path not in ("", "/") or endpoint.query or endpoint.fragment
            or endpoint.username is not None or "?" in origin or "#" in origin):
        raise ValueError("Enter only the server origin (scheme, host and port)")
    link = f"{endpoint.scheme}://{endpoint.netloc}/dashboard?room={UUID(room_id)}"
    parse_room_link(link)
    return link


class RoomAdmin:
    """The local server operator creates rooms and distributes named invitations."""
    def __init__(self, parent, use_credentials, *, database=DEFAULT_DATABASE):
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        self.window = tk.Toplevel(parent)
        self.window.title("Nuzlocke Tracker · Crear sala e invitar")
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.grab_set()
        self.use_credentials = use_credentials
        self.messagebox, self.filedialog = messagebox, filedialog
        self.database = Path(database).absolute()
        self.origin = tk.StringVar(value=DEFAULT_ORIGIN)
        self.db_label = tk.StringVar(value=str(self.database))
        self.name, self.owner, self.guest = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.status = tk.StringVar(value="Crea una sala o elige una existente.")
        self.rooms, self.members = [], []
        self.invitation = None
        page = ttk.Frame(self.window, padding=16)
        page.pack(fill="both", expand=True)
        page.columnconfigure(1, weight=1)
        ttk.Label(page, text="1. Crea tu sala", font=("TkDefaultFont", 13, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(page, text="Nombre de sala").grid(row=1, column=0, sticky="w")
        ttk.Entry(page, textvariable=self.name).grid(row=1, column=1, sticky="ew")
        ttk.Label(page, text="Tu nombre").grid(row=2, column=0, sticky="w")
        ttk.Entry(page, textvariable=self.owner).grid(row=2, column=1, sticky="ew")
        ttk.Button(page, text="Crear sala", command=self.create).grid(row=2, column=2)
        ttk.Label(page, text="Salas existentes").grid(row=3, column=0, sticky="w")
        self.room_list = ttk.Combobox(page, state="readonly")
        self.room_list.grid(row=3, column=1, sticky="ew")
        self.room_list.bind("<<ComboboxSelected>>", lambda _: self.select_room())
        ttk.Button(page, text="Recuperar acceso del anfitrión", command=self.recover_host).grid(row=3, column=2)
        ttk.Separator(page).grid(row=4, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(page, text="2. Invita a tus amigos", font=("TkDefaultFont", 13, "bold")).grid(row=5, column=0, columnspan=3, sticky="w")
        ttk.Label(page, text="Nombre del amigo").grid(row=6, column=0, sticky="w")
        ttk.Entry(page, textvariable=self.guest).grid(row=6, column=1, sticky="ew")
        ttk.Button(page, text="Crear invitación", command=self.invite).grid(row=6, column=2)
        ttk.Label(page, text="Participantes").grid(row=7, column=0, sticky="w")
        self.member_list = ttk.Combobox(page, state="readonly")
        self.member_list.grid(row=7, column=1, sticky="ew")
        self.member_list.bind("<<ComboboxSelected>>", lambda _: self.clear_invitation())
        ttk.Button(page, text="Renovar invitación", command=self.renew).grid(row=7, column=2)
        ttk.Label(page, textvariable=self.status, wraplength=540).grid(row=8, column=0, columnspan=3, sticky="w")
        self.copy_button = ttk.Button(page, text="Copiar invitación privada", command=self.copy, state="disabled")
        self.copy_button.grid(row=9, column=0, columnspan=2, sticky="w")
        ttk.Button(page, text="Volver al juego", command=self.close).grid(row=9, column=2, sticky="e")
        advanced = ttk.LabelFrame(page, text="Configuración del servidor (solo anfitrión)", padding=6)
        advanced.columnconfigure(1, weight=1)
        ttk.Label(advanced, text="Base de salas").grid(row=0, column=0)
        ttk.Entry(advanced, textvariable=self.db_label, state="readonly").grid(row=0, column=1, sticky="ew")
        ttk.Button(advanced, text="Elegir base", command=self.choose_database).grid(row=0, column=2)
        ttk.Label(advanced, text="Servidor").grid(row=1, column=0)
        ttk.Entry(advanced, textvariable=self.origin).grid(row=1, column=1, sticky="ew")
        ttk.Button(advanced, text="Actualizar", command=self.refresh).grid(row=1, column=2)
        def toggle():
            if advanced.winfo_ismapped():
                advanced.grid_remove()
            else:
                advanced.grid(row=12, column=0, columnspan=3, sticky="ew")
        ttk.Button(page, text="Configuración avanzada", command=toggle).grid(row=11, column=0, columnspan=3, sticky="w")
        self.origin.trace_add("write", lambda *_: self.clear_invitation())
        for child in page.winfo_children():
            if child != advanced:
                child.grid_configure(padx=3, pady=3)
        self.refresh()

    def error(self, error):
        self.messagebox.showerror("Salas", str(error), parent=self.window)

    def clear_invitation(self):
        self.invitation = None
        self.copy_button.configure(state="disabled")
        self.status.set("Selecciona una sala para invitar. Las invitaciones son privadas y de un solo uso.")

    def choose_database(self):
        path = self.filedialog.askopenfilename(parent=self.window, initialdir=str(self.database.parent),
                                                filetypes=[("SQLite", "*.sqlite3"), ("All", "*")])
        if path:
            self.database = Path(path).absolute()
            self.db_label.set(str(self.database))
            self.refresh()

    def selected_room(self):
        index = self.room_list.current()
        if not 0 <= index < len(self.rooms):
            raise ValueError("Selecciona una sala.")
        return self.rooms[index]

    def refresh(self, selected=None):
        self.clear_invitation()
        self.rooms, self.members = [], []
        self.room_list.configure(values=())
        self.room_list.set("")
        self.member_list.configure(values=())
        self.member_list.set("")
        try:
            if self.database.exists():
                with closing(RoomStore(self.database)) as store:
                    self.rooms = store.list_rooms()
            self.room_list.configure(values=[f"{room.name} · {room.id[:8]}" for room in self.rooms])
            if self.rooms:
                self.room_list.current(next((i for i, r in enumerate(self.rooms) if r.id == selected), 0))
                self.select_room()
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)

    def select_room(self, player_id=None):
        self.clear_invitation()
        self.members = []
        self.member_list.configure(values=())
        self.member_list.set("")
        try:
            room = self.selected_room()
            with closing(RoomStore(self.database)) as store:
                self.members = store.list_members(room.id)
            self.member_list.configure(values=[f"{m.display_name} · {m.player_id[:8]}" for m in self.members])
            if self.members:
                self.member_list.current(next((i for i, m in enumerate(self.members)
                                               if m.player_id == (player_id or room.owner_id)), 0))
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)

    def create(self):
        try:
            room_link(self.origin.get().strip(), "00000000-0000-0000-0000-000000000000")
            self.database.parent.mkdir(parents=True, exist_ok=True)
            with closing(RoomStore(self.database)) as store:
                room, token = store.create_room_with_owner(self.name.get(), self.owner.get())
            self.refresh(room.id)
            self.use_credentials(room_link(self.origin.get().strip(), room.id), token, self.owner.get().strip())
            self.status.set("Sala creada y tu acceso preparado. Ahora puedes invitar a tus amigos.")
            self.name.set("")
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)

    def recover_host(self):
        try:
            room = self.selected_room()
            link = room_link(self.origin.get().strip(), room.id)
            if not self.messagebox.askyesno("Recuperar acceso", "Usa esta opción solo si perdiste el acceso. "
                    "Se cerrará el acceso anterior del anfitrión. ¿Continuar?", parent=self.window):
                return
            with closing(RoomStore(self.database)) as store:
                owner = store.get_member(room.id, room.owner_id)
                token = store.provision_player(room.owner_id)
            self.use_credentials(link, token, owner.display_name)
            self.status.set("Acceso del anfitrión preparado. Vuelve al juego.")
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)

    def show_invitation(self, member, code, link):
        self.invitation = invitation_link(link, code)
        self.status.set(f"Invitación creada para {member.display_name}. Pulsa Copiar invitación privada y envíala por privado.")
        self.copy_button.configure(state="normal")

    def invite(self):
        try:
            room = self.selected_room()
            link = room_link(self.origin.get().strip(), room.id)
            with closing(RoomStore(self.database)) as store:
                member, code = store.invite_guest(room.id, self.guest.get())
            self.select_room(member.player_id)
            self.show_invitation(member, code, link)
            self.guest.set("")
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)

    def renew(self):
        try:
            room = self.selected_room()
            index = self.member_list.current()
            if not 0 <= index < len(self.members):
                raise ValueError("Selecciona un participante.")
            member = self.members[index]
            if member.player_id == room.owner_id:
                raise ValueError("Para el anfitrión utiliza Recuperar acceso del anfitrión.")
            link = room_link(self.origin.get().strip(), room.id)
            if not self.messagebox.askyesno("Renovar invitación", f"¿Crear una nueva invitación privada para {member.display_name}? "
                     "Al aceptarla, se sustituirá su acceso anterior.", parent=self.window):
                return
            with closing(RoomStore(self.database)) as store:
                code = store.renew_invitation(room.id, member.player_id)
            self.show_invitation(member, code, link)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.error(error)

    def copy(self):
        if self.invitation:
            self.window.clipboard_clear()
            self.window.clipboard_append(self.invitation)
            self.status.set("Invitación copiada. Pégala en un mensaje privado para tu amigo. Dura 24 horas y es de un solo uso.")

    def close(self):
        self.clear_invitation()
        self.window.destroy()
