import sys
from PySide6.QtWidgets import QApplication
from oot_rando.gui_qt import main_window as mw

if hasattr(mw, "main"):
    raise SystemExit(mw.main())
mw.configure_qt_highdpi_before_app()
app = QApplication(sys.argv)
mw.apply_qt_app_branding(app)
win = mw.RandomizerWindow()
win.show()
raise SystemExit(app.exec())
