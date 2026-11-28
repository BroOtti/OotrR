# Spoiler page ported 1:1 to v0.8.5 (masked table, in-page confirmation, Segmented views, 1040px columns).
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from oot_rando import native_dialogs
from oot_rando.gui_qt.state import ARCHIVE, QtAppState
from oot_rando.gui_qt.theme_qt import COLORS, Segmented
from oot_rando.native_dialogs import open_in_file_manager
from oot_rando.paths import seeds_dir
from oot_rando.randomizer import spoiler_report

MINOR_ITEMS = (
    "Green Rupee", "Blue Rupee", "Red Rupee", "Purple Rupee", "Gold Rupee", "Recovery Heart",
    "Gold Skulltula Token", "Bombs (", "Bombchus (", "Arrows (", "Deku Nuts", "Deku Seeds",
    "Business Scrub Seed", "Magic Jar",
)


class _SpoilerCover(QWidget):
    """Draws blurred placeholder table rows behind a centered reveal/confirm card."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAutoFillBackground(False)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)

        self.card = QFrame(self)
        self.card.setObjectName("Card")
        self.card.setFixedWidth(420)
        c_lay = QVBoxLayout(self.card)
        c_lay.setContentsMargins(24, 20, 24, 22)
        c_lay.setSpacing(6)

        self.title_lbl = QLabel("No seed open", self.card)
        self.title_lbl.setObjectName("CardHeading")
        c_lay.addWidget(self.title_lbl)

        self.text_lbl = QLabel("", self.card)
        self.text_lbl.setObjectName("MutedLabel")
        self.text_lbl.setWordWrap(True)
        c_lay.addWidget(self.text_lbl)

        self.btn_row = QHBoxLayout()
        self.btn_row.setContentsMargins(0, 8, 0, 0)
        self.btn_row.setSpacing(8)
        c_lay.addLayout(self.btn_row)

        row.addWidget(self.card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(2)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(COLORS["surface"]))
        w, h = self.width(), self.height()
        widths = (0.46, 0.31, 0.38, 0.27, 0.42, 0.35, 0.29, 0.44, 0.33, 0.40)
        c_line = QColor(COLORS["line"])
        c_alt = QColor(COLORS["field_hover"])
        painter.setPen(Qt.PenStyle.NoPen)
        for idx, y in enumerate(range(14, h, 30)):
            frac = widths[idx % len(widths)]
            painter.setBrush(c_line if idx % 4 else c_alt)
            for x0, part in ((16, frac * 0.55), (w * 0.48, frac * 0.60), (w * 0.82, 0.10)):
                painter.drawRoundedRect(int(x0), y, max(12, int(w * part)), 9, 4, 4)

    def set_buttons(self, buttons) -> None:
        while self.btn_row.count():
            item = self.btn_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for label, obj_name, cb in buttons:
            btn = QPushButton(label, self.card)
            btn.setObjectName(obj_name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(cb)
            self.btn_row.addWidget(btn)
        self.btn_row.addStretch(1)


class SpoilerPageQt(QWidget):
    def __init__(self, state: QtAppState, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.state = state
        self._report: Optional[Dict[str, Any]] = None
        self._cover_state: Optional[str] = "none"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # Header action card
        top_card = QFrame(self)
        top_card.setObjectName("Card")
        t_lay = QHBoxLayout(top_card)
        t_lay.setContentsMargins(24, 16, 24, 16)
        t_lay.setSpacing(10)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        h_lbl = QLabel("Seed spoiler", top_card)
        h_lbl.setObjectName("CardHeading")
        info_col.addWidget(h_lbl)

        self.info_lbl = QLabel("Open a seed to read its spoiler.", top_card)
        self.info_lbl.setObjectName("SmallLabel")
        self.info_lbl.setWordWrap(True)
        info_col.addWidget(self.info_lbl)
        t_lay.addLayout(info_col, 1)

        self.hide_btn = QPushButton("Hide again", top_card)
        self.hide_btn.setObjectName("LinkButton")
        self.hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide_btn.clicked.connect(self.reset_spoiler)
        self.hide_btn.hide()
        t_lay.addWidget(self.hide_btn)

        open_btn = QPushButton("Open spoiler.txt", top_card)
        open_btn.setObjectName("SecondaryButton")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(self.open_spoiler_text)
        t_lay.addWidget(open_btn)

        exp_btn = QPushButton("Export…", top_card)
        exp_btn.setObjectName("SecondaryButton")
        exp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exp_btn.clicked.connect(self.export_spoiler)
        t_lay.addWidget(exp_btn)

        lay.addWidget(top_card)

        # Main card
        body_card = QFrame(self)
        body_card.setObjectName("Card")
        b_lay = QVBoxLayout(body_card)
        b_lay.setContentsMargins(24, 18, 24, 18)
        b_lay.setSpacing(10)

        filters = QHBoxLayout()
        filters.setSpacing(10)

        self.view_switch = Segmented(
            [("zones", "By zone"), ("playthrough", "Progression playthrough")],
            self.set_spoiler_view,
            value="zones",
            parent=body_card,
        )
        filters.addWidget(self.view_switch)

        self.search_edit = QLineEdit(body_card)
        self.search_edit.setPlaceholderText("Search a location, a reward…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(280)
        self.search_edit.textChanged.connect(self.render_spoiler)
        filters.addWidget(self.search_edit)

        filters.addStretch(1)

        self.minor_cb = QCheckBox("Minor items", body_card)
        self.minor_cb.setToolTip("Show rupees, hearts, ammo, and skulltula tokens.")
        self.minor_cb.setChecked(True)
        self.minor_cb.toggled.connect(self.render_spoiler)
        filters.addWidget(self.minor_cb)
        b_lay.addLayout(filters)

        # Stacked content: page 0 = masked cover, page 1 = revealed views
        self._mask_stack = QStackedWidget(body_card)
        self._cover = _SpoilerCover(self._mask_stack)
        self._mask_stack.addWidget(self._cover)

        self._views_stack = QStackedWidget(self._mask_stack)

        self.zones_tree = QTreeWidget(self._views_stack)
        self.zones_tree.setColumnCount(5)
        self.zones_tree.setHeaderLabels(["Zone / location", "Reward", "Originally", "Sphere", "Type"])
        self.zones_tree.setAlternatingRowColors(True)
        self.zones_tree.setRootIsDecorated(True)
        self.zones_tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        z_hdr = self.zones_tree.header()
        z_hdr.setStretchLastSection(False)
        z_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        z_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        z_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        z_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        z_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        z_hdr.resizeSection(2, 130)
        z_hdr.resizeSection(3, 66)
        z_hdr.resizeSection(4, 100)
        self._views_stack.addWidget(self.zones_tree)

        self.play_tree = QTreeWidget(self._views_stack)
        self.play_tree.setColumnCount(2)
        self.play_tree.setHeaderLabels(["Sphere / location", "Reward"])
        self.play_tree.setAlternatingRowColors(True)
        self.play_tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        p_hdr = self.play_tree.header()
        p_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        p_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._views_stack.addWidget(self.play_tree)

        self._mask_stack.addWidget(self._views_stack)
        b_lay.addWidget(self._mask_stack, 1)

        self.summary_lbl = QLabel("", body_card)
        self.summary_lbl.setObjectName("SmallLabel")
        b_lay.addWidget(self.summary_lbl)

        lay.addWidget(body_card, 1)
        self._set_cover("none")

    def set_spoiler_view(self, key: str) -> None:
        self.view_switch.set_value(key)
        self._views_stack.setCurrentWidget(self.play_tree if key == "playthrough" else self.zones_tree)

    def _set_cover(self, state: Optional[str]) -> None:
        self._cover_state = state
        if state is None:
            self._mask_stack.setCurrentWidget(self._views_stack)
            self.hide_btn.show()
            return
        self.hide_btn.hide()
        self._mask_stack.setCurrentWidget(self._cover)
        if state == "none":
            self._cover.title_lbl.setText("No seed open")
            self._cover.text_lbl.setText(
                "Open or create a seed: its spoiler lists every reward and where it is."
            )
            self._cover.set_buttons([])
        elif state == "hidden":
            self._cover.title_lbl.setText("The spoiler is hidden")
            self._cover.text_lbl.setText(
                "It shows every reward of this seed and where it is. Reveal it only if you want to know."
            )
            self._cover.set_buttons([("Reveal the spoiler…", "GoldButton", self.reveal_spoiler)])
        else:
            manifest = self.state.artifact_manifest or {}
            seed = str(manifest.get("settings", {}).get("seed") or self.state.seed_name or "this seed")
            self._cover.title_lbl.setText("Show every reward?")
            self._cover.text_lbl.setText(
                f"Every randomized reward of seed {seed} will be listed. You can hide it again, but not forget it."
            )
            self._cover.set_buttons([
                ("Yes, reveal", "GoldButton", self.confirm_spoiler),
                ("Cancel", "SecondaryButton", lambda: self._set_cover("hidden")),
            ])

    @staticmethod
    def _is_minor(label: str) -> bool:
        return label.startswith(MINOR_ITEMS) or label == "Deku Stick"

    def _load_report(self) -> Dict[str, Any]:
        if not self.state.artifact:
            raise ValueError("No seed open. Generate a game or open a seed folder.")
        return spoiler_report.load_report(self.state.artifact, [seeds_dir(), ARCHIVE])

    def _notify_err(self, title: str, msg: str) -> None:
        win = self.window()
        if hasattr(win, "show_notice"):
            win.show_notice("error", title, msg)
        else:
            QMessageBox.warning(self, title, msg)

    def reset_spoiler(self) -> None:
        self._report = None
        self.zones_tree.clear()
        self.play_tree.clear()
        self.summary_lbl.setText("")
        if self.state.artifact:
            self.info_lbl.setText("Hidden until you reveal it.")
            self._set_cover("hidden")
        else:
            self.info_lbl.setText("Open a seed to read its spoiler.")
            self._set_cover("none")

    def reveal_spoiler(self) -> None:
        self._set_cover("confirm" if self.state.artifact else "none")

    def confirm_spoiler(self) -> None:
        try:
            self._report = self._load_report()
            seed_txt = str(self._report.get("seed") or "?")
            sid = str(self._report.get("seed_id") or "")[:16]
            rows = self._report.get("rows") or []
            self.info_lbl.setText(
                f"Seed {seed_txt} · identity {sid} · {len(rows)} shuffled locations"
            )
            self._set_cover(None)
            self.render_spoiler()
        except Exception as exc:
            self._set_cover("hidden")
            self._notify_err("Could not load spoiler", str(exc))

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
                node = QTreeWidgetItem([f"{region}   ({counts.get(region, 0)})", "", "", "", ""])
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
            s_node = QTreeWidgetItem([f"Sphere {sphere_entry.get('sphere')}   ({len(entries)})", ""])
            self.play_tree.addTopLevelItem(s_node)
            s_node.setExpanded(True)
            for loc, it in entries:
                c = QTreeWidgetItem([loc, it])
                brush = minor_brush if self._is_minor(it) else major_brush
                c.setForeground(0, brush)
                c.setForeground(1, brush)
                s_node.addChild(c)

        self.summary_lbl.setText(
            f"{shown} of {len(rows)} locations shown · {len(playthrough)} progression spheres"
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
                win = self.window()
                if hasattr(win, "show_toast"):
                    win.show_toast("Spoiler exported.")
                self.state.status_changed.emit("Spoiler exported: " + chosen)
        except Exception as exc:
            self._notify_err("Export spoiler", str(exc))

    def open_spoiler_text(self) -> None:
        try:
            report = self._load_report()
            p = Path(str(report.get("path") or ""))
            if p.is_file():
                open_in_file_manager(p)
            else:
                win = self.window()
                if hasattr(win, "show_notice"):
                    win.show_notice("info", "No spoiler.txt on disk", "No spoiler.txt file was found for this seed.")
                else:
                    QMessageBox.information(self, "Spoiler file", "No spoiler.txt file found on disk for this seed.")
        except Exception as exc:
            self._notify_err("Open spoiler.txt", str(exc))
