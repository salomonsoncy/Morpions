"""Implementation legere et thread-safe du protocole WebSocket (RFC 6455) en stdlib."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import socket
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler
from typing import Any, Iterator

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_FRAME_BYTES = 16 * 1024
_MAX_MESSAGE_BYTES = 16 * 1024

OP_CONTINUATION = 0x0
OP_TEXT = 0x1
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


class WebSocketError(Exception):
    """Erreur de protocole ou de transport WebSocket."""


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise EOFError("Connexion WebSocket fermee par le pair.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class WebSocketConnection:
    """Connexion WebSocket full-duplex sur un socket TCP."""

    def __init__(self, sock: socket.socket, client_ip: str = "unknown") -> None:
        self._sock = sock
        self._send_lock = threading.Lock()
        self.closed = False
        self.client_ip = client_ip
        self.session_id = secrets.token_hex(16)
        self.last_seen = time.monotonic()

    def _send_frame(self, opcode: int, payload: bytes) -> bool:
        with self._send_lock:
            if self.closed:
                return False
            length = len(payload)
            first_byte = 0x80 | (opcode & 0x0F)
            if length < 126:
                header = struct.pack("!BB", first_byte, length)
            elif length < 65536:
                header = struct.pack("!BBH", first_byte, 126, length)
            else:
                header = struct.pack("!BBQ", first_byte, 127, length)
            try:
                self._sock.sendall(header + payload)
                return True
            except OSError:
                self.closed = True
                return False

    def send_text(self, text: str) -> bool:
        return self._send_frame(OP_TEXT, text.encode("utf-8"))

    def send_json(self, payload: dict[str, Any]) -> bool:
        return self.send_text(json.dumps(payload, ensure_ascii=False))

    def send_ping(self) -> bool:
        return self._send_frame(OP_PING, b"keepalive")

    def send_pong(self, payload: bytes = b"") -> bool:
        return self._send_frame(OP_PONG, payload[:125])

    def close(self, code: int = 1000, reason: str = "") -> None:
        payload = struct.pack("!H", code) + reason.encode("utf-8")[:120]
        self._send_frame(OP_CLOSE, payload)
        with self._send_lock:
            if self.closed:
                return
            self.closed = True
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass

    def iter_messages(self) -> Iterator[str]:
        """Lit les messages texte complets jusqu'a la fermeture."""
        fragments: list[bytes] = []
        fragments_bytes = 0
        expecting_continuation = False

        while not self.closed:
            try:
                header = _recv_exact(self._sock, 2)
            except (EOFError, OSError):
                break

            b1, b2 = header[0], header[1]
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            length = b2 & 0x7F

            if not masked:
                self.close(1002, "Trame client non masquee")
                break

            try:
                if length == 126:
                    length = struct.unpack("!H", _recv_exact(self._sock, 2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", _recv_exact(self._sock, 8))[0]

                if length > _MAX_FRAME_BYTES:
                    self.close(1009, "Message trop volumineux")
                    break

                mask_key = _recv_exact(self._sock, 4)
                payload = _recv_exact(self._sock, length) if length > 0 else b""
            except (EOFError, OSError):
                break

            payload = bytes(payload[i] ^ mask_key[i % 4] for i in range(length))

            self.last_seen = time.monotonic()

            if opcode == OP_CLOSE:
                self.close(1000)
                break
            if opcode == OP_PING:
                self.send_pong(payload)
                continue
            if opcode == OP_PONG:
                continue

            if opcode == OP_TEXT:
                fragments = [payload]
                fragments_bytes = len(payload)
                if fin:
                    try:
                        yield payload.decode("utf-8")
                    except UnicodeDecodeError:
                        self.close(1007, "UTF-8 invalide")
                        break
                    fragments = []
                    fragments_bytes = 0
                    expecting_continuation = False
                else:
                    expecting_continuation = True
            elif opcode == OP_CONTINUATION and expecting_continuation:
                fragments_bytes += len(payload)
                if fragments_bytes > _MAX_MESSAGE_BYTES:
                    self.close(1009, "Message fragmente trop volumineux")
                    break
                fragments.append(payload)
                if fin:
                    full_bytes = b"".join(fragments)
                    fragments = []
                    fragments_bytes = 0
                    expecting_continuation = False
                    try:
                        yield full_bytes.decode("utf-8")
                    except UnicodeDecodeError:
                        self.close(1007, "UTF-8 invalide")
                        break
            else:
                self.close(1002, "Trame WebSocket non supportee")
                break


def try_handshake(
    handler: BaseHTTPRequestHandler,
    client_ip: str = "unknown",
) -> WebSocketConnection | None:
    """Effectue la negociation HTTP->WebSocket si la requete est valide."""
    upgrade = handler.headers.get("Upgrade", "").strip().lower()
    connection = handler.headers.get("Connection", "").strip().lower()
    ws_key = handler.headers.get("Sec-WebSocket-Key", "").strip()

    if upgrade != "websocket" or "upgrade" not in connection or not ws_key or len(ws_key) > 64:
        return None

    accept_bytes = hashlib.sha1((ws_key + _WS_GUID).encode("ascii", errors="ignore")).digest()
    accept_token = base64.b64encode(accept_bytes).decode("ascii")

    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept_token}\r\n\r\n"
    ).encode("ascii")

    try:
        handler.wfile.write(response)
        handler.wfile.flush()
    except OSError:
        return None
    handler.close_connection = True
    handler.connection.settimeout(None)
    return WebSocketConnection(handler.connection, client_ip=client_ip)
