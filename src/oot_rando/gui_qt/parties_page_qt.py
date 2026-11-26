# Classic My Games page ported 1:1 to native PySide6 with 4-column visual save cards.
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from oot_rando import native_dialogs
from oot_rando.gui.party_save_card import summarize_party_save
from oot_rando.gui_qt.party_save_card_qt import PartySaveCardWidget
from oot_rando.gui_qt.state import QtAppState, discover_parties_root
from oot_rando.parties import PartyLibrary
from oot_rando.party_health import check_party_health
from oot_rando.paths import data_dir, open_in_file_manager
from oot_rando.tracker.auto_tracker import resolve_party_save_root


class _PartyJobThread(QThread):
    finished_ok = Signal(object)
    finished_err = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
            self.finished_ok.emit(res)
        except Exception as exc:
            self.finished_err.emit(str(exc))


class PartiesPageQt(QWidget):
    party_activated = Signal(dict, str)

    def __init__(
        self,
        state: QtAppState,
        *,
        on_new_party: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._on_new_party = on_new_party
        self._worker: Optional[_PartyJobThread] = None
        self.party_library: Optional[PartyLibrary] = None
        self.party_library_error: str = ""

        self._parties_enabled: bool = bool(self.state.app_state.get("parties_enabled", False))
        self._open_library()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget(scroll)
        body.setObjectName("PageScrollBody")
        self._body_lay = QVBoxLayout(body)
        self._body_lay.setContentsMargins(0, 0, 6, 16)
        self._body_lay.setSpacing(12)
        scroll.setWidget(body)

        # Opt-in card
        opt_card = QFrame(body)
        opt_card.setObjectName("Card")
        o_lay = QVBoxLayout(opt_card)
        o_lay.setContentsMargins(24, 20, 24, 22)
        o_lay.setSpacing(8)

        o_title = QLabel("Keep each adventure with its save", opt_card)
        o_title.setObjectName("CardHeading")
        o_lay.addWidget(o_title)

        o_sub = QLabel(
            "Optional and off by default. When on, every generated seed is kept with its own save in a named game "
            "that you can switch between. When off, seeds are installed directly in the mods folder as before.",
            opt_card,
        )
        o_sub.setObjectName("MutedLabel")
        o_sub.setWordWrap(True)
        o_lay.addWidget(o_sub)

        self.enable_cb = QCheckBox("Enable My Games", opt_card)
        self.enable_cb.setChecked(self._parties_enabled)
        self.enable_cb.toggled.connect(self._toggle_parties)
        o_lay.addWidget(self.enable_cb)
        self._body_lay.addWidget(opt_card)

        # Actions bar
        self.actions_bar = QWidget(body)
        a_lay = QHBoxLayout(self.actions_bar)
        a_lay.setContentsMargins(0, 2, 0, 2)
        a_lay.setSpacing(8)

        new_btn = QPushButton("+ New party", self.actions_bar)
        new_btn.setObjectName("GoldButton")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(self._on_new_party)
        a_lay.addWidget(new_btn)

        imp_btn = QPushButton("Import a seed…", self.actions_bar)
        imp_btn.setObjectName("SecondaryButton")
        imp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        imp_btn.clicked.connect(self._import_party)
        a_lay.addWidget(imp_btn)

        cap_btn = QPushButton("Keep the installed party…", self.actions_bar)
        cap_btn.setObjectName("SecondaryButton")
        cap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cap_btn.clicked.connect(self._capture_party)
        a_lay.addWidget(cap_btn)
        a_lay.addStretch(1)
        self._body_lay.addWidget(self.actions_bar)

        # Search row
        self.search_bar = QWidget(body)
        s_lay = QHBoxLayout(self.search_bar)
        s_lay.setContentsMargins(0, 0, 0, 0)
        s_lay.setSpacing(10)
        s_lbl = QLabel("Search by name", self.search_bar)
        s_lay.addWidget(s_lbl)
        self.search_edit = QLineEdit(self.search_bar)
        self.search_edit.setPlaceholderText("Filter saved adventures…")
        self.search_edit.textChanged.connect(self.render_parties)
        s_lay.addWidget(self.search_edit, 1)
        self._body_lay.addWidget(self.search_bar)

        # Cards container
        self.cards_host = QWidget(body)
        self.cards_lay = QVBoxLayout(self.cards_host)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.setSpacing(12)
        self._body_lay.addWidget(self.cards_host)
        self._body_lay.addStretch(1)

        self._sync_visibility()
        self.render_parties()

    def _open_library(self) -> None:
        try:
            root = discover_parties_root(str(self.state.app_state.get("parties_root") or ""))
            self.party_library = PartyLibrary(root)
            self.party_library_error = ""
            if str(root) != str(self.state.app_state.get("parties_root") or ""):
                self.state.write_app_state(parties_root=str(root))
            try:
                self.party_library.migrate_saves_directory(self.state.mods or None)
            except Exception:
                pass
        except Exception as exc:
            self.party_library = None
            self.party_library_error = str(exc)

    def _ensure_party_icons(self) -> None:
        if getattr(self, "_party_icons_started", False):
            return
        try:
            from PySide6.QtCore import QTimer
            from oot_rando.paths import state_dir
            from oot_rando.pc_port import is_port_folder
            from oot_rando.tracker.game_overlay import IconCache
            port = None
            if self.state.mods:
                mp = Path(self.state.mods)
                cand = mp.parent if mp.name.lower() == "mods" else mp
                if is_port_folder(cand):
                    port = cand
            romfs = (port / "romfs") if port else None
            cache = IconCache(state_dir() / "icons", romfs, self.state.nup or None)
            if not cache.missing():
                self._party_icons_started = True
                return
            self._party_icons_started = True
            done_flag = [False]
            cache.ensure(done=lambda: done_flag.__setitem__(0, True))
            def _poll():
                if done_flag[0]:
                    self.render_parties()
                elif getattr(cache, "_thread", None) and cache._thread.is_alive():
                    QTimer.singleShot(350, _poll)
            QTimer.singleShot(350, _poll)
        except Exception:
            pass

    def _toggle_parties(self, checked: bool) -> None:
        self._parties_enabled = bool(checked)
        self.state.write_app_state(parties_enabled=self._parties_enabled)
        if self._parties_enabled and self.party_library is None:
            self._open_library()
        self._sync_visibility()
        self.render_parties()

    def _sync_visibility(self) -> None:
        self.actions_bar.setVisible(self._parties_enabled)
        self.search_bar.setVisible(self._parties_enabled)

    def _clear_cards(self) -> None:
        while self.cards_lay.count():
            item = self.cards_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _add_empty_card(self, title: str, body: str) -> None:
        card = QFrame(self.cards_host)
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(6)
        h = QLabel(title, card)
        h.setObjectName("CardHeading")
        lay.addWidget(h)
        b = QLabel(body, card)
        b.setObjectName("MutedLabel")
        b.setWordWrap(True)
        lay.addWidget(b)
        self.cards_lay.addWidget(card)

    def render_parties(self) -> None:
        self._clear_cards()
        if not self._parties_enabled:
            return
        if self.party_library is None:
            self._add_empty_card("Library unavailable", self.party_library_error or "Could not open party library.")
            return
        try:
            parties = self.party_library.list()
        except Exception as exc:
            self._add_empty_card("Library unavailable", str(exc))
            return

        query = self.search_edit.text().strip().casefold()
        shown = [p for p in parties if query in str(p.get("name", "")).casefold()]
        if not shown:
            self._add_empty_card(
                "No party found" if parties else "Your next adventure starts here",
                "Try another name." if parties else "Create a party, import a seed or keep the one already installed.",
            )
            return

        self._ensure_party_icons()
        for party in shown:
            self.cards_lay.addWidget(self._build_party_card(party))

    def _build_party_card(self, party: dict) -> QFrame:
        ident = party["id"]
        active = bool(self.party_library and ident == self.party_library.active_id)
        bundle = self.party_library.bundle(party)
        manifest_path = bundle / "seed" / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
        settings = manifest.get("settings", {}) if isinstance(manifest, dict) else {}
        mode = "Archipelago" if settings.get("archipelago") else "Solo"

        live_saves = resolve_party_save_root(party.get("saves"), party.get("mods"), bundle / "save")
        snap_saves = bundle / "save"
        if active and live_saves.is_dir() and any(live_saves.rglob("progress.sav")):
            saves = live_saves
        elif snap_saves.is_dir() and any(snap_saves.rglob("progress.sav")):
            saves = snap_saves
        else:
            saves = live_saves if active else snap_saves

        started = saves.is_dir() and any(saves.glob("slot_*/progress.sav"))
        status_text = "ACTIVE" if active else ("In progress" if started else "Not started yet")

        card = QFrame(self.cards_host)
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(24, 18, 24, 20)
        c_lay.setSpacing(8)

        # Header row
        hdr = QHBoxLayout()
        name_lbl = QLabel(str(party.get("name", "Unnamed")), card)
        name_lbl.setObjectName("CardHeading")
        name_lbl.setWordWrap(True)
        hdr.addWidget(name_lbl, 1)

        chip = QLabel(status_text, card)
        chip.setObjectName("SeedChip")
        hdr.addWidget(chip, 0, Qt.AlignmentFlag.AlignRight)
        c_lay.addLayout(hdr)

        mods_p = Path(str(party.get("mods", "")))
        dest = ("Recomp (" + mods_p.parent.name + ")") if mods_p.name.lower() == "mods" else "Emulator"
        meta_lbl = QLabel(mode + " · " + dest + " · Seed " + str(settings.get("seed", "")), card)
        meta_lbl.setObjectName("MutedLabel")
        meta_lbl.setWordWrap(True)
        c_lay.addWidget(meta_lbl)

        updated_raw = str(party.get("updated") or "")
        if updated_raw:
            try:
                copied = datetime.fromisoformat(updated_raw).astimezone().strftime("%Y-%m-%d %H:%M")
                upd_lbl = QLabel("Last copy: " + copied, card)
                upd_lbl.setObjectName("SmallLabel")
                c_lay.addWidget(upd_lbl)
            except Exception:
                pass

        # 4-column visual save card
        try:
            summary = summarize_party_save(bundle / "seed", saves)
            c_lay.addWidget(PartySaveCardWidget(summary, parent=card))
        except Exception:
            pass

        # Action buttons row
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 4, 0, 0)
        btn_row.setSpacing(8)

        act_btn = QPushButton("Continue" if active else "Activate", card)
        act_btn.setObjectName("GoldButton")
        act_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        act_btn.clicked.connect(lambda _=False, k=ident: self._activate_party(k))
        btn_row.addWidget(act_btn)

        ren_btn = QPushButton("Rename", card)
        ren_btn.setObjectName("SecondaryButton")
        ren_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ren_btn.clicked.connect(lambda _=False, k=ident: self._rename_party(k))
        btn_row.addWidget(ren_btn)

        fld_btn = QPushButton("Folder", card)
        fld_btn.setObjectName("SecondaryButton")
        fld_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        fld_btn.clicked.connect(lambda _=False, k=ident: self._open_party_folder(k))
        btn_row.addWidget(fld_btn)

        hlth_btn = QPushButton("Health", card)
        hlth_btn.setObjectName("SecondaryButton")
        hlth_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hlth_btn.clicked.connect(lambda _=False, k=ident: self._health_check(k))
        btn_row.addWidget(hlth_btn)

        btn_row.addStretch(1)

        del_btn = QPushButton("Delete", card)
        del_btn.setObjectName("SecondaryButton")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.setEnabled(not active)
        del_btn.clicked.connect(lambda _=False, k=ident: self._delete_party(k))
        btn_row.addWidget(del_btn)

        c_lay.addLayout(btn_row)
        return card

    def _run_job(self, status_msg: str, fn: Callable[[], Any], on_done: Callable[[Any], None]) -> None:
        if self._worker is not None and self._worker.isRunning():
            self.state.status_changed.emit("An operation is already running.")
            return
        self.state.status_changed.emit(status_msg)
        self._worker = _PartyJobThread(fn, self)
        self._worker.finished_ok.connect(on_done)
        self._worker.finished_err.connect(self._on_job_error)
        self._worker.start()

    def _on_job_error(self, message: str) -> None:
        self.state.status_changed.emit("Operation failed.")
        QMessageBox.warning(self, "My Games", message)

    def _activate_party(self, ident: str) -> None:
        if self.party_library is None:
            return
        if ident == self.party_library.active_id:
            party = self.party_library.get(ident)
            seed_dir = str(self.party_library.bundle(party) / "seed")
            self.party_activated.emit(party, seed_dir)
            return

        def job():
            return self.party_library.activate(ident, self.state.ap_address)

        def done(party):
            seed_dir = str(self.party_library.bundle(party) / "seed")
            self.render_parties()
            self.party_activated.emit(party, seed_dir)

        self._run_job("Saving outgoing party and installing the chosen one…", job, done)

    def _rename_party(self, ident: str) -> None:
        if self.party_library is None:
            return
        party = self.party_library.get(ident)
        new_name, ok = QInputDialog.getText(self, "Rename party", "New name:", text=str(party.get("name", "")))
        if not ok or not new_name.strip():
            return
        try:
            self.party_library.rename(ident, new_name.strip())
            self.render_parties()
            self.state.status_changed.emit("Renamed party to " + new_name.strip() + ".")
        except Exception as exc:
            QMessageBox.warning(self, "Rename failed", str(exc))

    def _open_party_folder(self, ident: str) -> None:
        if self.party_library is None:
            return
        open_in_file_manager(self.party_library.folder(ident))

    def _health_check(self, ident: str) -> None:
        if self.party_library is None:
            return
        try:
            report = check_party_health(self.party_library, ident)
            lines = []
            for chk in report.get("checks", []):
                tag = "[OK]" if chk.get("ok") else "[WARN]"
                lines.append(tag + " " + str(chk.get("label", chk.get("code", ""))) + ": " + str(chk.get("detail", "")))
            title = "Party Health — Healthy" if report.get("ok") else "Party Health — Issues Found"
            QMessageBox.information(self, title, chr(10).join(lines) if lines else "No diagnostics available.")
        except Exception as exc:
            QMessageBox.warning(self, "Party Health", str(exc))

    def _delete_party(self, ident: str) -> None:
        if self.party_library is None:
            return
        party = self.party_library.get(ident)
        reply = QMessageBox.question(
            self,
            "Delete party",
            "Delete " + str(party.get("name", "this party")) + " and its stored save snapshot?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self.party_library.delete(ident)
            self.render_parties()
            self.state.status_changed.emit("Deleted party " + str(party.get("name", "")) + ".")
        except Exception as exc:
            QMessageBox.warning(self, "Delete failed", str(exc))

    def _import_party(self) -> None:
        if self.party_library is None:
            return
        chosen = native_dialogs.ask_directory(
            title="Select a seed folder to import",
            initialdir=self.state.mods or "",
            qt_parent=self,
        )
        if not chosen:
            return
        seed_path = Path(chosen)
        name, ok = QInputDialog.getText(self, "Import seed", "Party name:", text=seed_path.name)
        if not ok or not name.strip():
            return
        if not self.state.mods or not Path(self.state.mods).is_dir():
            QMessageBox.warning(self, "Setup needed", "Choose your Mods folder in Setup first.")
            return
        saves_root = resolve_party_save_root(None, self.state.mods, None)

        def job():
            return self.party_library.create(name.strip(), seed_path, Path(self.state.mods), saves_root)

        def done(party):
            self.render_parties()
            self.state.status_changed.emit("Imported party: " + str(party.get("name", "")))

        self._run_job("Importing seed into My Games…", job, done)

    def _capture_party(self) -> None:
        if self.party_library is None:
            return
        if not self.state.mods or not Path(self.state.mods).is_dir():
            QMessageBox.warning(self, "Setup needed", "Choose your Mods folder in Setup first.")
            return
        name, ok = QInputDialog.getText(self, "Keep installed party", "Party name:", text="Current Adventure")
        if not ok or not name.strip():
            return
        saves_root = resolve_party_save_root(None, self.state.mods, None)

        def job():
            return self.party_library.capture_installed(name.strip(), Path(self.state.mods), saves_root)

        def done(party):
            self.render_parties()
            self.state.status_changed.emit("Captured installed party: " + str(party.get("name", "")))

        self._run_job("Capturing currently installed seed and save…", job, done)
