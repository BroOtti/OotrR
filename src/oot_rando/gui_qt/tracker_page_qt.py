# Classic Tracker page ported 1:1 to native PySide6 with live background polling and Qt pop-out window.
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from oot_rando.gui_qt.home_page import TRACKER_KINDS, StatusDot
from oot_rando.gui_qt.state import QtAppState
from oot_rando.gui_qt.theme_qt import COLORS, STATE_COLORS, FontsQt, build_shell_stylesheet
from oot_rando.randomizer.randomizer_services import read_artifact
from oot_rando.tracker import live_memory
from oot_rando.tracker.auto_tracker import TrackerSession

STATE_LABELS = {
    "available": "Available",
    "partial": "Partial",
    "blocked": "Not yet",
    "unknown": "Unknown",
    "done": "Done",
}


class _FilterChip(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, label: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 7, 12, 8)
        lay.setSpacing(1)

        self.count_lbl = QLabel("–", self)
        self.count_lbl.setObjectName("CardHeading")
        lay.addWidget(self.count_lbl)

        self.name_lbl = QLabel(label, self)
        self.name_lbl.setObjectName("SmallLabel")
        lay.addWidget(self.name_lbl)

        self.set_active(False)

    def set_count(self, value: str) -> None:
        self.count_lbl.setText(value)

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        if active:
            self.setStyleSheet(
                "_FilterChip { background-color: " + COLORS["green_soft"] + "; "
                "border: 1px solid " + COLORS["green"] + "; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(
                "_FilterChip { background-color: " + COLORS["field"] + "; "
                "border: 1px solid " + COLORS["line"] + "; border-radius: 8px; }"
            )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)


class _TrackerRefreshThread(QThread):
    finished_refresh = Signal(object, object, str)

    def __init__(self, session: TrackerSession, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._session = session

    def run(self) -> None:
        try:
            details = self._session.refresh()
            self.finished_refresh.emit(self._session, details, "")
        except Exception as exc:
            self.finished_refresh.emit(self._session, None, str(exc))


class _TrackerPopoutDialog(QDialog):
    def __init__(self, fonts: FontsQt, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("OoT Randomizer — Tracker")
        self.resize(520, 620)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setObjectName("ShellContent")
        self.setStyleSheet(build_shell_stylesheet(fonts))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)

        self.header_lbl = QLabel("Available locations", self)
        self.header_lbl.setObjectName("CardHeading")
        lay.addWidget(self.header_lbl)

        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Zone / location", "State", "Type"])
        self.tree.setAlternatingRowColors(True)
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.resizeSection(1, 90)
        hdr.resizeSection(2, 110)
        lay.addWidget(self.tree, 1)


class TrackerPageQt(QWidget):
    tracker_updated = Signal()
    live_party_snapshot = Signal(dict, str)

    def __init__(
        self,
        state: QtAppState,
        fonts: FontsQt,
        *,
        on_open_setup: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.fonts = fonts
        self._on_open_setup = on_open_setup
        self._filter = "all"
        self._refresh_worker: Optional[_TrackerRefreshThread] = None
        self._last_signature: Any = None
        self._zone_open: Dict[str, bool] = {}
        self._popout: Optional[_TrackerPopoutDialog] = None
        self._hud: Any = None
        self._last_hud_sig: Any = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # Top connection bar
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.sync_dot = StatusDot("off", self)
        bar.addWidget(self.sync_dot)

        self.conn_lbl = QLabel(self.state.connection_status, self)
        self.conn_lbl.setWordWrap(True)
        bar.addWidget(self.conn_lbl, 1)

        change_btn = QPushButton("Change", self)
        change_btn.setObjectName("LinkButton")
        change_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        change_btn.clicked.connect(self._on_open_setup)
        bar.addWidget(change_btn)

        self.hud_btn = hud_btn = QPushButton("In-game overlay", self)
        hud_btn.setObjectName("LinkButton")
        hud_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hud_btn.clicked.connect(self._toggle_hud)
        bar.addWidget(hud_btn)

        pop_btn = QPushButton("Pop-out window", self)
        pop_btn.setObjectName("LinkButton")
        pop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pop_btn.clicked.connect(self._toggle_popout)
        bar.addWidget(pop_btn)
        lay.addLayout(bar)

        # Main card
        card = QFrame(self)
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(20, 16, 20, 16)
        c_lay.setSpacing(10)

        # Filter chips + Search row
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self._chips: Dict[str, _FilterChip] = {}
        for key, label in (
            ("available", "Available"),
            ("blocked", "Not yet"),
            ("done", "Done"),
            ("all", "All"),
        ):
            chip = _FilterChip(key, label, card)
            chip.clicked.connect(self.set_filter)
            top_row.addWidget(chip)
            self._chips[key] = chip

        top_row.addStretch(1)
        s_lbl = QLabel("Search", card)
        s_lbl.setObjectName("SmallLabel")
        top_row.addWidget(s_lbl)

        self.search_edit = QLineEdit(card)
        self.search_edit.setPlaceholderText("Filter checks or zones…")
        self.search_edit.setFixedWidth(210)
        self.search_edit.textChanged.connect(self.render_tracker)
        top_row.addWidget(self.search_edit)
        c_lay.addLayout(top_row)

        # Empty state label
        self.empty_lbl = QLabel(
            "No game open. Create a seed in New seed, or open one from Home.",
            card,
        )
        self.empty_lbl.setObjectName("MutedLabel")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setContentsMargins(20, 48, 20, 48)
        c_lay.addWidget(self.empty_lbl)

        # Tree widget
        self.tree = QTreeWidget(card)
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Zone / location", "State", "Reward", "Type"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.resizeSection(1, 110)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.resizeSection(3, 130)
        self.tree.hide()
        c_lay.addWidget(self.tree, 1)

        # Footer row
        foot = QHBoxLayout()
        self.summary_lbl = QLabel("Open a seed to show its locations.", card)
        self.summary_lbl.setObjectName("SmallLabel")
        foot.addWidget(self.summary_lbl, 1)

        exp_btn = QPushButton("Expand all", card)
        exp_btn.setObjectName("LinkButton")
        exp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exp_btn.clicked.connect(lambda: self._set_all_expanded(True))
        foot.addWidget(exp_btn)

        col_btn = QPushButton("Collapse all", card)
        col_btn.setObjectName("LinkButton")
        col_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        col_btn.clicked.connect(lambda: self._set_all_expanded(False))
        foot.addWidget(col_btn)
        c_lay.addLayout(foot)

        self.hud_status_lbl = QLabel("", card)
        self.hud_status_lbl.setObjectName("SmallLabel")
        c_lay.addWidget(self.hud_status_lbl)

        lay.addWidget(card, 1)

        self._last_mirror_sig = None
        self._was_live_connected = False
        self._last_disk_save_sig = None

        # Periodic save / live-memory poll
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1500)
        self._poll_timer.timeout.connect(self._tick)
        self._poll_timer.start()

        self.set_filter("all")

    def set_filter(self, key: str) -> None:
        if key not in self._chips:
            return
        self._filter = key
        for k, chip in self._chips.items():
            chip.set_active(k == key)
        self.render_tracker()

    def load_tracker(self, manual_directory: Optional[Path] = None) -> None:
        self.state.tracker = None
        self.state.current_checks = []
        self.state.check_states = {}
        self.state.tracker_counts = None
        self._last_signature = None
        self._last_mirror_sig = None
        self._was_live_connected = False
        self._last_disk_save_sig = None

        if not self.state.artifact or not Path(self.state.artifact).is_dir():
            self.conn_lbl.setText("Open a seed to start tracking.")
            self.sync_dot.set_state("off")
            self.render_tracker()
            self.state.state_changed.emit()
            return

        try:
            _manifest, catalogue = read_artifact(self.state.artifact)
            self.state.current_checks = list(catalogue.get("checks") or [])
            live = live_memory.LiveGameData() if live_memory.supported() else None
            self.state.tracker = TrackerSession(
                self.state.artifact,
                self.state.slot,
                save_path=self.state.save_path,
                live=live,
                manual_directory=manual_directory,
            )
            if self.state.save_path and Path(self.state.save_path).is_file():
                self.state.connection_status = "Reading at the latest save"
                self.sync_dot.set_state("ok")
            else:
                self.state.connection_status = "Choose a progress.sav file in Setup to enable automatic tracking."
                self.sync_dot.set_state("warn")
            self.conn_lbl.setText(self.state.connection_status)
            self.render_tracker()
            self.refresh_tracker()
        except Exception as exc:
            self.state.connection_status = "Tracker error: " + str(exc)
            self.conn_lbl.setText(self.state.connection_status)
            self.sync_dot.set_state("warn")
            self.render_tracker()

    def _tick(self) -> None:
        if self.state.auto_save:
            if self.state.follow_newest_save():
                self.state.state_changed.emit()
        if self.state.tracker is not None:
            self.refresh_tracker()

    def refresh_tracker(self) -> None:
        tracker = self.state.tracker
        if tracker is None:
            return
        if self._refresh_worker is not None and self._refresh_worker.isRunning():
            return
        tracker.save_path = self.state.save_path
        self._refresh_worker = _TrackerRefreshThread(tracker, self)
        self._refresh_worker.finished_refresh.connect(self._on_refresh_done)
        self._refresh_worker.start()

    def _on_refresh_done(self, tracker: Any, details: Any, error: str) -> None:
        if tracker is not self.state.tracker:
            return
        if error:
            self.state.connection_status = "Reading paused: " + error + " — retrying automatically."
            self.conn_lbl.setText(self.state.connection_status)
            self.sync_dot.set_state("warn")
            return

        info = details or {}
        label = str(info.get("status") or "At the latest save")
        when = str(info.get("updated_at") or "")
        self.state.connection_status = label + (" · " + when if when else "")
        self.conn_lbl.setText(self.state.connection_status)
        live_ok = bool(getattr(tracker, "live_connected", False))
        linked = bool(self.state.save_path) and Path(self.state.save_path).is_file()
        self.sync_dot.set_state("ok" if (linked or live_ok) else "warn")

        want_ms = 500 if ((self._hud is not None and self._hud.enabled) or live_ok) else 1500
        if self._poll_timer.interval() != want_ms:
            self._poll_timer.setInterval(want_ms)

        states = {chk["id"]: tracker.check_state(chk["id"]) for chk in self.state.current_checks}
        sig = tuple((cid, tuple(sorted(st.items()))) for cid, st in states.items())
        if sig != self._last_signature:
            self._last_signature = sig
            self.state.check_states = states
            self.render_tracker()
            self.state.state_changed.emit()

        inv, _readable, _tracked = tracker.inventory()
        keys = tracker.keys()
        mirror_sig = (sig, tuple(sorted(inv.items())), tuple(str(k) for k in keys), live_ok)
        disk_sig = None
        if linked:
            try:
                sp = Path(self.state.save_path)
                st_info = sp.stat()
                disk_sig = (str(sp), st_info.st_mtime_ns, st_info.st_size)
            except OSError:
                disk_sig = None
        was_live = self._was_live_connected
        self._was_live_connected = live_ok
        prev_disk = self._last_disk_save_sig
        self._last_disk_save_sig = disk_sig
        if getattr(tracker, "_observed", False) and hasattr(tracker, "party_card_summary"):
            card_summary = tracker.party_card_summary()
            if disk_sig is not None:
                card_summary["base_save_mtime_ns"] = disk_sig[1]
            if was_live and not live_ok:
                self._last_mirror_sig = mirror_sig
                self.tracker_updated.emit()
                self.live_party_snapshot.emit(card_summary, "run_end")
                QTimer.singleShot(650, self._tick)
            elif prev_disk is not None and disk_sig is not None and disk_sig != prev_disk:
                self._last_mirror_sig = mirror_sig
                self.tracker_updated.emit()
                self.live_party_snapshot.emit(card_summary, "save")
            elif mirror_sig != self._last_mirror_sig:
                self._last_mirror_sig = mirror_sig
                self.tracker_updated.emit()
                self.live_party_snapshot.emit(card_summary, "live")
        elif mirror_sig != self._last_mirror_sig:
            self._last_mirror_sig = mirror_sig
            self.tracker_updated.emit()

        if self._hud is not None and self._hud.enabled:
            self._update_hud(states)

    def _save_expanded_zones(self) -> None:
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            reg = top.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(reg, str):
                self._zone_open[reg] = top.isExpanded()

    def _set_all_expanded(self, expanded: bool) -> None:
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            top.setExpanded(expanded)
            reg = top.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(reg, str):
                self._zone_open[reg] = expanded

    def render_tracker(self) -> None:
        tracker = self.state.tracker
        if tracker is None:
            self.tree.clear()
            self.tree.hide()
            self.empty_lbl.show()
            for chip in self._chips.values():
                chip.set_count("–")
            self.summary_lbl.setText("Open a seed to show its locations.")
            return

        self._save_expanded_zones()
        self.empty_lbl.hide()
        self.tree.show()
        self.tree.clear()

        states = self.state.check_states or {
            chk["id"]: tracker.check_state(chk["id"]) for chk in self.state.current_checks
        }
        self.state.check_states = states

        total = len(self.state.current_checks)
        done_n = 0
        avail_n = 0
        blocked_n = 0
        for chk in self.state.current_checks:
            st = states.get(chk["id"], {})
            if st.get("completed"):
                done_n += 1
            elif st.get("access") == "available":
                avail_n += 1
            else:
                blocked_n += 1

        self.state.tracker_counts = {
            "total": total,
            "done": done_n,
            "available": avail_n,
            "blocked": blocked_n,
        }
        self._chips["available"].set_count(str(avail_n))
        self._chips["blocked"].set_count(str(blocked_n))
        self._chips["done"].set_count(str(done_n))
        self._chips["all"].set_count(str(total))

        query = self.search_edit.text().strip().casefold()
        zone_nodes: Dict[str, QTreeWidgetItem] = {}
        shown = 0

        for chk in self.state.current_checks:
            cid = chk["id"]
            st = states.get(cid, {})
            completed = bool(st.get("completed"))
            access = str(st.get("access") or "unknown")
            tag = "done" if completed else access

            if self._filter == "available" and not (not completed and access == "available"):
                continue
            if self._filter == "blocked" and (completed or access == "available"):
                continue
            if self._filter == "done" and not completed:
                continue

            region = str(chk.get("region") or "Other")
            name = str(chk.get("name") or "") if chk.get("category") != "world_chests" else "Chest"
            reward = str(st.get("reward") or "") if completed else ""
            kind = TRACKER_KINDS.get(str(chk.get("category") or ""), "")
            hay = " ".join((region, name, reward, kind)).casefold()
            if query and query not in hay:
                continue

            if region not in zone_nodes:
                node = QTreeWidgetItem([region, "", "", ""])
                node.setData(0, Qt.ItemDataRole.UserRole, region)
                self.tree.addTopLevelItem(node)
                node.setExpanded(bool(query) or self._zone_open.get(region, False))
                zone_nodes[region] = node

            child = QTreeWidgetItem([name, STATE_LABELS.get(tag, tag), reward, kind])
            child.setData(0, Qt.ItemDataRole.UserRole, ("check", cid))
            brush = QBrush(QColor(STATE_COLORS.get(tag, COLORS["text"])))
            for col in range(4):
                child.setForeground(col, brush)
            zone_nodes[region].addChild(child)
            shown += 1

        for region, node in zone_nodes.items():
            node.setText(0, region + "   (" + str(node.childCount()) + ")")

        self.summary_lbl.setText(
            str(done_n) + " / " + str(total) + " completed · "
            + str(avail_n) + " available · " + str(shown) + " shown (double-click to toggle manual checks)"
        )
        self._update_popout(states)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not (isinstance(data, tuple) and len(data) == 2 and data[0] == "check"):
            return
        tracker = self.state.tracker
        if tracker is None:
            return
        cid = data[1]
        try:
            if cid in tracker.manual.allowed:
                cur = bool(self.state.check_states.get(cid, {}).get("completed"))
                tracker.manual.set_completed(cid, not cur)
                self.refresh_tracker()
        except Exception:
            pass

    def _toggle_popout(self) -> None:
        if self._popout is not None and self._popout.isVisible():
            self._popout.close()
            self._popout = None
            return
        self._popout = _TrackerPopoutDialog(self.fonts, parent=self)
        self._update_popout(self.state.check_states)
        self._popout.show()

    def _update_popout(self, states: Dict[str, Dict[str, Any]]) -> None:
        if self._popout is None or not self._popout.isVisible():
            return
        tree = self._popout.tree
        tree.clear()
        zones: Dict[str, QTreeWidgetItem] = {}
        avail_count = 0
        for chk in self.state.current_checks:
            st = states.get(chk["id"], {})
            if st.get("completed") or st.get("access") != "available":
                continue
            region = str(chk.get("region") or "Other")
            name = str(chk.get("name") or "") if chk.get("category") != "world_chests" else "Chest"
            kind = TRACKER_KINDS.get(str(chk.get("category") or ""), "")
            if region not in zones:
                n = QTreeWidgetItem([region, "", ""])
                tree.addTopLevelItem(n)
                n.setExpanded(True)
                zones[region] = n
            c = QTreeWidgetItem([name, "Available", kind])
            brush = QBrush(QColor(STATE_COLORS["available"]))
            for col in range(3):
                c.setForeground(col, brush)
            zones[region].addChild(c)
            avail_count += 1
        self._popout.header_lbl.setText("Available locations (" + str(avail_count) + ")")

    def _update_hud(self, states: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        if self._hud is None:
            return
        from oot_rando.tracker import game_overlay
        tracker = self.state.tracker
        if tracker is None:
            self._hud.update_model(game_overlay.overlay_model({}, set(), set(), [], {}), live_active=False)
            return
        if states is None:
            states = {chk["id"]: tracker.check_state(chk["id"]) for chk in self.state.current_checks}
            self.state.check_states = states
        inv, readable, tracked = tracker.inventory()
        keys = tracker.keys()
        live_ok = bool(getattr(tracker, "live_connected", False))
        hud_sig = (tuple(sorted(inv.items())), tuple(str(k) for k in keys), len(states), sum(1 for v in states.values() if v.get("completed")), live_ok)
        if hud_sig != self._last_hud_sig:
            self._last_hud_sig = hud_sig
            model = game_overlay.overlay_model(inv, readable, tracked, self.state.current_checks, states, keys)
            self._hud.update_model(model, live_active=live_ok)
        extra = []
        if self._hud.icons and getattr(self._hud.icons, "status", ""):
            extra.append(self._hud.icons.status)
        if live_ok:
            extra.append("real time: connected")
        elif getattr(tracker, "live_status", ""):
            extra.append("real time unavailable: " + str(tracker.live_status))
        self.hud_status_lbl.setText(" · ".join([self._hud.status] + extra))

    def _on_hud_closed(self) -> None:
        self.hud_btn.setText("In-game overlay")
        self._poll_timer.setInterval(2000)
        self.hud_status_lbl.setText("Overlay hidden")

    def close_overlays(self) -> None:
        if self._hud is not None:
            if self._hud.enabled:
                self._hud.toggle()
            self._hud.close()
        if self._popout is not None:
            self._popout.close()

    def _toggle_hud(self) -> None:
        from oot_rando.gui_qt.game_overlay_qt import _HUD_PIXMAP_CACHE, QtGameHud
        from oot_rando.paths import state_dir
        from oot_rando.pc_port import is_port_folder
        from oot_rando.tracker import game_overlay
        if self._hud is None:
            self._hud = QtGameHud(self.state, self.fonts)
            self._hud.closed_hud.connect(self._on_hud_closed)
            port = None
            if self.state.mods:
                mp = Path(self.state.mods)
                cand = mp.parent if mp.name.lower() == "mods" else mp
                if is_port_folder(cand):
                    port = cand
            romfs = (port / "romfs") if port else None
            icons = game_overlay.IconCache(state_dir() / "icons", romfs, self.state.nup or None)
            self._hud.icons = icons
            done_flag = [False]
            icons.ensure(done=lambda: done_flag.__setitem__(0, True))
            def _check_icons():
                if done_flag[0]:
                    _HUD_PIXMAP_CACHE.clear()
                    self._last_hud_sig = None
                    self._update_hud()
                elif getattr(icons, "_thread", None) and icons._thread.is_alive():
                    QTimer.singleShot(350, _check_icons)
            QTimer.singleShot(350, _check_icons)
        active = self._hud.toggle()
        self.hud_btn.setText("Hide overlay" if active else "In-game overlay")
        self._poll_timer.setInterval(500 if active else 2000)
        self._last_hud_sig = None
        self._update_hud()
        if not active:
            self.hud_status_lbl.setText("Overlay hidden")
