# src/ui/main_window.py
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QObject, Signal, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QRadioButton,
    QLineEdit, QPushButton, QGroupBox, QTableWidget, QTableWidgetItem,
    QTextEdit, QFileDialog, QMessageBox, QCheckBox, QSpinBox, QComboBox,
    QDialog, QAbstractItemView
)

from src.ui.command_editor import CommandEditor, action_to_preview
from src.engine.config_schema import load_config, save_config
from src.engine.audio_devices import list_input_devices_simple, list_input_devices_advanced

# pygame (opcional)
try:
    import pygame  # type: ignore
    HAS_PYGAME = True
except Exception:
    pygame = None
    HAS_PYGAME = False


class LogBus(QObject):
    log = Signal(str)


class KeyGrabber(QDialog):
    """Captura una tecla simple para PTT (Keyboard)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Capturar tecla PTT (Keyboard)")
        self.setModal(True)
        self.setFixedSize(360, 140)
        self.key_text = None

        lay = QVBoxLayout(self)
        lab = QLabel("Pulsa una tecla para usarla como PTT.\n(ESC cancela)")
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
            self.key_text = None
            self.reject()
            return

        qt = e.key()
        txt = e.text()

        if Qt.Key_F1 <= qt <= Qt.Key_F24:
            self.key_text = f"f{qt - Qt.Key_F1 + 1}"
            self.accept()
            return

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
        }
        if qt in (Qt.Key_Return, Qt.Key_Enter):
            self.key_text = "enter"
            self.accept()
            return
        if qt in mapping:
            self.key_text = mapping[qt]
            self.accept()
            return

        if txt and len(txt) == 1:
            c = txt.lower()
            if c.isalpha() or c.isdigit():
                self.key_text = c
                self.accept()
                return

        QMessageBox.warning(self, "Tecla no soportada", "Esa tecla no está soportada aún. Prueba otra.")


class JoyButtonGrabber(QDialog):
    """
    Captura un botón de un joystick usando pygame.
    Arreglado para NO autocapturar:
    - Snapshot inicial de estados
    - Solo acepta transiciones 0->1 después de empezar
    """
    def __init__(self, parent=None, device_index: int = 0):
        super().__init__(parent)
        self.setWindowTitle("Capturar botón PTT (Joystick/HID)")
        self.setModal(True)
        self.setFixedSize(560, 190)

        self.device_index = device_index
        self.captured_button: Optional[int] = None

        lay = QVBoxLayout(self)
        self.lbl = QLabel("Preparando...\nESC cancela.")
        self.lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.lbl)

        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._poll)

        self.joy = None
        self._baseline: List[int] = []
        self._armed = False
        self._arm_at_ms = 0  # espera corta para evitar rebotes iniciales

    def showEvent(self, event):
        super().showEvent(event)

        if not HAS_PYGAME:
            QMessageBox.critical(self, "pygame", "pygame no está instalado.\nInstala con: python -m pip install pygame")
            self.reject()
            return

        assert pygame is not None
        pygame.init()
        pygame.joystick.init()

        count = pygame.joystick.get_count()
        if count <= 0:
            QMessageBox.warning(self, "Joystick", "No se detecta ningún joystick/periférico.")
            self.reject()
            return

        if self.device_index < 0 or self.device_index >= count:
            QMessageBox.warning(self, "Joystick", f"Dispositivo inválido. Detectados: {count}")
            self.reject()
            return

        self.joy = pygame.joystick.Joystick(self.device_index)
        self.joy.init()

        try:
            name = self.joy.get_name()
            btns = self.joy.get_numbuttons()
        except Exception:
            name = "?"
            btns = 0

        # Snapshot baseline
        pygame.event.pump()
        baseline = []
        for i in range(btns):
            try:
                baseline.append(1 if self.joy.get_button(i) else 0)
            except Exception:
                baseline.append(0)

        self._baseline = baseline

        self.lbl.setText(
            f"Dispositivo: {name}\n"
            f"Botones detectados: {btns}\n\n"
            "Pulsa un botón (debe pasar de 0→1).\n"
            "Si tienes switches/toggles ya activados, NO se capturarán.\n"
            "ESC cancela."
        )

        # pequeña espera para evitar que pygame “lea” basura al inicio
        self._armed = False
        self._arm_at_ms = 150  # 150ms
        QTimer.singleShot(self._arm_at_ms, self._arm)

        self.timer.start()

    def _arm(self):
        self._armed = True

    def closeEvent(self, event):
        try:
            self.timer.stop()
        except Exception:
            pass
        super().closeEvent(event)

    def keyPressEvent(self, e: QKeyEvent):
        if e.key() == Qt.Key_Escape:
            self.reject()

    def _poll(self):
        if not self._armed:
            return
        if self.joy is None:
            return

        assert pygame is not None
        pygame.event.pump()

        try:
            n = self.joy.get_numbuttons()
        except Exception:
            n = 0

        if not self._baseline or len(self._baseline) != n:
            self._baseline = [0] * n

        for i in range(n):
            try:
                cur = 1 if self.joy.get_button(i) else 0
            except Exception:
                continue

            if self._baseline[i] == 0 and cur == 1:
                self.captured_button = int(i)
                self.accept()
                return

        for i in range(n):
            try:
                self._baseline[i] = 1 if self.joy.get_button(i) else 0
            except Exception:
                self._baseline[i] = 0


def list_joysticks() -> List[Dict[str, Any]]:
    if not HAS_PYGAME:
        return []
    assert pygame is not None
    pygame.init()
    pygame.joystick.init()
    out = []
    try:
        count = pygame.joystick.get_count()
    except Exception:
        count = 0

    for i in range(count):
        try:
            joy = pygame.joystick.Joystick(i)
            joy.init()
            name = joy.get_name()
            btns = joy.get_numbuttons()
        except Exception:
            name = f"Joystick {i}"
            btns = 0
        out.append({"index": i, "name": name, "buttons": btns})
    return out


class MainWindow(QMainWindow):
    def __init__(self, cfg: Dict[str, Any], cfg_path: str):
        super().__init__()
        self.setWindowTitle("Voice Control Configurator")
        self.resize(1120, 820)

        self.cfg = cfg
        self.cfg_path = cfg_path
        self.engine = None

        self.logbus = LogBus()
        self.logbus.log.connect(self._append_log)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        # --- Activación ---
        grp_act = QGroupBox("Activación")
        layout.addWidget(grp_act)
        act_lay = QVBoxLayout(grp_act)

        row_mode = QHBoxLayout()
        self.rb_ptt = QRadioButton("PTT")
        self.rb_wake = QRadioButton("Wake Word")
        row_mode.addWidget(self.rb_ptt)
        row_mode.addWidget(self.rb_wake)
        row_mode.addStretch(1)
        act_lay.addLayout(row_mode)

        # PTT source
        row_src = QHBoxLayout()
        row_src.addWidget(QLabel("PTT source:"))
        self.cmb_ptt_source = QComboBox()
        self.cmb_ptt_source.addItem("Keyboard", "keyboard")
        self.cmb_ptt_source.addItem("Joystick / HID", "joystick")
        row_src.addWidget(self.cmb_ptt_source)
        row_src.addStretch(1)
        act_lay.addLayout(row_src)

        # PTT teclado
        self.row_ptt_keyboard = QHBoxLayout()
        self.row_ptt_keyboard.addWidget(QLabel("Tecla PTT:"))
        self.txt_ptt = QLineEdit()
        self.txt_ptt.setPlaceholderText("f9")
        self.row_ptt_keyboard.addWidget(self.txt_ptt)
        self.btn_cap_ptt = QPushButton("Capturar")
        self.row_ptt_keyboard.addWidget(self.btn_cap_ptt)
        self.row_ptt_keyboard.addStretch(1)
        act_lay.addLayout(self.row_ptt_keyboard)

        # PTT joystick
        self.row_ptt_joy = QHBoxLayout()
        self.row_ptt_joy.addWidget(QLabel("Dispositivo:"))
        self.cmb_joy = QComboBox()
        self.row_ptt_joy.addWidget(self.cmb_joy, 1)
        self.btn_refresh_joy = QPushButton("Refrescar")
        self.row_ptt_joy.addWidget(self.btn_refresh_joy)
        self.row_ptt_joy.addWidget(QLabel("Botón:"))
        self.txt_joy_button = QLineEdit()
        self.txt_joy_button.setReadOnly(True)
        self.txt_joy_button.setFixedWidth(70)
        self.row_ptt_joy.addWidget(self.txt_joy_button)
        self.btn_cap_joy = QPushButton("Capturar botón")
        self.row_ptt_joy.addWidget(self.btn_cap_joy)
        self.row_ptt_joy.addStretch(1)
        act_lay.addLayout(self.row_ptt_joy)

        # Wake
        row_wake = QHBoxLayout()
        row_wake.addWidget(QLabel("Wake words (coma):"))
        self.txt_wake = QLineEdit()
        row_wake.addWidget(self.txt_wake)
        act_lay.addLayout(row_wake)

        # --- Sistema ---
        grp_sys = QGroupBox("Sistema")
        layout.addWidget(grp_sys)
        sys_lay = QVBoxLayout(grp_sys)

        row_model = QHBoxLayout()
        row_model.addWidget(QLabel("Modelo Vosk:"))
        self.txt_model = QLineEdit()
        row_model.addWidget(self.txt_model)
        self.btn_browse_model = QPushButton("...")
        row_model.addWidget(self.btn_browse_model)
        sys_lay.addLayout(row_model)

        row_mic = QHBoxLayout()
        row_mic.addWidget(QLabel("Micrófono:"))
        self.cmb_mic = QComboBox()
        row_mic.addWidget(self.cmb_mic, 1)

        self.chk_mic_advanced = QCheckBox("Avanzado")
        self.chk_mic_virtual = QCheckBox("Mostrar virtuales")
        self.chk_mic_virtual.setChecked(True)

        row_mic.addWidget(self.chk_mic_advanced)
        row_mic.addWidget(self.chk_mic_virtual)

        self.btn_refresh_mic = QPushButton("Refrescar")
        row_mic.addWidget(self.btn_refresh_mic)
        sys_lay.addLayout(row_mic)

        row_beep = QHBoxLayout()
        self.chk_beep = QCheckBox("Beep")
        row_beep.addWidget(self.chk_beep)
        row_beep.addWidget(QLabel("Hz:"))
        self.spn_beep_hz = QSpinBox()
        self.spn_beep_hz.setRange(100, 4000)
        row_beep.addWidget(self.spn_beep_hz)
        row_beep.addWidget(QLabel("ms:"))
        self.spn_beep_ms = QSpinBox()
        self.spn_beep_ms.setRange(10, 2000)
        row_beep.addWidget(self.spn_beep_ms)
        self.btn_test_beep = QPushButton("Probar")
        row_beep.addWidget(self.btn_test_beep)
        row_beep.addStretch(1)
        sys_lay.addLayout(row_beep)

        # --- Comandos ---
        grp_cmd = QGroupBox("Comandos")
        layout.addWidget(grp_cmd, 1)
        cmd_lay = QVBoxLayout(grp_cmd)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["ID", "Frases", "Tipo", "Binding"])
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        cmd_lay.addWidget(self.tbl, 1)

        row_cmd_btn = QHBoxLayout()
        self.btn_add = QPushButton("Añadir")
        self.btn_edit = QPushButton("Editar")
        self.btn_del = QPushButton("Eliminar")
        row_cmd_btn.addWidget(self.btn_add)
        row_cmd_btn.addWidget(self.btn_edit)
        row_cmd_btn.addWidget(self.btn_del)
        row_cmd_btn.addStretch(1)
        cmd_lay.addLayout(row_cmd_btn)

        # --- Control ---
        row_ctrl = QHBoxLayout()
        self.btn_load = QPushButton("Cargar config")
        self.btn_save = QPushButton("Guardar config")
        self.btn_apply = QPushButton("Aplicar al motor")
        self.btn_last_error = QPushButton("Ver último error")
        self.btn_start = QPushButton("Iniciar motor")
        self.btn_stop = QPushButton("Parar motor")
        row_ctrl.addWidget(self.btn_load)
        row_ctrl.addWidget(self.btn_save)
        row_ctrl.addWidget(self.btn_apply)
        row_ctrl.addWidget(self.btn_last_error)
        row_ctrl.addStretch(1)
        row_ctrl.addWidget(self.btn_start)
        row_ctrl.addWidget(self.btn_stop)
        layout.addLayout(row_ctrl)

        # --- Logs ---
        grp_log = QGroupBox("Logs")
        layout.addWidget(grp_log)
        log_lay = QVBoxLayout(grp_log)
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        log_lay.addWidget(self.txt_log)

        # wiring
        self.btn_browse_model.clicked.connect(self._browse_model)
        self.btn_refresh_mic.clicked.connect(self._refresh_mics)
        self.chk_mic_advanced.toggled.connect(self._refresh_mics)
        self.chk_mic_virtual.toggled.connect(self._refresh_mics)

        self.btn_test_beep.clicked.connect(self._test_beep)

        self.btn_add.clicked.connect(self._add_cmd)
        self.btn_edit.clicked.connect(self._edit_cmd)
        self.btn_del.clicked.connect(self._del_cmd)

        self.btn_load.clicked.connect(self._load_cfg_dialog)
        self.btn_save.clicked.connect(self._save_cfg)
        self.btn_apply.clicked.connect(self._apply_to_engine)
        self.btn_start.clicked.connect(self._start_engine)
        self.btn_stop.clicked.connect(self._stop_engine)
        self.btn_last_error.clicked.connect(self._show_last_error)

        self.rb_ptt.toggled.connect(self._refresh_activation_visibility)
        self.cmb_ptt_source.currentIndexChanged.connect(self._refresh_activation_visibility)
        self.btn_cap_ptt.clicked.connect(self._capture_ptt_key)

        self.btn_refresh_joy.clicked.connect(self._refresh_joysticks)
        self.btn_cap_joy.clicked.connect(self._capture_joy_button)

        # init
        self._refresh_mics()
        self._refresh_joysticks()
        self._cfg_to_ui()
        self._refresh_table()
        self._refresh_activation_visibility()

    # logs
    def _append_log(self, msg: str) -> None:
        self.txt_log.append(msg)

    def log(self, msg: str) -> None:
        self.logbus.log.emit(msg)

    # last error
    def _show_last_error(self) -> None:
        if not self.engine or not getattr(self.engine, "state", None) or not self.engine.state.last_error:
            QMessageBox.information(self, "Motor", "No hay errores registrados.")
            return
        QMessageBox.critical(self, "Último error del motor", self.engine.state.last_error)

    # refresh
    def _refresh_mics(self) -> None:
        advanced = bool(self.chk_mic_advanced.isChecked())
        show_virtual = bool(self.chk_mic_virtual.isChecked())

        # conservar selección previa (si existía)
        prev = self.cmb_mic.currentData()

        self.cmb_mic.blockSignals(True)
        self.cmb_mic.clear()
        self.cmb_mic.addItem("Por defecto", None)

        if advanced:
            items = list_input_devices_advanced()
            for it in items:
                label = f"[{it['index']}] {it['name']} (ch={it['ch']}, {it['sr']}Hz)"
                self.cmb_mic.addItem(label, it["index"])
        else:
            items = list_input_devices_simple(show_virtual=show_virtual)
            for it in items:
                label = f"{it['name']} (ch={it['ch']}, {it['sr']}Hz)"
                if it.get("is_virtual", False):
                    label += "  [Virtual]"
                self.cmb_mic.addItem(label, it["index"])

        # re-seleccionar lo que estaba, si sigue existiendo
        if prev is None:
            self.cmb_mic.setCurrentIndex(0)
        else:
            found = self.cmb_mic.findData(prev)
            self.cmb_mic.setCurrentIndex(found if found >= 0 else 0)

        self.cmb_mic.blockSignals(False)

    def _refresh_joysticks(self) -> None:
        self.cmb_joy.clear()
        joys = list_joysticks()
        if not joys:
            self.cmb_joy.addItem("(No hay joysticks o falta pygame)", -1)
            return
        for j in joys:
            self.cmb_joy.addItem(f"[{j['index']}] {j['name']}  (btns:{j['buttons']})", j["index"])

    # ui <-> cfg
    def _cfg_to_ui(self) -> None:
        act = self.cfg.get("activation", {})
        mode = act.get("mode", "ptt")
        self.rb_ptt.setChecked(mode == "ptt")
        self.rb_wake.setChecked(mode == "wake")

        ptt_source = act.get("ptt_source", "keyboard")
        idx = self.cmb_ptt_source.findData(ptt_source)
        self.cmb_ptt_source.setCurrentIndex(idx if idx >= 0 else 0)

        self.txt_ptt.setText(str(act.get("ptt_key", "f9")))
        wws = act.get("wake_words", [])
        self.txt_wake.setText(", ".join([str(x) for x in wws]) if isinstance(wws, list) else "")

        audio = self.cfg.get("audio", {})
        self.txt_model.setText(str(audio.get("vosk_model_path", "")))

        wanted = audio.get("input_device", None)
        idxm = self.cmb_mic.findData(wanted)
        self.cmb_mic.setCurrentIndex(idxm if idxm >= 0 else 0)

        pj = act.get("ptt_joystick", {}) or {}
        dev_idx = int(pj.get("device_index", 0))
        btn_idx = int(pj.get("button_index", 0))
        self.txt_joy_button.setText(str(btn_idx))

        idj = self.cmb_joy.findData(dev_idx)
        if idj >= 0:
            self.cmb_joy.setCurrentIndex(idj)

        fb = self.cfg.get("feedback", {})
        self.chk_beep.setChecked(bool(fb.get("beep_enabled", True)))
        self.spn_beep_hz.setValue(int(fb.get("beep_freq_hz", 1200)))
        self.spn_beep_ms.setValue(int(fb.get("beep_duration_ms", 120)))

    def _ui_to_cfg(self) -> Dict[str, Any]:
        cfg = dict(self.cfg)

        cfg["activation"] = cfg.get("activation", {})
        cfg["activation"]["mode"] = "ptt" if self.rb_ptt.isChecked() else "wake"
        cfg["activation"]["ptt_source"] = self.cmb_ptt_source.currentData() or "keyboard"
        cfg["activation"]["ptt_key"] = self.txt_ptt.text().strip() or "f9"

        cfg["activation"]["ptt_joystick"] = cfg["activation"].get("ptt_joystick", {}) or {}
        cfg["activation"]["ptt_joystick"]["device_index"] = int(self.cmb_joy.currentData() or 0)
        try:
            cfg["activation"]["ptt_joystick"]["button_index"] = int(self.txt_joy_button.text().strip() or "0")
        except Exception:
            cfg["activation"]["ptt_joystick"]["button_index"] = 0

        ww = [x.strip() for x in self.txt_wake.text().split(",") if x.strip()]
        cfg["activation"]["wake_words"] = ww

        cfg["audio"] = cfg.get("audio", {})
        cfg["audio"]["vosk_model_path"] = self.txt_model.text().strip()
        cfg["audio"]["input_device"] = self.cmb_mic.currentData()

        cfg["feedback"] = cfg.get("feedback", {})
        cfg["feedback"]["beep_enabled"] = bool(self.chk_beep.isChecked())
        cfg["feedback"]["beep_freq_hz"] = int(self.spn_beep_hz.value())
        cfg["feedback"]["beep_duration_ms"] = int(self.spn_beep_ms.value())

        self.cfg = cfg
        return cfg

    def _refresh_activation_visibility(self) -> None:
        is_ptt = self.rb_ptt.isChecked()
        self.cmb_ptt_source.setEnabled(is_ptt)

        src = self.cmb_ptt_source.currentData() or "keyboard"

        self.txt_ptt.setEnabled(is_ptt and src == "keyboard")
        self.btn_cap_ptt.setEnabled(is_ptt and src == "keyboard")

        enable_joy = is_ptt and src == "joystick"
        self.cmb_joy.setEnabled(enable_joy)
        self.btn_refresh_joy.setEnabled(enable_joy)
        self.btn_cap_joy.setEnabled(enable_joy)
        self.txt_joy_button.setEnabled(enable_joy)

        self.txt_wake.setEnabled((not is_ptt))

    # table
    def _refresh_table(self) -> None:
        cmds = self.cfg.get("commands", [])
        if not isinstance(cmds, list):
            cmds = []

        self.tbl.setRowCount(len(cmds))
        for i, c in enumerate(cmds):
            cid = str(c.get("id", ""))
            phrases = c.get("phrases", [])
            if not isinstance(phrases, list):
                phrases = []
            phrases_txt = ", ".join([str(p) for p in phrases])
            action = c.get("action", {})
            atype = str(action.get("type", ""))
            binding = action_to_preview(action)

            self.tbl.setItem(i, 0, QTableWidgetItem(cid))
            self.tbl.setItem(i, 1, QTableWidgetItem(phrases_txt))
            self.tbl.setItem(i, 2, QTableWidgetItem(atype))
            self.tbl.setItem(i, 3, QTableWidgetItem(binding))

    def _selected_row(self) -> int:
        idxs = self.tbl.selectionModel().selectedRows()
        return idxs[0].row() if idxs else -1

    # actions
    def _browse_model(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Selecciona carpeta del modelo Vosk")
        if path:
            self.txt_model.setText(path)

    def _test_beep(self) -> None:
        if not self.chk_beep.isChecked():
            QMessageBox.information(self, "Beep", "El beep está desactivado. Actívalo para probarlo.")
            return
        freq = int(self.spn_beep_hz.value())
        dur = int(self.spn_beep_ms.value())
        try:
            import winsound
            winsound.Beep(freq, dur)
            self.log(f"[UI] Beep test: {freq}Hz {dur}ms")
        except Exception:
            print("\a", end="", flush=True)
            self.log("[UI] Beep test (fallback)")

    def _capture_ptt_key(self) -> None:
        dlg = KeyGrabber(self)
        if dlg.exec() == QDialog.Accepted and dlg.key_text:
            self.txt_ptt.setText(dlg.key_text)
            self.log(f"[UI] PTT keyboard capturado: {dlg.key_text}")
            if self.engine and getattr(self.engine, "state", None) and self.engine.state.running:
                self._apply_to_engine()

    def _capture_joy_button(self) -> None:
        dev = int(self.cmb_joy.currentData() or 0)
        dlg = JoyButtonGrabber(self, device_index=dev)
        if dlg.exec() == QDialog.Accepted and dlg.captured_button is not None:
            self.txt_joy_button.setText(str(dlg.captured_button))
            self.log(f"[UI] PTT joystick capturado: device={dev} button={dlg.captured_button}")
            if self.engine and getattr(self.engine, "state", None) and self.engine.state.running:
                self._apply_to_engine()

    # -------------------------
    # FIX: Add/Edit auto-apply
    # -------------------------
    def _add_cmd(self) -> None:
        dlg = CommandEditor(self)
        if dlg.exec() == QDialog.Accepted:
            cmd = dlg.get_command()

            cmds = self.cfg.get("commands", [])
            if not isinstance(cmds, list):
                cmds = []

            ids = {c.get("id") for c in cmds if isinstance(c, dict)}
            if cmd.get("id") in ids:
                QMessageBox.warning(self, "ID duplicado", "Ya existe un comando con ese ID.")
                return

            cmds.append(cmd)
            self.cfg["commands"] = cmds
            self._refresh_table()

            self.log(f"[UI] Comando añadido: id='{cmd.get('id')}' frases={cmd.get('phrases')}")

            # auto-apply si motor activo
            if self.engine and getattr(self.engine, "state", None) and self.engine.state.running:
                try:
                    self.engine.set_config(self.cfg)
                    self.log("[UI] Auto-aplicado al motor (motor activo).")
                except Exception as e:
                    self.log(f"[UI] ERROR auto-aplicando al motor: {e}")

    def _edit_cmd(self) -> None:
        row = self._selected_row()
        if row < 0:
            return
        cmds = self.cfg.get("commands", [])
        if not isinstance(cmds, list) or row >= len(cmds):
            return
        old = cmds[row]
        dlg = CommandEditor(self, old)
        if dlg.exec() == QDialog.Accepted:
            cmd = dlg.get_command()

            if cmd.get("id") != old.get("id"):
                ids = {c.get("id") for c in cmds if isinstance(c, dict)}
                if cmd.get("id") in ids:
                    QMessageBox.warning(self, "ID duplicado", "Ya existe un comando con ese ID.")
                    return

            cmds[row] = cmd
            self.cfg["commands"] = cmds
            self._refresh_table()

            self.log(f"[UI] Comando editado: old='{old.get('id')}' new='{cmd.get('id')}' frases={cmd.get('phrases')}")

            # auto-apply si motor activo
            if self.engine and getattr(self.engine, "state", None) and self.engine.state.running:
                try:
                    self.engine.set_config(self.cfg)
                    self.log("[UI] Auto-aplicado al motor (motor activo).")
                except Exception as e:
                    self.log(f"[UI] ERROR auto-aplicando al motor: {e}")

    def _del_cmd(self) -> None:
        row = self._selected_row()
        if row < 0:
            return
        cmds = self.cfg.get("commands", [])
        if not isinstance(cmds, list) or row >= len(cmds):
            return
        del cmds[row]
        self.cfg["commands"] = cmds
        self._refresh_table()

        # auto-apply si motor activo
        if self.engine and getattr(self.engine, "state", None) and self.engine.state.running:
            try:
                self.engine.set_config(self.cfg)
                self.log("[UI] Auto-aplicado al motor (motor activo).")
            except Exception as e:
                self.log(f"[UI] ERROR auto-aplicando al motor: {e}")

    def _load_cfg_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Cargar config", "", "JSON (*.json)")
        if not path:
            return
        try:
            cfg = load_config(path)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo cargar: {e}")
            return
        self.cfg = cfg
        self.cfg_path = path
        self._cfg_to_ui()
        self._refresh_table()
        self._refresh_activation_visibility()
        self.log(f"[UI] Config cargada: {path}")

    def _save_cfg(self) -> None:
        self._ui_to_cfg()
        try:
            save_config(self.cfg_path, self.cfg)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo guardar: {e}")
            return
        self.log(f"[UI] Config guardada: {self.cfg_path}")

    def _apply_to_engine(self) -> None:
        if not self.engine:
            QMessageBox.information(self, "Motor", "El motor no está iniciado.")
            return
        self._ui_to_cfg()
        try:
            self.engine.set_config(self.cfg)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo aplicar: {e}")
            return
        self.log("[UI] Config aplicada al motor.")

    def _start_engine(self) -> None:
        if not self.engine:
            QMessageBox.information(self, "Motor", "El motor no está inyectado por app.py")
            return
        self._ui_to_cfg()
        try:
            self.engine.set_config(self.cfg)
            self.engine.start()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo iniciar: {e}")
            return
        self.log("[UI] Motor iniciado.")

    def _stop_engine(self) -> None:
        if not self.engine:
            return
        try:
            self.engine.stop()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo parar: {e}")
            return
        self.log("[UI] Motor parado.")
