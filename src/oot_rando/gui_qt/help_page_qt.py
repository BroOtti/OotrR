# Classic Help page ported 1:1 to native PySide6.
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from oot_rando import __version__, updater
from oot_rando.gui_qt.state import QtAppState
from oot_rando.randomizer.randomizer_core import GENERATOR_VERSION

HELP_SECTIONS = [
    (
        "Prepare a game",
        "In Setup, choose your .nup file and the mods folder. In New seed, pick an adventure, then click "
        "Generate and install: the seed is written straight into the mods folder. Close the game during installation.",
    ),
    (
        "Play on a PC port (Hookshot, Longshot...)",
        "Choose the mods folder next to the game exe (hookshot.exe, longshot.exe...). Each seed is installed "
        "in its own sub-folder. Only one seed of this application stays active at a time; the previous one is archived.",
    ),
    (
        "Track the exploration",
        "The tracker follows the most recent save by itself. Locations are updated after the game saves. "
        "Rewards of completed checks appear next to their name.",
    ),
    (
        "Understand the states",
        "Available: the logic estimates you can get the reward with your inventory. Blocked: a known condition "
        "is missing. Unknown: the data does not allow a conclusion. These locations stay visible by default.",
    ),
    (
        "Keep the right save",
        "Generate a new seed, start a new game, then save after the intro. The tracker picks the newest save; "
        "choose another in Setup. An old save cannot be linked automatically. The tracker never changes its files.",
    ),
    (
        "Repeatable sources",
        "In a new seed, the shuffled reward can only be picked up once. Then pots, bushes, crates, beehives, "
        "rocks and trees go back to their vanilla loot. Old seeds keep their rules.",
    ),
    (
        "Compatibility",
        "The glitchless logic is built in (remake world, derived from the Archipelago OoT rules). Some remake "
        "matches are approximate. Small keys stay in place. Only settings supported by the generator are offered.",
    ),
]


class _UpdateCheckThread(QThread):
    finished_ok = Signal(object)
    finished_err = Signal(str)

    def __init__(self, experimental: bool, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._experimental = bool(experimental)

    def run(self) -> None:
        try:
            rel = updater.latest_release(experimental=self._experimental)
            self.finished_ok.emit(rel)
        except Exception as exc:
            self.finished_err.emit(str(exc))


class HelpPageQt(QWidget):
    def __init__(
        self,
        state: QtAppState,
        *,
        on_check_updates: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._on_check_updates = on_check_updates
        self._update_worker: Optional[_UpdateCheckThread] = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget(scroll)
        body.setObjectName("PageScrollBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 6, 16)
        lay.setSpacing(14)
        scroll.setWidget(body)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        for idx, (heading, text) in enumerate(HELP_SECTIONS):
            card = QFrame(body)
            card.setObjectName("Card")
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(24, 20, 24, 22)
            c_lay.setSpacing(4)

            num_lbl = QLabel(f"{idx + 1:02d}", card)
            num_lbl.setObjectName("FieldLabel")
            c_lay.addWidget(num_lbl)

            h_lbl = QLabel(heading, card)
            h_lbl.setObjectName("CardHeading")
            c_lay.addWidget(h_lbl)

            t_lbl = QLabel(text, card)
            t_lbl.setObjectName("MutedLabel")
            t_lbl.setWordWrap(True)
            t_lbl.setContentsMargins(0, 4, 0, 0)
            c_lay.addWidget(t_lbl)
            c_lay.addStretch(1)

            grid.addWidget(card, idx // 2, idx % 2)

        lay.addLayout(grid)

        ver_lbl = QLabel(
            "Application version: " + __version__ + " (generator " + str(GENERATOR_VERSION) + ")",
            body,
        )
        lay.addWidget(ver_lbl)

        upd_row = QHBoxLayout()
        upd_row.setSpacing(12)
        self.chk_btn = QPushButton("Check for updates", body)
        self.chk_btn.setObjectName("SecondaryButton")
        self.chk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_btn.clicked.connect(self._handle_check_updates)
        upd_row.addWidget(self.chk_btn)

        self.startup_cb = QCheckBox("Check at start-up", body)
        self.startup_cb.setChecked(self.state.check_updates)
        self.startup_cb.toggled.connect(self._toggle_startup_check)
        upd_row.addWidget(self.startup_cb)
        upd_row.addStretch(1)
        lay.addLayout(upd_row)
        lay.addStretch(1)

    def _toggle_startup_check(self, checked: bool) -> None:
        self.state.check_updates = bool(checked)
        self.state.write_app_state(check_updates=bool(checked))

    def _handle_check_updates(self) -> None:
        if self._on_check_updates is not None:
            self._on_check_updates()
            return
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        self.chk_btn.setEnabled(False)
        self.state.status_changed.emit("Checking for updates…")
        self._update_worker = _UpdateCheckThread(self.state.experimental_updates, self)
        self._update_worker.finished_ok.connect(self._on_update_ok)
        self._update_worker.finished_err.connect(self._on_update_err)
        self._update_worker.start()

    def _on_update_ok(self, release) -> None:
        self.chk_btn.setEnabled(True)
        if release is None:
            self.state.status_changed.emit("Up to date (" + __version__ + ").")
            QMessageBox.information(self, "Up to date", "You are running the latest version (" + __version__ + ").")
            return
        ver = str(getattr(release, "version", release))
        self.state.status_changed.emit("Update available: " + ver)
        QMessageBox.information(self, "Update available", "A newer version is available: " + ver)

    def _on_update_err(self, message: str) -> None:
        self.chk_btn.setEnabled(True)
        self.state.status_changed.emit("Update check failed.")
        QMessageBox.information(self, "Update check", message)
