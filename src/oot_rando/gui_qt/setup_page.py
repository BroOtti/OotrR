"""Classic Setup page ported 1:1 to native PySide6."""
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import sys

from oot_rando import __version__, desktop_shortcuts, native_dialogs, updater
from oot_rando.gui_qt.state import QtAppState


class SetupPage(QWidget):
    def __init__(
        self,
        state: QtAppState,
        *,
        on_reload_tracker: Optional[Callable[[], None]] = None,
        on_install_qol: Optional[Callable[[bool, bool], None]] = None,
        normalize_mods_dir: Optional[Callable[[str], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._on_reload_tracker = on_reload_tracker
        self._on_install_qol = on_install_qol
        self._normalize_mods_dir = normalize_mods_dir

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

        # 1. Game files card
        game_card, g_lay = self._make_card(
            body,
            "Game files",
            "Seeds are generated straight into the mods folder. The original files stay in place.",
        )
        self.nup_edit = self._add_path_row(g_lay, "GAME FILE (.NUP)", self._choose_nup)
        self.nup_edit.editingFinished.connect(lambda: self.state.set_nup(self.nup_edit.text()))

        self.mods_edit = self._add_path_row(
            g_lay,
            "MODS FOLDER — PC PORT (HOOKSHOT, LONGSHOT...) / MODS OR THE EMULATOR TITLE FOLDER",
            self._choose_mods,
        )
        self.mods_edit.editingFinished.connect(self._commit_mods_edit)

        hint_pc = QLabel("PC port (Hookshot, Longshot...): choose the mods folder next to the game exe.", game_card)
        hint_pc.setObjectName("SmallLabel")
        g_lay.addWidget(hint_pc)

        emu_lbl = QLabel("OTHER EMULATOR EXECUTABLES (OPTIONAL)", game_card)
        emu_lbl.setObjectName("FieldLabel")
        emu_lbl.setContentsMargins(0, 8, 0, 0)
        g_lay.addWidget(emu_lbl)

        self.emu_edit = QLineEdit(game_card)
        self.emu_edit.editingFinished.connect(lambda: self.state.set_extra_emulators(self.emu_edit.text()))
        g_lay.addWidget(self.emu_edit)

        emu_hint = QLabel(
            "Live tracking finds Hookshot, Longshot, Lichii, Ryuchii, Eden, yuzu, suyu, citron and sudachi. "
            "Another yuzu-based emulator? Add its executable name here (comma-separated; on Linux, with or without .exe).",
            game_card,
        )
        emu_hint.setObjectName("SmallLabel")
        emu_hint.setWordWrap(True)
        g_lay.addWidget(emu_hint)
        lay.addWidget(game_card)

        # 2. Quality of life only card
        qol_card, q_lay = self._make_card(
            body,
            "Quality of life only",
            "No randomization: only the options below, in their own folder (OoT_QoL).",
        )
        self.qol_intro_cb = QCheckBox("Skip the introduction cutscene", qol_card)
        self.qol_intro_cb.setChecked(self.state.qol_intro_skip)
        self.qol_intro_cb.toggled.connect(self._on_qol_toggled)
        q_lay.addWidget(self.qol_intro_cb)

        self.qol_chests_cb = QCheckBox("Chests (big and small) without cutscene", qol_card)
        self.qol_chests_cb.setChecked(self.state.qol_fast_chests)
        self.qol_chests_cb.toggled.connect(self._on_qol_toggled)
        q_lay.addWidget(self.qol_chests_cb)

        qol_row = QHBoxLayout()
        qol_row.setContentsMargins(0, 6, 0, 0)
        qol_row.addStretch(1)
        qol_note = QLabel("Close the game first. A randomizer seed in the same folder turns it off.", qol_card)
        qol_note.setObjectName("MutedLabel")
        qol_row.addWidget(qol_note)
        self.qol_btn = QPushButton("Install quality of life only", qol_card)
        self.qol_btn.setObjectName("SecondaryButton")
        self.qol_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.qol_btn.clicked.connect(self._handle_qol_click)
        qol_row.addWidget(self.qol_btn)
        q_lay.addLayout(qol_row)
        lay.addWidget(qol_card)

        # 3. Save card
        save_card, s_lay = self._make_card(
            body,
            "Save",
            "The tracker reads your progress.sav. It is found automatically; pick it by hand only if needed.",
        )
        self.auto_save_cb = QCheckBox("Follow the most recent save (every slot)", save_card)
        self.auto_save_cb.toggled.connect(self.state.set_auto_save)
        s_lay.addWidget(self.auto_save_cb)

        sf_lbl = QLabel("SAVE FILE", save_card)
        sf_lbl.setObjectName("FieldLabel")
        sf_lbl.setContentsMargins(0, 6, 0, 0)
        s_lay.addWidget(sf_lbl)

        sf_row = QHBoxLayout()
        sf_row.setSpacing(8)
        self.save_edit = QLineEdit(save_card)
        self.save_edit.editingFinished.connect(lambda: self.state.set_save_path(self.save_edit.text()))
        sf_row.addWidget(self.save_edit, 1)

        choose_save_btn = QPushButton("Choose…", save_card)
        choose_save_btn.setObjectName("SecondaryButton")
        choose_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        choose_save_btn.clicked.connect(self._choose_save)
        sf_row.addWidget(choose_save_btn)

        detect_btn = QPushButton("Detect", save_card)
        detect_btn.setObjectName("SecondaryButton")
        detect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        detect_btn.clicked.connect(self.state.detect_save)
        sf_row.addWidget(detect_btn)
        s_lay.addLayout(sf_row)

        prof_lbl = QLabel("PROFILE", save_card)
        prof_lbl.setObjectName("FieldLabel")
        prof_lbl.setContentsMargins(0, 6, 0, 0)
        s_lay.addWidget(prof_lbl)

        prof_row = QHBoxLayout()
        prof_row.setSpacing(8)
        self.slot_edit = QLineEdit(save_card)
        self.slot_edit.setMaximumWidth(220)
        self.slot_edit.editingFinished.connect(lambda: self.state.set_slot(self.slot_edit.text()))
        prof_row.addWidget(self.slot_edit)

        reload_btn = QPushButton("Reload the tracker", save_card)
        reload_btn.setObjectName("SecondaryButton")
        reload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reload_btn.clicked.connect(self._handle_reload_tracker)
        prof_row.addWidget(reload_btn)
        prof_row.addStretch(1)
        s_lay.addLayout(prof_row)

        self.conn_status_lbl = QLabel("", save_card)
        self.conn_status_lbl.setObjectName("SmallLabel")
        self.conn_status_lbl.setWordWrap(True)
        s_lay.addWidget(self.conn_status_lbl)

        self.turbo_cb = QCheckBox("Turbo A: hold A in dialogue & press X to skip cutscenes", save_card)
        self.turbo_cb.setChecked(self.state.turbo_enabled)
        self.turbo_cb.toggled.connect(self.state.set_turbo_enabled)
        s_lay.addWidget(self.turbo_cb)

        self.turbo_status_lbl = QLabel("", save_card)
        self.turbo_status_lbl.setObjectName("SmallLabel")
        s_lay.addWidget(self.turbo_status_lbl)
        lay.addWidget(save_card)

        # 4. Application updates card
        ver_note = f"Installed version: {__version__}" + (" (experimental)" if updater.is_prerelease(__version__) else "") + "."
        upd_card, u_lay = self._make_card(body, "Application updates", ver_note)
        self.exp_cb = QCheckBox("Use experimental versions (pre-releases)", upd_card)
        self.exp_cb.toggled.connect(self.state.set_experimental_updates)
        u_lay.addWidget(self.exp_cb)

        upd_hint = QLabel(
            "Experimental versions get new features first, but may contain bugs or break a seed in progress. "
            "Untick to go back to the latest stable version: it is offered for download, then the application restarts.",
            upd_card,
        )
        upd_hint.setObjectName("SmallLabel")
        upd_hint.setWordWrap(True)
        u_lay.addWidget(upd_hint)
        lay.addWidget(upd_card)

        # 5. Start Menu & App Launcher shortcut card
        sc_sub = (
            "Add OoT Randomizer with its Triforce icon to your Windows Start Menu so you can launch it from anywhere."
            if sys.platform == "win32"
            else "Add OoT Randomizer with its Triforce icon to your Linux application menu and Wayland dock/taskbar."
        )
        sc_card, sc_lay = self._make_card(body, "Start Menu & app launcher", sc_sub)
        self.shortcut_status_lbl = QLabel("", sc_card)
        self.shortcut_status_lbl.setObjectName("SmallLabel")
        self.shortcut_status_lbl.setWordWrap(True)
        sc_lay.addWidget(self.shortcut_status_lbl)

        sc_btn_row = QHBoxLayout()
        sc_btn_row.setContentsMargins(0, 4, 0, 0)
        sc_btn_row.setSpacing(8)

        self.shortcut_install_btn = QPushButton("Create shortcut", sc_card)
        self.shortcut_install_btn.setObjectName("SecondaryButton")
        self.shortcut_install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shortcut_install_btn.setToolTip(
            "Create or update the OoT Randomizer shortcut with the Triforce icon in your OS application menu."
        )
        self.shortcut_install_btn.clicked.connect(self._handle_install_shortcut)
        sc_btn_row.addWidget(self.shortcut_install_btn)

        self.shortcut_remove_btn = QPushButton("Remove shortcut", sc_card)
        self.shortcut_remove_btn.setObjectName("SecondaryButton")
        self.shortcut_remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shortcut_remove_btn.setToolTip("Remove the OoT Randomizer Start Menu / application launcher shortcut.")
        self.shortcut_remove_btn.clicked.connect(self._handle_remove_shortcut)
        sc_btn_row.addWidget(self.shortcut_remove_btn)

        sc_btn_row.addStretch(1)
        sc_lay.addLayout(sc_btn_row)
        lay.addWidget(sc_card)

        lay.addStretch(1)
        self.state.state_changed.connect(self.refresh)
        self.refresh()

    def _make_card(self, parent: QWidget, heading: str, subtitle: str):
        card = QFrame(parent)
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(24, 20, 24, 22)
        c_lay.setSpacing(8)
        h = QLabel(heading, card)
        h.setObjectName("CardHeading")
        c_lay.addWidget(h)
        if subtitle:
            sub = QLabel(subtitle, card)
            sub.setObjectName("MutedLabel")
            sub.setWordWrap(True)
            c_lay.addWidget(sub)
        return card, c_lay

    def _add_path_row(self, parent_lay: QVBoxLayout, label: str, on_choose: Callable[[], None]) -> QLineEdit:
        lbl = QLabel(label)
        lbl.setObjectName("FieldLabel")
        lbl.setContentsMargins(0, 4, 0, 0)
        parent_lay.addWidget(lbl)
        row = QHBoxLayout()
        row.setSpacing(8)
        edit = QLineEdit()
        row.addWidget(edit, 1)
        btn = QPushButton("Choose…")
        btn.setObjectName("SecondaryButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(on_choose)
        row.addWidget(btn)
        parent_lay.addLayout(row)
        return edit

    def _choose_nup(self) -> None:
        start = str(Path(self.state.nup).parent) if self.state.nup else ""
        chosen = native_dialogs.ask_open_file(
            title="Select OoT Remake game file (.nup)",
            initialdir=start,
            filetypes=[("Game file", "*.nup"), ("All files", "*.*")],
            qt_parent=self,
        )
        if chosen:
            self.state.set_nup(chosen)

    def _commit_mods_edit(self) -> None:
        raw = self.mods_edit.text().strip()
        if not raw:
            self.state.set_mods("")
            return
        if self._normalize_mods_dir is not None:
            resolved = self._normalize_mods_dir(raw)
            if not resolved:
                self.mods_edit.setText(self.state.mods)
                return
            self.state.set_mods(resolved)
        else:
            self.state.set_mods(raw)

    def _on_qol_toggled(self) -> None:
        self.state.qol_intro_skip = bool(self.qol_intro_cb.isChecked())
        self.state.qol_fast_chests = bool(self.qol_chests_cb.isChecked())
        self.state.write_app_state(
            qol_intro_skip=self.state.qol_intro_skip,
            qol_fast_chests=self.state.qol_fast_chests,
        )

    def _choose_mods(self) -> None:
        chosen = native_dialogs.ask_directory(
            title="Select Mods folder",
            initialdir=self.state.mods or "",
            qt_parent=self,
        )
        if chosen:
            if self._normalize_mods_dir is not None:
                resolved = self._normalize_mods_dir(chosen)
                if resolved:
                    self.state.set_mods(resolved)
            else:
                self.state.set_mods(chosen)

    def _choose_save(self) -> None:
        start = str(Path(self.state.save_path).parent) if self.state.save_path else ""
        chosen = native_dialogs.ask_open_file(
            title="Select progress.sav",
            initialdir=start,
            filetypes=[("Save file", "*.sav"), ("All files", "*.*")],
            qt_parent=self,
        )
        if chosen:
            self.state.set_auto_save(False)
            self.state.set_save_path(chosen)

    def _handle_reload_tracker(self) -> None:
        if self._on_reload_tracker is not None:
            self._on_reload_tracker()

    def _handle_qol_click(self) -> None:
        if self._on_install_qol is not None:
            self._on_install_qol(self.qol_intro_cb.isChecked(), self.qol_chests_cb.isChecked())
        else:
            QMessageBox.information(self, "Quality of life", "QoL installer worker will be wired with seed generation.")

    def _refresh_shortcut_card(self) -> None:
        if not hasattr(self, "shortcut_status_lbl"):
            return
        st_info = desktop_shortcuts.shortcut_status()
        supported = bool(st_info.get("supported"))
        exists = bool(st_info.get("exists"))
        kind = str(st_info.get("kind_label") or "Shortcut")
        spath = str(st_info.get("path") or "")
        if not supported:
            self.shortcut_status_lbl.setText("Application menu shortcuts are only supported on Windows and Linux.")
            self.shortcut_install_btn.setEnabled(False)
            self.shortcut_remove_btn.setVisible(False)
            return
        if exists:
            self.shortcut_status_lbl.setText(kind + " installed: " + spath)
            self.shortcut_install_btn.setText("Update " + kind.lower())
            self.shortcut_remove_btn.setVisible(True)
            self.shortcut_remove_btn.setEnabled(True)
        else:
            self.shortcut_status_lbl.setText("Not installed yet (" + spath + ")")
            self.shortcut_install_btn.setText("Create " + kind.lower())
            self.shortcut_remove_btn.setVisible(False)
        self.shortcut_install_btn.setEnabled(True)

    def _handle_install_shortcut(self) -> None:
        try:
            res = desktop_shortcuts.install_start_menu_shortcut()
            self._refresh_shortcut_card()
            self.state.status_changed.emit("Shortcut ready: " + str(res.get("path", "")))
            QMessageBox.information(
                self,
                "Shortcut created",
                "OoT Randomizer was added to your application menu:" + chr(10) + str(res.get("path", "")),
            )
        except Exception as exc:
            QMessageBox.warning(self, "Could not create shortcut", str(exc))

    def _handle_remove_shortcut(self) -> None:
        try:
            removed = desktop_shortcuts.remove_start_menu_shortcut()
            self._refresh_shortcut_card()
            if removed:
                self.state.status_changed.emit("Application menu shortcut removed.")
        except Exception as exc:
            QMessageBox.warning(self, "Could not remove shortcut", str(exc))

    def refresh(self) -> None:
        st = self.state
        if self.nup_edit.text() != st.nup:
            self.nup_edit.setText(st.nup)
        if self.mods_edit.text() != st.mods:
            self.mods_edit.setText(st.mods)
        if self.emu_edit.text() != st.extra_emulators:
            self.emu_edit.setText(st.extra_emulators)
        if self.save_edit.text() != st.save_path:
            self.save_edit.setText(st.save_path)
        if self.slot_edit.text() != st.slot:
            self.slot_edit.setText(st.slot)
        self.auto_save_cb.blockSignals(True)
        self.auto_save_cb.setChecked(st.auto_save)
        self.auto_save_cb.blockSignals(False)
        self.exp_cb.blockSignals(True)
        self.exp_cb.setChecked(st.experimental_updates)
        self.exp_cb.blockSignals(False)
        self.conn_status_lbl.setText(st.connection_status)
        self.turbo_cb.blockSignals(True)
        self.turbo_cb.setChecked(st.turbo_enabled)
        self.turbo_cb.blockSignals(False)
        self.turbo_status_lbl.setText(st.turbo_status)
        self.turbo_status_lbl.setVisible(bool(st.turbo_status))
        self._refresh_shortcut_card()
