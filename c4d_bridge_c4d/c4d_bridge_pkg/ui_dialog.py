"""Dockable GeDialog UI for C4D to Blender (lightweight two-way bridge)."""

import queue
import time

import c4d  # type: ignore

from . import __version__, bridge_receiver, bridge_sender, protocol

# Gadget IDs
ID_STATUS_TEXT = 1001
ID_PING_BTN = 1002

ID_LISTEN_BTN = 1010
ID_SYNC_TIMELINE = 1011
ID_C4D_PORT = 1012

ID_FORMAT_COMBO = 1020
ID_SCOPE_COMBO = 1021
ID_RANGE_COMBO = 1022
ID_BLENDER_PORT = 1023
ID_SEND_BTN = 1024

ID_LAST_TEXT = 1030

_FMT_ITEMS = [(0, "Alembic (.abc)"), (1, "USD (.usdc)")]
_SCOPE_ITEMS = [(0, "Selected"), (1, "Entire Scene")]
_RANGE_ITEMS = [(0, "Preview"), (1, "Timeline"), (2, "Current Frame")]


class C4DBridgeDialog(c4d.gui.GeDialog):
    """Compact dockable Cinema 4D dialog for Two-Way Blender Bridge."""

    def __init__(self):
        super().__init__()
        self._receiver = None

    def CreateLayout(self):
        self.SetTitle(f"C4D to Blender v{__version__}")

        # Status & Ping row
        if self.GroupBegin(2000, c4d.BFH_SCALEFIT, cols=2, rows=1):
            self.GroupBorderSpace(6, 6, 6, 4)
            self.AddStaticText(ID_STATUS_TEXT, c4d.BFH_SCALEFIT, name="Blender: Not checked")
            self.AddButton(ID_PING_BTN, c4d.BFH_RIGHT, initw=92, name="Ping Blender")
        self.GroupEnd()

        # Receive from Blender group
        if self.GroupBegin(2010, c4d.BFH_SCALEFIT, cols=1, rows=0, title="Receive from Blender"):
            self.GroupBorder(c4d.BORDER_GROUP_IN)
            self.GroupBorderSpace(8, 6, 8, 8)

            if self.GroupBegin(2011, c4d.BFH_SCALEFIT, cols=3, rows=1):
                self.AddButton(
                    ID_LISTEN_BTN,
                    c4d.BFH_SCALEFIT,
                    name=f"Start Listener (:{protocol.DEFAULT_C4D_PORT})",
                )
                self.AddStaticText(0, c4d.BFH_RIGHT, name="Port:")
                self.AddEditNumberArrows(ID_C4D_PORT, c4d.BFH_RIGHT, initw=76)
            self.GroupEnd()

            self.AddCheckbox(ID_SYNC_TIMELINE, c4d.BFH_LEFT, initw=0, inith=0, name="Sync FPS & Frame Range on Merge")
        self.GroupEnd()

        # Send to Blender group
        if self.GroupBegin(2020, c4d.BFH_SCALEFIT, cols=2, rows=0, title="Send to Blender"):
            self.GroupBorder(c4d.BORDER_GROUP_IN)
            self.GroupBorderSpace(8, 6, 8, 8)

            self.AddStaticText(0, c4d.BFH_LEFT, name="Format:")
            self.AddComboBox(ID_FORMAT_COMBO, c4d.BFH_SCALEFIT)
            for idx, lbl in _FMT_ITEMS:
                self.AddChild(ID_FORMAT_COMBO, idx, lbl)

            self.AddStaticText(0, c4d.BFH_LEFT, name="Scope:")
            self.AddComboBox(ID_SCOPE_COMBO, c4d.BFH_SCALEFIT)
            for idx, lbl in _SCOPE_ITEMS:
                self.AddChild(ID_SCOPE_COMBO, idx, lbl)

            self.AddStaticText(0, c4d.BFH_LEFT, name="Range:")
            self.AddComboBox(ID_RANGE_COMBO, c4d.BFH_SCALEFIT)
            for idx, lbl in _RANGE_ITEMS:
                self.AddChild(ID_RANGE_COMBO, idx, lbl)

            self.AddStaticText(0, c4d.BFH_LEFT, name="Blender Port:")
            self.AddEditNumberArrows(ID_BLENDER_PORT, c4d.BFH_SCALEFIT)
        self.GroupEnd()

        self.AddButton(ID_SEND_BTN, c4d.BFH_SCALEFIT, inith=28, name="Send to Blender")
        self.AddStaticText(ID_LAST_TEXT, c4d.BFH_SCALEFIT, name="Ready.")
        return True

    def InitValues(self):
        self.SetInt32(ID_C4D_PORT, protocol.DEFAULT_C4D_PORT, min=1024, max=65535)
        self.SetBool(ID_SYNC_TIMELINE, True)
        self.SetInt32(ID_FORMAT_COMBO, 0)
        self.SetInt32(ID_SCOPE_COMBO, 0)
        self.SetInt32(ID_RANGE_COMBO, 0)
        self.SetInt32(ID_BLENDER_PORT, protocol.DEFAULT_BLENDER_PORT, min=1024, max=65535)
        self._refresh_ping()
        return True

    def _refresh_ping(self):
        port = self.GetInt32(ID_BLENDER_PORT) or protocol.DEFAULT_BLENDER_PORT
        ok, msg = protocol.ping_blender(port=port)
        self.SetString(ID_STATUS_TEXT, msg if ok else "Blender listener offline")

    def _toggle_listener(self):
        port = self.GetInt32(ID_C4D_PORT) or protocol.DEFAULT_C4D_PORT
        if self._receiver is not None and self._receiver.is_running:
            self._receiver.stop()
            self._receiver = None
            self.SetTimer(0)
            self.SetString(ID_LISTEN_BTN, f"Start Listener (:{port})")
            self.SetString(ID_LAST_TEXT, "C4D listener stopped.")
            return

        c4d_ver = str(c4d.GetC4DVersion()) if hasattr(c4d, "GetC4DVersion") else ""
        self._receiver = bridge_receiver.C4DReceiverTCPServer(port=port, c4d_version=c4d_ver)
        ok, msg = self._receiver.start()
        if ok:
            self.SetTimer(200)
            self.SetString(ID_LISTEN_BTN, f"Stop Listener (:{port})")
        else:
            self._receiver = None
        self.SetString(ID_LAST_TEXT, msg)

    def _send_to_blender(self):
        doc = c4d.documents.GetActiveDocument()
        fmt = "usdc" if self.GetInt32(ID_FORMAT_COMBO) == 1 else "abc"
        scope = "entire" if self.GetInt32(ID_SCOPE_COMBO) == 1 else "selected"
        r_idx = self.GetInt32(ID_RANGE_COMBO)
        range_mode = "timeline" if r_idx == 1 else ("current" if r_idx == 2 else "preview")
        port = self.GetInt32(ID_BLENDER_PORT) or protocol.DEFAULT_BLENDER_PORT

        _exp_ok, sent_ok, msg, _fp = bridge_sender.export_and_send(
            doc=doc,
            fmt=fmt,
            scope=scope,
            range_mode=range_mode,
            scale_factor=0.01,
            port=port,
        )
        stamp = time.strftime("%H:%M:%S")
        self.SetString(ID_LAST_TEXT, f"[{stamp}] {msg}")
        self.SetString(ID_STATUS_TEXT, "Blender online" if sent_ok else "Blender listener offline")

    def Timer(self, msg):
        if self._receiver is None or not self._receiver.is_running:
            return
        sync_tl = bool(self.GetBool(ID_SYNC_TIMELINE))
        doc = c4d.documents.GetActiveDocument()
        while True:
            try:
                payload = self._receiver.incoming_queue.get_nowait()
            except queue.Empty:
                break
            _ok, status = bridge_receiver.import_from_blender(doc, payload, sync_timeline=sync_tl)
            stamp = time.strftime("%H:%M:%S")
            self.SetString(ID_LAST_TEXT, f"[{stamp}] {status}")

    def Command(self, cid, msg):
        if cid == ID_PING_BTN:
            self._refresh_ping()
            return True
        if cid == ID_LISTEN_BTN:
            self._toggle_listener()
            return True
        if cid == ID_SEND_BTN:
            self._send_to_blender()
            return True
        return True

    def DestroyWindow(self):
        self.SetTimer(0)
        if self._receiver is not None:
            self._receiver.stop()
            self._receiver = None
