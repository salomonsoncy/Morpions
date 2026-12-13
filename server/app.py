#!/usr/bin/env python3
"""Passerelle HTTP/WebSocket securisee pour Tic-Tac-Toes By Slmn."""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import os
import queue
import subprocess
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from rooms import OnlineRoomManager  # noqa: E402
from ws import try_handshake  # noqa: E402

PROJECT_ROOT = SERVER_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

C_ENGINE_TIMEOUT_SECONDS = 1.5
MAX_HTTP_BODY_BYTES = 16 * 1024

AI_DIFFICULTY_MAP: dict[str, int] = {
    "easy": 1,
    "1": 1,
    "medium": 2,
    "2": 2,
    "hard": 3,
    "3": 3,
}
DEFAULT_AI_DIFFICULTY = 2


def normalize_ai_difficulty(raw_difficulty: Any) -> int:
    """Valide le niveau de difficulte ('easy'/'medium'/'hard' ou 1..3), defaut securise 'medium'."""
    if isinstance(raw_difficulty, bool) or raw_difficulty is None:
        return DEFAULT_AI_DIFFICULTY
    if isinstance(raw_difficulty, int):
        return raw_difficulty if raw_difficulty in (1, 2, 3) else DEFAULT_AI_DIFFICULTY
    if isinstance(raw_difficulty, str):
        key = raw_difficulty.strip().lower()
        return AI_DIFFICULTY_MAP.get(key, DEFAULT_AI_DIFFICULTY)
    return DEFAULT_AI_DIFFICULTY

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("tic_tac_toes.server")


class _PayloadTooLargeError(Exception):
    """Signale un corps HTTP depassant la taille maximale autorisee."""


def find_bridge_binary() -> Path:
    """Localise le binaire morpion_bridge compile dans la racine du projet."""
    if os.name == "nt":
        candidates = [
            PROJECT_ROOT / "morpion_bridge.exe",
            PROJECT_ROOT / "morpion_bridge",
        ]
    else:
        candidates = [
            PROJECT_ROOT / "morpion_bridge",
            PROJECT_ROOT / "morpion_bridge.exe",
        ]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "Binaire 'morpion_bridge' introuvable. Compilez-le d'abord avec gcc ou make."
    )


class CEngineBridge:
    """Gere le pont vers morpion_bridge avec timeout strict et isolation en ligne."""

    def __init__(self, binary_path: Path) -> None:
        self.binary_path = binary_path
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self.scores: dict[str, int] = {"X": 0, "O": 0, "draws": 0}
        self._start_process()

    def _start_process(self) -> None:
        self._process = subprocess.Popen(
            [str(self.binary_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            cwd=str(PROJECT_ROOT),
        )

    def _ensure_running(self) -> None:
        if self._process is None or self._process.poll() is not None:
            self._start_process()

    def _kill_process_locked(self) -> None:
        if self._process is not None:
            try:
                self._process.kill()
                self._process.wait(timeout=1)
            except Exception:
                pass
            self._process = None

    def _readline_with_timeout(self, proc: subprocess.Popen[str]) -> str:
        result_queue: queue.Queue[str] = queue.Queue(maxsize=1)

        def _reader() -> None:
            try:
                assert proc.stdout is not None
                result_queue.put(proc.stdout.readline())
            except Exception:
                result_queue.put("")

        thread = threading.Thread(target=_reader, daemon=True)
        thread.start()
        try:
            return result_queue.get(timeout=C_ENGINE_TIMEOUT_SECONDS)
        except queue.Empty as exc:
            self._kill_process_locked()
            raise TimeoutError(
                f"Le moteur C a depasse le delai maximal ({C_ENGINE_TIMEOUT_SECONDS}s)."
            ) from exc

    def _send_command(self, command: str) -> dict[str, Any]:
        with self._lock:
            self._ensure_running()
            assert self._process is not None
            assert self._process.stdin is not None
            assert self._process.stdout is not None

            try:
                self._process.stdin.write(command + "\n")
                self._process.stdin.flush()
                raw_line = self._readline_with_timeout(self._process)
            except OSError:
                self._kill_process_locked()
                self._start_process()
                assert self._process is not None
                assert self._process.stdin is not None
                assert self._process.stdout is not None
                self._process.stdin.write(command + "\n")
                self._process.stdin.flush()
                raw_line = self._readline_with_timeout(self._process)

            if not raw_line:
                stderr_out = ""
                if self._process is not None and self._process.stderr is not None:
                    try:
                        stderr_out = self._process.stderr.read().strip()
                    except Exception:
                        stderr_out = ""
                self._kill_process_locked()
                raise RuntimeError(
                    f"Le moteur C n'a renvoye aucune reponse. {stderr_out}".strip()
                )

            payload = json.loads(raw_line)
            if command.startswith("MOVE ") and payload.get("ok"):
                status = payload.get("status")
                if status == "won":
                    winner = payload.get("winner")
                    if winner in ("X", "O"):
                        self.scores[winner] += 1
                elif status == "draw":
                    self.scores["draws"] += 1

            payload["scores"] = dict(self.scores)
            return payload

    def get_state(self) -> dict[str, Any]:
        return self._send_command("STATE")

    def new_game(self, mode: int, difficulty: int = DEFAULT_AI_DIFFICULTY) -> dict[str, Any]:
        safe_diff = normalize_ai_difficulty(difficulty)
        return self._send_command(f"NEW {mode} {safe_diff}")

    def play_move(self, cell: int) -> dict[str, Any]:
        return self._send_command(f"MOVE {cell}")

    def reset_scores(self) -> dict[str, Any]:
        with self._lock:
            self.scores = {"X": 0, "O": 0, "draws": 0}
        return self.get_state()

    def validate_online_move(self, grid: list[str], player: str, cell: int) -> dict[str, Any]:
        """Valide un coup en ligne dans un processus C isole et sans etat avec timeout."""
        if (
            not isinstance(grid, list)
            or len(grid) != 9
            or any(ch not in (" ", "X", "O") for ch in grid)
            or player not in ("X", "O")
            or not isinstance(cell, int)
            or isinstance(cell, bool)
            or cell < 1
            or cell > 9
        ):
            return {"ok": False, "error": "Parametres de coup invalides."}

        grid_token = "".join("_" if ch == " " else ch for ch in grid)
        command_input = f"CHECK_MOVE {grid_token} {player} {cell}\nQUIT\n"
        try:
            completed = subprocess.run(
                [str(self.binary_path)],
                input=command_input,
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=C_ENGINE_TIMEOUT_SECONDS,
                cwd=str(PROJECT_ROOT),
            )
        except subprocess.TimeoutExpired:
            logger.error("Timeout du binaire C lors de CHECK_MOVE.")
            return {"ok": False, "error": "Delai de validation du moteur C depasse."}
        except OSError as exc:
            logger.error("Erreur d'execution du binaire C: %s", exc)
            return {"ok": False, "error": "Moteur C indisponible."}

        first_line = completed.stdout.splitlines()[0] if completed.stdout else ""
        if not first_line:
            return {"ok": False, "error": "Reponse vide du moteur C."}
        try:
            parsed = json.loads(first_line)
        except json.JSONDecodeError:
            return {"ok": False, "error": "Reponse JSON invalide du moteur C."}
        if not isinstance(parsed, dict):
            return {"ok": False, "error": "Format de reponse invalide du moteur C."}
        return parsed

    def close(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                try:
                    if self._process.stdin is not None:
                        self._process.stdin.write("QUIT\n")
                        self._process.stdin.flush()
                    self._process.wait(timeout=2)
                except Exception:
                    self._process.kill()
                finally:
                    self._process = None


def _extract_client_ip(handler: BaseHTTPRequestHandler) -> str:
    forwarded_for = handler.headers.get("X-Forwarded-For", "").strip()
    if forwarded_for:
        first_ip = forwarded_for.split(",")[0].strip()
        if first_ip:
            return first_ip[:64]
    if handler.client_address:
        return str(handler.client_address[0])[:64]
    return "unknown"


def make_handler(
    bridge: CEngineBridge,
    room_manager: OnlineRoomManager,
) -> type[BaseHTTPRequestHandler]:
    """Construit le gestionnaire HTTP/WebSocket lie au pont C."""

    class MorpionRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Logs discrets uniquement en cas d'erreur ou demarrage
            return

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")

        def _send_json(self, data: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length_header = self.headers.get("Content-Length", "0")
            try:
                content_length = int(length_header)
            except ValueError:
                return {}
            if content_length <= 0:
                return {}
            if content_length > MAX_HTTP_BODY_BYTES:
                raise _PayloadTooLargeError()
            raw = self.rfile.read(content_length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
                return parsed if isinstance(parsed, dict) else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                return {}

        def _serve_static(self, rel_path: str) -> None:
            clean_rel = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
            target = (FRONTEND_DIR / clean_rel).resolve()

            # Protection contre la traversee de repertoire
            if not str(target).startswith(str(FRONTEND_DIR.resolve())) or not target.is_file():
                self._send_json({"ok": False, "error": "Ressource introuvable."}, HTTPStatus.NOT_FOUND)
                return

            mime_type, _ = mimetypes.guess_type(str(target))
            if mime_type is None:
                mime_type = "application/octet-stream"
            if mime_type.startswith("text/") or mime_type in ("application/javascript", "application/json"):
                mime_type = f"{mime_type}; charset=utf-8"

            content = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/ws":
                client_ip = _extract_client_ip(self)
                ws_conn = try_handshake(self, client_ip=client_ip)
                if ws_conn is None:
                    self._send_json(
                        {"ok": False, "error": "Mise a niveau WebSocket requise."},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return

                if not room_manager.register_client(ws_conn):
                    ws_conn.close(1013, "Serveur temporairement sature")
                    return

                try:
                    for raw_text in ws_conn.iter_messages():
                        room_manager.handle_raw_message(ws_conn, raw_text)
                except Exception as exc:
                    logger.error("Erreur inattendue sur WebSocket (ip=%s): %s", client_ip, exc)
                finally:
                    room_manager.unregister_client(ws_conn)
                    ws_conn.close()
                return

            if parsed.path == "/healthz":
                self._send_json({"ok": True, "status": "healthy"})
                return
            if parsed.path == "/api/state":
                try:
                    self._send_json(bridge.get_state())
                except Exception as exc:
                    self._send_json(
                        {"ok": False, "error": f"Erreur moteur C : {exc}"},
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                return

            self._serve_static(parsed.path)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            try:
                body = self._read_json_body()
            except _PayloadTooLargeError:
                self._send_json(
                    {"ok": False, "error": "Requete trop volumineuse."},
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                )
                return

            try:
                if parsed.path == "/api/new-game":
                    mode = body.get("mode", 1)
                    if not isinstance(mode, int) or isinstance(mode, bool) or mode not in (1, 2):
                        self._send_json(
                            {"ok": False, "error": "Mode invalide (1 ou 2 attendu)."},
                            HTTPStatus.BAD_REQUEST,
                        )
                        return
                    difficulty = normalize_ai_difficulty(body.get("difficulty"))
                    result = bridge.new_game(mode, difficulty)
                    self._send_json(result, HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
                    return

                if parsed.path == "/api/move":
                    cell = body.get("cell")
                    if not isinstance(cell, int) or isinstance(cell, bool) or cell < 1 or cell > 9:
                        self._send_json(
                            {"ok": False, "error": "Numero de case invalide (entier 1..9 attendu)."},
                            HTTPStatus.BAD_REQUEST,
                        )
                        return
                    result = bridge.play_move(cell)
                    self._send_json(result, HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST)
                    return

                if parsed.path == "/api/reset-scores":
                    self._send_json(bridge.reset_scores())
                    return

                self._send_json({"ok": False, "error": "Endpoint inconnu."}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json(
                    {"ok": False, "error": f"Erreur serveur/moteur C : {exc}"},
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                )

    return MorpionRequestHandler


def _default_port() -> int:
    raw_port = os.environ.get("PORT", "8000").strip()
    try:
        port = int(raw_port)
        return port if 0 <= port <= 65535 else 8000
    except ValueError:
        return 8000


def main() -> int:
    default_host = os.environ.get("HOST", "0.0.0.0").strip() or "0.0.0.0"
    default_port = _default_port()

    parser = argparse.ArgumentParser(description="Serveur Tic-Tac-Toes By Slmn (Moteur C + Web)")
    parser.add_argument("--host", default=default_host, help="Adresse d'ecoute (defaut: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=default_port, help="Port HTTP (defaut: $PORT ou 8000)")
    parser.add_argument("--open", action="store_true", help="Ouvrir le navigateur automatiquement")
    args = parser.parse_args()

    try:
        binary_path = find_bridge_binary()
        bridge = CEngineBridge(binary_path)
    except Exception as exc:
        print(f"Erreur d'initialisation du moteur C : {exc}", file=sys.stderr)
        return 1

    room_manager = OnlineRoomManager(bridge)

    class MorpionHTTPServer(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    server = MorpionHTTPServer((args.host, args.port), make_handler(bridge, room_manager))
    actual_port = server.server_address[1]
    local_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    local_url = f"http://{local_host}:{actual_port}"
    print(
        f"Tic-Tac-Toes By Slmn pret sur http://{args.host}:{actual_port} "
        f"(acces local : {local_url} | moteur C : {binary_path.name})",
        flush=True,
    )
    print("Appuyez sur Ctrl+C pour arreter le serveur.", flush=True)

    if args.open:
        webbrowser.open(local_url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArret du serveur Tic-Tac-Toes By Slmn...")
    finally:
        room_manager.stop()
        server.server_close()
        bridge.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
