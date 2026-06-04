import sys
from pathlib import Path

from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from ui.app_window import AppWindow


def _app_icon() -> QIcon:
    if getattr(sys, 'frozen', False):
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).resolve().parent
    ico = base / 'icon.ico'
    return QIcon(str(ico)) if ico.exists() else QIcon()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("小说排版助手")
    app.setWindowIcon(_app_icon())

    font = QFont("Microsoft YaHei UI", 10)
    app.setFont(font)

    window = AppWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
