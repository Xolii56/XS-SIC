# app.py
import sys
from PySide6.QtWidgets import QApplication

from src.engine.config_schema import load_config
from src.engine.voice_engine import VoiceEngine
from src.ui.main_window import MainWindow

CONFIG_PATH = "config.json"


def main():
    cfg = load_config(CONFIG_PATH)

    app = QApplication(sys.argv)

    win = MainWindow(cfg, CONFIG_PATH)

    # Motor con callback hacia UI (thread-safe mediante signal)
    engine = VoiceEngine(cfg, on_log=win.log)
    win.engine = engine

    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
