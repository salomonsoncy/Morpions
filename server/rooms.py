"""Gestionnaire de salles multijoueur securise pour Tic-Tac-Toes By Slmn."""

from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Protocol

from ws import WebSocketConnection

logger = logging.getLogger("tic_tac_toes.rooms")

ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 6
ROOM_TTL_SECONDS = 15 * 60
DISCONNECTED_ROOM_TTL_SECONDS = 30
PING_INTERVAL_SECONDS = 20
CLEANUP_INTERVAL_SECONDS = 10

MAX_ACTIVE_ROOMS = 100
MAX_ROOMS_PER_IP = 5
MAX_WS_CLIENTS = 300

MAX_WS_EVENTS_PER_SEC = 5
MAX_THROTTLE_STRIKES = 25
MAX_RAW_MESSAGE_BYTES = 4096

MAX_JOIN_FAILURES_PER_MIN = 5
JOIN_FAILURE_WINDOW_SECONDS = 60
JOIN_BLOCK_SECONDS = 60

FORBIDDEN_MOVE_KEYS = frozenset(
    {"grid", "symbol", "player", "winner", "status", "winningLine", "scores", "playerId"}
)
_HTML_TAG_RE = re.compile(r"<[^>]*>")


class MoveValidator(Protocol):
    def validate_online_move(self, grid: list[str], player: str, cell: int) -> dict[str, Any]:
        ...


@dataclass
class PlayerSlot:
    player_id: str
    symbol: str
    name: str
    conn: WebSocketConnection


@dataclass
class OnlineRoom:
    code: str
    creator_ip: str = "unknown"
    players: dict[str, PlayerSlot | None] = field(default_factory=lambda: {"X": None, "O": None})
    grid: list[str] = field(default_factory=lambda: [" "] * 9)
    current_player: str = "X"
    starting_player: str = "X"
    status: str = "waiting"  # waiting | playing | won | draw
    winner: str | None = None
    winning_line: list[int] = field(default_factory=list)
    scores: dict[str, int] = field(default_factory=lambda: {"X": 0, "O": 0, "draws": 0})
    round_id: int = 0
    move_in_flight: bool = False
    last_activity: float = field(default_factory=time.monotonic)
    disconnected_since: float | None = None

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def is_full(self) -> bool:
        return self.players["X"] is not None and self.players["O"] is not None

    def is_empty(self) -> bool:
        return self.players["X"] is None and self.players["O"] is None

    def all_disconnected(self) -> bool:
        return all(slot is None or slot.conn.closed for slot in self.players.values())

    def active_connections(self) -> list[WebSocketConnection]:
        conns: list[WebSocketConnection] = []
        for slot in self.players.values():
            if slot is not None and not slot.conn.closed:
                conns.append(slot.conn)
        return conns

    def snapshot(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "grid": list(self.grid),
            "currentPlayer": self.current_player,
            "startingPlayer": self.starting_player,
            "status": self.status,
            "winner": self.winner,
            "winningLine": list(self.winning_line),
            "scores": dict(self.scores),
            "players": {
                "X": self.players["X"].name if self.players["X"] else None,
                "O": self.players["O"].name if self.players["O"] else None,
            },
        }


def _sanitize_name(raw_name: Any, fallback: str) -> str:
    """Nettoie un pseudo (2 a 20 caracteres alphanumeriques/espaces), sinon repli."""
    if not isinstance(raw_name, str):
        return fallback
    without_tags = _HTML_TAG_RE.sub("", raw_name[:200])
    filtered = "".join(ch if (ch.isalnum() or ch == " ") else " " for ch in without_tags)
    cleaned = " ".join(filtered.strip().split())[:20].strip()
    if len(cleaned) < 2:
        return fallback
    return cleaned


class OnlineRoomManager:
    """Registre thread-safe et securise des salles actives, anti-spam et expiration."""

    def __init__(self, validator: MoveValidator) -> None:
        self._validator = validator
        self._lock = threading.Lock()
        self._rooms: dict[str, OnlineRoom] = {}
        # conn -> (room_code, player_id, symbol)
        self._client_room: dict[WebSocketConnection, tuple[str, str, str]] = {}
        self._clients: set[WebSocketConnection] = set()

        # Anti-spam par connexion WebSocket
        self._msg_timestamps: dict[WebSocketConnection, deque[float]] = {}
        self._throttle_strikes: dict[WebSocketConnection, int] = {}
        self._last_throttle_notice: dict[WebSocketConnection, float] = {}

        # Rate limiting anti brute-force de codes de salle (par connexion et par IP)
        self._conn_join_failures: dict[WebSocketConnection, deque[float]] = {}
        self._conn_join_blocked_until: dict[WebSocketConnection, float] = {}
        self._ip_join_failures: dict[str, deque[float]] = {}
        self._ip_join_blocked_until: dict[str, float] = {}

        self._stop_event = threading.Event()
        self._maintenance_thread = threading.Thread(
            target=self._maintenance_loop,
            name="tic-tac-toes-room-maintenance",
            daemon=True,
        )
        self._maintenance_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            conns = list(self._clients)
        for conn in conns:
            conn.close(1001, "Arret du serveur")

    def register_client(self, conn: WebSocketConnection) -> bool:
        with self._lock:
            if len(self._clients) >= MAX_WS_CLIENTS:
                logger.warning("Nombre maximal de connexions WebSocket atteint (%d).", MAX_WS_CLIENTS)
                return False
            self._clients.add(conn)
            return True

    def unregister_client(self, conn: WebSocketConnection) -> None:
        notify_targets: list[tuple[WebSocketConnection, dict[str, Any]]] = []
        with self._lock:
            self._clients.discard(conn)
            self._msg_timestamps.pop(conn, None)
            self._throttle_strikes.pop(conn, None)
            self._last_throttle_notice.pop(conn, None)
            self._conn_join_failures.pop(conn, None)
            self._conn_join_blocked_until.pop(conn, None)
            notify_targets = self._detach_client_locked(conn)

        for target, payload in notify_targets:
            target.send_json(payload)

    def _generate_code_locked(self) -> str:
        for _ in range(500):
            code = "".join(secrets.choice(ROOM_ALPHABET) for _ in range(ROOM_CODE_LENGTH))
            if code not in self._rooms:
                return code
        raise RuntimeError("Impossible de generer un code de salle unique.")

    def _detach_client_locked(
        self, conn: WebSocketConnection
    ) -> list[tuple[WebSocketConnection, dict[str, Any]]]:
        mapping = self._client_room.pop(conn, None)
        if mapping is None:
            return []

        room_code, _, symbol = mapping
        room = self._rooms.get(room_code)
        if room is None:
            return []

        slot = room.players.get(symbol)
        leaver_name = slot.name if slot is not None else f"Joueur {symbol}"
        room.players[symbol] = None

        other_symbol = "O" if symbol == "X" else "X"
        other_slot = room.players.get(other_symbol)

        notifications: list[tuple[WebSocketConnection, dict[str, Any]]] = []
        if other_slot is not None:
            self._client_room.pop(other_slot.conn, None)
            notifications.append(
                (
                    other_slot.conn,
                    {
                        "type": "opponent_left",
                        "message": f"{leaver_name} a quitte la partie.",
                    },
                )
            )

        self._rooms.pop(room_code, None)
        return notifications

    def _check_ws_rate_limit_locked(self, conn: WebSocketConnection, now: float) -> str:
        timestamps = self._msg_timestamps.setdefault(conn, deque())
        while timestamps and timestamps[0] <= now - 1.0:
            timestamps.popleft()

        if len(timestamps) >= MAX_WS_EVENTS_PER_SEC:
            strikes = self._throttle_strikes.get(conn, 0) + 1
            self._throttle_strikes[conn] = strikes
            if strikes >= MAX_THROTTLE_STRIKES:
                return "close"
            return "drop"

        timestamps.append(now)
        self._throttle_strikes[conn] = 0
        return "ok"

    def _is_join_blocked_locked(self, conn: WebSocketConnection, now: float) -> bool:
        conn_until = self._conn_join_blocked_until.get(conn, 0.0)
        if now < conn_until:
            return True
        if conn_until:
            self._conn_join_blocked_until.pop(conn, None)

        ip_until = self._ip_join_blocked_until.get(conn.client_ip, 0.0)
        if now < ip_until:
            return True
        if ip_until:
            self._ip_join_blocked_until.pop(conn.client_ip, None)
        return False

    def _record_join_failure_locked(self, conn: WebSocketConnection, now: float) -> bool:
        """Enregistre un echec de jointure et retourne True si la connexion vient d'etre bloquee."""
        blocked = False

        conn_failures = self._conn_join_failures.setdefault(conn, deque())
        while conn_failures and conn_failures[0] <= now - JOIN_FAILURE_WINDOW_SECONDS:
            conn_failures.popleft()
        conn_failures.append(now)
        if len(conn_failures) > MAX_JOIN_FAILURES_PER_MIN:
            self._conn_join_blocked_until[conn] = now + JOIN_BLOCK_SECONDS
            conn_failures.clear()
            blocked = True

        ip = conn.client_ip
        ip_failures = self._ip_join_failures.setdefault(ip, deque())
        while ip_failures and ip_failures[0] <= now - JOIN_FAILURE_WINDOW_SECONDS:
            ip_failures.popleft()
        ip_failures.append(now)
        if len(ip_failures) > MAX_JOIN_FAILURES_PER_MIN * 2:
            self._ip_join_blocked_until[ip] = now + JOIN_BLOCK_SECONDS
            ip_failures.clear()
            blocked = True

        if blocked:
            logger.warning(
                "Blocage anti brute-force sur join_room (ip=%s, session=%s).",
                ip,
                conn.session_id[:8],
            )
        return blocked

    def handle_raw_message(self, conn: WebSocketConnection, raw_text: str) -> None:
        if not isinstance(raw_text, str) or len(raw_text) > MAX_RAW_MESSAGE_BYTES:
            conn.send_json(
                {
                    "type": "error",
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": "Message WebSocket trop volumineux.",
                }
            )
            return

        now = time.monotonic()
        send_rate_notice = False
        with self._lock:
            verdict = self._check_ws_rate_limit_locked(conn, now)
            if verdict == "drop":
                last_notice = self._last_throttle_notice.get(conn, 0.0)
                if now - last_notice >= 1.0:
                    self._last_throttle_notice[conn] = now
                    send_rate_notice = True

        if verdict == "close":
            logger.warning("Fermeture de connexion pour flood WebSocket (ip=%s).", conn.client_ip)
            conn.close(1008, "Trop de requetes")
            return
        if verdict == "drop":
            if send_rate_notice:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "RATE_LIMITED",
                        "message": "Trop d'actions rapides. Patientez un instant.",
                    }
                )
            return

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            conn.send_json({"type": "error", "code": "BAD_JSON", "message": "Message JSON invalide."})
            return

        if not isinstance(data, dict):
            conn.send_json({"type": "error", "code": "BAD_PAYLOAD", "message": "Format de message invalide."})
            return

        msg_type = data.get("type")
        if not isinstance(msg_type, str):
            conn.send_json({"type": "error", "code": "BAD_PAYLOAD", "message": "Type de message manquant."})
            return

        if msg_type == "ping":
            conn.send_json({"type": "pong"})
            return
        if msg_type == "create_room":
            self._handle_create_room(conn, data)
            return
        if msg_type == "join_room":
            self._handle_join_room(conn, data)
            return
        if msg_type == "move":
            self._handle_move(conn, data)
            return
        if msg_type == "rematch":
            self._handle_rematch(conn)
            return
        if msg_type == "leave_room":
            with self._lock:
                notify_targets = self._detach_client_locked(conn)
            for target, payload in notify_targets:
                target.send_json(payload)
            conn.send_json({"type": "left_room"})
            return

        conn.send_json({"type": "error", "code": "UNKNOWN_TYPE", "message": "Action WebSocket inconnue."})

    def _handle_create_room(self, conn: WebSocketConnection, data: dict[str, Any]) -> None:
        raw_name = data.get("name")
        if raw_name is not None and not isinstance(raw_name, str):
            conn.send_json({"type": "error", "code": "BAD_PAYLOAD", "message": "Pseudo invalide."})
            return

        host_name = _sanitize_name(raw_name, "Joueur 1")

        with self._lock:
            current_mapping = self._client_room.get(conn)
            current_code = current_mapping[0] if current_mapping else None

            active_count = len(self._rooms) - (1 if current_code in self._rooms else 0)
            if active_count >= MAX_ACTIVE_ROOMS:
                logger.warning("Plafond global de salles atteint (%d).", MAX_ACTIVE_ROOMS)
                conn.send_json(
                    {
                        "type": "error",
                        "code": "SERVER_BUSY",
                        "message": "Le serveur est temporairement plein. Reessayez plus tard.",
                    }
                )
                return

            ip_rooms = sum(
                1
                for code, r in self._rooms.items()
                if r.creator_ip == conn.client_ip and code != current_code
            )
            if ip_rooms >= MAX_ROOMS_PER_IP:
                logger.warning("Plafond de salles par IP atteint (ip=%s).", conn.client_ip)
                conn.send_json(
                    {
                        "type": "error",
                        "code": "ROOM_LIMIT_REACHED",
                        "message": "Limite de salles actives atteinte pour votre connexion.",
                    }
                )
                return

            notify_old = self._detach_client_locked(conn)
            code = self._generate_code_locked()
            player_id = secrets.token_hex(16)
            room = OnlineRoom(code=code, creator_ip=conn.client_ip)
            room.players["X"] = PlayerSlot(
                player_id=player_id,
                symbol="X",
                name=host_name,
                conn=conn,
            )
            self._rooms[code] = room
            self._client_room[conn] = (code, player_id, "X")
            snapshot = room.snapshot()

        for target, payload in notify_old:
            target.send_json(payload)

        conn.send_json(
            {
                "type": "room_created",
                "roomCode": code,
                "symbol": "X",
                "room": snapshot,
            }
        )

    def _handle_join_room(self, conn: WebSocketConnection, data: dict[str, Any]) -> None:
        now = time.monotonic()
        with self._lock:
            if self._is_join_blocked_locked(conn, now):
                conn.send_json(
                    {
                        "type": "error",
                        "code": "RATE_LIMITED",
                        "message": "Trop de codes errones. Veuillez patienter une minute avant de reessayer.",
                    }
                )
                return

        raw_code = data.get("code")
        raw_name = data.get("name")
        if raw_name is not None and not isinstance(raw_name, str):
            conn.send_json({"type": "error", "code": "BAD_PAYLOAD", "message": "Pseudo invalide."})
            return

        if not isinstance(raw_code, str) or not raw_code.strip():
            conn.send_json(
                {
                    "type": "error",
                    "code": "INVALID_CODE",
                    "message": "Veuillez saisir un code de salle valide.",
                }
            )
            return

        code = raw_code.strip().upper()
        if len(code) != ROOM_CODE_LENGTH or any(ch not in ROOM_ALPHABET for ch in code):
            with self._lock:
                blocked = self._record_join_failure_locked(conn, now)
            conn.send_json(
                {
                    "type": "error",
                    "code": "RATE_LIMITED" if blocked else "INVALID_CODE",
                    "message": (
                        "Trop de codes errones. Veuillez patienter une minute avant de reessayer."
                        if blocked
                        else f"Code de salle invalide ({ROOM_CODE_LENGTH} caracteres attendus)."
                    ),
                }
            )
            return

        guest_name = _sanitize_name(raw_name, "Joueur 2")

        with self._lock:
            if self._is_join_blocked_locked(conn, now):
                conn.send_json(
                    {
                        "type": "error",
                        "code": "RATE_LIMITED",
                        "message": "Trop de codes errones. Veuillez patienter une minute avant de reessayer.",
                    }
                )
                return

            room = self._rooms.get(code)
            if room is None:
                blocked = self._record_join_failure_locked(conn, now)
                conn.send_json(
                    {
                        "type": "error",
                        "code": "RATE_LIMITED" if blocked else "ROOM_NOT_FOUND",
                        "message": (
                            "Trop de codes errones. Veuillez patienter une minute avant de reessayer."
                            if blocked
                            else f"Aucune salle active trouvee pour le code {code}."
                        ),
                    }
                )
                return

            existing = self._client_room.get(conn)
            if existing is not None and existing[0] == code:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "ALREADY_IN_ROOM",
                        "message": "Vous etes deja connecte a cette salle.",
                    }
                )
                return

            if room.is_full():
                logger.warning(
                    "Tentative d'acces d'un 3e client sur la salle complete %s (ip=%s, session=%s).",
                    code,
                    conn.client_ip,
                    conn.session_id[:8],
                )
                self._record_join_failure_locked(conn, now)
                conn.send_json(
                    {
                        "type": "error",
                        "code": "ROOM_FULL",
                        "message": "Cette salle est deja complete (2/2 joueurs).",
                    }
                )
                return

            notify_old = self._detach_client_locked(conn)
            player_id = secrets.token_hex(16)
            room.players["O"] = PlayerSlot(
                player_id=player_id,
                symbol="O",
                name=guest_name,
                conn=conn,
            )
            room.status = "playing"
            room.current_player = room.starting_player
            room.disconnected_since = None
            room.touch()
            self._client_room[conn] = (code, player_id, "O")
            snapshot = room.snapshot()
            recipients = room.active_connections()

        for target, payload in notify_old:
            target.send_json(payload)

        conn.send_json(
            {
                "type": "room_joined",
                "roomCode": code,
                "symbol": "O",
                "room": snapshot,
            }
        )
        for recipient in recipients:
            recipient.send_json({"type": "room_state", "room": snapshot})

    def _handle_move(self, conn: WebSocketConnection, data: dict[str, Any]) -> None:
        tampered = FORBIDDEN_MOVE_KEYS & set(data.keys())
        if tampered:
            logger.warning(
                "Tentative de manipulation client detectee (%s) depuis ip=%s.",
                ",".join(sorted(tampered)),
                conn.client_ip,
            )
            conn.send_json(
                {
                    "type": "error",
                    "code": "TAMPERING_DETECTED",
                    "message": "Requete refusee : seul le numero de case est autorise.",
                }
            )
            return

        cell = data.get("cell")
        if not isinstance(cell, int) or isinstance(cell, bool) or cell < 1 or cell > 9:
            conn.send_json(
                {
                    "type": "error",
                    "code": "INVALID_CELL",
                    "message": "Numero de case invalide (1 a 9 attendu).",
                }
            )
            return

        with self._lock:
            mapping = self._client_room.get(conn)
            if mapping is None:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "NOT_IN_ROOM",
                        "message": "Vous n'etes dans aucune salle active.",
                    }
                )
                return

            room_code, player_id, symbol = mapping
            room = self._rooms.get(room_code)
            if room is None:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "ROOM_NOT_FOUND",
                        "message": "Cette salle n'existe plus.",
                    }
                )
                return

            if not room.is_full():
                conn.send_json(
                    {
                        "type": "error",
                        "code": "WAITING_OPPONENT",
                        "message": "En attente de votre adversaire avant de jouer.",
                    }
                )
                return

            if room.status != "playing":
                conn.send_json(
                    {
                        "type": "error",
                        "code": "GAME_OVER",
                        "message": "La manche est terminee. Cliquez sur Rejouer (Revanche).",
                    }
                )
                return

            slot = room.players.get(symbol)
            if slot is None or slot.conn is not conn or slot.player_id != player_id:
                logger.warning(
                    "Incoherence d'identifiant joueur sur la salle %s (ip=%s).",
                    room_code,
                    conn.client_ip,
                )
                conn.send_json(
                    {
                        "type": "error",
                        "code": "UNAUTHORIZED",
                        "message": "Session joueur invalide pour cette salle.",
                    }
                )
                return

            if room.current_player != symbol:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "NOT_YOUR_TURN",
                        "message": "Patientez, c'est au tour de votre adversaire.",
                    }
                )
                return

            if room.grid[cell - 1] != " ":
                conn.send_json(
                    {
                        "type": "error",
                        "code": "INVALID_MOVE",
                        "message": "Cette case est deja occupee.",
                    }
                )
                return

            if room.move_in_flight:
                return

            room.move_in_flight = True
            grid_copy = list(room.grid)
            round_id = room.round_id

        try:
            c_result = self._validator.validate_online_move(grid_copy, symbol, cell)
        except Exception as exc:
            logger.error("Erreur validation moteur C (salle %s): %s", room_code, exc)
            with self._lock:
                room = self._rooms.get(room_code)
                if room is not None and room.round_id == round_id:
                    room.move_in_flight = False
            conn.send_json(
                {
                    "type": "error",
                    "code": "ENGINE_ERROR",
                    "message": "Erreur temporaire de validation du coup.",
                }
            )
            return

        if not c_result.get("ok"):
            with self._lock:
                room = self._rooms.get(room_code)
                if room is not None and room.round_id == round_id:
                    room.move_in_flight = False
            conn.send_json(
                {
                    "type": "error",
                    "code": "INVALID_MOVE",
                    "message": c_result.get("error") or "Coup invalide.",
                }
            )
            return

        recipients: list[WebSocketConnection] = []
        snapshot: dict[str, Any] | None = None
        with self._lock:
            room = self._rooms.get(room_code)
            if room is None:
                return
            room.move_in_flight = False

            slot = room.players.get(symbol)
            if (
                room.round_id != round_id
                or room.status != "playing"
                or room.current_player != symbol
                or room.grid[cell - 1] != " "
                or slot is None
                or slot.conn is not conn
                or slot.player_id != player_id
            ):
                return

            room.grid = list(c_result["grid"])
            room.status = c_result["status"]
            room.winner = c_result.get("winner")
            room.winning_line = list(c_result.get("winningLine") or [])
            room.current_player = c_result["currentPlayer"]
            room.touch()

            if room.status == "won" and room.winner in ("X", "O"):
                room.scores[room.winner] += 1
            elif room.status == "draw":
                room.scores["draws"] += 1

            snapshot = room.snapshot()
            recipients = room.active_connections()

        if snapshot is not None:
            for recipient in recipients:
                recipient.send_json({"type": "room_state", "room": snapshot})

    def _handle_rematch(self, conn: WebSocketConnection) -> None:
        with self._lock:
            mapping = self._client_room.get(conn)
            if mapping is None:
                return

            room_code, player_id, symbol = mapping
            room = self._rooms.get(room_code)
            if room is None or not room.is_full():
                conn.send_json(
                    {
                        "type": "error",
                        "code": "CANNOT_REMATCH",
                        "message": "Impossible de relancer sans adversaire connecte.",
                    }
                )
                return

            slot = room.players.get(symbol)
            if slot is None or slot.conn is not conn or slot.player_id != player_id:
                return

            if room.status not in ("won", "draw") or room.move_in_flight:
                return

            room.round_id += 1
            room.grid = [" "] * 9
            room.starting_player = "O" if room.starting_player == "X" else "X"
            room.current_player = room.starting_player
            room.status = "playing"
            room.winner = None
            room.winning_line = []
            room.touch()
            snapshot = room.snapshot()
            recipients = room.active_connections()

        for recipient in recipients:
            recipient.send_json({"type": "room_state", "room": snapshot})

    def _maintenance_loop(self) -> None:
        last_ping = time.monotonic()
        while not self._stop_event.wait(CLEANUP_INTERVAL_SECONDS):
            now = time.monotonic()
            if now - last_ping >= PING_INTERVAL_SECONDS:
                last_ping = now
                with self._lock:
                    conns = list(self._clients)
                for conn in conns:
                    conn.send_ping()

            self._cleanup_expired_rooms(now)

    def _cleanup_expired_rooms(self, now: float) -> None:
        expired_notifications: list[tuple[WebSocketConnection, dict[str, Any]]] = []
        with self._lock:
            expired_codes: list[str] = []
            for code, room in self._rooms.items():
                if room.all_disconnected():
                    if room.disconnected_since is None:
                        room.disconnected_since = now
                    if (now - room.disconnected_since) >= DISCONNECTED_ROOM_TTL_SECONDS:
                        expired_codes.append(code)
                        continue
                else:
                    room.disconnected_since = None

                if (now - room.last_activity) >= ROOM_TTL_SECONDS:
                    expired_codes.append(code)

            for code in expired_codes:
                room = self._rooms.pop(code, None)
                if room is None:
                    continue
                for slot in room.players.values():
                    if slot is not None:
                        self._client_room.pop(slot.conn, None)
                        if not slot.conn.closed:
                            expired_notifications.append(
                                (
                                    slot.conn,
                                    {
                                        "type": "opponent_left",
                                        "message": "La salle a expire apres inactivite.",
                                    },
                                )
                            )

            # Purge des entrees IP expirees pour limiter l'empreinte memoire
            expired_ips = [
                ip for ip, until in self._ip_join_blocked_until.items() if now >= until
            ]
            for ip in expired_ips:
                self._ip_join_blocked_until.pop(ip, None)

            stale_ip_failures = [
                ip
                for ip, dq in self._ip_join_failures.items()
                if not dq or (now - dq[-1]) >= JOIN_FAILURE_WINDOW_SECONDS
            ]
            for ip in stale_ip_failures:
                self._ip_join_failures.pop(ip, None)

        for target, payload in expired_notifications:
            target.send_json(payload)
