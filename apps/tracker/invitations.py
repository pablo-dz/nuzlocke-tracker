"""Private invitations and native-vault room profiles for the desktop flow."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import re
import ssl
from secrets import token_urlsafe

from .main import parse_room_link
from .room_client import RoomClient
from .room_credentials import native_store

ACCOUNT = "desktop-room"


def invitation_link(link, code):
    parse_room_link(link)
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
        raise ValueError("Invitación inválida.")
    return f"{link}#invite={code}"


def parse_invitation(value):
    link, separator, fragment = value.strip().partition("#invite=")
    if not separator or not re.fullmatch(r"[A-Za-z0-9_-]{43}", fragment):
        raise ValueError("Pega la invitación completa que te envió el anfitrión.")
    try:
        parse_room_link(link)
    except ValueError:
        raise ValueError("La invitación no tiene una dirección de sala válida.") from None
    return link, fragment


def service_key(database, run_id):
    scope = json.dumps([str(database.resolve()), run_id], ensure_ascii=True)
    return "Nuzlocke Tracker desktop: " + sha256(scope.encode()).hexdigest()


def vault_required():
    vault = native_store()
    if vault is None:
        raise ValueError("Para recordar tu conexión instala el soporte de llavero (keyring). Consulta el README.")
    return vault


def load_profile(vault, database, run_id):
    try:
        raw = vault.get_password(service_key(database, run_id), ACCOUNT)
        if raw is None:
            return None
        profile = json.loads(raw)
        if set(profile) != {"link", "token", "ca", "name"}:
            raise ValueError
        origin, room = parse_room_link(profile["link"])
        RoomClient(origin, room, profile["token"], cafile=profile["ca"] or None)
        if not isinstance(profile["name"], str):
            raise ValueError
        return profile
    except Exception:
        raise ValueError("No se pudo recuperar la conexión guardada. Revisa el llavero o solicita otra invitación.") from None


def save_profile(vault, database, run_id, profile):
    try:
        vault.set_password(service_key(database, run_id), ACCOUNT, json.dumps(profile))
    except Exception:
        raise ValueError("No se pudo guardar la conexión en el llavero. Conserva la aplicación abierta y vuelve a intentar.") from None


def redeem(value, ca=""):
    link, code = parse_invitation(value)
    origin, room = parse_room_link(link)
    token = token_urlsafe(32)
    client = RoomClient(origin, room, token, cafile=ca or None)
    connection = (HTTPSConnection(client.host, client.port, timeout=3, context=client.tls)
                  if client.tls else HTTPConnection(client.host, client.port, timeout=3))
    try:
        with closing(connection):
            connection.request("POST", f"/v1/rooms/{room}/redeem",
                               body=json.dumps({"code": code, "token": token}),
                               headers={"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if response.status == 400:
                    raise ValueError("Invitación inválida, caducada o ya utilizada. Pide otra al anfitrión.")
                if response.status != 200:
                    raise ValueError("No se pudo aceptar la invitación. Comprueba el servidor.")
                body = response.read(4097)
                if len(body) > 4096:
                    raise ValueError("Respuesta de sala inválida.")
                member = json.loads(body)
                if (not isinstance(member, dict) or member.get("room_id") != room
                        or not isinstance(member.get("display_name"), str)):
                    raise ValueError("Respuesta de sala inválida.")
    except ssl.SSLCertVerificationError:
        raise ValueError("No se pudo verificar el certificado HTTPS del servidor. Comprueba los certificados y la fecha del equipo.") from None
    except (OSError, HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("No se pudo confirmar la invitación. Comprueba la conexión o pide una nueva al anfitrión.") from None
    return {"link": link, "token": token, "ca": ca, "name": member["display_name"]}


def dashboard_access_link(profile):
    """Ask the server for a one-use browser handoff; no bearer in the URL."""
    link = profile["link"]
    origin, room = parse_room_link(link)
    client = RoomClient(origin, room, profile["token"], cafile=profile.get("ca") or None)
    try:
        result = client._request("POST", "/dashboard-ticket", {})
        code = result.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
            raise ValueError
    except Exception:
        raise ValueError("No se pudo abrir la sala. Comprueba que el servidor esté conectado.") from None
    return f"{link}#access={code}"
