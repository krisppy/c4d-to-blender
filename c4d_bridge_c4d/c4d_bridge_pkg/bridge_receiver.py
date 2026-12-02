"""Background localhost TCP receiver for Blender -> Cinema 4D pushes."""

import json
import os
import queue
import socket
import threading

from .protocol import DEFAULT_C4D_PORT, DEFAULT_HOST


class C4DReceiverTCPServer:
    """Lightweight newline-delimited JSON TCP server for Blender -> Cinema 4D."""

    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_C4D_PORT, c4d_version=""):
        self.host = host
        self.port = int(port)
        self.c4d_version = c4d_version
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
            return True, f"Listening on {self.host}:{self.port}"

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
            name=f"C4DReceiverTCP:{self.port}",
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
                    "c4d_version": self.c4d_version,
                    "message": "C4D listener ready",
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
                    "message": f"Queued {payload.get('scene_name') or 'blender_export'} for C4D merge",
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


def import_from_blender(doc, payload, sync_timeline=True):
    """Merge an incoming Blender Alembic/USD file into the active C4D document.

    Must be called on Cinema 4D's main thread.
    """
    if doc is None:
        return False, "No active Cinema 4D document."

    filepath = str(payload.get("filepath") or "").strip()
    if not filepath or not os.path.isfile(filepath):
        return False, f"File not found: {filepath}"

    try:
        import c4d  # type: ignore
    except ImportError:
        return False, "Cinema 4D module not available."

    if sync_timeline:
        fps = payload.get("fps")
        if isinstance(fps, (int, float)) and fps > 0:
            doc.SetFps(int(round(fps)))
        cur_fps = int(doc.GetFps()) if hasattr(doc, "GetFps") else 24
        f_start = payload.get("frame_start")
        f_end = payload.get("frame_end")
        if isinstance(f_start, int) and isinstance(f_end, int) and f_end >= f_start:
            t_start = c4d.BaseTime(f_start, cur_fps)
            t_end = c4d.BaseTime(f_end, cur_fps)
            doc.SetMinTime(t_start)
            doc.SetMaxTime(t_end)
            doc.SetLoopMinTime(t_start)
            doc.SetLoopMaxTime(t_end)

    flags = (
        getattr(c4d, "SCENEFILTER_OBJECTS", 1)
        | getattr(c4d, "SCENEFILTER_MATERIALS", 2)
        | getattr(c4d, "SCENEFILTER_MERGESCENE", 4)
    )
    doc.StartUndo()
    try:
        ok = c4d.documents.MergeDocument(doc, filepath, flags, None)
    finally:
        doc.EndUndo()

    if not ok:
        return False, f"Cinema 4D failed to merge {os.path.basename(filepath)}"

    c4d.EventAdd()
    return True, f"Merged {os.path.basename(filepath)} from Blender"
