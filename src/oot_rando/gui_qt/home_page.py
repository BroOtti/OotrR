"""Classic Home dashboard ported 1:1 to native PySide6."""
from pathlib import Path
from typing import Callable, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from oot_rando.gui_qt.state import QtAppState
from oot_rando.gui_qt.theme_qt import COLORS

TRACKER_KINDS = {
    "full_chests": "Chest",
    "full_skulltula": "Gold Skulltula",
    "full_freestanding": "Freestanding item",
    "full_shop": "Shop",
    "full_pots": "Pot",
    "full_crates": "Crate",
    "full_beehives": "Beehive",
    "full_bushes": "Bush",
    "full_rocks": "Rock",
    "full_trees": "Tree",
    "full_npc": "NPC",
    "full_scrub": "Business scrub",
    "kokiri_chests": "Chest",
    "world_chests": "Chest",
    "vanilla_chest": "Chest",
    "vanilla_song": "Song",
    "full_boss": "Dungeon reward",
    "full_bossheart": "Boss heart container",
    "full_fairy": "Great fairy",
    "full_quest": "Quest reward",
    "full_master_sword": "Master Sword",
    "full_gerudo_card": "Gerudo Membership Card",
}


class StatusDot(QWidget):
    def __init__(self, state: str = "off", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._color = QColor(COLORS["faint"])
        self.setFixedSize(10, 10)
        self.set_state(state)

    def set_state(self, state: str) -> None:
        palette = {"ok": COLORS["green"], "warn": COLORS["amber"], "off": COLORS["faint"]}
        self._color = QColor(palette.get(state, COLORS["faint"]))
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(1, 1, 8, 8)


class HomePage(QWidget):
    def __init__(
        self,
        state: QtAppState,
        *,
        on_navigate: Callable[[str], None],
        on_open_seed: Callable[[], None],
        on_open_folder: Callable[[], None],
        on_regenerate: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._on_navigate = on_navigate
        self._on_open_seed = on_open_seed
        self._on_open_folder = on_open_folder
        self._on_regenerate = on_regenerate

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
        lay.setContentsMargins(0, 0, 6, 12)
        lay.setSpacing(12)
        scroll.setWidget(body)

        # Hero Card
        hero = QFrame(body)
        hero.setObjectName("HeroCard")
        h_lay = QVBoxLayout(hero)
        h_lay.setContentsMargins(28, 24, 28, 24)
        h_lay.setSpacing(0)

        lbl_kicker = QLabel("CURRENT ADVENTURE", hero)
        lbl_kicker.setObjectName("HeroField")
        h_lay.addWidget(lbl_kicker)

        self.seed_lbl = QLabel("No adventure yet", hero)
        self.seed_lbl.setObjectName("HeroTitle")
        self.seed_lbl.setWordWrap(True)
        self.seed_lbl.setContentsMargins(0, 4, 0, 14)
        h_lay.addWidget(self.seed_lbl)

        self.progress_bar = QProgressBar(hero)
        self.progress_bar.setObjectName("HeroBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        h_lay.addWidget(self.progress_bar)

        row = QHBoxLayout()
        row.setContentsMargins(0, 14, 0, 0)
        row.setSpacing(10)

        self.progress_lbl = QLabel("Create a seed to start playing.", hero)
        self.progress_lbl.setObjectName("HeroProgress")
        row.addWidget(self.progress_lbl)

        self.available_lbl = QLabel("", hero)
        self.available_lbl.setObjectName("HeroMuted")
        row.addWidget(self.available_lbl)

        row.addStretch(1)

        self.regen_btn = QPushButton("Regenerate", hero)
        self.regen_btn.setObjectName("HeroSecondary")
        self.regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.regen_btn.clicked.connect(self._on_regenerate)
        self.regen_btn.hide()
        row.addWidget(self.regen_btn)

        self.secondary_btn = QPushButton("Open a seed…", hero)
        self.secondary_btn.setObjectName("HeroSecondary")
        self.secondary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.secondary_btn)

        self.primary_btn = QPushButton("Create a seed", hero)
        self.primary_btn.setObjectName("GoldButton")
        self.primary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.primary_btn)

        h_lay.addLayout(row)
        lay.addWidget(hero)

        # Quick links row
        links_row = QHBoxLayout()
        links_row.setContentsMargins(4, 0, 0, 4)
        links_row.setSpacing(18)
        for text, cb in (
            ("Open a seed…", self._on_open_seed),
            ("Open the folder", self._on_open_folder),
            ("Spoiler", lambda: self._on_navigate("spoiler")),
            ("Mod Manager", lambda: self._on_navigate("midnas_devotion")),
        ):
            btn = QPushButton(text, body)
            btn.setObjectName("LinkButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(cb)
            links_row.addWidget(btn)
        links_row.addStretch(1)
        lay.addLayout(links_row)

        # 4 Status Tiles
        tiles_grid = QGridLayout()
        tiles_grid.setContentsMargins(0, 0, 0, 2)
        tiles_grid.setHorizontalSpacing(12)
        self._tiles: Dict[str, Dict[str, QWidget]] = {}
        for col, (key, title) in enumerate((
            ("game", "GAME FILE"),
            ("mods", "MODS FOLDER"),
            ("save", "SAVE"),
            ("live", "LIVE TRACKING"),
        )):
            tiles_grid.setColumnStretch(col, 1)
            box = QFrame(body)
            box.setObjectName("Card")
            b_lay = QVBoxLayout(box)
            b_lay.setContentsMargins(18, 14, 18, 16)
            b_lay.setSpacing(6)

            t_lbl = QLabel(title, box)
            t_lbl.setObjectName("FieldLabel")
            b_lay.addWidget(t_lbl)

            val_row = QHBoxLayout()
            val_row.setContentsMargins(0, 2, 0, 0)
            val_row.setSpacing(7)
            dot = StatusDot("off", box)
            val_lbl = QLabel("—", box)
            val_lbl.setObjectName("ValueLabel")
            val_row.addWidget(dot)
            val_row.addWidget(val_lbl, 1)
            b_lay.addLayout(val_row)

            fix_btn = QPushButton("Fix ›", box)
            fix_btn.setObjectName("LinkButton")
            fix_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            fix_btn.clicked.connect(lambda _=False: self._on_navigate("setup"))
            fix_btn.hide()
            b_lay.addWidget(fix_btn, 0, Qt.AlignmentFlag.AlignLeft)

            tiles_grid.addWidget(box, 0, col)
            self._tiles[key] = {"dot": dot, "value": val_lbl, "fix": fix_btn}
        lay.addLayout(tiles_grid)

        # Available Now Card
        avail_card = QFrame(body)
        avail_card.setObjectName("Card")
        a_lay = QVBoxLayout(avail_card)
        a_lay.setContentsMargins(24, 20, 24, 22)
        a_lay.setSpacing(8)

        a_hdr = QHBoxLayout()
        a_title = QLabel("Available now", avail_card)
        a_title.setObjectName("CardHeading")
        a_hdr.addWidget(a_title)
        a_hdr.addStretch(1)

        self.see_all_btn = QPushButton("Open the tracker ›", avail_card)
        self.see_all_btn.setObjectName("LinkButton")
        self.see_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.see_all_btn.clicked.connect(lambda: self._on_navigate("tracker"))
        a_hdr.addWidget(self.see_all_btn)
        a_lay.addLayout(a_hdr)

        self._avail_list_host = QWidget(avail_card)
        self._avail_list_lay = QVBoxLayout(self._avail_list_host)
        self._avail_list_lay.setContentsMargins(0, 0, 0, 0)
        self._avail_list_lay.setSpacing(0)
        a_lay.addWidget(self._avail_list_host)

        lay.addWidget(avail_card)
        lay.addStretch(1)

        self.state.state_changed.connect(self.refresh)
        self.refresh()

    def _set_tile(self, key: str, status: str, text: str, show_fix: bool = False) -> None:
        tile = self._tiles[key]
        tile["dot"].set_state(status)
        tile["value"].setText(text)
        tile["fix"].setVisible(show_fix)

    def _reconnect_btn(self, btn: QPushButton, callback: Callable[[], None]) -> None:
        prev = getattr(btn, "_bound_cb", None)
        if prev is not None:
            try:
                btn.clicked.disconnect(prev)
            except Exception:
                pass
        btn._bound_cb = callback
        btn.clicked.connect(callback)

    def refresh(self) -> None:
        st = self.state
        counts = st.tracker_counts if st.tracker else None
        title = st.party_context["name"] if st.party_context else (st.seed_name or "No adventure yet")
        self.seed_lbl.setText(title)

        if counts:
            self.progress_bar.setRange(0, max(counts.get("total", 1), 1))
            self.progress_bar.setValue(counts.get("done", 0))
            self.progress_lbl.setText(str(counts.get("done", 0)) + " / " + str(counts.get("total", 0)) + " found")
            self.available_lbl.setText("·  " + str(counts.get("available", 0)) + " available now")
        else:
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)
            self.progress_lbl.setText("Seed installed" if st.artifact else "Create a seed to start playing.")
            self.available_lbl.setText("")

        if st.artifact:
            self.primary_btn.setText("Continue")
            self._reconnect_btn(self.primary_btn, lambda: self._on_navigate("tracker"))
            self.secondary_btn.setText("New seed")
            self._reconnect_btn(self.secondary_btn, lambda: self._on_navigate("newseed"))
        else:
            self.primary_btn.setText("Create a seed")
            self._reconnect_btn(self.primary_btn, lambda: self._on_navigate("newseed"))
            self.secondary_btn.setText("Open a seed…")
            self._reconnect_btn(self.secondary_btn, self._on_open_seed)

        self.regen_btn.setVisible(st.regen_settings is not None)

        if st.nup and Path(st.nup).is_file():
            self._set_tile("game", "ok", "Found", False)
        else:
            self._set_tile("game", "warn", "Missing", True)

        if st.mods and Path(st.mods).is_dir():
            self._set_tile("mods", "ok", "PC port" if st.hookshot_root() else "Emulator", False)
        else:
            self._set_tile("mods", "warn", "Missing", True)

        linked = bool(st.save_path) and Path(st.save_path).is_file()
        if linked:
            self._set_tile("save", "ok", "Linked", False)
        else:
            self._set_tile("save", "warn", "Not linked", True)

        if st.tracker and getattr(st.tracker, "live", False) and not getattr(st.tracker, "live_status", ""):
            self._set_tile("live", "ok", "On", False)
        else:
            self._set_tile("live", "off", "Game not running" if st.tracker else "Waiting for a seed", False)

        self._render_available_list()

    def _render_available_list(self) -> None:
        while self._avail_list_lay.count():
            item = self._avail_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        states = self.state.check_states
        reachable = [
            chk for chk in self.state.current_checks
            if not states.get(chk["id"], {}).get("completed")
            and states.get(chk["id"], {}).get("access") == "available"
        ]
        self.see_all_btn.setText(f"See all {len(reachable)} ›" if reachable else "Open the tracker ›")
        if not reachable:
            msg = "Nothing new in reach right now." if self.state.tracker else "Open or create a seed to see what you can reach."
            lbl = QLabel(msg, self._avail_list_host)
            lbl.setObjectName("MutedLabel")
            lbl.setContentsMargins(0, 6, 0, 0)
            self._avail_list_lay.addWidget(lbl)
            return

        for idx, chk in enumerate(reachable[:5]):
            if idx:
                line = QFrame(self._avail_list_host)
                line.setObjectName("RuleLine")
                self._avail_list_lay.addWidget(line)
            row_w = QWidget(self._avail_list_host)
            r_lay = QHBoxLayout(row_w)
            r_lay.setContentsMargins(0, 8, 0, 8)
            r_lay.setSpacing(10)
            r_lay.addWidget(StatusDot("ok", row_w))
            name = chk["name"] if chk.get("category") != "world_chests" else "Chest"
            r_lay.addWidget(QLabel(str(chk.get("region") or "Other") + " — " + str(name), row_w), 1)
            kind = QLabel(TRACKER_KINDS.get(chk.get("category", ""), ""), row_w)
            kind.setObjectName("SmallLabel")
            r_lay.addWidget(kind)
            self._avail_list_lay.addWidget(row_w)
