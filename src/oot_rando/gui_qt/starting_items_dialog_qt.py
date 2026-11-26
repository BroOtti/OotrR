# Categorized Starting Items pop-out dialog for start_inventory_from_pool.
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from oot_rando.gui_qt.theme_qt import COLORS, FontsQt, build_shell_stylesheet
from oot_rando.logic import rando_options

ITEM_CATEGORIES: List[Tuple[str, List[Tuple[str, int]]]] = [
    ("Weapons & Gear", [
        ("Kokiri Sword", 1),
        ("Biggoron Sword", 1),
        ("Deku Shield", 1),
        ("Hylian Shield", 1),
        ("Mirror Shield", 1),
        ("Iron Boots", 1),
        ("Hover Boots", 1),
        ("Double Defense", 1),
        ("Stone of Agony", 1),
        ("Zeldas Letter", 1),
    ]),
    ("Items & Magic", [
        ("Slingshot", 3),
        ("Bow", 3),
        ("Boomerang", 1),
        ("Progressive Hookshot", 2),
        ("Megaton Hammer", 1),
        ("Lens of Truth", 1),
        ("Bomb Bag", 3),
        ("Bombchus (10)", 5),
        ("Ocarina", 2),
        ("Magic Meter", 2),
        ("Fire Arrows", 1),
        ("Ice Arrows", 1),
        ("Light Arrows", 1),
        ("Dins Fire", 1),
        ("Farores Wind", 1),
        ("Nayrus Love", 1),
    ]),
    ("Upgrades & Bottles", [
        ("Progressive Strength Upgrade", 3),
        ("Progressive Scale", 2),
        ("Progressive Wallet", 3),
        ("Deku Nut Capacity", 2),
        ("Deku Stick Capacity", 2),
        ("Bottle", 4),
        ("Bottle with Milk", 4),
        ("Heart Container", 17),
        ("Piece of Heart", 36),
        ("Gold Skulltula Token", 100),
    ]),
    ("Stones & Medallions", [
        ("__HEADER__", "Spiritual Stones"),
        ("Kokiri Emerald", 1),
        ("Goron Ruby", 1),
        ("Zora Sapphire", 1),
        ("__HEADER__", "Medallions"),
        ("Light Medallion", 1),
        ("Forest Medallion", 1),
        ("Fire Medallion", 1),
        ("Water Medallion", 1),
        ("Spirit Medallion", 1),
        ("Shadow Medallion", 1),
    ]),
    ("Songs", [
        ("Zeldas Lullaby", 1),
        ("Eponas Song", 1),
        ("Sarias Song", 1),
        ("Suns Song", 1),
        ("Song of Time", 1),
        ("Song of Storms", 1),
        ("Minuet of Forest", 1),
        ("Bolero of Fire", 1),
        ("Serenade of Water", 1),
        ("Requiem of Spirit", 1),
        ("Nocturne of Shadow", 1),
        ("Prelude of Light", 1),
    ]),
]


class StartingItemsDialog(QDialog):
    def __init__(self, initial: Optional[Dict[str, int]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Starting Inventory")
        self.resize(740, 560)
        self.setMinimumSize(620, 460)
        self.setObjectName("ShellContent")

        fonts = FontsQt()
        extra_qss = (
            "QTabWidget::pane { border: 1px solid " + COLORS["line"] + "; background: " + COLORS["surface"] + "; border-radius: 8px; }"
            "QTabBar::tab { background: " + COLORS["field"] + "; color: " + COLORS["muted"] + "; border: 1px solid " + COLORS["line"] + "; "
            "border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; padding: 7px 14px; margin-right: 3px; }"
            "QTabBar::tab:selected { background: " + COLORS["surface"] + "; color: " + COLORS["text"] + "; font-weight: 600; }"
        )
        self.setStyleSheet(build_shell_stylesheet(fonts) + chr(10) + extra_qss)

        self._initial: Dict[str, int] = dict(initial or {})
        self._controls: Dict[str, Tuple[str, QWidget, QWidget]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        hdr = QLabel("Choose starting items", self)
        hdr.setObjectName("CardHeading")
        root.addWidget(hdr)

        sub = QLabel(
            "Selected items are held from the start and removed from the item pool. "
            "Progressive and stackable items use a count stepper.",
            self,
        )
        sub.setObjectName("MutedLabel")
        sub.setWordWrap(True)
        root.addWidget(sub)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Filter items by name…")
        self.search_edit.textChanged.connect(self._apply_filter)
        search_row.addWidget(self.search_edit, 1)

        clear_btn = QPushButton("Clear all", self)
        clear_btn.setObjectName("SecondaryButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_all)
        search_row.addWidget(clear_btn)
        root.addLayout(search_row)

        self.tabs = QTabWidget(self)
        root.addWidget(self.tabs, 1)

        allowed = set(rando_options.STARTABLE_ITEMS)
        for cat_name, entries in ITEM_CATEGORIES:
            scroll = QScrollArea(self.tabs)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            page = QWidget(scroll)
            page.setStyleSheet("background: " + COLORS["surface"] + ";")
            grid = QGridLayout(page)
            grid.setContentsMargins(16, 14, 16, 14)
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(8)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)

            row_i = 0
            col_i = 0
            for item_name, max_cnt in entries:
                if item_name not in allowed:
                    continue
                val = int(self._initial.get(item_name, 0))
                cell = QWidget(page)
                c_lay = QHBoxLayout(cell)
                c_lay.setContentsMargins(4, 2, 4, 2)
                c_lay.setSpacing(8)
                if max_cnt <= 1:
                    cb = QCheckBox(item_name, cell)
                    cb.setChecked(val > 0)
                    cb.toggled.connect(self._update_summary)
                    c_lay.addWidget(cb, 1)
                    self._controls[item_name] = ("bool", cb, cell)
                else:
                    lbl = QLabel(item_name, cell)
                    spin = QSpinBox(cell)
                    spin.setRange(0, min(max_cnt, rando_options.MAX_START_COUNT))
                    spin.setValue(max(0, min(val, max_cnt)))
                    spin.setFixedWidth(68)
                    spin.valueChanged.connect(self._update_summary)
                    c_lay.addWidget(lbl, 1)
                    c_lay.addWidget(spin)
                    self._controls[item_name] = ("int", spin, cell)

                grid.addWidget(cell, row_i, col_i)
                col_i += 1
                if col_i >= 2:
                    col_i = 0
                    row_i += 1

            grid.setRowStretch(row_i + 1, 1)
            scroll.setWidget(page)
            self.tabs.addTab(scroll, cat_name.replace('&', '&&'))

        self.summary_lbl = QLabel("", self)
        self.summary_lbl.setObjectName("SmallLabel")
        self.summary_lbl.setWordWrap(True)
        root.addWidget(self.summary_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)

        ok_btn = QPushButton("Apply starting items", self)
        ok_btn.setObjectName("GoldButton")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(self.accept)
        btns.addWidget(ok_btn)
        root.addLayout(btns)

        self._update_summary()

    def _apply_filter(self, text: str) -> None:
        q = text.strip().casefold()
        for item_name, (_kind, _ctrl, cell) in self._controls.items():
            cell.setVisible(not q or q in item_name.casefold())

    def _clear_all(self) -> None:
        for _item_name, (kind, ctrl, _cell) in self._controls.items():
            if kind == "bool":
                ctrl.setChecked(False)
            else:
                ctrl.setValue(0)
        self._update_summary()

    def selected_items(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for item_name, (kind, ctrl, _cell) in self._controls.items():
            if kind == "bool":
                if ctrl.isChecked():
                    out[item_name] = 1
            else:
                v = int(ctrl.value())
                if v > 0:
                    out[item_name] = v
        return dict(sorted(out.items()))

    def _update_summary(self) -> None:
        items = self.selected_items()
        if not items:
            self.summary_lbl.setText("Selected: None")
        else:
            self.summary_lbl.setText("Selected (" + str(len(items)) + "): " + rando_options.format_items(items))
