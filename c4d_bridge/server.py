"""Background localhost TCP listener & C4D client helpers for C4D to Blender.

Blender listens on 127.0.0.1:19895 for incoming C4D -> Blender exports.
Cinema 4D listens on 127.0.0.1:19896 for incoming Blender -> C4D pushes.
"""

import json
import queue
import socket
import threading

DEFAULT_HOST = "127.0.0.1"
DEFAULT_BLENDER_PORT = 19895
DEFAULT_C4D_PORT = 19896


class C4DBridgeTCPServer:
    """Lightweight newline-delimited JSON TCP server for Cinema 4D -> Blender."""

    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_BLENDER_PORT, blender_version=""):
        self.host = host
        self.port = int(port)
        self.blender_version = blender_version
        self._sock = None
        self._thread = None
        self._stop_event = threading.Event()
        self.incoming_queue = queue.Queue()
        self.last_error = ""

    @property
    def is_running(self):
        return (
            self._thread is not None
            and self._thread.is_alive()
            and not self._stop_event.is_set()
        )

    def start(self):
        """Bind localhost TCP socket and start background accept loop."""
        if self.is_running:
            return True, f"Already listening on {self.host}:{self.port}"

        self._stop_event.clear()
        self.last_error = ""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
            sock.listen(8)
            sock.settimeout(0.35)
            self._sock = sock
        except OSError as exc:
            self.last_error = str(exc)
            return False, f"Failed to bind {self.host}:{self.port}: {exc}"

        self._thread = threading.Thread(
            target=self._serve_loop,
            daemon=True,
            name=f"C4DBridgeTCP:{self.port}",
        )
        self._thread.start()
        return True, f"Listening on {self.host}:{self.port}"

    def stop(self):
        """Stop the TCP listener cleanly."""
        self._stop_event.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _serve_loop(self):
        while not self._stop_event.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                conn, _addr = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            try:
                self._handle_client(conn)
            except Exception as exc:
                self.last_error = str(exc)
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _handle_client(self, conn):
        conn.settimeout(3.0)
        chunks = []
        while True:
            data = conn.recv(4096)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break

        raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        if not raw:
            self._send_json(conn, {"status": "error", "message": "Empty payload"})
            return

        try:
            payload = json.loads(raw.splitlines()[0])
        except json.JSONDecodeError as exc:
            self._send_json(conn, {"status": "error", "message": f"Invalid JSON: {exc}"})
            return

        action = str(payload.get("action") or "").lower()
        if action == "ping":
            self._send_json(
                conn,
                {
                    "status": "ok",
                    "blender_version": self.blender_version,
                    "message": "C4D to Blender ready",
                },
            )
            return

        if action == "import":
            filepath = str(payload.get("filepath") or "").strip()
            if not filepath:
                self._send_json(conn, {"status": "error", "message": "Missing filepath"})
                return
            self.incoming_queue.put(payload)
            self._send_json(
                conn,
                {
                    "status": "ok",
                    "message": f"Queued {payload.get('scene_name') or 'scene'} for import",
                },
            )
            return

        self._send_json(conn, {"status": "error", "message": f"Unknown action: {action}"})

    @staticmethod
    def _send_json(conn, obj):
        try:
            line = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
            conn.sendall(line)
        except OSError:
            pass


def send_to_c4d(payload, host=DEFAULT_HOST, port=DEFAULT_C4D_PORT, timeout=3.0):
    """Send a newline-delimited JSON message to Cinema 4D's C4D to Blender listener."""
    raw_line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(raw_line)
            chunks = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
        reply_raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        if not reply_raw:
            return True, {"status": "ok"}, "Sent to Cinema 4D"
        parsed = json.loads(reply_raw.splitlines()[0])
        if parsed.get("status") == "ok":
            return True, parsed, parsed.get("message") or "Sent to Cinema 4D"
        return False, parsed, parsed.get("message") or "Cinema 4D returned an error"
    except (ConnectionRefusedError, TimeoutError, OSError):
        return False, None, "Cinema 4D listener offline"
    except Exception as exc:
        return False, None, f"Bridge error: {exc}"


def ping_c4d(host=DEFAULT_HOST, port=DEFAULT_C4D_PORT, timeout=1.5):
    """Check whether Cinema 4D's C4D to Blender TCP listener is online."""
    ok, data, msg = send_to_c4d({"action": "ping"}, host=host, port=port, timeout=timeout)
    if ok:
        ver = (data or {}).get("c4d_version", "")
        return True, f"C4D online ({ver})" if ver else "C4D online"
    return False, msg
