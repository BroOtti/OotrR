# Classic Spoiler page ported 1:1 to native PySide6.
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from oot_rando import native_dialogs
from oot_rando.gui_qt.state import ARCHIVE, QtAppState
from oot_rando.gui_qt.theme_qt import COLORS
from oot_rando.native_dialogs import open_in_file_manager
from oot_rando.paths import seeds_dir
from oot_rando.randomizer import spoiler_report

MINOR_ITEMS = ('Green Rupee', 'Blue Rupee', 'Red Rupee', 'Purple Rupee', 'Gold Rupee', 'Recovery Heart',
                   'Gold Skulltula Token', 'Bombs (', 'Bombchus (', 'Arrows (', 'Deku Nuts', 'Deku Seeds',
                   'Business Scrub Seed', 'Magic Jar')


class SpoilerPageQt(QWidget):
    def __init__(self, state: QtAppState, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.state = state
        self._report: Optional[Dict[str, Any]] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # Header action card
        top_card = QFrame(self)
        top_card.setObjectName("Card")
        t_lay = QHBoxLayout(top_card)
        t_lay.setContentsMargins(24, 18, 24, 18)
        t_lay.setSpacing(10)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        h_lbl = QLabel("Seed spoiler", top_card)
        h_lbl.setObjectName("CardHeading")
        info_col.addWidget(h_lbl)

        self.info_lbl = QLabel("Open a seed to read its spoiler.", top_card)
        self.info_lbl.setObjectName("SmallLabel")
        self.info_lbl.setWordWrap(True)
        info_col.addWidget(self.info_lbl)
        t_lay.addLayout(info_col, 1)

        reveal_btn = QPushButton("Reveal the spoiler", top_card)
        reveal_btn.setObjectName("GoldButton")
        reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reveal_btn.clicked.connect(self.reveal_spoiler)
        t_lay.addWidget(reveal_btn)

        hide_btn = QPushButton("Hide", top_card)
        hide_btn.setObjectName("SecondaryButton")
        hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hide_btn.clicked.connect(self.reset_spoiler)
        t_lay.addWidget(hide_btn)

        exp_btn = QPushButton("Export as text…", top_card)
        exp_btn.setObjectName("LinkButton")
        exp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exp_btn.clicked.connect(self.export_spoiler)
        t_lay.addWidget(exp_btn)

        open_btn = QPushButton("Open spoiler.txt", top_card)
        open_btn.setObjectName("LinkButton")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(self.open_spoiler_text)
        t_lay.addWidget(open_btn)

        lay.addWidget(top_card)

        # Trees card
        body_card = QFrame(self)
        body_card.setObjectName("Card")
        b_lay = QVBoxLayout(body_card)
        b_lay.setContentsMargins(24, 18, 24, 18)
        b_lay.setSpacing(10)

        filters = QHBoxLayout()
        filters.setSpacing(10)
        self.search_edit = QLineEdit(body_card)
        self.search_edit.setPlaceholderText("Search zone, location, or reward…")
        self.search_edit.setMaximumWidth(320)
        self.search_edit.textChanged.connect(self.render_spoiler)
        filters.addWidget(self.search_edit)

        filters.addStretch(1)

        self.minor_cb = QCheckBox("Minor items (rupees, hearts, ammo, tokens)", body_card)
        self.minor_cb.setChecked(True)
        self.minor_cb.toggled.connect(self.render_spoiler)
        filters.addWidget(self.minor_cb)
        b_lay.addLayout(filters)

        self.tabs = QTabWidget(body_card)

        self.zones_tree = QTreeWidget(self.tabs)
        self.zones_tree.setColumnCount(5)
        self.zones_tree.setHeaderLabels(["Zone / location", "Reward", "Originally", "Sphere", "Type"])
        self.zones_tree.setAlternatingRowColors(True)
        self.zones_tree.setRootIsDecorated(True)
        z_hdr = self.zones_tree.header()
        z_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        z_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        z_hdr.resizeSection(2, 160)
        z_hdr.resizeSection(3, 64)
        z_hdr.resizeSection(4, 130)
        self.tabs.addTab(self.zones_tree, "By zone")

        self.play_tree = QTreeWidget(self.tabs)
        self.play_tree.setColumnCount(2)
        self.play_tree.setHeaderLabels(["Sphere / location", "Reward"])
        self.play_tree.setAlternatingRowColors(True)
        p_hdr = self.play_tree.header()
        p_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        p_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabs.addTab(self.play_tree, "Progression playthrough")

        b_lay.addWidget(self.tabs, 1)

        self.summary_lbl = QLabel("", body_card)
        self.summary_lbl.setObjectName("SmallLabel")
        b_lay.addWidget(self.summary_lbl)

        lay.addWidget(body_card, 1)

    @staticmethod
    def _is_minor(label: str) -> bool:
        return label.startswith(MINOR_ITEMS) or label == "Deku Stick"

    def _load_report(self) -> Dict[str, Any]:
        if not self.state.artifact:
            raise ValueError("No seed open. Generate a game or open a seed folder.")
        return spoiler_report.load_report(self.state.artifact, [seeds_dir(), ARCHIVE])

    def reset_spoiler(self) -> None:
        self._report = None
        self.zones_tree.clear()
        self.play_tree.clear()
        self.summary_lbl.setText("")
        if self.state.artifact:
            self.info_lbl.setText("Spoiler hidden. Click Reveal the spoiler to show rewards.")
        else:
            self.info_lbl.setText("Open a seed to read its spoiler.")

    def reveal_spoiler(self) -> None:
        if not self.state.artifact:
            self.info_lbl.setText("First open a seed from Home.")
            return
        reply = QMessageBox.question(
            self,
            "Reveal the spoiler",
            "Show every randomized reward of this seed?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._report = self._load_report()
            seed_txt = str(self._report.get("seed") or "?")
            sid = str(self._report.get("seed_id") or "")[:16]
            rows = self._report.get("rows") or []
            path = str(self._report.get("path") or "")
            self.info_lbl.setText(
                "Seed " + seed_txt + " · identity " + sid + " · " + str(len(rows)) + " shuffled locations · " + path
            )
            self.render_spoiler()
        except Exception as exc:
            QMessageBox.warning(self, "Spoiler", str(exc))

    def render_spoiler(self) -> None:
        self.zones_tree.clear()
        self.play_tree.clear()
        if not self._report:
            self.summary_lbl.setText("")
            return

        query = self.search_edit.text().strip().casefold()
        show_minor = self.minor_cb.isChecked()
        major_brush = QBrush(QColor(COLORS["text"]))
        minor_brush = QBrush(QColor(COLORS["muted"]))

        rows = self._report.get("rows") or []
        counts: Dict[str, int] = {}
        for r in rows:
            reg = str(r.get("region") or "Other")
            counts[reg] = counts.get(reg, 0) + 1

        zone_nodes: Dict[str, QTreeWidgetItem] = {}
        shown = 0
        for r in rows:
            item_lbl = str(r.get("item") or "")
            is_minor = self._is_minor(item_lbl)
            if is_minor and not show_minor:
                continue
            region = str(r.get("region") or "Other")
            loc = str(r.get("location") or "")
            orig = str(r.get("original") or "")
            kind = str(r.get("kind") or "")
            hay = " ".join((region, loc, item_lbl, orig, kind)).casefold()
            if query and query not in hay:
                continue
            if region not in zone_nodes:
                node = QTreeWidgetItem([region + "   (" + str(counts.get(region, 0)) + ")", "", "", "", ""])
                self.zones_tree.addTopLevelItem(node)
                node.setExpanded(bool(query))
                zone_nodes[region] = node
            sphere = "" if r.get("sphere") is None else str(r.get("sphere"))
            child = QTreeWidgetItem([loc, item_lbl, orig, sphere, kind])
            brush = minor_brush if is_minor else major_brush
            for col in range(5):
                child.setForeground(col, brush)
            zone_nodes[region].addChild(child)
            shown += 1

        playthrough = self._report.get("playthrough") or []
        for sphere_entry in playthrough:
            entries = [
                (str(loc), str(it))
                for loc, it in sphere_entry.get("items", [])
                if (show_minor or not self._is_minor(str(it)))
                and (not query or query in (str(loc) + " " + str(it)).casefold())
            ]
            if not entries:
                continue
            s_node = QTreeWidgetItem(["Sphere " + str(sphere_entry.get("sphere")) + "   (" + str(len(entries)) + ")", ""])
            self.play_tree.addTopLevelItem(s_node)
            s_node.setExpanded(True)
            for loc, it in entries:
                c = QTreeWidgetItem([loc, it])
                brush = minor_brush if self._is_minor(it) else major_brush
                c.setForeground(0, brush)
                c.setForeground(1, brush)
                s_node.addChild(c)

        self.summary_lbl.setText(
            str(shown) + " of " + str(len(rows)) + " locations shown · " + str(len(playthrough)) + " progression spheres"
        )

    def export_spoiler(self) -> None:
        try:
            report = self._load_report()
            default_name = "spoiler_" + str(report.get("seed") or str(report.get("seed_id", ""))[:16]) + ".txt"
            chosen = native_dialogs.ask_save_file(
                title="Export Spoiler Log",
                initialfile=default_name,
                defaultextension=".txt",
                filetypes=[("Text", "*.txt")],
                qt_parent=self,
            )
            if chosen:
                spoiler_report.write_text(report, chosen)
                self.state.status_changed.emit("Spoiler exported: " + chosen)
        except Exception as exc:
            QMessageBox.warning(self, "Export spoiler", str(exc))

    def open_spoiler_text(self) -> None:
        try:
            report = self._load_report()
            p = Path(str(report.get("path") or ""))
            if p.is_file():
                open_in_file_manager(p)
            else:
                QMessageBox.information(self, "Spoiler file", "No spoiler.txt file found on disk for this seed.")
        except Exception as exc:
            QMessageBox.warning(self, "Open spoiler.txt", str(exc))
