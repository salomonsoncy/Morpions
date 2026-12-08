"""Gestionnaire de salles multijoueur en ligne pour Morpion."""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from ws import WebSocketConnection

ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 4
ROOM_TTL_SECONDS = 30 * 60
PING_INTERVAL_SECONDS = 20
CLEANUP_INTERVAL_SECONDS = 60


class MoveValidator(Protocol):
    def validate_online_move(self, grid: list[str], player: str, cell: int) -> dict[str, Any]:
        ...


@dataclass
class PlayerSlot:
    symbol: str
    name: str
    conn: WebSocketConnection


@dataclass
class OnlineRoom:
    code: str
    players: dict[str, PlayerSlot | None] = field(default_factory=lambda: {"X": None, "O": None})
    grid: list[str] = field(default_factory=lambda: [" "] * 9)
    current_player: str = "X"
    starting_player: str = "X"
    status: str = "waiting"  # waiting | playing | won | draw
    winner: str | None = None
    winning_line: list[int] = field(default_factory=list)
    scores: dict[str, int] = field(default_factory=lambda: {"X": 0, "O": 0, "draws": 0})
    last_activity: float = field(default_factory=time.monotonic)

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def is_full(self) -> bool:
        return self.players["X"] is not None and self.players["O"] is not None

    def is_empty(self) -> bool:
        return self.players["X"] is None and self.players["O"] is None

    def active_connections(self) -> list[WebSocketConnection]:
        conns: list[WebSocketConnection] = []
        for slot in self.players.values():
            if slot is not None:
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
    if not isinstance(raw_name, str):
        return fallback
    cleaned = " ".join(raw_name.strip().split())
    if not cleaned:
        return fallback
    return cleaned[:20]


class OnlineRoomManager:
    """Registre thread-safe des salles actives, keep-alive et expiration."""

    def __init__(self, validator: MoveValidator) -> None:
        self._validator = validator
        self._lock = threading.Lock()
        self._rooms: dict[str, OnlineRoom] = {}
        self._client_room: dict[WebSocketConnection, tuple[str, str]] = {}
        self._clients: set[WebSocketConnection] = set()
        self._stop_event = threading.Event()
        self._maintenance_thread = threading.Thread(
            target=self._maintenance_loop,
            name="morpion-room-maintenance",
            daemon=True,
        )
        self._maintenance_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            conns = list(self._clients)
        for conn in conns:
            conn.close(1001, "Arret du serveur")

    def register_client(self, conn: WebSocketConnection) -> None:
        with self._lock:
            self._clients.add(conn)

    def unregister_client(self, conn: WebSocketConnection) -> None:
        notify_targets: list[tuple[WebSocketConnection, dict[str, Any]]] = []
        with self._lock:
            self._clients.discard(conn)
            notify_targets = self._detach_client_locked(conn)

        for target, payload in notify_targets:
            target.send_json(payload)

    def _generate_code_locked(self) -> str:
        for _ in range(200):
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

        room_code, symbol = mapping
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

    def handle_raw_message(self, conn: WebSocketConnection, raw_text: str) -> None:
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            conn.send_json({"type": "error", "code": "BAD_JSON", "message": "Message JSON invalide."})
            return

        if not isinstance(data, dict):
            conn.send_json({"type": "error", "code": "BAD_PAYLOAD", "message": "Format de message invalide."})
            return

        msg_type = data.get("type")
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
            notify_targets: list[tuple[WebSocketConnection, dict[str, Any]]]
            with self._lock:
                notify_targets = self._detach_client_locked(conn)
            for target, payload in notify_targets:
                target.send_json(payload)
            conn.send_json({"type": "left_room"})
            return

        conn.send_json({"type": "error", "code": "UNKNOWN_TYPE", "message": "Action WebSocket inconnue."})

    def _handle_create_room(self, conn: WebSocketConnection, data: dict[str, Any]) -> None:
        host_name = _sanitize_name(data.get("name"), "Joueur 1")
        notify_old: list[tuple[WebSocketConnection, dict[str, Any]]]

        with self._lock:
            notify_old = self._detach_client_locked(conn)
            code = self._generate_code_locked()
            room = OnlineRoom(code=code)
            room.players["X"] = PlayerSlot(symbol="X", name=host_name, conn=conn)
            self._rooms[code] = room
            self._client_room[conn] = (code, "X")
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
        raw_code = data.get("code")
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
        guest_name = _sanitize_name(data.get("name"), "Joueur 2")

        with self._lock:
            room = self._rooms.get(code)
            if room is None:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "ROOM_NOT_FOUND",
                        "message": f"Aucune salle active trouvee pour le code {code}.",
                    }
                )
                return

            if room.is_full():
                conn.send_json(
                    {
                        "type": "error",
                        "code": "ROOM_FULL",
                        "message": "Cette salle est deja complete (2/2 joueurs).",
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

            notify_old = self._detach_client_locked(conn)
            room.players["O"] = PlayerSlot(symbol="O", name=guest_name, conn=conn)
            room.status = "playing"
            room.current_player = room.starting_player
            room.touch()
            self._client_room[conn] = (code, "O")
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
        cell = data.get("cell")
        if not isinstance(cell, int) or isinstance(cell, bool):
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

            room_code, symbol = mapping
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

            if room.current_player != symbol:
                conn.send_json(
                    {
                        "type": "error",
                        "code": "NOT_YOUR_TURN",
                        "message": "Patientez, c'est au tour de votre adversaire.",
                    }
                )
                return

            grid_copy = list(room.grid)

        # Validation officielle par le binaire C hors verrou global de salle (le pont C a son propre verrou)
        c_result = self._validator.validate_online_move(grid_copy, symbol, cell)
        if not c_result.get("ok"):
            conn.send_json(
                {
                    "type": "error",
                    "code": "INVALID_MOVE",
                    "message": c_result.get("error") or "Coup invalide.",
                }
            )
            return

        with self._lock:
            room = self._rooms.get(room_code)
            if room is None or room.status != "playing" or room.current_player != symbol:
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

        for recipient in recipients:
            recipient.send_json({"type": "room_state", "room": snapshot})

    def _handle_rematch(self, conn: WebSocketConnection) -> None:
        with self._lock:
            mapping = self._client_room.get(conn)
            if mapping is None:
                return

            room_code, _ = mapping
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

            if room.status not in ("won", "draw"):
                return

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
        last_cleanup = time.monotonic()
        while not self._stop_event.wait(PING_INTERVAL_SECONDS):
            with self._lock:
                conns = list(self._clients)
            for conn in conns:
                conn.send_ping()

            now = time.monotonic()
            if now - last_cleanup >= CLEANUP_INTERVAL_SECONDS:
                last_cleanup = now
                self._cleanup_expired_rooms(now)

    def _cleanup_expired_rooms(self, now: float) -> None:
        expired_notifications: list[tuple[WebSocketConnection, dict[str, Any]]] = []
        with self._lock:
            expired_codes = [
                code
                for code, room in self._rooms.items()
                if room.is_empty() or (now - room.last_activity) >= ROOM_TTL_SECONDS
            ]
            for code in expired_codes:
                room = self._rooms.pop(code, None)
                if room is None:
                    continue
                for slot in room.players.values():
                    if slot is not None:
                        self._client_room.pop(slot.conn, None)
                        expired_notifications.append(
                            (
                                slot.conn,
                                {
                                    "type": "opponent_left",
                                    "message": "La salle a expire apres inactivite.",
                                },
                            )
                        )

        for target, payload in expired_notifications:
            target.send_json(payload)
