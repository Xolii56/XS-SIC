# src/ui/command_editor.py
from typing import Any, Dict, List, Optional

import ctypes
from ctypes import wintypes

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QListWidget,
    QComboBox, QSpinBox, QDoubleSpinBox, QGroupBox, QCheckBox, QMessageBox
)

# ----------------------------
# WinAPI para Left/Right mods
# ----------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
GetAsyncKeyState = user32.GetAsyncKeyState
GetAsyncKeyState.argtypes = [wintypes.INT]
GetAsyncKeyState.restype = wintypes.SHORT

VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU    = 0xA4  # Left Alt
VK_RMENU    = 0xA5  # Right Alt
VK_LSHIFT   = 0xA0
VK_RSHIFT   = 0xA1

def _vk_down(vk: int) -> bool:
    return bool(GetAsyncKeyState(vk) & 0x8000)


FINAL_KEYS = [
    "a","b","c","d","e","f","g","h","i","j","k","l","m","n","o","p","q","r","s","t","u","v","w","x","y","z",
    "0","1","2","3","4","5","6","7","8","9",
    "space","tab","enter","escape","backspace","delete","insert","home","end","page up","page down",
    "f1","f2","f3","f4","f5","f6","f7","f8","f9","f10","f11","f12",
    "f13","f14","f15","f16","f17","f18","f19","f20","f21","f22","f23","f24"
]

VJOY_AXES = ["x", "y", "z", "rx", "ry"]
VJOY_BTN_MODES = ["tap", "double", "hold"]
VJOY_AXIS_MODES = ["set_percent", "inc_percent", "set_raw"]


def _pretty_key(k: Dict[str, Any]) -> str:
    key = k.get("key", "?")
    side = k.get("side")
    if key in ("ctrl", "alt", "shift") and side in ("left", "right"):
        return f"{side[0].upper()}{key.capitalize()}"
    return key.upper() if isinstance(key, str) and len(key) == 1 else str(key)


def action_to_preview(action: Dict[str, Any]) -> str:
    t = action.get("type")

    # --- Keyboard actions ---
    if t == "tap":
        k = action.get("key", {}).get("key", "?")
        return (k.upper() if isinstance(k, str) and len(k) == 1 else str(k))
    if t == "hold":
        k = action.get("key", {}).get("key", "?")
        s = float(action.get("seconds", 1.0))
        k2 = (k.upper() if isinstance(k, str) and len(k) == 1 else str(k))
        return f"{k2} ({s:.2f}s)"
    if t == "double_tap":
        k = action.get("key", {}).get("key", "?")
        ms = int(action.get("interval_ms", 120))
        k2 = (k.upper() if isinstance(k, str) and len(k) == 1 else str(k))
        return f"{k2} x2 ({ms}ms)"
    if t == "hotkey":
        parts = [_pretty_key(x) for x in action.get("keys", [])]
        return " + ".join(parts) if parts else "?"

    # --- vJoy actions ---
    if t == "vjoy_button":
        b = action.get("button", "?")
        mode = str(action.get("mode", "tap"))
        if mode == "tap":
            ms = int(action.get("tap_ms", 80))
            return f"vJoy B{b} tap ({ms}ms)"
        if mode == "double":
            tap = int(action.get("tap_ms", 60))
            gap = int(action.get("gap_ms", 60))
            return f"vJoy B{b} x2 (tap {tap}ms, gap {gap}ms)"
        if mode == "hold":
            ms = int(action.get("hold_ms", 2000))
            return f"vJoy B{b} hold ({ms}ms)"
        return f"vJoy B{b} ({mode})"

    if t == "vjoy_axis":
        axis = str(action.get("axis", "?")).lower()
        mode = str(action.get("mode", "set_percent"))

        # NUEVO: parametrizado
        if action.get("from_param") == "x":
            if mode == "set_percent":
                return f"vJoy {axis.upper()} = {{x}}%"
            if mode == "inc_percent":
                return f"vJoy {axis.upper()} += {{x}}%"
            return f"vJoy {axis.upper()} (param {{x}})"

        if mode == "set_percent":
            p = float(action.get("percent", 50))
            return f"vJoy {axis.upper()} = {p:.0f}%"
        if mode == "inc_percent":
            dp = float(action.get("delta_percent", 0))
            sign = "+" if dp >= 0 else ""
            return f"vJoy {axis.upper()} {sign}{dp:.0f}%"
        if mode == "set_raw":
            v = int(action.get("value", 0))
            return f"vJoy {axis.upper()} raw={v}"
        return f"vJoy {axis.upper()} ({mode})"

    return "?"


# ----------------------------
# Dialogo de captura (Qt)
# ----------------------------
def _qt_key_to_name(qt_key: int, text: str) -> Optional[str]:
    if Qt.Key_F1 <= qt_key <= Qt.Key_F24:
        return f"f{qt_key - Qt.Key_F1 + 1}"

    mapping = {
        Qt.Key_Space: "space",
        Qt.Key_Tab: "tab",
        Qt.Key_Backspace: "backspace",
        Qt.Key_Delete: "delete",
        Qt.Key_Insert: "insert",
        Qt.Key_Home: "home",
        Qt.Key_End: "end",
        Qt.Key_PageUp: "page up",
        Qt.Key_PageDown: "page down",
        Qt.Key_Escape: "escape",
    }
    if qt_key in (Qt.Key_Return, Qt.Key_Enter):
        return "enter"
    if qt_key in mapping:
        return mapping[qt_key]

    if text and len(text) == 1:
        c = text.lower()
        if c.isalpha() or c.isdigit():
            return c

    return None


class CaptureKeyDialog(QDialog):
    def __init__(self, parent=None, title="Capturar tecla"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setFixedSize(420, 150)
        self.key_name: Optional[str] = None

        lay = QVBoxLayout(self)
        lab = QLabel("Pulsa una tecla.\nESC cancela.")
        lab.setAlignment(Qt.AlignCenter)
        lay.addWidget(lab)

        self.setFocusPolicy(Qt.StrongFocus)

    def showEvent(self, event):
        super().showEvent(event)
        self.activateWindow()
        self.raise_()
        self.setFocus(Qt.ActiveWindowFocusReason)
        self.grabKeyboard()

    def closeEvent(self, event):
        try:
            self.releaseKeyboard()
        except Exception:
            pass
        super().closeEvent(event)

    def keyPressEvent(self, e: QKeyEvent):
        if e.key() == Qt.Key_Escape:
            self.reject()
            return

        name = _qt_key_to_name(e.key(), e.text())
        if not name:
            QMessageBox.warning(self, "Tecla no soportada", "Esa tecla aún no está soportada. Prueba otra.")
            return

        self.key_name = name
        self.accept()


class CaptureHotkeyDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Capturar combo")
        self.setModal(True)
        self.setFixedSize(520, 170)
        self.keys: Optional[List[Dict[str, Any]]] = None

        lay = QVBoxLayout(self)
        lab = QLabel(
            "Mantén los modificadores (Ctrl/Alt/Shift) y pulsa la tecla final.\n"
            "Se detecta Left/Right automáticamente. ESC cancela."
        )
        lab.setAlignment(Qt.AlignCenter)
        lay.addWidget(lab)

        self.setFocusPolicy(Qt.StrongFocus)

    def showEvent(self, event):
        super().showEvent(event)
        self.activateWindow()
        self.raise_()
        self.setFocus(Qt.ActiveWindowFocusReason)
        self.grabKeyboard()

    def closeEvent(self, event):
        try:
            self.releaseKeyboard()
        except Exception:
            pass
        super().closeEvent(event)

    def keyPressEvent(self, e: QKeyEvent):
        if e.key() == Qt.Key_Escape:
            self.reject()
            return

        if e.key() in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt):
            return

        final = _qt_key_to_name(e.key(), e.text())
        if not final:
            QMessageBox.warning(self, "Tecla no soportada", "Esa tecla final aún no está soportada. Prueba otra.")
            return

        keys: List[Dict[str, Any]] = []

        if _vk_down(VK_LCONTROL):
            keys.append({"key": "ctrl", "side": "left"})
        if _vk_down(VK_RCONTROL):
            keys.append({"key": "ctrl", "side": "right"})

        if _vk_down(VK_LMENU):
            keys.append({"key": "alt", "side": "left"})
        if _vk_down(VK_RMENU):
            keys.append({"key": "alt", "side": "right"})

        if _vk_down(VK_LSHIFT):
            keys.append({"key": "shift", "side": "left"})
        if _vk_down(VK_RSHIFT):
            keys.append({"key": "shift", "side": "right"})

        keys.append({"key": final})
        self.keys = keys
        self.accept()


# ----------------------------
# Editor de comandos
# ----------------------------
class CommandEditor(QDialog):
    def __init__(self, parent=None, cmd: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.setWindowTitle("Editar comando" if cmd else "Nuevo comando")
        self.setModal(True)
        self.resize(640, 780)

        root = QVBoxLayout(self)

        # ID
        row_id = QHBoxLayout()
        row_id.addWidget(QLabel("ID:"))
        self.txt_id = QLineEdit()
        row_id.addWidget(self.txt_id)
        root.addLayout(row_id)

        # Frases
        root.addWidget(QLabel("Frases (una por entrada):"))
        self.list_phrases = QListWidget()
        root.addWidget(self.list_phrases)

        row_phrase = QHBoxLayout()
        self.txt_phrase = QLineEdit()
        self.btn_add_phrase = QPushButton("Añadir")
        self.btn_del_phrase = QPushButton("Eliminar")
        row_phrase.addWidget(self.txt_phrase)
        row_phrase.addWidget(self.btn_add_phrase)
        row_phrase.addWidget(self.btn_del_phrase)
        root.addLayout(row_phrase)

        self.btn_add_phrase.clicked.connect(self._on_add_phrase)
        self.btn_del_phrase.clicked.connect(self._on_del_phrase)

        # Tipo
        row_type = QHBoxLayout()
        row_type.addWidget(QLabel("Tipo:"))
        self.cmb_type = QComboBox()
        self.cmb_type.addItems([
            "tap", "hold", "double_tap", "hotkey",
            "vjoy_button", "vjoy_axis"
        ])
        row_type.addWidget(self.cmb_type)
        root.addLayout(row_type)

        # Paneles
        self.grp_tap = QGroupBox("Keyboard: Tap")
        self.grp_hold = QGroupBox("Keyboard: Hold")
        self.grp_double = QGroupBox("Keyboard: Double tap")
        self.grp_hotkey = QGroupBox("Keyboard: Hotkey")

        self.grp_vjoy_btn = QGroupBox("vJoy: Button")
        self.grp_vjoy_axis = QGroupBox("vJoy: Axis")

        root.addWidget(self.grp_tap)
        root.addWidget(self.grp_hold)
        root.addWidget(self.grp_double)
        root.addWidget(self.grp_hotkey)
        root.addWidget(self.grp_vjoy_btn)
        root.addWidget(self.grp_vjoy_axis)

        # --- Keyboard: Tap ---
        lay_tap = QHBoxLayout(self.grp_tap)
        lay_tap.addWidget(QLabel("Tecla:"))
        self.cmb_tap_key = QComboBox()
        self.cmb_tap_key.addItems(FINAL_KEYS)
        lay_tap.addWidget(self.cmb_tap_key, 1)
        self.btn_cap_tap = QPushButton("Capturar")
        lay_tap.addWidget(self.btn_cap_tap)

        # --- Keyboard: Hold ---
        lay_hold = QHBoxLayout(self.grp_hold)
        lay_hold.addWidget(QLabel("Tecla:"))
        self.cmb_hold_key = QComboBox()
        self.cmb_hold_key.addItems(FINAL_KEYS)
        lay_hold.addWidget(self.cmb_hold_key, 1)
        self.btn_cap_hold = QPushButton("Capturar")
        lay_hold.addWidget(self.btn_cap_hold)
        lay_hold.addWidget(QLabel("Segundos:"))
        self.spn_hold_sec = QDoubleSpinBox()
        self.spn_hold_sec.setRange(0.05, 20.0)
        self.spn_hold_sec.setSingleStep(0.05)
        self.spn_hold_sec.setValue(2.0)
        lay_hold.addWidget(self.spn_hold_sec)

        # --- Keyboard: Double ---
        lay_double = QHBoxLayout(self.grp_double)
        lay_double.addWidget(QLabel("Tecla:"))
        self.cmb_double_key = QComboBox()
        self.cmb_double_key.addItems(FINAL_KEYS)
        lay_double.addWidget(self.cmb_double_key, 1)
        self.btn_cap_double = QPushButton("Capturar")
        lay_double.addWidget(self.btn_cap_double)
        lay_double.addWidget(QLabel("Intervalo (ms):"))
        self.spn_double_ms = QSpinBox()
        self.spn_double_ms.setRange(20, 2000)
        self.spn_double_ms.setValue(120)
        lay_double.addWidget(self.spn_double_ms)

        # --- Keyboard: Hotkey ---
        lay_hot = QVBoxLayout(self.grp_hotkey)

        mod_row1 = QHBoxLayout()
        self.chk_lctrl = QCheckBox("Left Ctrl")
        self.chk_rctrl = QCheckBox("Right Ctrl")
        self.chk_lalt = QCheckBox("Left Alt")
        self.chk_ralt = QCheckBox("Right Alt")
        mod_row1.addWidget(self.chk_lctrl)
        mod_row1.addWidget(self.chk_rctrl)
        mod_row1.addWidget(self.chk_lalt)
        mod_row1.addWidget(self.chk_ralt)
        lay_hot.addLayout(mod_row1)

        mod_row2 = QHBoxLayout()
        self.chk_lshift = QCheckBox("Left Shift")
        self.chk_rshift = QCheckBox("Right Shift")
        mod_row2.addWidget(self.chk_lshift)
        mod_row2.addWidget(self.chk_rshift)
        mod_row2.addStretch(1)
        lay_hot.addLayout(mod_row2)

        final_row = QHBoxLayout()
        final_row.addWidget(QLabel("Tecla final:"))
        self.cmb_hot_final = QComboBox()
        self.cmb_hot_final.addItems(FINAL_KEYS)
        final_row.addWidget(self.cmb_hot_final, 1)
        self.btn_cap_hotkey = QPushButton("Capturar combo")
        final_row.addWidget(self.btn_cap_hotkey)
        lay_hot.addLayout(final_row)

        # --- vJoy: Button ---
        lay_vb = QVBoxLayout(self.grp_vjoy_btn)

        row_vb1 = QHBoxLayout()
        row_vb1.addWidget(QLabel("Botón (1-64):"))
        self.spn_vjoy_btn = QSpinBox()
        self.spn_vjoy_btn.setRange(1, 64)
        self.spn_vjoy_btn.setValue(1)
        row_vb1.addWidget(self.spn_vjoy_btn)
        row_vb1.addSpacing(20)
        row_vb1.addWidget(QLabel("Modo:"))
        self.cmb_vjoy_btn_mode = QComboBox()
        self.cmb_vjoy_btn_mode.addItems(VJOY_BTN_MODES)
        row_vb1.addWidget(self.cmb_vjoy_btn_mode, 1)
        lay_vb.addLayout(row_vb1)

        row_vb2 = QHBoxLayout()
        self.lbl_vb_tap = QLabel("Tap (ms):")
        self.spn_vb_tap_ms = QSpinBox()
        self.spn_vb_tap_ms.setRange(10, 2000)
        self.spn_vb_tap_ms.setValue(80)

        self.lbl_vb_gap = QLabel("Gap (ms):")
        self.spn_vb_gap_ms = QSpinBox()
        self.spn_vb_gap_ms.setRange(10, 2000)
        self.spn_vb_gap_ms.setValue(60)

        self.lbl_vb_hold = QLabel("Hold (ms):")
        self.spn_vb_hold_ms = QSpinBox()
        self.spn_vb_hold_ms.setRange(10, 20000)
        self.spn_vb_hold_ms.setValue(2000)

        row_vb2.addWidget(self.lbl_vb_tap)
        row_vb2.addWidget(self.spn_vb_tap_ms)
        row_vb2.addWidget(self.lbl_vb_gap)
        row_vb2.addWidget(self.spn_vb_gap_ms)
        row_vb2.addWidget(self.lbl_vb_hold)
        row_vb2.addWidget(self.spn_vb_hold_ms)
        row_vb2.addStretch(1)
        lay_vb.addLayout(row_vb2)

        # --- vJoy: Axis ---
        lay_va = QVBoxLayout(self.grp_vjoy_axis)

        row_va1 = QHBoxLayout()
        row_va1.addWidget(QLabel("Axis:"))
        self.cmb_vjoy_axis = QComboBox()
        self.cmb_vjoy_axis.addItems(VJOY_AXES)
        row_va1.addWidget(self.cmb_vjoy_axis)
        row_va1.addSpacing(20)
        row_va1.addWidget(QLabel("Modo:"))
        self.cmb_vjoy_axis_mode = QComboBox()
        self.cmb_vjoy_axis_mode.addItems(VJOY_AXIS_MODES)
        row_va1.addWidget(self.cmb_vjoy_axis_mode, 1)
        lay_va.addLayout(row_va1)

        # NUEVO: checkbox param {x}
        row_va_param = QHBoxLayout()
        self.chk_va_param_x = QCheckBox("Usar parámetro {x} (0–100) en vez de valor fijo")
        row_va_param.addWidget(self.chk_va_param_x)
        row_va_param.addStretch(1)
        lay_va.addLayout(row_va_param)

        row_va2 = QHBoxLayout()
        self.lbl_va_percent = QLabel("Percent (0-100):")
        self.spn_va_percent = QDoubleSpinBox()
        self.spn_va_percent.setRange(0.0, 100.0)
        self.spn_va_percent.setSingleStep(1.0)
        self.spn_va_percent.setValue(50.0)

        self.lbl_va_delta = QLabel("Delta % (-100..100):")
        self.spn_va_delta = QDoubleSpinBox()
        self.spn_va_delta.setRange(-100.0, 100.0)
        self.spn_va_delta.setSingleStep(1.0)
        self.spn_va_delta.setValue(5.0)

        self.lbl_va_raw = QLabel("Raw (1..32768):")
        self.spn_va_raw = QSpinBox()
        self.spn_va_raw.setRange(1, 32768)
        self.spn_va_raw.setValue(16384)

        row_va2.addWidget(self.lbl_va_percent)
        row_va2.addWidget(self.spn_va_percent)
        row_va2.addWidget(self.lbl_va_delta)
        row_va2.addWidget(self.spn_va_delta)
        row_va2.addWidget(self.lbl_va_raw)
        row_va2.addWidget(self.spn_va_raw)
        row_va2.addStretch(1)
        lay_va.addLayout(row_va2)

        # Preview
        self.lbl_preview = QLabel("Binding: -")
        self.lbl_preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(self.lbl_preview)

        # Botones
        row_btn = QHBoxLayout()
        row_btn.addStretch(1)
        self.btn_ok = QPushButton("OK")
        self.btn_cancel = QPushButton("Cancelar")
        row_btn.addWidget(self.btn_ok)
        row_btn.addWidget(self.btn_cancel)
        root.addLayout(row_btn)

        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)

        # señales
        self.cmb_type.currentTextChanged.connect(self._refresh_panels)

        self.btn_cap_tap.clicked.connect(self._cap_tap)
        self.btn_cap_hold.clicked.connect(self._cap_hold)
        self.btn_cap_double.clicked.connect(self._cap_double)
        self.btn_cap_hotkey.clicked.connect(self._cap_hotkey)

        for w in [
            # keyboard
            self.cmb_tap_key, self.cmb_hold_key, self.spn_hold_sec,
            self.cmb_double_key, self.spn_double_ms,
            self.chk_lctrl, self.chk_rctrl, self.chk_lalt, self.chk_ralt,
            self.chk_lshift, self.chk_rshift, self.cmb_hot_final,
            # vjoy button
            self.spn_vjoy_btn, self.cmb_vjoy_btn_mode, self.spn_vb_tap_ms, self.spn_vb_gap_ms, self.spn_vb_hold_ms,
            # vjoy axis
            self.cmb_vjoy_axis, self.cmb_vjoy_axis_mode, self.chk_va_param_x,
            self.spn_va_percent, self.spn_va_delta, self.spn_va_raw,
        ]:
            try:
                w.currentTextChanged.connect(self._update_preview)
            except Exception:
                pass
            try:
                w.valueChanged.connect(self._update_preview)
            except Exception:
                pass
            try:
                w.stateChanged.connect(self._update_preview)
            except Exception:
                pass

        self.cmb_vjoy_btn_mode.currentTextChanged.connect(self._refresh_vjoy_btn_fields)
        self.cmb_vjoy_axis_mode.currentTextChanged.connect(self._refresh_vjoy_axis_fields)
        self.chk_va_param_x.stateChanged.connect(self._refresh_vjoy_axis_fields)

        if cmd:
            self._load_cmd(cmd)
        else:
            self._refresh_panels()
            self._update_preview()

    # ---- captura ----
    def _cap_tap(self):
        dlg = CaptureKeyDialog(self, "Capturar tecla (Tap)")
        if dlg.exec() == QDialog.Accepted and dlg.key_name:
            self._set_combo(self.cmb_tap_key, dlg.key_name)
            self._update_preview()

    def _cap_hold(self):
        dlg = CaptureKeyDialog(self, "Capturar tecla (Hold)")
        if dlg.exec() == QDialog.Accepted and dlg.key_name:
            self._set_combo(self.cmb_hold_key, dlg.key_name)
            self._update_preview()

    def _cap_double(self):
        dlg = CaptureKeyDialog(self, "Capturar tecla (Double tap)")
        if dlg.exec() == QDialog.Accepted and dlg.key_name:
            self._set_combo(self.cmb_double_key, dlg.key_name)
            self._update_preview()

    def _cap_hotkey(self):
        dlg = CaptureHotkeyDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.keys:
            for c in [self.chk_lctrl, self.chk_rctrl, self.chk_lalt, self.chk_ralt, self.chk_lshift, self.chk_rshift]:
                c.setChecked(False)

            final = dlg.keys[-1].get("key", "space")
            for item in dlg.keys[:-1]:
                k = item.get("key")
                side = item.get("side")
                if k == "ctrl":
                    (self.chk_lctrl if side == "left" else self.chk_rctrl).setChecked(True)
                if k == "alt":
                    (self.chk_lalt if side == "left" else self.chk_ralt).setChecked(True)
                if k == "shift":
                    (self.chk_lshift if side == "left" else self.chk_rshift).setChecked(True)

            self._set_combo(self.cmb_hot_final, final)
            self._update_preview()

    # ---- phrases ----
    def _on_add_phrase(self) -> None:
        t = self.txt_phrase.text().strip()
        if not t:
            return
        self.list_phrases.addItem(t)
        self.txt_phrase.clear()

    def _on_del_phrase(self) -> None:
        for item in self.list_phrases.selectedItems():
            self.list_phrases.takeItem(self.list_phrases.row(item))

    # ---- load ----
    def _load_cmd(self, cmd: Dict[str, Any]) -> None:
        self.txt_id.setText(cmd.get("id", ""))
        for p in cmd.get("phrases", []):
            self.list_phrases.addItem(str(p))

        action = cmd.get("action", {}) or {}
        t = str(action.get("type", "tap"))

        idx = self.cmb_type.findText(t)
        self.cmb_type.setCurrentIndex(idx if idx >= 0 else 0)

        if t == "tap":
            self._set_combo(self.cmb_tap_key, action.get("key", {}).get("key", "space"))

        elif t == "hold":
            self._set_combo(self.cmb_hold_key, action.get("key", {}).get("key", "backspace"))
            self.spn_hold_sec.setValue(float(action.get("seconds", 2.0)))

        elif t == "double_tap":
            self._set_combo(self.cmb_double_key, action.get("key", {}).get("key", "space"))
            self.spn_double_ms.setValue(int(action.get("interval_ms", 120)))

        elif t == "hotkey":
            keys = action.get("keys", [])
            for c in [self.chk_lctrl, self.chk_rctrl, self.chk_lalt, self.chk_ralt, self.chk_lshift, self.chk_rshift]:
                c.setChecked(False)

            final = None
            for item in keys:
                k = item.get("key")
                side = item.get("side")
                if k in ("ctrl", "alt", "shift") and side in ("left", "right"):
                    if k == "ctrl":
                        (self.chk_lctrl if side == "left" else self.chk_rctrl).setChecked(True)
                    if k == "alt":
                        (self.chk_lalt if side == "left" else self.chk_ralt).setChecked(True)
                    if k == "shift":
                        (self.chk_lshift if side == "left" else self.chk_rshift).setChecked(True)
                else:
                    final = k
            if final:
                self._set_combo(self.cmb_hot_final, final)

        elif t == "vjoy_button":
            self.spn_vjoy_btn.setValue(int(action.get("button", 1)))
            mode = str(action.get("mode", "tap"))
            im = self.cmb_vjoy_btn_mode.findText(mode)
            self.cmb_vjoy_btn_mode.setCurrentIndex(im if im >= 0 else 0)
            self.spn_vb_tap_ms.setValue(int(action.get("tap_ms", 80)))
            self.spn_vb_gap_ms.setValue(int(action.get("gap_ms", 60)))
            self.spn_vb_hold_ms.setValue(int(action.get("hold_ms", 2000)))

        elif t == "vjoy_axis":
            ax = str(action.get("axis", "x")).lower()
            ia = self.cmb_vjoy_axis.findText(ax)
            self.cmb_vjoy_axis.setCurrentIndex(ia if ia >= 0 else 0)

            mode = str(action.get("mode", "set_percent"))
            im = self.cmb_vjoy_axis_mode.findText(mode)
            self.cmb_vjoy_axis_mode.setCurrentIndex(im if im >= 0 else 0)

            # NUEVO: from_param
            self.chk_va_param_x.setChecked(str(action.get("from_param", "")).lower() == "x")

            self.spn_va_percent.setValue(float(action.get("percent", 50)))
            self.spn_va_delta.setValue(float(action.get("delta_percent", 5)))
            self.spn_va_raw.setValue(int(action.get("value", 16384)))

        self._refresh_panels()
        self._update_preview()

    @staticmethod
    def _set_combo(cmb: QComboBox, value: str) -> None:
        idx = cmb.findText(value)
        if idx >= 0:
            cmb.setCurrentIndex(idx)
        else:
            cmb.addItem(value)
            cmb.setCurrentText(value)

    # ---- panels ----
    def _refresh_panels(self) -> None:
        t = self.cmb_type.currentText()

        self.grp_tap.setVisible(t == "tap")
        self.grp_hold.setVisible(t == "hold")
        self.grp_double.setVisible(t == "double_tap")
        self.grp_hotkey.setVisible(t == "hotkey")

        self.grp_vjoy_btn.setVisible(t == "vjoy_button")
        self.grp_vjoy_axis.setVisible(t == "vjoy_axis")

        self._refresh_vjoy_btn_fields()
        self._refresh_vjoy_axis_fields()
        self._update_preview()

    def _refresh_vjoy_btn_fields(self) -> None:
        mode = self.cmb_vjoy_btn_mode.currentText()
        is_tap = (mode == "tap")
        is_double = (mode == "double")
        is_hold = (mode == "hold")

        self.lbl_vb_tap.setVisible(is_tap or is_double)
        self.spn_vb_tap_ms.setVisible(is_tap or is_double)

        self.lbl_vb_gap.setVisible(is_double)
        self.spn_vb_gap_ms.setVisible(is_double)

        self.lbl_vb_hold.setVisible(is_hold)
        self.spn_vb_hold_ms.setVisible(is_hold)

    def _refresh_vjoy_axis_fields(self) -> None:
        mode = self.cmb_vjoy_axis_mode.currentText()
        using_param = self.chk_va_param_x.isChecked()

        # si usan {x}, desactivamos el valor fijo (para evitar confusiones)
        self.lbl_va_percent.setVisible(mode == "set_percent")
        self.spn_va_percent.setVisible(mode == "set_percent")
        self.lbl_va_delta.setVisible(mode == "inc_percent")
        self.spn_va_delta.setVisible(mode == "inc_percent")
        self.lbl_va_raw.setVisible(mode == "set_raw")
        self.spn_va_raw.setVisible(mode == "set_raw")

        # pero si param, deshabilitar
        if mode == "set_percent":
            self.spn_va_percent.setEnabled(not using_param)
        if mode == "inc_percent":
            self.spn_va_delta.setEnabled(not using_param)
        if mode == "set_raw":
            # por ahora no mezclamos set_raw con {x}
            if using_param:
                self.chk_va_param_x.setChecked(False)
                using_param = False
            self.spn_va_raw.setEnabled(True)

    def _update_preview(self) -> None:
        action = self._build_action()
        self.lbl_preview.setText(f"Binding: {action_to_preview(action)}")

    # ---- validation ----
    def _validate(self) -> Optional[str]:
        if not self.txt_id.text().strip():
            return "El ID no puede estar vacío."
        if self.list_phrases.count() == 0:
            return "Añade al menos una frase."

        t = self.cmb_type.currentText()

        if t == "hotkey":
            if self.chk_lalt.isChecked() and self.chk_ralt.isChecked():
                return "No marques Left Alt y Right Alt a la vez."
            if self.chk_lctrl.isChecked() and self.chk_rctrl.isChecked():
                return "No marques Left Ctrl y Right Ctrl a la vez."
            if self.chk_lshift.isChecked() and self.chk_rshift.isChecked():
                return "No marques Left Shift y Right Shift a la vez."

        if t == "vjoy_button":
            b = int(self.spn_vjoy_btn.value())
            if b < 1 or b > 64:
                return "El botón vJoy debe estar entre 1 y 64."

        if t == "vjoy_axis":
            ax = self.cmb_vjoy_axis.currentText().strip().lower()
            if ax not in VJOY_AXES:
                return "Axis vJoy inválido."

            mode = self.cmb_vjoy_axis_mode.currentText()
            using_param = self.chk_va_param_x.isChecked()

            if mode == "set_raw" and using_param:
                return "Para set_raw no se soporta {x} (por ahora)."

            # Además: si usas {x}, te recomiendo que en frases pongas {x}
            if using_param:
                has_template = any("{x}" in self.list_phrases.item(i).text() for i in range(self.list_phrases.count()))
                if not has_template:
                    return "Has marcado {x} pero ninguna frase contiene '{x}'. Ej: 'velocidad {x}'."

        return None

    def accept(self) -> None:
        err = self._validate()
        if err:
            QMessageBox.warning(self, "Validación", err)
            return
        super().accept()

    # ---- output ----
    def get_command(self) -> Dict[str, Any]:
        return {
            "id": self.txt_id.text().strip(),
            "phrases": [self.list_phrases.item(i).text().strip() for i in range(self.list_phrases.count())],
            "action": self._build_action()
        }

    def _build_action(self) -> Dict[str, Any]:
        t = self.cmb_type.currentText()

        if t == "tap":
            return {"type": "tap", "key": {"key": self.cmb_tap_key.currentText()}}
        if t == "hold":
            return {"type": "hold", "key": {"key": self.cmb_hold_key.currentText()}, "seconds": float(self.spn_hold_sec.value())}
        if t == "double_tap":
            return {"type": "double_tap", "key": {"key": self.cmb_double_key.currentText()}, "interval_ms": int(self.spn_double_ms.value())}
        if t == "hotkey":
            keys: List[Dict[str, Any]] = []
            if self.chk_lctrl.isChecked(): keys.append({"key": "ctrl", "side": "left"})
            if self.chk_rctrl.isChecked(): keys.append({"key": "ctrl", "side": "right"})
            if self.chk_lalt.isChecked():  keys.append({"key": "alt", "side": "left"})
            if self.chk_ralt.isChecked():  keys.append({"key": "alt", "side": "right"})
            if self.chk_lshift.isChecked(): keys.append({"key": "shift", "side": "left"})
            if self.chk_rshift.isChecked(): keys.append({"key": "shift", "side": "right"})
            keys.append({"key": self.cmb_hot_final.currentText()})
            return {"type": "hotkey", "keys": keys}

        if t == "vjoy_button":
            mode = self.cmb_vjoy_btn_mode.currentText()
            out: Dict[str, Any] = {
                "type": "vjoy_button",
                "button": int(self.spn_vjoy_btn.value()),
                "mode": mode
            }
            if mode == "tap":
                out["tap_ms"] = int(self.spn_vb_tap_ms.value())
            elif mode == "double":
                out["tap_ms"] = int(self.spn_vb_tap_ms.value())
                out["gap_ms"] = int(self.spn_vb_gap_ms.value())
            elif mode == "hold":
                out["hold_ms"] = int(self.spn_vb_hold_ms.value())
            return out

        if t == "vjoy_axis":
            mode = self.cmb_vjoy_axis_mode.currentText()
            out2: Dict[str, Any] = {
                "type": "vjoy_axis",
                "axis": self.cmb_vjoy_axis.currentText().strip().lower(),
                "mode": mode
            }

            # NUEVO: param {x}
            if self.chk_va_param_x.isChecked():
                out2["from_param"] = "x"
                out2["range"] = {"min": 0, "max": 100}
                out2["clamp"] = True

                # si por lo que sea alguien pone set_raw, no lo dejamos aquí
                if mode == "set_raw":
                    # fallback seguro
                    out2["mode"] = "set_percent"
                    out2["axis"] = out2["axis"]
                return out2

            # Valor fijo (como antes)
            if mode == "set_percent":
                out2["percent"] = float(self.spn_va_percent.value())
            elif mode == "inc_percent":
                out2["delta_percent"] = float(self.spn_va_delta.value())
            elif mode == "set_raw":
                out2["value"] = int(self.spn_va_raw.value())
            return out2

        return {"type": "tap", "key": {"key": "space"}}
