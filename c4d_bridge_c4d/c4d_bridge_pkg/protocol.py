"""Shared localhost TCP newline-delimited JSON protocol for C4D to Blender."""

import json
import socket

DEFAULT_HOST = "127.0.0.1"
DEFAULT_BLENDER_PORT = 19895
DEFAULT_C4D_PORT = 19896


def send_tcp_message(payload, host=DEFAULT_HOST, port=DEFAULT_BLENDER_PORT, timeout=3.0):
    """Send a newline-delimited JSON message to Blender's C4D to Blender listener.

    Returns (ok: bool, response_dict_or_none, status_message: str).
    """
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
            return True, {"status": "ok"}, "Sent to Blender"
        parsed = json.loads(reply_raw.splitlines()[0])
        if parsed.get("status") == "ok":
            return True, parsed, parsed.get("message") or "Sent to Blender"
        return False, parsed, parsed.get("message") or "Blender returned an error"
    except (ConnectionRefusedError, TimeoutError, OSError):
        return False, None, "Blender listener offline"
    except Exception as exc:
        return False, None, f"Bridge error: {exc}"


def ping_blender(host=DEFAULT_HOST, port=DEFAULT_BLENDER_PORT, timeout=1.5):
    """Check whether Blender's C4D to Blender TCP listener is online."""
    ok, data, msg = send_tcp_message({"action": "ping"}, host=host, port=port, timeout=timeout)
    if ok:
        ver = (data or {}).get("blender_version", "")
        return True, f"Blender online ({ver})" if ver else "Blender online"
    return False, msg
