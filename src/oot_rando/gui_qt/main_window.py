# Pure PySide6 main window preserving the classic OoT Randomizer shell on Wayland/X11/Windows.
import os
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from oot_rando import __version__, native_dialogs
from oot_rando.gui_qt.help_page_qt import HelpPageQt
from oot_rando.gui_qt.home_page import HomePage
from oot_rando.gui_qt.multiworld_page_qt import MultiworldPageQt
from oot_rando.gui_qt.new_seed_page_qt import NewSeedPageQt, TriforceSpinnerWidget
from oot_rando.gui_qt.parties_page_qt import PartiesPageQt
from oot_rando.gui_qt.setup_page import SetupPage
from oot_rando.gui_qt.sidebar import Sidebar
from oot_rando.gui_qt.spoiler_page_qt import SpoilerPageQt
from oot_rando.gui_qt.state import QtAppState, find_installed_seed_dir
from oot_rando.gui_qt.theme_qt import FontsQt, build_shell_stylesheet
from oot_rando.gui_qt.tracker_page_qt import TrackerPageQt
from oot_rando.paths import open_in_file_manager
from oot_rando.randomizer.randomizer_services import read_artifact, regeneration_settings


class RandomizerWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.fonts = FontsQt()
        self.state = QtAppState(self)

        self.setWindowTitle("OoT Randomizer " + __version__)
        self.resize(1320, 860)
        self.setMinimumSize(1020, 680)

        root = QWidget(self)
        self.setCentralWidget(root)
        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        self.sidebar = Sidebar(
            self.fonts,
            on_select=self.show_page,
            footer="Version " + __version__,
            parent=root,
        )
        root_lay.addWidget(self.sidebar)

        # Outer mode stack keeps Mozencaz Light QSS 100% isolated from Midna Devotion
        self._mode_stack = QStackedWidget(root)
        root_lay.addWidget(self._mode_stack, 1)

        self._content = QWidget(self._mode_stack)
        self._content.setObjectName("ShellContent")
        self._content.setStyleSheet(build_shell_stylesheet(self.fonts))
        self._content_lay = QVBoxLayout(self._content)
        self._content_lay.setContentsMargins(34, 26, 34, 18)
        self._content_lay.setSpacing(0)
        self._mode_stack.addWidget(self._content)

        self._midna_host = QWidget(self._mode_stack)
        self._midna_host_lay = QVBoxLayout(self._midna_host)
        self._midna_host_lay.setContentsMargins(0, 0, 0, 0)
        self._midna_host_lay.setSpacing(0)
        self._mode_stack.addWidget(self._midna_host)

        # Classic Randomizer header
        self._header = QWidget(self._content)
        hdr_lay = QHBoxLayout(self._header)
        hdr_lay.setContentsMargins(0, 0, 0, 18)
        hdr_lay.setSpacing(12)

        titles = QWidget(self._header)
        t_lay = QVBoxLayout(titles)
        t_lay.setContentsMargins(0, 0, 0, 0)
        t_lay.setSpacing(2)

        self._title_lbl = QLabel("Welcome", titles)
        self._title_lbl.setObjectName("PageTitle")
        t_lay.addWidget(self._title_lbl)

        self._subtitle_lbl = QLabel("Your adventure at a glance.", titles)
        self._subtitle_lbl.setObjectName("PageSubtitle")
        t_lay.addWidget(self._subtitle_lbl)
        hdr_lay.addWidget(titles, 1)

        self._seed_chip = QLabel("No seed open", self._header)
        self._seed_chip.setObjectName("SeedChip")
        hdr_lay.addWidget(self._seed_chip, 0, Qt.AlignmentFlag.AlignTop)
        self._content_lay.addWidget(self._header)

        # Classic Randomizer stacked pages
        self.stack = QStackedWidget(self._content)
        self._content_lay.addWidget(self.stack, 1)

        # Classic Randomizer bottom status bar (bottom-right progress + animated Triforce)
        self._bottom = QWidget(self._content)
        b_lay = QHBoxLayout(self._bottom)
        b_lay.setContentsMargins(0, 12, 0, 0)
        b_lay.setSpacing(10)
        b_lay.addStretch(1)
        self._status_lbl = QLabel("Choose your game, then prepare your run.", self._bottom)
        self._status_lbl.setObjectName("StatusLabel")
        self._status_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        b_lay.addWidget(self._status_lbl)
        self._triforce_spinner = TriforceSpinnerWidget(22, self._bottom)
        b_lay.addWidget(self._triforce_spinner)
        self._content_lay.addWidget(self._bottom)

        self._pages: Dict[str, Tuple[QWidget, str, str]] = {}
        self._midna_window = None
        self._midna_theme_id = "mozencaz"
        self._turbo: Any = None

        self.state.mods_dir_changed.connect(self._on_mods_dir_changed)
        self.state.status_changed.connect(self._status_lbl.setText)
        self.state.busy_changed.connect(self._on_busy_changed)
        self.state.turbo_toggled.connect(self._on_turbo_toggled)
        self._turbo_timer = QTimer(self)
        self._turbo_timer.setInterval(1500)
        self._turbo_timer.timeout.connect(self._sync_turbo_status)
        self._turbo_timer.start()

        self._register_pages()
        self.show_page("home")
        QTimer.singleShot(80, self._restore_last_artifact)
        QTimer.singleShot(140, self._start_turbo)

    def _add_page(self, key: str, nav: str, title: str, subtitle: str, widget: QWidget) -> None:
        self.stack.addWidget(widget)
        self._pages[key] = (widget, title, subtitle)
        self.sidebar.add(key, nav)

    def _load_midna_icon(self) -> Optional[QPixmap]:
        try:
            from oot_rando.midnas_devotion.launcher import resolve_asset
            icon_path = resolve_asset("icon.png")
            if icon_path and Path(icon_path).is_file():
                pm = QPixmap(str(icon_path))
                if not pm.isNull():
                    return pm.scaled(18, 18, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        except Exception:
            pass
        return None

    def _open_seed_folder_dialog(self) -> None:
        chosen = native_dialogs.ask_directory(
            title="Open a seed folder",
            initialdir=self.state.mods or "",
            qt_parent=self,
        )
        if chosen:
            self.use_artifact(Path(chosen))

    def _open_current_folder(self) -> None:
        target = self.state.artifact or (Path(self.state.mods) if self.state.mods else None)
        if target and Path(target).exists():
            open_in_file_manager(target)
        else:
            self._status_lbl.setText("No seed or mods folder configured yet.")

    def _register_pages(self) -> None:
        self.home_page = HomePage(
            self.state,
            on_navigate=self.show_page,
            on_open_seed=self._open_seed_folder_dialog,
            on_open_folder=self._open_current_folder,
            on_regenerate=lambda: self.show_page("newseed"),
            parent=self.stack,
        )
        self._add_page("home", "Home", "Welcome", "Your adventure at a glance.", self.home_page)

        self.parties_page = PartiesPageQt(
            self.state,
            on_new_party=lambda: self.show_page("newseed"),
            get_midna_window=lambda: self._midna_window,
            on_pause_services=self._pause_party_services,
            parent=self.stack,
        )
        self.parties_page.party_activated.connect(self._on_party_activated)
        self._add_page("parties", "My Games", "My Games", "Find each adventure with its seed and its save.", self.parties_page)

        self.new_seed_page = NewSeedPageQt(
            self.state,
            parties_page=self.parties_page,
            get_midna_window=lambda: self._midna_window,
            on_pause_services=self._pause_party_services,
            parent=self.stack,
        )
        self.new_seed_page.seed_generated.connect(self._on_seed_generated)
        self.new_seed_page.party_generated.connect(self._on_party_generated)
        self._add_page("newseed", "New seed", "New seed", "Pick an adventure, then generate it.", self.new_seed_page)

        self.tracker_page = TrackerPageQt(
            self.state,
            self.fonts,
            on_open_setup=lambda: self.show_page("setup"),
            parent=self.stack,
        )
        self._add_page("tracker", "Tracker", "Tracker", "What you found, and what you can reach now.", self.tracker_page)

        self.multiworld_page = MultiworldPageQt(
            self.state,
            get_full_values=lambda: dict(self.new_seed_page._full_values),
            get_open_forest=lambda: self.new_seed_page._game_cbs["open_forest"].isChecked() if "open_forest" in self.new_seed_page._game_cbs else True,
            parties_page=self.parties_page,
            get_midna_window=lambda: self._midna_window,
            on_pause_services=self._pause_party_services,
            parent=self.stack,
        )
        self.multiworld_page.patch_installed.connect(self._on_seed_generated)
        self.multiworld_page.party_generated.connect(self._on_party_generated)
        self.tracker_page.tracker_updated.connect(self.multiworld_page.push_tracker_progress)
        self._add_page("multiworld", "Multiworld", "Multiworld", "Play with friends through Archipelago. Three steps.", self.multiworld_page)

        midna_title = "Midna" + chr(39) + "s Devotion (Mods)"
        self._pages["midnas_devotion"] = (self._midna_host, midna_title, "")
        self.sidebar.add_action(
            "midnas_devotion",
            midna_title,
            lambda: self.show_page("midnas_devotion"),
            icon_pixmap=self._load_midna_icon(),
        )

        self.sidebar.gap()
        self.setup_page = SetupPage(
            self.state,
            on_reload_tracker=lambda: self.tracker_page.load_tracker(),
            parent=self.stack,
        )
        self._add_page("setup", "Setup", "Setup", "Where your game lives. Set once.", self.setup_page)

        self.spoiler_page = SpoilerPageQt(self.state, parent=self.stack)
        self._add_page("spoiler", "Spoiler", "Spoiler", "Every reward of the open seed. Reveal only if you want to know.", self.spoiler_page)

        self.help_page = HelpPageQt(self.state, parent=self.stack)
        self._add_page("help", "Help", "Help", "How the application works, step by step.", self.help_page)

    def _on_busy_changed(self, busy: bool) -> None:
        if busy:
            self._triforce_spinner.start()
        else:
            self._triforce_spinner.stop()

    def _restore_last_artifact(self) -> None:
        # 1. Reconcile Longshot channel/version updates & party paths
        lib = self.parties_page.party_library
        if lib is not None and self.state.mods:
            try:
                from oot_rando import pc_port
                info = pc_port.resolve_longshot_update(self.state.mods)
                rec = info.get("recommended") if isinstance(info, dict) else None
                if rec and rec.get("mods_dir"):
                    lib.migrate_mods_directory(str(rec["mods_dir"]), root=info.get("root"))
                lib.migrate_saves_directory(self.state.mods)
                self.parties_page.render_parties()
            except Exception:
                pass

        # 2. Restore active party if My Games is enabled
        if self.parties_page._parties_enabled and lib is not None and lib.active_id:
            try:
                party = lib.get(lib.active_id)
                live_seed = Path(party["mods"]) / party["mod_name"]
                seed_dir = live_seed if live_seed.is_dir() else (lib.bundle(party) / "seed")
                if seed_dir.is_dir():
                    self.use_artifact(seed_dir, party=party, silent=True)
                    return
            except Exception:
                pass

        # 3. Restore last_artifact if valid
        last = self.state.app_state.get("last_artifact")
        if last and (Path(last) / "manifest.json").is_file():
            try:
                self.use_artifact(Path(last), silent=True)
                return
            except Exception:
                pass

        # 4. Fallback: auto-detect any installed seed (or Merged_Zelda_Rando) inside mods_dir
        installed = find_installed_seed_dir(self.state.mods)
        if installed is not None:
            self.use_artifact(installed, silent=True)

    def use_artifact(self, directory: Path, *, party: Optional[dict] = None, silent: bool = False) -> None:
        try:
            manifest, _cat = read_artifact(directory)
        except Exception as exc:
            if not silent:
                QMessageBox.warning(self, "Open seed", str(exc))
            return

        self.state.party_context = dict(party) if party else None
        self.state.artifact = Path(directory)
        seed_txt = str(manifest.get("settings", {}).get("seed") or str(manifest.get("seed_id", ""))[:12])
        self.state.seed_name = seed_txt[:28]
        self.state.regen_settings = regeneration_settings(manifest)

        chip_text = str(party["name"]) if party else ("Seed  " + self.state.seed_name)
        self._seed_chip.setText(chip_text)
        self.state.write_app_state(last_artifact=str(Path(directory).resolve()))

        if self.state.auto_save:
            self.state.follow_newest_save()

        manual_dir = None
        if party and self.parties_page.party_library is not None:
            self.state.slot = "party-" + str(party["id"])
            manual_dir = self.parties_page.party_library.tracker_dir(party["id"])

        self.tracker_page.load_tracker(manual_directory=manual_dir)
        self.multiworld_page.set_seed_manifest(manifest)
        self.spoiler_page.reset_spoiler()
        self.state.state_changed.emit()

        if self.sidebar.current == "home":
            self._title_lbl.setText("Welcome back")
        self._status_lbl.setText("Seed opened: " + self.state.seed_name)

    def _ensure_midna_mounted(self) -> None:
        if self._midna_window is not None:
            return
        from oot_rando.midnas_devotion.core.config import AppConfig
        from oot_rando.midnas_devotion.ui.main_window import MainWindow as MidnaMainWindow

        cfg = AppConfig()
        cfg.embedded_in_randomizer = True
        if self.state.mods:
            cfg.sync_from_randomizer(self.state.mods, persist=True)
        win = MidnaMainWindow(cfg)
        win.setWindowFlags(Qt.WindowType.Widget)
        win.set_theme_change_callback(self._on_midna_theme_changed)
        self._midna_window = win
        self._midna_theme_id = str(getattr(cfg, "effective_ui_theme", "mozencaz") or "mozencaz").strip().lower()
        if self.state.artifact and hasattr(win, "select_seed_for_artifact"):
            win.select_seed_for_artifact(str(self.state.artifact))
        self._midna_host_lay.addWidget(win)
        win.show()

    def _pause_party_services(self) -> None:
        try:
            self.multiworld_page.stop_client()
        except Exception:
            pass
        if self._turbo is not None:
            try:
                self._turbo.stop()
            except Exception:
                pass

    def _on_seed_generated(self, installed_dir: str) -> None:
        self.use_artifact(Path(installed_dir))
        if self._midna_window is not None and self.state.mods:
            try:
                self._midna_window.cfg.sync_from_randomizer(self.state.mods, persist=True)
                self._midna_window.refresh_all()
                if self.state.artifact and hasattr(self._midna_window, "select_seed_for_artifact"):
                    self._midna_window.select_seed_for_artifact(str(self.state.artifact))
            except Exception:
                pass
        self.show_page("home")

    def _on_party_generated(self, party: dict, seed_dir: str, note: str) -> None:
        self.parties_page.last_switch_note = note
        self.parties_page.render_parties()
        self._on_party_activated(party, seed_dir)
        self.show_page("parties")
        msg = "Party installed: " + str(party.get("name", "")) + chr(10) + chr(10) + "Start a new save in the game."
        if note:
            msg = msg + chr(10) + chr(10) + note
        QMessageBox.information(self, "Party ready", msg)

    def _on_party_activated(self, party: dict, seed_dir: str) -> None:
        self.use_artifact(Path(seed_dir), party=party)
        self._start_turbo()
        note = getattr(self.parties_page, "last_switch_note", "") or ""
        if note:
            self._status_lbl.setText("Active party: " + str(party.get("name", "")) + ". " + note)
        else:
            self._status_lbl.setText("Active party: " + str(party.get("name", "")) + ". You can start the game.")
        if self._midna_window is not None and self.state.mods:
            try:
                self._midna_window.cfg.sync_from_randomizer(self.state.mods, persist=True)
                self._midna_window.refresh_all()
                if self.state.artifact and hasattr(self._midna_window, "select_seed_for_artifact"):
                    self._midna_window.select_seed_for_artifact(str(self.state.artifact))
                if hasattr(self._midna_window, "set_party_banner"):
                    self._midna_window.set_party_banner(
                        note,
                        show_remerge=("Apply & Build" in note),
                        party_name=str(party.get("name", "")),
                        stage_dir=str(self.parties_page.stage_root()),
                    )
            except Exception:
                pass

    def _port_root_dir(self) -> Optional[Path]:
        if not self.state.mods:
            return None
        from oot_rando.pc_port import is_port_folder
        mp = Path(self.state.mods)
        for cand in (mp.parent if mp.name.lower() == "mods" else mp, mp):
            if is_port_folder(cand):
                return cand
        return mp.parent if mp.name.lower() == "mods" else None

    def _start_turbo(self) -> None:
        from oot_rando.tracker import turbo_a
        if self._turbo is not None:
            try:
                self._turbo.stop()
            except Exception:
                pass
        root = self._port_root_dir()
        self._turbo = turbo_a.TurboA(root or "")
        self._turbo.enabled = self.state.turbo_enabled
        self._turbo.start()
        self._sync_turbo_status()

    def _on_turbo_toggled(self, enabled: bool) -> None:
        if self._turbo is None:
            self._start_turbo()
            return
        self._turbo.enabled = bool(enabled)
        if self._turbo.running:
            self._turbo.status = ("Turbo A on: hold A in a dialogue (events only)" if enabled else "Turbo A off") + "; press X to skip a cutscene"
        else:
            self._turbo.status = "Turbo A on" if enabled else "Turbo A off"
        self._sync_turbo_status()

    def _sync_turbo_status(self) -> None:
        if self._turbo is None:
            return
        txt = str(self._turbo.status or "")
        if getattr(self._turbo, "last_hold", ""):
            txt = txt + " — last: " + str(self._turbo.last_hold)
        if txt != self.state.turbo_status:
            self.state.turbo_status = txt
            self.state.state_changed.emit()

    def _on_mods_dir_changed(self, new_mods: str) -> None:
        self._start_turbo()
        if self._midna_window is not None:
            try:
                if self._midna_window.cfg.sync_from_randomizer(new_mods, persist=True):
                    self._midna_window.refresh_all()
                if self.state.artifact and hasattr(self._midna_window, "select_seed_for_artifact"):
                    self._midna_window.select_seed_for_artifact(str(self.state.artifact))
            except Exception:
                pass

    def _on_midna_theme_changed(self, theme_id: str) -> None:
        self._midna_theme_id = str(theme_id or "").strip().lower()
        if self.sidebar.current == "midnas_devotion":
            self.sidebar.set_midna_style(self._midna_theme_id == "araragi")

    def show_page(self, key: str) -> None:
        if key not in self._pages:
            return
        if key == "midnas_devotion":
            self._ensure_midna_mounted()
            if self._midna_window is not None and self.state.mods:
                try:
                    self._midna_window.cfg.sync_from_randomizer(self.state.mods, persist=True)
                except Exception:
                    pass
            self._mode_stack.setCurrentWidget(self._midna_host)
            self.sidebar.select(key)
            self.sidebar.set_midna_style(self._midna_theme_id == "araragi")
            return

        widget, title, subtitle = self._pages[key]
        self._mode_stack.setCurrentWidget(self._content)
        self.stack.setCurrentWidget(widget)
        self.sidebar.set_midna_style(False)
        self.sidebar.select(key)
        if key == "home":
            title = "Welcome back" if self.state.artifact else "Welcome"
        self._title_lbl.setText(title)
        self._subtitle_lbl.setText(subtitle)

    def closeEvent(self, event) -> None:
        if self._midna_window is not None and getattr(self._midna_window, "worker", None) is not None:
            if self._midna_window.worker.isRunning():
                QMessageBox.information(
                    self,
                    "Operation running",
                    "Wait for Midna" + chr(39) + "s Devotion to finish applying mods before closing.",
                )
                event.ignore()
                return
        if self._turbo is not None:
            if getattr(self._turbo, "remapped", False) and self._turbo.game_is_running():
                ans = QMessageBox.question(
                    self,
                    "Turbo A active",
                    "The game is still running with Turbo A active. Closing now disables Turbo A until you restart the game. Close anyway?",
                )
                if ans != QMessageBox.StandardButton.Yes:
                    event.ignore()
                    return
            try:
                self._turbo.stop()
            except Exception:
                pass
        self.tracker_page.close_overlays()
        self.multiworld_page.stop_client()
        super().closeEvent(event)


def main(argv=None) -> int:
    if sys.platform.startswith("linux") and not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "wayland;xcb"
    qt_argv = [sys.argv[0], *list(argv)] if argv is not None else sys.argv
    app = QApplication(qt_argv)
    print("Qt platform:", app.platformName(), flush=True)
    win = RandomizerWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
