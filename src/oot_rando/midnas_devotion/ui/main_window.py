"""Main PySide6 window for Midna's Devotion (standalone and embedded inside the OoT Randomizer).

Provides the 4-step mod management workflow, dual-theme rendering (Mozencaz Light
and Dark Araragi Midna), drag-and-drop archive preflighting, load-order management,
and asynchronous mod-merge execution via ``BuildWorker``.
"""
from __future__ import annotations

import os
import subprocess
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPoint, QSize, QThread, QTimer, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QIcon,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from oot_rando.midnas_devotion.core.config import (
    MANAGED_MOD_NAMES,
    AppConfig,
    CoreModEntry,
    SeedInfo,
    StandaloneMod,
    _norm_path_key,
    clean_subprocess_env,
    pretty_mod_name,
)
from oot_rando.paths import open_in_file_manager
from oot_rando.midnas_devotion.core.merger import BuildOptions, run_build
from oot_rando.midnas_devotion.core.preflight import (
    MOD_ARCHIVE_QT_FILTER,
    SUPPORTED_ARCHIVE_EXTS,
    ArchiveHandle,
    install_archive_to_dir,
    is_supported_archive_path,
    list_archive_variants,
    sanitize_mod_name,
)
from oot_rando.midnas_devotion.ui.midna_dance import MidnaDanceWidget
from oot_rando.midnas_devotion.ui.mod_files_dialog import ModFilesDialog
from oot_rando.midnas_devotion.ui.preflight_dialog import PreflightDialog
from oot_rando.midnas_devotion.ui.settings_dialog import (
    SettingsDialog,
    find_missing_creatable_folders,
    prompt_create_missing_folders,
)
from oot_rando.native_dialogs import ask_directory, ask_open_file
from oot_rando.midnas_devotion.ui.ui_theme import (
    MidnaInstructionsDialog,
    THEME_ARARAGI,
    THEME_MOZENCAZ,
    UiExperienceDialog,
    app_palette,
    app_stylesheet,
    central_stylesheet,
    status_color,
)


def _find_asset(filename: str) -> Optional[str]:
    """Resolve a bundled Midna UI asset file path, returning None if absent."""
    from oot_rando.midnas_devotion.launcher import resolve_asset
    resolved = resolve_asset(filename)
    return resolved if (resolved and os.path.isfile(resolved)) else None


def _find_app_icon() -> Optional[str]:
    """Locate the bundled application window icon (``icon.png``)."""
    return _find_asset("icon.png")


class BackdropWidget(QWidget):
    """Central widget painting either plain parchment or a cached, dimmed Midna artwork backdrop."""

    def __init__(self, image_path: Optional[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pixmap = QPixmap(image_path) if image_path and os.path.isfile(image_path) else QPixmap()
        self._scaled_cache: Optional[QPixmap] = None
        self._scaled_size: QSize = QSize()
        self._plain_mode: bool = False

    def set_plain_mode(self, plain: bool) -> None:
        """Switch between plain Mozencaz parchment and dimmed dark Midna artwork."""
        self._plain_mode = plain
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self.rect()
        if self._plain_mode:
            painter.fillRect(rect, QColor("#f2eee3"))
            super().paintEvent(event)
            return
        painter.fillRect(rect, QColor(16, 20, 26))
        if not self._pixmap.isNull() and rect.width() > 0 and rect.height() > 0:
            # Cache the smooth-scaled backdrop per viewport size to avoid rescaling on every hover repaint.
            if self._scaled_cache is None or self._scaled_size != rect.size():
                self._scaled_size = QSize(rect.size())
                self._scaled_cache = self._pixmap.scaled(
                    self._scaled_size,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            scaled = self._scaled_cache
            x = (rect.width() - scaled.width()) // 2
            y = (rect.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            painter.fillRect(rect, QColor(12, 16, 22, 112))
        super().paintEvent(event)


def _extract_archive_paths(mime_data) -> List[str]:
    """Extract supported local mod archive paths from a Qt drag-and-drop payload."""
    if not mime_data or not mime_data.hasUrls():
        return []
    paths: List[str] = []
    for url in mime_data.urls():
        if url.isLocalFile():
            p = url.toLocalFile()
            if is_supported_archive_path(p):
                paths.append(p)
    return paths


class DropZoneFrame(QFrame):
    """Dashed drag-and-drop card for .zip / .7z / .rar mod archives."""

    files_dropped = Signal(list)
    browse_clicked = Signal()

    IDLE_STYLE = (
        "QFrame#dropZone { background: rgba(22, 32, 44, 150); border: 2px dashed #4a6b8a; border-radius: 7px; }"
        "QFrame#dropZone:hover { background: rgba(31, 42, 54, 175); border-color: #64b5f6; }"
    )
    ACTIVE_STYLE = (
        "QFrame#dropZone { background: rgba(22, 51, 74, 180); border: 2px dashed #64b5f6; border-radius: 7px; }"
    )
    PLAIN_IDLE_STYLE = (
        "QFrame#dropZone { background: #f7f3ea; border: 2px dashed #cfc5ad; border-radius: 7px; }"
        "QFrame#dropZone:hover { background: #efe9db; border-color: #2f7a55; }"
    )
    PLAIN_ACTIVE_STYLE = (
        "QFrame#dropZone { background: #e4efe7; border: 2px dashed #2f7a55; border-radius: 7px; }"
    )

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._plain_mode: bool = False
        self._drag_active: bool = False
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setStyleSheet(self.IDLE_STYLE)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.title_lbl = QLabel("Drop any mod archive here to check & add")
        t_font = QFont()
        t_font.setBold(True)
        self.title_lbl.setFont(t_font)
        self.title_lbl.setStyleSheet("border: none; color: #e3f2fd;")

        self.sub_lbl = QLabel("Supports .zip, .7z, .rar, .tar.gz, .tar.xz, and .tar.zst (UI, models, BGM, etc.)")
        self.sub_lbl.setStyleSheet("border: none; color: #90a4ae; font-size: 11px;")

        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.sub_lbl)

        self.browse_btn = QPushButton("Browse File…")
        self.browse_btn.setMinimumHeight(32)
        self.browse_btn.clicked.connect(self.browse_clicked.emit)

        lay.addLayout(text_col, 1)
        lay.addWidget(self.browse_btn)

    def set_plain_mode(self, plain: bool) -> None:
        self._plain_mode = plain
        self.sub_lbl.setStyleSheet(
            "border: none; color: #6c766d; font-size: 11px;"
            if plain
            else "border: none; color: #90a4ae; font-size: 11px;"
        )
        self.set_drag_active(self._drag_active)

    def set_drag_active(self, active: bool) -> None:
        self._drag_active = active
        if self._plain_mode:
            self.setStyleSheet(self.PLAIN_ACTIVE_STYLE if active else self.PLAIN_IDLE_STYLE)
            if active:
                self.title_lbl.setText("Release to check mod compatibility!")
                self.title_lbl.setStyleSheet("border: none; color: #2f7a55;")
            else:
                self.title_lbl.setText("Drop any mod archive here to check & add")
                self.title_lbl.setStyleSheet("border: none; color: #1f2a24;")
            return
        self.setStyleSheet(self.ACTIVE_STYLE if active else self.IDLE_STYLE)
        if active:
            self.title_lbl.setText("Release to check mod compatibility!")
            self.title_lbl.setStyleSheet("border: none; color: #64b5f6;")
        else:
            self.title_lbl.setText("Drop any mod archive here to check & add")
            self.title_lbl.setStyleSheet("border: none; color: #e3f2fd;")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if _extract_archive_paths(event.mimeData()):
            self.set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if _extract_archive_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.set_drag_active(False)
        paths = _extract_archive_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)


class BuildWorker(QThread):
    """Background worker thread running ``core.merger.run_build`` without blocking the UI."""

    log_line = Signal(str)
    progress_val = Signal(int)
    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, cfg: AppConfig, opts: BuildOptions) -> None:
        super().__init__()
        self.cfg = cfg
        self.opts = opts

    def run(self) -> None:
        try:
            run_build(
                self.cfg,
                self.opts,
                log=lambda msg: self.log_line.emit(msg),
                progress=lambda pct: self.progress_val.emit(pct),
            )
            self.finished_ok.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


def _friendly_step_from_log(line: str) -> Optional[str]:
    """Translate numbered ``run_build`` log lines into user-facing progress captions."""
    s = line.strip()
    if s.startswith("1."):
        return "Setting up playable character…"
    if s.startswith("2."):
        return "Applying randomizer seed…"
    if s.startswith("3."):
        return "Merging UI, model & audio mods…"
    if s.startswith("4."):
        return "Applying NPC compatibility fixes…"
    if s.startswith("5."):
        return "Merging in-game text and hints…"
    if s.startswith("6."):
        return "Updating game memory table…"
    if s.startswith("7."):
        return "Syncing standalone mods…"
    if s.startswith("8."):
        return "Auto-merging shared BGM / audio tables…"
    if s.startswith("Done!"):
        return "All done — your mod setup is ready!"
    return None


def _friendly_seed_label(seed: SeedInfo, is_newest: bool) -> str:
    """Format a ``SeedInfo`` entry for the Step 1 dropdown with timestamp and newest badge."""
    ts = datetime.fromtimestamp(seed.mtime).strftime("%b %d, %H:%M")
    short_id = seed.name.replace("OoT_Randomizer_", "Seed ")
    prefix = "★ Newest · " if is_newest else ""
    return f"{prefix}{short_id}   ({ts})"


def _make_step_card(step_num: int, title: str, subtitle: str) -> Tuple[QFrame, QVBoxLayout]:
    """Create a numbered step card container with themeable badge, heading, divider, and body layout."""
    card = QFrame()
    card.setObjectName(f"stepCard{step_num}")
    card.setStyleSheet(
        f"QFrame#stepCard{step_num} {{ "
        "background: rgba(26, 30, 38, 150); border: 1px solid #3a3a3a; border-radius: 8px; }"
    )
    outer = QVBoxLayout(card)
    outer.setContentsMargins(14, 12, 14, 12)
    outer.setSpacing(10)

    hdr = QHBoxLayout()
    hdr.setSpacing(10)

    badge = QLabel(f"STEP {step_num}")
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setStyleSheet(
        "background: rgba(21, 101, 192, 195); color: #ffffff; font-weight: bold; font-size: 11px; "
        "padding: 4px 9px; border-radius: 4px; border: none;"
    )
    badge.setFixedHeight(24)

    text_col = QVBoxLayout()
    text_col.setSpacing(1)
    title_lbl = QLabel(title)
    tf = QFont()
    tf.setPointSize(11)
    tf.setBold(True)
    title_lbl.setFont(tf)
    title_lbl.setStyleSheet("border: none; color: #f5f5f5;")

    sub_lbl = QLabel(subtitle)
    sub_lbl.setStyleSheet("border: none; color: #9e9e9e; font-size: 11px;")
    sub_lbl.setWordWrap(True)

    text_col.addWidget(title_lbl)
    text_col.addWidget(sub_lbl)

    hdr.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
    hdr.addLayout(text_col, 1)
    outer.addLayout(hdr)

    sep = QFrame()
    sep.setFrameShape(QFrame.Shape.HLine)
    sep.setStyleSheet("background: #333333; max-height: 1px; border: none;")
    outer.addWidget(sep)

    body = QVBoxLayout()
    body.setSpacing(8)
    card.setMinimumWidth(0)
    card._step_num = step_num  # type: ignore[attr-defined]
    card._step_badge = badge  # type: ignore[attr-defined]
    card._step_title = title_lbl  # type: ignore[attr-defined]
    card._step_sub = sub_lbl  # type: ignore[attr-defined]
    card._step_sep = sep  # type: ignore[attr-defined]
    outer.addLayout(body, 1)
    return card, body


class MainWindow(QMainWindow):
    """Primary Midna's Devotion interface supporting both Mozencaz Light and Dark Araragi themes."""

    def __init__(self, cfg: AppConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self.seeds: List[SeedInfo] = []
        self.standalone_mods: List[StandaloneMod] = []
        self.char_mods: List[CoreModEntry] = []
        self.library_visual_mods: List[CoreModEntry] = []
        self.worker: Optional[BuildWorker] = None
        self._pending_refresh: bool = False
        self._ui_ready: bool = False
        self._initial_restored: bool = False
        self._status_tone: str = "neutral"
        self._step_cards: List[QFrame] = []
        self._section_labels: List[QLabel] = []
        self._theme_change_callback = None

        self.setWindowTitle("Midna's Devotion — Ocarina of Time Mod Manager & Merger (for Longshot + Mozencaz's Randomizer)")
        icon_path = _find_app_icon()
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))

        self.resize(1220, 840)
        self.setAcceptDrops(True)
        self._build_ui()
        self.apply_ui_theme(self.cfg.effective_ui_theme, persist=False)
        self._onboarding_running: bool = False
        self._onboarding_scheduled: bool = False
        self._migration_notice_shown: bool = False
        self._initial_setup_prompted: bool = False
        self._relocation_prompted: bool = False
        self.refresh_all()

        if not getattr(self.cfg, "embedded_in_randomizer", False):
            self.schedule_startup_onboarding(delay_ms=200)

    def _build_ui(self) -> None:
        self._mod_enabled: Dict[str, bool] = {}
        self._mod_order: List[str] = []
        self._context_mod_name: Optional[str] = None
        self._active_preset_name: str = str(self.cfg.saved_state.get("active_preset_name") or "")
        self._active_out_preset_name: str = str(self.cfg.saved_state.get("active_out_preset_name") or "")
        self._relocation_prompted_keys: set[str] = set()
        self._missing_folders_checked_sig: Optional[tuple] = None
        self._last_merged_sig: Optional[tuple] = None

        central = BackdropWidget(_find_asset("backdrop.png"))
        self.central_widget = central
        central.setObjectName("backdropCentral")
        self.setCentralWidget(central)

        outer_root = QVBoxLayout(central)
        outer_root.setContentsMargins(0, 0, 0, 0)
        outer_root.setSpacing(0)

        self._view_stack = QStackedWidget()
        self._view_stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        outer_root.addWidget(self._view_stack)

        self._main_page = QWidget()
        self._main_page.setObjectName("midnaMainPage")
        self._main_page.setStyleSheet("QWidget#midnaMainPage { background: transparent; }")
        root = QVBoxLayout(self._main_page)
        self._main_root_layout = root
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(8)

        # --- 1. COMPACT 2-ROW HEADER (Loadouts + Target Setup) ---
        top_frame = QFrame()
        self.top_frame = top_frame
        top_frame.setObjectName("topBar")
        top_frame.setMinimumWidth(0)
        top_vbox = QVBoxLayout(top_frame)
        top_vbox.setContentsMargins(12, 8, 12, 8)
        top_vbox.setSpacing(7)

        # Row 1: Loadouts & Quick Actions
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(6)

        self._loadouts_hdr_lbl = QLabel("MOD LOADOUTS:")
        self._loadouts_hdr_lbl.setToolTip("Quick-switch saved combinations of Playable Character, enabled mods, and priority order.")
        self._section_labels.append(self._loadouts_hdr_lbl)
        row1.addWidget(self._loadouts_hdr_lbl)

        self._loadout_pills_host = QWidget()
        self._loadout_pills_host.setStyleSheet("background: transparent;")
        self._loadout_pills_lay = QHBoxLayout(self._loadout_pills_host)
        self._loadout_pills_lay.setContentsMargins(0, 0, 0, 0)
        self._loadout_pills_lay.setSpacing(5)
        row1.addWidget(self._loadout_pills_host)

        self._btn_update_loadout = QPushButton("Save")
        self._btn_update_loadout.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_update_loadout.setToolTip("Update the active loadout with your current character and enabled mods.")
        self._btn_update_loadout.clicked.connect(self._save_or_update_active_loadout)
        row1.addWidget(self._btn_update_loadout)

        self._btn_new_loadout = QPushButton("+ New Loadout…")
        self._btn_new_loadout.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_new_loadout.setToolTip("Save your current character and enabled mods as a reusable loadout button.")
        self._btn_new_loadout.clicked.connect(self._prompt_new_loadout)
        row1.addWidget(self._btn_new_loadout)

        self.btn_presets = QPushButton("Manage ▾")
        self.btn_presets.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_presets.setToolTip("Apply, save, or delete saved mod loadouts.")
        self.btn_presets.clicked.connect(self._open_presets_menu)
        row1.addWidget(self.btn_presets)

        row1.addStretch(1)

        self._btn_add_mod_unified = QPushButton("+ Add Mod ▾")
        self._btn_add_mod_unified.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_add_mod_unified.setToolTip("Install a .zip/.7z/.rar mod archive, link a mod folder, or add a playable character.")
        self._btn_add_mod_unified.clicked.connect(self._open_unified_add_menu)
        row1.addWidget(self._btn_add_mod_unified)

        self.out_folders_btn = QPushButton("Out Folders ▾")
        self.out_folders_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.out_folders_btn.setToolTip("Switch output targets (Live Game, Sandbox, or Custom Output Folder) and save/apply Out Folder Loadouts.")
        self.out_folders_btn.clicked.connect(self._open_out_folders_menu)
        row1.addWidget(self.out_folders_btn)

        self.folders_btn = QPushButton("Folders ▾")
        self.folders_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folders_btn.setToolTip("Open UserModLibrary, ArchivedSeeds, staged_for_generation, Merged_Zelda_Rando, or active output folder.")
        self.folders_btn.clicked.connect(self._open_quick_folders_menu)
        row1.addWidget(self.folders_btn)

        self.ui_style_btn = QPushButton("Theme")
        self.ui_style_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ui_style_btn.setToolTip("Switch Midna tab between Dark Midna and Mozencaz Light.")
        self.ui_style_btn.clicked.connect(self._open_ui_style_picker)
        row1.addWidget(self.ui_style_btn)

        self.instructions_btn = QPushButton("Guide")
        self.instructions_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.instructions_btn.setToolTip("How Midna weaves playable characters, randomizer seeds, and mods together.")
        self.instructions_btn.clicked.connect(self._open_instructions)
        row1.addWidget(self.instructions_btn)
        top_vbox.addLayout(row1)

        hdr_div = QFrame()
        self._hdr_div = hdr_div
        hdr_div.setFixedHeight(1)
        top_vbox.addWidget(hdr_div)

        # Row 2: Playable Character + Active Randomizer Seed + Keep Rando Logo
        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(6)

        char_lbl = QLabel("1. Character:")
        char_lbl.setToolTip("Step 1: Choose Vanilla Link or a Playable Character mod to weave as your base model layer.")
        self._section_labels.append(char_lbl)
        row2.addWidget(char_lbl)

        self.char_combo = QComboBox()
        self.char_combo.setMinimumWidth(150)
        self.char_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.char_combo.setMinimumContentsLength(14)
        self.char_combo.setMinimumHeight(28)
        self.char_combo.currentIndexChanged.connect(self._on_step1_changed)
        row2.addWidget(self.char_combo, 2)

        self.btn_add_char = QPushButton("+")
        self.btn_add_char.setFixedSize(28, 28)
        self.btn_add_char.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_char.setToolTip("Import a Playable Character archive (.zip/.7z/.rar) or link a character mod folder.")
        self.btn_add_char.clicked.connect(self._show_add_char_menu)
        row2.addWidget(self.btn_add_char)

        self.btn_rm_char = QPushButton("✕")
        self.btn_rm_char.setFixedSize(28, 28)
        self.btn_rm_char.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rm_char.setToolTip("Remove or unlink the selected custom Playable Character mod.")
        self.btn_rm_char.clicked.connect(self._remove_selected_char_mod)
        row2.addWidget(self.btn_rm_char)

        row2.addSpacing(8)

        seed_lbl = QLabel("2. Active Seed:")
        seed_lbl.setToolTip("Step 2: Choose the Randomizer seed (or Party run) to protect and weave with your mods.")
        self._section_labels.append(seed_lbl)
        row2.addWidget(seed_lbl)

        self.seed_combo = QComboBox()
        self.seed_combo.setMinimumWidth(180)
        self.seed_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.seed_combo.setMinimumContentsLength(18)
        self.seed_combo.setMinimumHeight(28)
        self.seed_combo.currentIndexChanged.connect(self._on_step1_changed)
        row2.addWidget(self.seed_combo, 3)

        self.btn_add_seed = QPushButton("Browse…")
        self.btn_add_seed.setMinimumHeight(28)
        self.btn_add_seed.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_seed.setToolTip("Select a Randomizer seed folder from disk.")
        self.btn_add_seed.clicked.connect(self._browse_seed_folder)
        row2.addWidget(self.btn_add_seed)

        self.btn_manage_seeds = QPushButton("Seeds ▾")
        self.btn_manage_seeds.setMinimumHeight(28)
        self.btn_manage_seeds.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manage_seeds.setToolTip("Open, unlink, archive, or clean up loose non-party randomizer seeds safely.")
        self.btn_manage_seeds.clicked.connect(self._open_seed_manage_menu)
        row2.addWidget(self.btn_manage_seeds)

        row2.addSpacing(8)

        self.cb_prefer_rando_logo = QCheckBox("Keep Rando Title Logo")
        self.cb_prefer_rando_logo.setToolTip("Preserve the OoT Randomizer title screen logo when UI mods also edit title textures.")
        self.cb_prefer_rando_logo.toggled.connect(self._on_logo_pref_toggled)
        row2.addWidget(self.cb_prefer_rando_logo)

        top_vbox.addLayout(row2)
        root.addWidget(top_frame)

        # --- 2. PARTY SWITCH RE-MERGE BANNER ---
        self._party_stage_dir = ""
        self.party_banner = QFrame()
        self.party_banner.setObjectName("partyBanner")
        self.party_banner.setStyleSheet(
            "QFrame#partyBanner { background: rgba(20, 44, 52, 210); border: 1px solid #26c6da; border-radius: 6px; }"
        )
        pb_lay = QHBoxLayout(self.party_banner)
        pb_lay.setContentsMargins(12, 6, 12, 6)
        pb_lay.setSpacing(10)
        self.party_banner_lbl = QLabel("")
        self.party_banner_lbl.setWordWrap(True)
        self.party_banner_lbl.setStyleSheet("border: none; background: transparent; color: #e0f7fa; font-weight: bold;")
        self.party_banner_merge_btn = QPushButton("Merge Active Party Seed Now")
        self.party_banner_merge_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.party_banner_merge_btn.setStyleSheet(
            "QPushButton { background: #00838f; color: #ffffff; border: 1px solid #4dd0e1; border-radius: 5px; padding: 4px 12px; font-weight: bold; }"
            "QPushButton:hover { background: #0097a7; }"
        )
        self.party_banner_merge_btn.clicked.connect(self._on_party_banner_remerge)
        self.party_banner_dismiss_btn = QPushButton("Dismiss")
        self.party_banner_dismiss_btn.clicked.connect(lambda: self.party_banner.setVisible(False))
        pb_lay.addWidget(self.party_banner_lbl, 1)
        pb_lay.addWidget(self.party_banner_merge_btn)
        pb_lay.addWidget(self.party_banner_dismiss_btn)
        self.party_banner.setVisible(False)
        root.addWidget(self.party_banner)

        # --- 3. SINGLE-LINE AUTO-GUARD & CONFLICT BAR ---
        self.overlap_card = QFrame()
        self.overlap_card.setObjectName("autoGuardBar")
        ov_lay = QHBoxLayout(self.overlap_card)
        ov_lay.setContentsMargins(12, 6, 10, 6)
        ov_lay.setSpacing(10)

        self.overlap_title = QLabel()
        ov_font = QFont()
        ov_font.setBold(True)
        self.overlap_title.setFont(ov_font)
        ov_lay.addWidget(self.overlap_title)

        self.overlap_detail = QLabel()
        self.overlap_detail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        ov_lay.addWidget(self.overlap_detail, 1)

        self.btn_overlap_inspector = QPushButton("Inspect Overlaps & Conflicts…")
        self.btn_overlap_inspector.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_overlap_inspector.setToolTip("View every shared file across enabled mods and see which mod wins priority.")
        self.btn_overlap_inspector.clicked.connect(self._open_overlap_inspector)
        ov_lay.addWidget(self.btn_overlap_inspector)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setToolTip("Rescan mod folders, seeds, and library on disk.")
        self._refresh_btn.clicked.connect(self.refresh_all)
        ov_lay.addWidget(self._refresh_btn)
        root.addWidget(self.overlap_card)

        # --- 4. TWO-TIER VERTICAL MOD WORKSPACE (ACTIVE BUILD + INACTIVE LIBRARY) ---
        work_split = QSplitter(Qt.Orientation.Vertical)
        work_split.setChildrenCollapsible(False)

        # Tier A: ACTIVE IN THIS BUILD
        active_panel = QFrame()
        self._active_panel = active_panel
        active_panel.setObjectName("activeBuildPanel")
        ap_lay = QVBoxLayout(active_panel)
        ap_lay.setContentsMargins(12, 8, 12, 8)
        ap_lay.setSpacing(6)

        ap_hdr = QHBoxLayout()
        ap_hdr.setSpacing(6)
        self._active_hdr_lbl = QLabel("3. ACTIVE IN THIS BUILD")
        self._active_hdr_lbl.setToolTip("Step 3: Mods enabled for your next merge. Lower items override higher items when two mods touch the same non-mergeable file.")
        self._section_labels.append(self._active_hdr_lbl)
        ap_hdr.addWidget(self._active_hdr_lbl)

        self._active_sub_lbl = QLabel("Top → bottom load order (lower wins shared files · UI/Mals/RESTBL/BARS auto-merged)")
        ap_hdr.addWidget(self._active_sub_lbl)
        ap_hdr.addStretch(1)

        self.btn_move_up = QPushButton("▲")
        self.btn_move_up.setFixedWidth(28)
        self.btn_move_up.setToolTip("Move selected mod up (lower override priority).")
        self.btn_move_up.clicked.connect(lambda: self._move_selected_mod(-1))

        self.btn_move_dn = QPushButton("▼")
        self.btn_move_dn.setFixedWidth(28)
        self.btn_move_dn.setToolTip("Move selected mod down (higher override priority).")
        self.btn_move_dn.clicked.connect(lambda: self._move_selected_mod(+1))

        self.btn_inspect_mod = QPushButton("Inspect Files…")
        self.btn_inspect_mod.setToolTip("View all files inside the selected mod.")
        self.btn_inspect_mod.clicked.connect(self._inspect_selected_mod)

        self.btn_open_mod = QPushButton("Folder")
        self.btn_open_mod.setToolTip("Open the selected mod folder in your file manager.")
        self.btn_open_mod.clicked.connect(self._open_selected_mod_folder)

        self.btn_rename_mod = QPushButton("Rename…")
        self.btn_rename_mod.setToolTip("Rename the selected mod.")
        self.btn_rename_mod.clicked.connect(self._rename_selected_mod)

        self.btn_delete_mod = QPushButton("Remove")
        self.btn_delete_mod.setToolTip("Unlink mod from list or delete a staged mod copy.")
        self.btn_delete_mod.clicked.connect(self._delete_selected_mod)

        for b in (self.btn_move_up, self.btn_move_dn, self.btn_inspect_mod, self.btn_open_mod, self.btn_rename_mod, self.btn_delete_mod):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            ap_hdr.addWidget(b)
        ap_lay.addLayout(ap_hdr)

        self.mod_list = QListWidget()
        self.mod_list.setMinimumHeight(135)
        self.mod_list.viewport().setAutoFillBackground(False)
        self.mod_list.viewport().setStyleSheet("background: transparent;")
        self.mod_list.setSpacing(4)
        self.mod_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mod_list.customContextMenuRequested.connect(self._show_mod_context_menu)
        self.mod_list.currentItemChanged.connect(self._on_active_selection_changed)
        ap_lay.addWidget(self.mod_list, 1)

        self._protected_seed_bar = QFrame()
        self._protected_seed_bar.setObjectName("protectedSeedBar")
        ps_lay = QHBoxLayout(self._protected_seed_bar)
        ps_lay.setContentsMargins(10, 5, 10, 5)
        ps_lay.setSpacing(8)
        self._protected_seed_lbl = QLabel("🔒 Protected Base Seed Logic, Actors & Item Placements Always Preserved")
        ps_lay.addWidget(self._protected_seed_lbl, 1)
        ap_lay.addWidget(self._protected_seed_bar)
        work_split.addWidget(active_panel)

        # Tier B: LIBRARY — NOT IN EFFECT
        lib_panel = QFrame()
        self._lib_panel = lib_panel
        lib_panel.setObjectName("libraryPanel")
        lp_lay = QVBoxLayout(lib_panel)
        lp_lay.setContentsMargins(12, 7, 12, 8)
        lp_lay.setSpacing(5)

        lp_hdr = QHBoxLayout()
        lp_hdr.setSpacing(6)
        self._lib_hdr_lbl = QLabel("LIBRARY — NOT IN EFFECT")
        self._section_labels.append(self._lib_hdr_lbl)
        lp_hdr.addWidget(self._lib_hdr_lbl)

        self._lib_sub_lbl = QLabel("Click [+ Enable] or drop a .zip / .7z / .rar / .tar.* archive anywhere")
        lp_hdr.addWidget(self._lib_sub_lbl)
        lp_hdr.addStretch(1)

        self.btn_add_lib_vis = QPushButton("+ Enable Selected")
        self.btn_add_lib_vis.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_lib_vis.clicked.connect(self._add_selected_library_visuals)
        lp_hdr.addWidget(self.btn_add_lib_vis)

        self.btn_preflight_arc = QPushButton("Check Archive…")
        self.btn_preflight_arc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_preflight_arc.setToolTip("Inspect a .zip, .7z, .rar, or .tar.* archive for compatibility, RESTBL sizes, and overlaps before installing.")
        self.btn_preflight_arc.clicked.connect(self._browse_and_preflight)
        lp_hdr.addWidget(self.btn_preflight_arc)

        self.btn_import_vis_arc = QPushButton("+ Import Archive…")
        self.btn_import_vis_arc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_vis_arc.setToolTip("Extract a .zip, .7z, .rar, or .tar.* mod archive and enable it directly.")
        self.btn_import_vis_arc.clicked.connect(self._import_visual_archive_to_list)
        lp_hdr.addWidget(self.btn_import_vis_arc)

        self.btn_link_vis_dir = QPushButton("+ Link Folder…")
        self.btn_link_vis_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_link_vis_dir.setToolTip("Link an unzipped mod folder from disk.")
        self.btn_link_vis_dir.clicked.connect(self._link_visual_folder_to_list)
        lp_hdr.addWidget(self.btn_link_vis_dir)
        lp_lay.addLayout(lp_hdr)

        self.visual_lib_list = QListWidget()
        self.visual_lib_list.setMinimumHeight(72)
        self.visual_lib_list.viewport().setAutoFillBackground(False)
        self.visual_lib_list.viewport().setStyleSheet("background: transparent;")
        self.visual_lib_list.setSpacing(3)
        self.visual_lib_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.visual_lib_list.itemDoubleClicked.connect(self._on_library_item_double_clicked)
        self.visual_lib_list.itemSelectionChanged.connect(self._update_visual_picker_buttons)
        lp_lay.addWidget(self.visual_lib_list, 1)
        work_split.addWidget(lib_panel)

        work_split.setStretchFactor(0, 7)
        work_split.setStretchFactor(1, 3)
        work_split.setSizes([340, 145])
        root.addWidget(work_split, 1)

        # Keep drop_zone instantiated (hidden) for compatibility while MainWindow accepts drops anywhere
        self.drop_zone = DropZoneFrame()
        self.drop_zone.setVisible(False)
        self.drop_zone.files_dropped.connect(self._handle_dropped_archives)
        self.drop_zone.browse_clicked.connect(self._browse_and_preflight)

        # Collapsible technical log drawer (shown only when Log ▾ is clicked)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("monospace", 9))
        self.log_view.setFixedHeight(120)
        self.log_view.setVisible(False)
        root.addWidget(self.log_view)

        # --- 5. COMPACT BOTTOM FOOTER STRIP ---
        footer = QFrame()
        self._footer_frame = footer
        footer.setObjectName("studioFooter")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(10, 7, 10, 7)
        f_lay.setSpacing(8)

        # Segmented [Live Mode | Sandbox | Custom Out] buttons + visible Output Target path
        self._live_mode_btn = QPushButton("● Live Mode")
        self._live_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._live_mode_btn.setToolTip("Write merged build directly into your active Longshot mods/ folder.")
        self._live_mode_btn.clicked.connect(self._activate_standard_live_mode)
        f_lay.addWidget(self._live_mode_btn)

        self._sandbox_mode_btn = QPushButton("🧪 Sandbox")
        self._sandbox_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sandbox_mode_btn.setToolTip("Test-merge safely into a preview workspace folder without touching your live game.")
        self._sandbox_mode_btn.clicked.connect(lambda: self._set_sandbox_mode(True))
        f_lay.addWidget(self._sandbox_mode_btn)

        self._custom_out_btn = QPushButton("📁 Custom Out")
        self._custom_out_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._custom_out_btn.setToolTip("Build into a custom output folder or saved Out Folder Loadout without modifying your main live mods/ folder.")
        self._custom_out_btn.clicked.connect(self._open_out_folders_menu)
        f_lay.addWidget(self._custom_out_btn)

        # Hidden compatibility labels/buttons referenced by legacy helpers
        self.mode_badge = QLabel()
        self.mode_badge.setVisible(False)
        self.mode_btn = QPushButton()
        self.mode_btn.setVisible(False)
        self.mode_btn.clicked.connect(self._toggle_mode)
        self.summary_label = QLabel()
        self.summary_label.setVisible(False)

        status_col = QVBoxLayout()
        status_col.setContentsMargins(2, 0, 2, 0)
        status_col.setSpacing(1)
        self.status_lbl = QLabel("Ready — choose your mods above, then click MERGE NOW.")
        self.status_lbl.setMinimumWidth(0)
        self.status_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        status_col.addWidget(self.status_lbl)

        self.path_label = QLabel("Output: (not set)")
        self.path_label.setMinimumWidth(0)
        self.path_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status_col.addWidget(self.path_label)
        f_lay.addLayout(status_col, 1)

        self.log_toggle_btn = QPushButton("Log ▾")
        self.log_toggle_btn.setCheckable(True)
        self.log_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_toggle_btn.setToolTip("Show or hide technical merge log.")
        self.log_toggle_btn.toggled.connect(self._toggle_log_view)
        f_lay.addWidget(self.log_toggle_btn)

        self.settings_btn = QPushButton("⚙ Paths")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setToolTip("Configure Longshot, RomFS, Mods, and Library folder paths.")
        self.settings_btn.clicked.connect(self._open_settings)
        f_lay.addWidget(self.settings_btn)

        self._open_dir_btn = QPushButton("Out Folder")
        self._open_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_dir_btn.setToolTip("Open the currently active output folder (Live, Sandbox, or Custom Out) in your file manager.")
        self._open_dir_btn.clicked.connect(self._open_target_dir)
        f_lay.addWidget(self._open_dir_btn)

        self.launch_btn = QPushButton("▶ Play")
        self.launch_btn.setMinimumHeight(36)
        self.launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.launch_btn.setToolTip("Launch Longshot.")
        self.launch_btn.clicked.connect(self._launch_longshot)
        f_lay.addWidget(self.launch_btn)

        self.build_btn = QPushButton("● MERGE NOW")
        self.build_btn.setMinimumHeight(36)
        self.build_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.build_btn.setToolTip("Weave your selected Character, Randomizer Seed, and Active Mods into the target folder.")
        self.build_btn.clicked.connect(self._start_build)
        f_lay.addWidget(self.build_btn)

        root.addWidget(footer)

        self._build_page = self._create_build_progress_page()
        self._view_stack.addWidget(self._main_page)
        self._view_stack.addWidget(self._build_page)
        self._view_stack.setCurrentWidget(self._main_page)
        self._compact_mode = False
        self._ui_ready = True
        self._update_mode_ui()
        self._update_mod_action_buttons()

    def _create_build_progress_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("midnaBuildPage")
        page.setStyleSheet("QWidget#midnaBuildPage { background: transparent; }")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        center_row = QHBoxLayout()
        center_row.addStretch(1)

        self._build_card = QFrame()
        self._build_card.setObjectName("buildStageCard")
        self._build_card.setMinimumWidth(0)
        self._build_card.setMaximumWidth(860)
        self._build_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        card_lay = QVBoxLayout(self._build_card)
        card_lay.setContentsMargins(40, 32, 40, 32)
        card_lay.setSpacing(16)

        self.midna_dancer = MidnaDanceWidget(size=280)
        card_lay.addWidget(self.midna_dancer, 0, Qt.AlignmentFlag.AlignHCenter)

        self._build_mode_pill = QLabel()
        self._build_mode_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_lay.addWidget(self._build_mode_pill, 0, Qt.AlignmentFlag.AlignHCenter)

        self._build_title_lbl = QLabel("Weaving Your Mods Together…")
        self._build_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._build_title_lbl.setWordWrap(True)
        card_lay.addWidget(self._build_title_lbl)

        self._build_step_lbl = QLabel("Preparing build…")
        self._build_step_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._build_step_lbl.setWordWrap(True)
        card_lay.addWidget(self._build_step_lbl)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setFixedHeight(28)
        card_lay.addWidget(self.progress)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        self._build_log_toggle = QPushButton("Show Technical Log ▾")
        self._build_log_toggle.setCheckable(True)
        self._build_log_toggle.toggled.connect(self._toggle_build_log_view)
        ctrl_row.addStretch(1)
        ctrl_row.addWidget(self._build_log_toggle)

        self._build_back_btn = QPushButton("← Back to Mod Manager")
        self._build_back_btn.setVisible(False)
        self._build_back_btn.clicked.connect(self._return_from_build_view)
        ctrl_row.addWidget(self._build_back_btn)
        ctrl_row.addStretch(1)
        card_lay.addLayout(ctrl_row)

        self._build_log_view = QPlainTextEdit()
        self._build_log_view.setReadOnly(True)
        self._build_log_view.setFont(QFont("monospace", 9))
        self._build_log_view.setFixedHeight(220)
        self._build_log_view.setVisible(False)
        card_lay.addWidget(self._build_log_view)

        center_row.addWidget(self._build_card, 1)
        center_row.addStretch(1)
        outer.addLayout(center_row)
        outer.addStretch(1)
        return page

    def _toggle_build_log_view(self, checked: bool) -> None:
        self._build_log_view.setVisible(checked)
        self._build_log_toggle.setText("Hide Technical Log ▴" if checked else "Show Technical Log ▾")

    def _quick_folder_targets(self):
        from oot_rando.paths import data_dir

        target_mods = getattr(self.cfg, "target_mods_dir", "") or ""
        live_mods = getattr(self.cfg, "live_mods_dir", "") or ""
        active_mods = target_mods if (target_mods and os.path.isdir(target_mods)) else (live_mods or target_mods)

        merged_dir = ""
        for base_dir in (target_mods, live_mods):
            if base_dir:
                cand = os.path.join(base_dir, "Merged_Zelda_Rando")
                if os.path.isdir(cand):
                    merged_dir = cand
                    break
        if not merged_dir and active_mods:
            merged_dir = os.path.join(active_mods, "Merged_Zelda_Rando")

        stage_dir = self._party_stage_dir or getattr(self.cfg, "staged_mods_dir", "") or str(data_dir() / "staged_for_generation")
        return [
            ("UserModLibrary", getattr(self.cfg, "backup_dir", "") or "", True),
            ("ArchivedSeeds", getattr(self.cfg, "uninstalled_seeds_dir", "") or "", True),
            ("staged_for_generation", stage_dir, True),
            ("Merged_Zelda_Rando", merged_dir, False),
            ("Active mods/ Folder", active_mods, True),
        ]

    def _open_quick_folders_menu(self) -> None:
        """Show one-click folder shortcuts using the cross-platform file manager opener."""
        import importlib
        from oot_rando.paths import open_in_file_manager
        qtw = importlib.import_module(type(self.folders_btn).__module__)
        menu = qtw.QMenu(self)
        for label, path_str, create_if_missing in self._quick_folder_targets():
            act = menu.addAction(label)
            if not path_str:
                act.setEnabled(False)
                continue
            exists = os.path.isdir(path_str)
            if not exists and not create_if_missing:
                act.setText(label + " (not created yet)")
                act.setEnabled(False)
                continue
            def _open_target(_checked=False, p=path_str, make=create_if_missing, lbl=label):
                try:
                    if make:
                        os.makedirs(p, exist_ok=True)
                    open_in_file_manager(p)
                except Exception as exc:
                    self.status_lbl.setText("Could not open " + lbl + ": " + str(exc))
            act.triggered.connect(_open_target)
        menu.exec(self.folders_btn.mapToGlobal(self.folders_btn.rect().bottomLeft()))

    def set_party_banner(
        self,
        message: str,
        *,
        show_remerge: bool = True,
        party_name: str = "",
        stage_dir: str = "",
    ) -> None:
        """Show or hide the party-switch re-merge banner inside the Midna tab."""
        if stage_dir:
            self._party_stage_dir = stage_dir
        msg = (message or "").strip()
        if not msg:
            self.party_banner.setVisible(False)
            return
        prefix = ("Party " + party_name + ": ") if party_name else ""
        self.party_banner_lbl.setText(prefix + msg)
        self.party_banner_merge_btn.setVisible(bool(show_remerge))
        self.party_banner.setVisible(True)

    def _on_party_banner_remerge(self) -> None:
        """Trigger a one-click re-apply & merge for the currently active party seed."""
        self.party_banner.setVisible(False)
        self.refresh_all()
        self._start_build()

    def _return_from_build_view(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        self.midna_dancer.set_state("idle")
        self.midna_dancer.stop()
        self._view_stack.setCurrentWidget(self._main_page)

    def _style_build_mode_pill(self, plain: bool) -> None:
        """Style the build-progress mode pill for Sandbox or Live mode in the active theme."""
        if not hasattr(self, "_build_mode_pill"):
            return
        if self.cfg.sandbox_mode:
            self._build_mode_pill.setText("TEST MODE · Safe Preview")
            self._build_mode_pill.setStyleSheet(
                "font-weight: bold; font-size: 11px; padding: 3px 10px; border-radius: 10px; "
                "background: #f8eecf; border: 1px solid #d5a62b; color: #7a520b;"
                if plain
                else "font-weight: bold; font-size: 11px; padding: 3px 10px; border-radius: 10px; "
                "background: rgba(58, 36, 9, 185); border: 1px solid #ef6c00; color: #ffcc80;"
            )
        else:
            self._build_mode_pill.setText("LIVE MODE · Applying to Game")
            self._build_mode_pill.setStyleSheet(
                "font-weight: bold; font-size: 11px; padding: 3px 10px; border-radius: 10px; "
                "background: #e4efe7; border: 1px solid #2f7a55; color: #1f5c3e;"
                if plain
                else "font-weight: bold; font-size: 11px; padding: 3px 10px; border-radius: 10px; "
                "background: rgba(20, 62, 38, 185); border: 1px solid #43a047; color: #a5d6a7;"
            )

    def _style_build_page(self, plain: bool, compact: bool) -> None:
        """Apply light or dark styling to the full-page build progress overlay."""
        if not hasattr(self, "_build_card"):
            return
        self._style_build_mode_pill(plain)
        title_fs = "16px" if compact else "20px"
        step_fs = "11px" if compact else "13px"
        if plain:
            self._build_card.setStyleSheet(
                "QFrame#buildStageCard { background: #fffdf8; border: 1px solid #d5ccb7; border-radius: 12px; }"
            )
            self._build_title_lbl.setStyleSheet(
                f"border: none; background: transparent; color: #1f2a24; font-size: {title_fs}; font-weight: bold;"
            )
            self._build_step_lbl.setStyleSheet(
                f"border: none; background: transparent; color: #4c5850; font-size: {step_fs};"
            )
            self._build_back_btn.setStyleSheet(
                "QPushButton { background: #2f5f8f; color: #ffffff; font-weight: bold; "
                "border: 1px solid #254c73; border-radius: 5px; padding: 6px 14px; }"
                "QPushButton:hover { background: #27517a; }"
            )
        else:
            self._build_card.setStyleSheet(
                "QFrame#buildStageCard { background: rgba(16, 22, 32, 185); border: 1px solid #3f5872; border-radius: 14px; }"
            )
            self._build_title_lbl.setStyleSheet(
                f"border: none; background: transparent; color: #f0f6fc; font-size: {title_fs}; font-weight: bold;"
            )
            self._build_step_lbl.setStyleSheet(
                f"border: none; background: transparent; color: #90caf9; font-size: {step_fs};"
            )
            self._build_back_btn.setStyleSheet(
                "QPushButton { background: rgba(25, 118, 210, 220); color: #ffffff; font-weight: bold; "
                "border: 1px solid #64b5f6; border-radius: 5px; padding: 6px 14px; }"
                "QPushButton:hover { background: rgba(33, 150, 243, 235); }"
            )

    def _is_plain_ui(self) -> bool:
        if hasattr(self, "_plain_ui"):
            return bool(self._plain_ui)
        return self.cfg.effective_ui_theme == THEME_MOZENCAZ

    def set_theme_change_callback(self, callback) -> None:
        self._theme_change_callback = callback

    def _set_status_style(self, tone: str) -> None:
        self._status_tone = tone
        color = status_color(self._is_plain_ui(), tone)
        self.status_lbl.setStyleSheet(f"border: none; font-weight: bold; color: {color};")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not getattr(self, "_ui_ready", False):
            return
        w = self.width()
        want_compact = self._compact_mode
        if not self._compact_mode and w < 990:
            want_compact = True
        elif self._compact_mode and w > 1030:
            want_compact = False
        if want_compact != self._compact_mode:
            self._compact_mode = want_compact
            self.apply_ui_theme(self.cfg.effective_ui_theme, persist=False, notify=False)

    def _refresh_responsive_labels(self) -> None:
        if not getattr(self, "_ui_ready", False):
            return
        compact = getattr(self, "_compact_mode", False)
        self.btn_inspect_mod.setText("Inspect" if compact else "Inspect Files…")
        self.btn_rename_mod.setText("Rename" if compact else "Rename…")
        self.btn_overlap_inspector.setText("Overlaps…" if compact else "Inspect Overlaps…")
        self.launch_btn.setText("▶ Play" if compact else "▶ Play Longshot")
        if self.cfg.sandbox_mode:
            self.build_btn.setText("● MERGE (SANDBOX)" if not compact else "MERGE (TEST)")
        elif getattr(self.cfg, "custom_out_dir", ""):
            self.build_btn.setText("● MERGE (CUSTOM OUT)" if not compact else "MERGE (OUT)")
        else:
            self.build_btn.setText("● MERGE NOW")
        mod = self._selected_standalone_mod()
        if mod and mod.origin == "linked":
            self.btn_delete_mod.setText("Unlink" if compact else "Remove")
        else:
            self.btn_delete_mod.setText("Delete" if mod else "Remove")

    def _show_migration_notice(self) -> None:
        notices = list(getattr(self.cfg, "migration_notices", []) or [])
        if not notices:
            return
        self.cfg.acknowledge_migration_notices()
        body = (
            "Midna's Devotion updated its folder naming to be clearer and automatically "
            "migrated your existing folders and saved links:\n\n• "
            + "\n• ".join(notices)
            + "\n\nNo action is required — all of your mods and settings are preserved."
        )
        QMessageBox.information(self._modal_parent(), "Midna's Devotion Folder Structure Updated", body)

    def _sync_popup_palettes(self, plain: bool) -> None:
        """Force opaque light/dark palettes on QToolTip and QComboBox popups across Linux & Windows."""
        from PySide6.QtGui import QPalette

        bg = QColor("#fffdf8") if plain else QColor("#161a21")
        fg = QColor("#1f2a24") if plain else QColor("#f0f4f8")
        sel_bg = QColor("#e4efe7") if plain else QColor("#2b6cb0")
        sel_fg = QColor("#1f2a24") if plain else QColor("#ffffff")
        tip_bg = QColor("#fffdf8") if plain else QColor("#1b222c")

        tip_pal = QToolTip.palette()
        tip_pal.setColor(QPalette.ColorRole.ToolTipBase, tip_bg)
        tip_pal.setColor(QPalette.ColorRole.ToolTipText, fg)
        tip_pal.setColor(QPalette.ColorRole.Window, tip_bg)
        tip_pal.setColor(QPalette.ColorRole.WindowText, fg)
        QToolTip.setPalette(tip_pal)

        for combo in (getattr(self, "char_combo", None), getattr(self, "seed_combo", None)):
            if combo is None:
                continue
            view = combo.view()
            if view is None:
                continue
            pal = view.palette()
            pal.setColor(QPalette.ColorRole.Window, bg)
            pal.setColor(QPalette.ColorRole.Base, bg)
            pal.setColor(QPalette.ColorRole.AlternateBase, bg)
            pal.setColor(QPalette.ColorRole.Text, fg)
            pal.setColor(QPalette.ColorRole.WindowText, fg)
            pal.setColor(QPalette.ColorRole.Highlight, sel_bg)
            pal.setColor(QPalette.ColorRole.HighlightedText, sel_fg)
            bg_hex = bg.name()
            border_hex = "#cfc5ad" if plain else "#3c4856"
            popup = view.parentWidget()
            for target in (view, view.viewport(), popup):
                if target is not None:
                    target.setPalette(pal)
                    target.setAutoFillBackground(True)
            if popup is not None:
                popup.setStyleSheet(
                    f"background-color: {bg_hex}; border: 1px solid {border_hex}; padding: 0px; margin: 0px;"
                )
                lay = popup.layout()
                if lay is not None:
                    lay.setContentsMargins(0, 0, 0, 0)
                    lay.setSpacing(0)

    def apply_ui_theme(self, theme_id: str, persist: bool = True, notify: bool = True) -> None:
        chosen = THEME_MOZENCAZ if theme_id == THEME_MOZENCAZ else THEME_ARARAGI
        if persist:
            self.cfg.ui_theme = chosen
            try:
                self.cfg.save_settings()
            except OSError:
                pass
        plain = chosen == THEME_MOZENCAZ
        self._plain_ui = plain
        compact = getattr(self, "_compact_mode", False)

        self.central_widget.set_plain_mode(plain)
        self.central_widget.setStyleSheet(central_stylesheet(plain, compact=compact))
        if not getattr(self.cfg, "embedded_in_randomizer", False):
            qapp = QApplication.instance()
            if qapp is not None:
                qapp.setPalette(app_palette(plain))
                qapp.setStyleSheet(app_stylesheet(plain))
        self._sync_popup_palettes(plain)
        self.drop_zone.set_plain_mode(plain)
        self._style_build_page(plain, compact)

        if hasattr(self, "midna_dancer"):
            self.midna_dancer.set_display_size(210 if compact else 280)

        panel_bg = "#fffdf8" if plain else "rgba(18, 23, 32, 178)"
        panel_bd = "#dcd3be" if plain else "#334155"
        sub_fg = "#6c766d" if plain else "#94a3b8"
        hdr_fg = "#1f2a24" if plain else "#e2e8f0"

        self.top_frame.setStyleSheet(
            "QFrame#topBar { background: " + panel_bg + "; border: 1px solid " + panel_bd + "; border-radius: 8px; }"
        )
        if hasattr(self, "_hdr_div"):
            self._hdr_div.setStyleSheet("background: " + ("#e6decb" if plain else "#293548") + "; border: none;")
        if hasattr(self, "_active_panel"):
            self._active_panel.setStyleSheet(
                "QFrame#activeBuildPanel { background: " + panel_bg + "; border: 1px solid " + panel_bd + "; border-radius: 8px; }"
            )
        if hasattr(self, "_lib_panel"):
            self._lib_panel.setStyleSheet(
                "QFrame#libraryPanel { background: " + panel_bg + "; border: 1px solid " + panel_bd + "; border-radius: 8px; }"
            )
        if hasattr(self, "_footer_frame"):
            self._footer_frame.setStyleSheet(
                "QFrame#studioFooter { background: " + panel_bg + "; border: 1px solid " + panel_bd + "; border-radius: 8px; }"
            )
        if hasattr(self, "_protected_seed_bar"):
            self._protected_seed_bar.setStyleSheet(
                "QFrame#protectedSeedBar { background: " + ("#f2ede0" if plain else "rgba(15, 23, 42, 190)") + "; "
                "border: 1px solid " + ("#d5ccb7" if plain else "#334155") + "; border-radius: 5px; }"
            )
            self._protected_seed_lbl.setStyleSheet(
                "color: " + ("#3b463f" if plain else "#cbd5e1") + "; font-size: 11px; font-weight: 600; border: none; background: transparent;"
            )

        for lbl in self._section_labels:
            lbl.setStyleSheet("border: none; background: transparent; font-weight: 800; font-size: 11px; letter-spacing: 0.4px; color: " + hdr_fg + ";")
        for sub in (getattr(self, "_active_sub_lbl", None), getattr(self, "_lib_sub_lbl", None)):
            if sub is not None:
                sub.setStyleSheet("border: none; background: transparent; font-size: 11px; color: " + sub_fg + ";")
        if hasattr(self, "path_label"):
            self.path_label.setStyleSheet("border: none; background: transparent; font-size: 10.5px; color: " + sub_fg + ";")

        if hasattr(self, "_btn_add_mod_unified"):
            self._btn_add_mod_unified.setStyleSheet(
                "QPushButton { background: " + ("#2f7a55" if plain else "rgba(13, 148, 136, 210)") + "; "
                "color: #ffffff; font-weight: 700; border: 1px solid " + ("#246042" if plain else "#2dd4bf") + "; "
                "border-radius: 5px; padding: 4px 11px; }"
                "QPushButton:hover { background: " + ("#266948" if plain else "rgba(15, 118, 110, 235)") + "; }"
            )

        self.btn_delete_mod.setStyleSheet(
            "QPushButton { background: " + ("#fbeaea" if plain else "rgba(120, 32, 38, 190)") + "; "
            "color: " + ("#8e2c2c" if plain else "#fecaca") + "; "
            "border: 1px solid " + ("#e2b8b8" if plain else "#ef4444") + "; border-radius: 4px; padding: 4px 10px; font-weight: 700; }"
            "QPushButton:hover { background: " + ("#f5d8d8" if plain else "rgba(153, 27, 27, 220)") + "; }"
            "QPushButton:disabled { background: transparent; color: #64748b; border-color: #334155; }"
        )

        self.build_btn.setStyleSheet(
            "QPushButton { background: " + ("#1f6f54" if plain else "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #0284c7)") + "; "
            "color: #ffffff; font-weight: 800; font-size: 13px; border: 1px solid " + ("#185741" if plain else "#38bdf8") + "; "
            "border-radius: 6px; padding: 0 18px; }"
            "QPushButton:hover { background: " + ("#195c46" if plain else "#0ea5e9") + "; }"
            "QPushButton:disabled { background: rgba(51, 65, 85, 120); color: #64748b; border-color: #334155; }"
        )

        self.launch_btn.setStyleSheet(
            "QPushButton { background: " + ("#2f5f8f" if plain else "rgba(30, 64, 175, 200)") + "; "
            "color: #ffffff; font-weight: 700; font-size: 12.5px; border: 1px solid " + ("#254c73" if plain else "#60a5fa") + "; "
            "border-radius: 6px; padding: 0 14px; }"
            "QPushButton:hover { background: " + ("#27517a" if plain else "rgba(37, 99, 235, 225)") + "; }"
            "QPushButton:disabled { background: rgba(51, 65, 85, 120); color: #64748b; border-color: #334155; }"
        )

        self._set_status_style(getattr(self, "_status_tone", "neutral"))
        if getattr(self, "_ui_ready", False):
            self._update_mode_ui()
            if getattr(self, "_initial_restored", False):
                self._refresh_loadout_pills()
                self._rebuild_mod_lists()
                self._update_setup_summary()
        if notify:
            cb = getattr(self, "_theme_change_callback", None)
            if callable(cb):
                cb(chosen)

    def _modal_parent(self):
        return self if self.isVisible() else None

    def schedule_startup_onboarding(self, delay_ms: int = 180) -> None:
        "Schedule the non-overlapping startup onboarding pipeline once visible."
        if getattr(self, "_onboarding_running", False) or getattr(self, "_onboarding_scheduled", False):
            return
        self._onboarding_scheduled = True

        def _fire() -> None:
            self._onboarding_scheduled = False
            self.run_startup_onboarding()

        QTimer.singleShot(delay_ms, _fire)

    def run_startup_onboarding(self, *, force_headless: bool = False) -> None:
        "Execute theme picker, migration/Longshot relocation notices, folder setup, and missing-folder checks strictly in sequence."
        if getattr(self, "_onboarding_running", False):
            return
        if getattr(self.cfg, "embedded_in_randomizer", False) and not force_headless and not self.isVisible():
            return
        self._onboarding_running = True
        try:
            if not self.cfg.has_ui_theme_choice and not getattr(self, "_first_launch_done", False):
                self._prompt_first_launch(_chain=False)

            if getattr(self.cfg, "migration_notices", None) and not getattr(self, "_migration_notice_shown", False):
                self._migration_notice_shown = True
                self._show_migration_notice()
                self.cfg.acknowledge_migration_notices()

            reloc_info = getattr(self.cfg, "longshot_relocation_info", None)
            reloc_key = str(reloc_info.get("key") or "") if isinstance(reloc_info, dict) else ""
            prompted_keys = getattr(self, "_relocation_prompted_keys", set())
            if reloc_info and (not getattr(self, "_relocation_prompted", False) or (reloc_key and reloc_key not in prompted_keys)):
                self._relocation_prompted = True
                if reloc_key:
                    prompted_keys.add(reloc_key)
                    self._relocation_prompted_keys = prompted_keys
                self._prompt_longshot_relocation_if_needed()

            if not self.cfg.is_configured and not getattr(self, "_initial_setup_prompted", False):
                self._initial_setup_prompted = True
                self._prompt_initial_setup()

            cur_paths_sig = (
                self.cfg.romfs_dir,
                self.cfg.live_mods_dir,
                self.cfg.backup_dir,
                self.cfg.uninstalled_seeds_dir,
                self.cfg.workspace_dir,
            )
            if (self.cfg.is_configured or self.cfg.romfs_dir or self.cfg.live_mods_dir):
                if not getattr(self, "_missing_folders_prompted", False) or getattr(self, "_missing_folders_checked_sig", None) != cur_paths_sig:
                    if getattr(self, "_missing_folders_checked_sig", None) is not None and getattr(self, "_missing_folders_checked_sig", None) != cur_paths_sig:
                        self._missing_folders_prompted = False
                    self._missing_folders_checked_sig = cur_paths_sig
                    self._prompt_missing_folders_if_needed()
        finally:
            self._onboarding_running = False

    def _prompt_longshot_relocation_if_needed(self) -> None:
        info = getattr(self.cfg, "longshot_relocation_info", None)
        if not isinstance(info, dict):
            return
        mods_list = list(info.get("standalone_mods") or [])
        old_lib = str(info.get("old_library") or "")
        new_lib = str(info.get("new_library") or "")
        if not mods_list and not old_lib:
            self.cfg.longshot_relocation_info = None
            return
        bullets = []
        if mods_list:
            old_mods_val = info.get("old_mods")
            extra_dots = "…" if len(mods_list) > 5 else ""
            bullets.append(f"{len(mods_list)} standalone mod(s) in {old_mods_val}: " + ", ".join(mods_list[:5]) + extra_dots)
        if old_lib:
            bullets.append(f"UserModLibrary in {old_lib}")
        msg = (
            "Longshot updated to a newer folder:" + chr(10)
            + str(info.get("new_port", "")) + chr(10) + chr(10)
            + "Found mod folders still in your previous Longshot folder:" + chr(10) + "• "
            + (chr(10) + "• ").join(bullets) + chr(10) + chr(10)
            + "Copy them into the updated Longshot installation now? (Originals stay untouched as backup.)"
        )
        ans = QMessageBox.question(
            self._modal_parent(),
            "Carry Over Mods to Updated Longshot?",
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        handled = list(self.cfg.saved_state.get("handled_longshot_relocations") or [])
        reloc_key = str(info.get("key") or "")
        if reloc_key and reloc_key not in handled:
            handled.append(reloc_key)
        if ans == QMessageBox.StandardButton.Yes:
            from oot_rando.path_safety import fs_path
            copied_count = 0
            try:
                new_mods_dir = str(info.get("new_mods") or "")
                old_mods_dir = str(info.get("old_mods") or "")
                if mods_list and new_mods_dir and old_mods_dir:
                    os.makedirs(fs_path(new_mods_dir), exist_ok=True)
                    for m_name in mods_list:
                        src_m = os.path.join(old_mods_dir, m_name)
                        dst_m = os.path.join(new_mods_dir, m_name)
                        if os.path.isdir(src_m) and not os.path.exists(dst_m):
                            shutil.copytree(fs_path(src_m), fs_path(dst_m))
                            copied_count += 1
                if old_lib and new_lib and os.path.isdir(old_lib) and not os.path.exists(new_lib):
                    shutil.copytree(fs_path(old_lib), fs_path(new_lib))
                    self.cfg.backup_dir = new_lib
                    copied_count += 1
            except OSError as exc:
                QMessageBox.warning(self._modal_parent(), "Could Not Copy All Mods", str(exc))
            self.cfg.acknowledge_relocation_notice(reloc_key)
            self.refresh_all()
            if copied_count:
                self._set_status_style("ok")
                self.status_lbl.setText(f"✓  Carried over {copied_count} item(s) into updated Longshot folder.")
        else:
            self.cfg.acknowledge_relocation_notice(reloc_key)

    def _prompt_first_launch(self, *, _chain: bool = True) -> None:
        if getattr(self, "_first_launch_done", False):
            return
        self._first_launch_done = True
        dlg = UiExperienceDialog(
            current_theme=self.cfg.ui_theme,
            first_launch=True,
            parent=self._modal_parent(),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_theme:
            self.apply_ui_theme(dlg.selected_theme, persist=True)
        else:
            self.apply_ui_theme(self.cfg.effective_ui_theme, persist=True)
        if _chain:
            self.run_startup_onboarding(force_headless=True)

    def _prompt_text_input(self, title: str, label: str, initial_text: str = "") -> Tuple[str, bool]:
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.setModal(True)
        dlg.setMinimumWidth(380)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lbl = QLabel(label)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        edit = QLineEdit(dlg)
        edit.setText(initial_text)
        edit.selectAll()
        lay.addWidget(edit)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        ok_btn = QPushButton("OK")
        ok_btn.setDefault(True)
        cancel_btn.clicked.connect(dlg.reject)
        ok_btn.clicked.connect(dlg.accept)
        edit.returnPressed.connect(dlg.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        lay.addLayout(btn_row)

        edit.setFocus()
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return edit.text(), True
        return "", False

    def _open_instructions(self) -> None:
        """Display the workflow instructions dialog using the currently active UI theme."""
        MidnaInstructionsDialog(self._modal_parent(), plain=self._is_plain_ui()).exec()

    def _open_ui_style_picker(self) -> None:
        dlg = UiExperienceDialog(
            current_theme=self.cfg.effective_ui_theme,
            first_launch=False,
            parent=self._modal_parent(),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_theme:
            self.apply_ui_theme(dlg.selected_theme, persist=True)

    def _prompt_initial_setup(self) -> None:
        ans = QMessageBox.information(
            self._modal_parent(),
            "Welcome to Midna's Devotion",
            "Before you begin, tell Midna's Devotion where your Longshot folders are located.\n\n"
            "You can auto-fill everything in one click by selecting your Longshot folder.\n\n"
            "Open Folder Settings now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._open_settings()

    def _prompt_missing_folders_if_needed(self) -> None:
        if getattr(self, "_missing_folders_prompted", False):
            return
        self._missing_folders_prompted = True
        paths = {
            "romfs_dir": self.cfg.romfs_dir,
            "live_mods_dir": self.cfg.live_mods_dir,
            "backup_dir": self.cfg.backup_dir,
            "uninstalled_seeds_dir": self.cfg.uninstalled_seeds_dir,
            "workspace_dir": self.cfg.workspace_dir,
        }
        if not find_missing_creatable_folders(paths):
            return
        created = prompt_create_missing_folders(
            self._modal_parent(),
            paths,
            synced_keys=getattr(self.cfg, "rando_synced_keys", set()),
            skip_label="Not Now",
        )
        if not created:
            return
        for key, folder_path in created.items():
            setattr(self.cfg, key, folder_path)
        try:
            self.cfg.save_settings()
            self.cfg.sync_from_randomizer(persist=True)
        except OSError as exc:
            QMessageBox.warning(self, "Could Not Save Settings", str(exc))
            return
        self.refresh_all()
        self._set_status_style("ok")
        self.status_lbl.setText(f"✓  Created {len(created)} missing folder(s) for Midna's Devotion.")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg, self._modal_parent(), on_jump_to_setup=getattr(self, "_on_jump_to_setup", None))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    # --- Step 1 Character & Seed Helpers ---
    def _selected_char_entry(self) -> Optional[CoreModEntry]:
        """Return the ``CoreModEntry`` matching the active Step 1 character selection, or None."""
        path = self.char_combo.currentData()
        if not path:
            return None
        target_key = _norm_path_key(str(path))
        return next((e for e in self.char_mods if _norm_path_key(e.path) == target_key), None)

    def _show_add_char_menu(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        menu = QMenu(self)
        act_arc = menu.addAction("Import Character Mod from Archive (.zip / .7z / .rar / .tar.*)…")
        act_dir = menu.addAction("Link Existing Character Mod Folder…")
        chosen = menu.exec(self.btn_add_char.mapToGlobal(QPoint(0, self.btn_add_char.height())))
        if chosen == act_arc:
            self._import_archive_into_dir(self.cfg.core_slot_dir("character"), select_in_char=True)
        elif chosen == act_dir:
            start_dir = self.cfg.backup_dir if (self.cfg.backup_dir and os.path.isdir(self.cfg.backup_dir)) else os.path.expanduser("~")
            folder = ask_directory("Select Character Mod Folder (containing romfs/)", start_dir, qt_parent=self)
            if not folder:
                return
            try:
                entry = self.cfg.link_custom_core_mod("character", folder)
            except Exception as exc:
                QMessageBox.warning(self, "Invalid Mod Folder", str(exc))
                return
            self.refresh_all()
            self._select_combo_by_path(self.char_combo, entry.path)

    def _remove_selected_char_mod(self) -> None:
        entry = self._selected_char_entry()
        if not entry or entry.source_label == "Library":
            return
        msg = (
            f"Unlink '{entry.name}' from the character dropdown?\n\nYour files on disk will NOT be deleted."
            if entry.source_label == "Custom"
            else f"Delete the imported copy of '{entry.name}' from your manager workspace?"
        )
        ans = QMessageBox.question(
            self, "Remove Character Mod?", msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            self.cfg.remove_core_mod(entry)
        except Exception as exc:
            QMessageBox.warning(self, "Remove Failed", str(exc))
            return
        self.char_combo.setCurrentIndex(0)
        self.refresh_all()

    def _browse_seed_folder(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        start_dir = self.cfg.uninstalled_seeds_dir or self.cfg.backup_dir or os.path.expanduser("~")
        if not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~")
        folder = ask_directory("Select Randomizer Seed Folder", start_dir, qt_parent=self)
        if not folder:
            return
        try:
            seed_path = self.cfg.add_custom_seed_folder(folder)
        except Exception as exc:
            QMessageBox.warning(self, "Invalid Seed Folder", str(exc))
            return
        self.refresh_all()
        self._select_combo_by_path(self.seed_combo, seed_path)

    def _open_seed_manage_menu(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        from pathlib import Path
        import shutil
        from oot_rando.path_safety import safe_archive_target

        seed_data = self.seed_combo.currentData()
        seed_path = str(seed_data or "").strip()
        menu = QMenu(self)

        act_browse = menu.addAction("Link External Seed Folder…")
        act_browse.triggered.connect(self._browse_seed_folder)

        if not seed_path or not os.path.isdir(seed_path):
            menu.addSeparator()
            none_act = menu.addAction("(Select an Active Seed first to open, archive, or clean it up)")
            none_act.setEnabled(False)
            menu.exec(self.btn_manage_seeds.mapToGlobal(self.btn_manage_seeds.rect().bottomLeft()))
            return

        party_title = self._party_title_for_seed(seed_path)
        custom_list = [str(p) for p in (self.cfg.saved_state.get("custom_seed_paths") or [])]
        is_custom = any(_norm_path_key(p) == _norm_path_key(seed_path) for p in custom_list)
        in_live = bool(
            self.cfg.live_mods_dir
            and _norm_path_key(os.path.dirname(seed_path)) == _norm_path_key(self.cfg.live_mods_dir)
        )
        in_archived = bool(
            self.cfg.uninstalled_seeds_dir
            and _norm_path_key(os.path.dirname(seed_path)) == _norm_path_key(self.cfg.uninstalled_seeds_dir)
        )

        menu.addSeparator()
        act_open = menu.addAction("Open Selected Seed Folder")
        act_open.triggered.connect(lambda: open_in_file_manager(seed_path, env=clean_subprocess_env()))

        if party_title:
            note_act = menu.addAction("Managed by My Games (" + party_title + ") — Park or Delete in My Games")
            note_act.setEnabled(False)
        else:
            if in_live and self.cfg.uninstalled_seeds_dir:
                act_arch = menu.addAction("Park Live Seed into ArchivedSeeds")
                def _park_live_seed(_c=False):
                    try:
                        arch_root = Path(self.cfg.uninstalled_seeds_dir)
                        arch_root.mkdir(parents=True, exist_ok=True)
                        dst = safe_archive_target(arch_root, os.path.basename(seed_path))
                        shutil.move(seed_path, str(dst))
                        self.refresh_all()
                        self._select_combo_by_path(self.seed_combo, str(dst))
                        self._set_status_style("ok")
                        self.status_lbl.setText("✓ Parked loose seed in ArchivedSeeds: " + dst.name)
                    except Exception as exc:
                        QMessageBox.warning(self, "Could Not Archive Seed", str(exc))
                act_arch.triggered.connect(_park_live_seed)

            if is_custom:
                act_unlink = menu.addAction("Unlink Custom Seed from List (Keep Files)")
                def _unlink_seed(_c=False):
                    kept = [p for p in custom_list if _norm_path_key(p) != _norm_path_key(seed_path)]
                    self.cfg.save_settings({"custom_seed_paths": kept})
                    self.refresh_all()
                    self.status_lbl.setText("Unlinked custom seed folder: " + os.path.basename(seed_path))
                act_unlink.triggered.connect(_unlink_seed)

            if in_archived or in_live:
                act_trash = menu.addAction("Remove Loose Seed (Move to .deleted_seeds Backup)…")
                def _trash_seed(_c=False):
                    ans = QMessageBox.question(
                        self,
                        "Remove Loose Seed?",
                        "Move " + chr(39) + os.path.basename(seed_path) + chr(39) + " out of active use into .deleted_seeds?"
                        + chr(10) + chr(10)
                        + "Your party saves are untouched, and the folder can still be recovered from .deleted_seeds if needed.",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if ans != QMessageBox.StandardButton.Yes:
                        return
                    try:
                        trash_base = Path(self.cfg.uninstalled_seeds_dir or os.path.dirname(seed_path)) / ".deleted_seeds"
                        trash_base.mkdir(parents=True, exist_ok=True)
                        dst = safe_archive_target(trash_base, os.path.basename(seed_path))
                        shutil.move(seed_path, str(dst))
                        if is_custom:
                            kept = [p for p in custom_list if _norm_path_key(p) != _norm_path_key(seed_path)]
                            self.cfg.save_settings({"custom_seed_paths": kept})
                        self.refresh_all()
                        self._set_status_style("ok")
                        self.status_lbl.setText("Moved loose seed to backup trash: " + os.path.basename(seed_path))
                    except Exception as exc:
                        QMessageBox.warning(self, "Remove Seed Failed", str(exc))
                act_trash.triggered.connect(_trash_seed)

        menu.exec(self.btn_manage_seeds.mapToGlobal(self.btn_manage_seeds.rect().bottomLeft()))

    def _open_unified_add_menu(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        menu = QMenu(self)
        act_pre = menu.addAction("Check & Install Mod Archive (.zip / .7z / .rar / .tar.*)…")
        act_arc = menu.addAction("Quick-Import Mod Archive (.zip / .7z / .rar / .tar.*)…")
        act_dir = menu.addAction("Link Existing Mod Folder…")
        menu.addSeparator()
        act_c_arc = menu.addAction("Import Playable Character Archive…")
        act_c_dir = menu.addAction("Link Playable Character Folder…")
        chosen = menu.exec(self._btn_add_mod_unified.mapToGlobal(self._btn_add_mod_unified.rect().bottomLeft()))
        if chosen == act_pre:
            self._open_preflight()
        elif chosen == act_arc:
            self._import_visual_archive_to_list()
        elif chosen == act_dir:
            self._link_visual_folder_to_list()
        elif chosen == act_c_arc:
            self._import_archive_into_dir(self.cfg.core_slot_dir("character"), select_in_char=True)
        elif chosen == act_c_dir:
            start_dir = self.cfg.backup_dir if (self.cfg.backup_dir and os.path.isdir(self.cfg.backup_dir)) else os.path.expanduser("~")
            folder = ask_directory("Select Playable Character Mod Folder", start_dir, qt_parent=self)
            if folder:
                try:
                    ent = self.cfg.link_custom_core_mod("character", folder)
                    self.refresh_all()
                    self._select_combo_by_path(self.char_combo, ent.path)
                except Exception as exc:
                    QMessageBox.warning(self, "Invalid Character Mod", str(exc))

    def _on_logo_pref_toggled(self) -> None:
        self._update_setup_summary()

    def _sync_character_list_row(self) -> None:
        self._rebuild_mod_lists()

    def _on_step1_changed(self) -> None:
        if not self._ui_ready:
            return
        busy = bool(self.worker and self.worker.isRunning())
        ent = self._selected_char_entry()
        self.btn_rm_char.setEnabled((not busy) and (ent is not None) and (ent.source_label in ("Imported", "Custom")))
        self._rebuild_mod_lists()
        self._update_mod_action_buttons()
        self._update_setup_summary()

    def _refresh_visual_library_picker(self) -> None:
        self.library_visual_mods = self.cfg.find_library_visual_mods()

    def _recolor_visual_library_items(self) -> None:
        pass

    def _update_visual_picker_buttons(self) -> None:
        if not self._ui_ready:
            return
        busy = bool(self.worker and self.worker.isRunning())
        sel = self.visual_lib_list.selectedItems()
        self.btn_add_lib_vis.setEnabled((not busy) and bool(sel) and any(bool(it.data(Qt.ItemDataRole.UserRole)) for it in sel))
        if hasattr(self, "btn_preflight_arc"):
            self.btn_preflight_arc.setEnabled(not busy)
        self.btn_import_vis_arc.setEnabled(not busy)
        self.btn_link_vis_dir.setEnabled(not busy)

    def _on_library_item_double_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and len(data) == 2:
            self._enable_library_payload(data)

    def _enable_library_payload(self, payload: Tuple[str, str]) -> None:
        if self.worker and self.worker.isRunning():
            return
        kind, val = payload
        if kind == "standalone":
            self._set_mod_enabled(val, True)
            return
        if kind == "library":
            try:
                name = self.cfg.add_mod_folder_to_list(str(val))
                self._mod_enabled[name] = True
                if name not in self._mod_order:
                    self._mod_order.append(name)
                self._persist_mod_selection()
                self.refresh_all()
                self._check_and_select_mods_in_list([name])
            except Exception as exc:
                QMessageBox.warning(self, "Could Not Enable Mod", str(exc))

    def _add_selected_library_visuals(self) -> None:
        items = self.visual_lib_list.selectedItems()
        for it in items:
            payload = it.data(Qt.ItemDataRole.UserRole)
            if isinstance(payload, tuple) and len(payload) == 2:
                self._enable_library_payload(payload)

    def _link_visual_folder_to_list(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        start_dir = self.cfg.backup_dir if (self.cfg.backup_dir and os.path.isdir(self.cfg.backup_dir)) else os.path.expanduser("~")
        folder = ask_directory("Select Mod Folder (containing romfs/)", start_dir, qt_parent=self)
        if not folder:
            return
        try:
            from oot_rando.midnas_devotion.core.dedupe import ExistingModTarget, check_mod_duplicates, fingerprint_mod_dir
            from oot_rando.midnas_devotion.ui.dedupe_dialog import prompt_duplicate_resolution
            active_targets = [ExistingModTarget(name=m.name, path=m.source_path, origin=m.origin) for m in self.standalone_mods]
            cand_fp = fingerprint_mod_dir(folder)
            matches = check_mod_duplicates(cand_fp, active_targets)
            if matches:
                action, _ = prompt_duplicate_resolution(
                    self, cand_fp.display_name, matches, allow_replace=False, allow_keep_both=True, sandbox_mode=self.cfg.sandbox_mode
                )
                if action == "cancel":
                    return
            name = self.cfg.add_mod_folder_to_list(folder)
        except Exception as exc:
            QMessageBox.warning(self, "Invalid Mod Folder", str(exc))
            return
        self._mod_enabled[name] = True
        if name not in self._mod_order:
            self._mod_order.append(name)
        self._persist_mod_selection()
        self.refresh_all()
        self._check_and_select_mods_in_list([name])

    def _import_visual_archive_to_list(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        self._import_archive_into_dir(self.cfg.staged_mods_dir, select_in_char=False)

    def _import_archive_into_dir(self, target_parent_dir: str, select_in_char: bool) -> None:
        start_dir = os.path.expanduser("~/Downloads")
        if not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~")
        path = ask_open_file(
            "Select Mod Archive",
            start_dir,
            qt_filter=MOD_ARCHIVE_QT_FILTER,
            qt_parent=self,
        )
        if not path:
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            with ArchiveHandle(path) as arc:
                variants, exefs_hits = list_archive_variants(arc)
                QApplication.restoreOverrideCursor()

                if exefs_hits:
                    QMessageBox.critical(
                        self,
                        "Unsupported Code Mod",
                        f"This archive contains {len(exefs_hits)} Switch code-mod file(s) (exefs/), "
                        "which stock Longshot cannot load.",
                    )
                    return
                if not variants:
                    QMessageBox.warning(
                        self,
                        "No romfs/ Folder Found",
                        "Could not find a romfs/ folder inside this archive.",
                    )
                    return

                if len(variants) == 1:
                    chosen_variant = variants[0]
                else:
                    labels = [v if v else "(Archive Root)" for v in variants]
                    picked, ok = QInputDialog.getItem(
                        self,
                        "Choose Mod Variant",
                        "This archive includes multiple versions. Pick the one to add:",
                        labels,
                        0,
                        False,
                    )
                    if not ok:
                        return
                    chosen_variant = variants[labels.index(picked)]

                suggested = (
                    os.path.basename(chosen_variant)
                    if chosen_variant
                    else os.path.splitext(os.path.basename(path))[0]
                )
                mod_name, ok = self._prompt_text_input(
                    "Name Mod",
                    "Enter a name for this mod:",
                    sanitize_mod_name(suggested),
                )
                if not ok or not mod_name.strip():
                    return
                safe_name = sanitize_mod_name(mod_name)
                if safe_name in MANAGED_MOD_NAMES or safe_name.startswith("OoT_Randomizer_"):
                    QMessageBox.warning(
                        self,
                        "Reserved Mod Name",
                        f"'{safe_name}' is a reserved system mod name. Please pick a different name.",
                    )
                    return

                from oot_rando.midnas_devotion.core.dedupe import (
                    check_mod_duplicates,
                    collect_existing_mod_targets,
                    fingerprint_archive_variant,
                )
                from oot_rando.midnas_devotion.ui.dedupe_dialog import prompt_duplicate_resolution
                cand_fp = fingerprint_archive_variant(arc, chosen_variant, display_name=safe_name)
                matches = check_mod_duplicates(cand_fp, collect_existing_mod_targets(self.cfg, self.standalone_mods))
                install_dir = target_parent_dir
                if matches:
                    action, target_match = prompt_duplicate_resolution(
                        self,
                        safe_name,
                        matches,
                        allow_replace=True,
                        allow_keep_both=True,
                        sandbox_mode=self.cfg.sandbox_mode,
                    )
                    if action == "cancel":
                        return
                    if action == "replace" and target_match is not None:
                        safe_name = target_match.existing_name
                        install_dir = os.path.dirname(target_match.existing_path)

                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                dst = install_archive_to_dir(arc, chosen_variant, safe_name, install_dir)
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", str(exc))
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

        self.refresh_all()
        if select_in_char:
            self._select_combo_by_path(self.char_combo, os.path.abspath(dst))
            self._set_status_style("ok")
            self.status_lbl.setText(f"✓  Imported character mod '{os.path.basename(dst)}'.")
        else:
            self._check_and_select_mods_in_list([os.path.basename(dst)])
            self._set_status_style("ok")
            self.status_lbl.setText(f"✓  Added '{os.path.basename(dst)}' to your Mod List.")

    def _check_and_select_mods_in_list(self, names: List[str]) -> None:
        for n in names:
            self._mod_enabled[n] = True
            if n not in self._mod_order:
                self._mod_order.append(n)
        self._persist_mod_selection()
        self._rebuild_mod_lists()
        target_set = set(names)
        for i in range(self.mod_list.count()):
            if self.mod_list.item(i).data(Qt.ItemDataRole.UserRole) in target_set:
                self.mod_list.setCurrentRow(i)
                break
        self._update_mod_action_buttons()
        self._update_setup_summary()

    @staticmethod
    def _select_combo_by_path(combo: QComboBox, target_path: Optional[str]) -> bool:
        """Select the combo entry whose ``UserRole`` path matches ``target_path`` (case-safe on Windows)."""
        if target_path is None:
            combo.setCurrentIndex(0)
            return True
        target_key = _norm_path_key(target_path)
        for i in range(combo.count()):
            d = combo.itemData(i)
            if d and _norm_path_key(str(d)) == target_key:
                combo.setCurrentIndex(i)
                return True
        return False

    # --- Step 3 Mod List Management Helpers ---
    def _on_active_selection_changed(self, current: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if current is not None:
            role = current.data(Qt.ItemDataRole.UserRole)
            if isinstance(role, str) and role != "__step1_character__":
                self._context_mod_name = role
            else:
                self._context_mod_name = None
        self._update_mod_action_buttons()

    def _selected_standalone_mod(self) -> Optional[StandaloneMod]:
        if self._context_mod_name:
            found = next((m for m in self.standalone_mods if m.name == self._context_mod_name), None)
            if found is not None:
                return found
        it = self.mod_list.currentItem()
        if it is not None:
            role = it.data(Qt.ItemDataRole.UserRole)
            if isinstance(role, str) and role != "__step1_character__":
                return next((m for m in self.standalone_mods if m.name == role), None)
        lit = self.visual_lib_list.currentItem()
        if lit is not None:
            lrole = lit.data(Qt.ItemDataRole.UserRole)
            if isinstance(lrole, tuple) and len(lrole) == 2 and lrole[0] == "standalone":
                return next((m for m in self.standalone_mods if m.name == lrole[1]), None)
        return None

    def _update_mod_action_buttons(self) -> None:
        if not self._ui_ready:
            return
        busy = bool(self.worker and self.worker.isRunning())
        mod = self._selected_standalone_mod()
        active_names = [m.name for m in self._enabled_standalone_mods()]
        in_active = bool(mod and mod.name in active_names)
        idx = active_names.index(mod.name) if in_active else -1
        has_sel = (mod is not None) and (not busy)

        self.btn_move_up.setEnabled(has_sel and in_active and idx > 0)
        self.btn_move_dn.setEnabled(has_sel and in_active and 0 <= idx < len(active_names) - 1)
        self.btn_inspect_mod.setEnabled(has_sel)
        self.btn_open_mod.setEnabled(has_sel)
        self.btn_rename_mod.setEnabled(has_sel and (mod is not None and mod.origin != "linked"))
        self.btn_delete_mod.setEnabled(has_sel)
        self._refresh_responsive_labels()

    def _persist_mod_selection(self) -> None:
        enabled_names = [n for n in self._mod_order if self._mod_enabled.get(n)]
        try:
            self.cfg.set_mod_order(list(self._mod_order))
            self.cfg.save_settings({"enabled_standalone": enabled_names, "mod_order": list(self._mod_order)})
        except OSError:
            pass

    def _set_mod_enabled(self, mod_name: str, enabled: bool) -> None:
        self._mod_enabled[mod_name] = bool(enabled)
        if mod_name not in self._mod_order:
            self._mod_order.append(mod_name)
        self._persist_mod_selection()
        self._rebuild_mod_lists()
        self._update_mod_action_buttons()
        self._update_setup_summary()

    def _move_mod_by_name(self, mod_name: str, delta: int) -> None:
        active_names = [n for n in self._mod_order if self._mod_enabled.get(n)]
        if mod_name not in active_names:
            return
        pos = active_names.index(mod_name)
        target_pos = pos + delta
        if target_pos < 0 or target_pos >= len(active_names):
            return
        other_name = active_names[target_pos]
        i1 = self._mod_order.index(mod_name)
        i2 = self._mod_order.index(other_name)
        self._mod_order[i1], self._mod_order[i2] = self._mod_order[i2], self._mod_order[i1]
        self._context_mod_name = mod_name
        self._persist_mod_selection()
        self.standalone_mods = self.cfg.find_standalone_mods()
        self._rebuild_mod_lists()
        for i in range(self.mod_list.count()):
            if self.mod_list.item(i).data(Qt.ItemDataRole.UserRole) == mod_name:
                self.mod_list.setCurrentRow(i)
                break
        self._update_mod_action_buttons()
        self._update_setup_summary()

    def _move_selected_mod(self, delta: int) -> None:
        mod = self._selected_standalone_mod()
        if mod is not None:
            self._move_mod_by_name(mod.name, delta)

    def _open_row_menu_for_mod(self, mod_name: str, global_pos: QPoint, is_active: bool) -> None:
        if self.worker and self.worker.isRunning():
            return
        self._context_mod_name = mod_name
        mod = next((m for m in self.standalone_mods if m.name == mod_name), None)
        if mod is None:
            return
        menu = QMenu(self)
        act_toggle = menu.addAction("Disable (Move to Library)" if is_active else "Enable in Build")
        menu.addSeparator()
        act_up = menu.addAction("Move Up (Lower Priority)") if is_active else None
        act_dn = menu.addAction("Move Down (Higher Priority)") if is_active else None
        if is_active:
            menu.addSeparator()
        act_inspect = menu.addAction("Inspect Files & Conflicts…")
        act_open = menu.addAction("Open Mod Folder")
        menu.addSeparator()
        act_rename = menu.addAction("Rename Mod…") if mod.origin != "linked" else None
        act_delete = menu.addAction("Remove from List" if mod.origin == "linked" else "Delete Mod…")

        chosen = menu.exec(global_pos)
        if chosen == act_toggle:
            self._set_mod_enabled(mod_name, not is_active)
        elif act_up and chosen == act_up:
            self._move_mod_by_name(mod_name, -1)
        elif act_dn and chosen == act_dn:
            self._move_mod_by_name(mod_name, +1)
        elif chosen == act_inspect:
            self._inspect_selected_mod()
        elif chosen == act_open:
            self._open_selected_mod_folder()
        elif act_rename and chosen == act_rename:
            self._rename_selected_mod()
        elif chosen == act_delete:
            self._delete_selected_mod()

    def _open_library_folder_menu(self, folder_path: str, global_pos: QPoint) -> None:
        menu = QMenu(self)
        act_en = menu.addAction("+ Enable in Build")
        act_open = menu.addAction("Open Folder in File Manager")
        chosen = menu.exec(global_pos)
        if chosen == act_en:
            self._enable_library_payload(("library", folder_path))
        elif chosen == act_open and os.path.isdir(folder_path):
            open_in_file_manager(folder_path, env=clean_subprocess_env())

    def _show_mod_context_menu(self, pos: QPoint) -> None:
        it = self.mod_list.itemAt(pos)
        if not it:
            return
        role = it.data(Qt.ItemDataRole.UserRole)
        if isinstance(role, str) and role != "__step1_character__":
            self._open_row_menu_for_mod(role, self.mod_list.mapToGlobal(pos), is_active=True)

    def _inspect_selected_mod(self) -> None:
        mod = self._selected_standalone_mod()
        if not mod:
            return
        conflicts, auto_merged = self.cfg.mod_conflict_map(
            mod,
            self._enabled_standalone_mods(),
            char_path=self.char_combo.currentData(),
            rando_path=self.seed_combo.currentData(),
        )
        dlg = ModFilesDialog(mod, conflicts, auto_merged, self)
        dlg.exec()

    def _party_title_lookup(self) -> Dict[str, str]:
        import json
        from pathlib import Path
        from oot_rando.midnas_devotion.core.config import read_randomizer_state
        lookup: Dict[str, str] = {}
        self._active_party_seed_id = ""
        self._party_records_cache = []
        rstate = read_randomizer_state()
        parties_enabled = bool(rstate.get("parties_enabled", False))
        saved_root = str(rstate.get("parties_root") or "").strip()
        cand_roots: List[Path] = []
        try:
            from oot_rando.gui_qt.state import discover_parties_root
            disc = discover_parties_root(saved_root)
            if disc:
                cand_roots.append(Path(disc))
        except Exception:
            pass
        if saved_root:
            cand_roots.append(Path(saved_root))
        try:
            from oot_rando.paths import data_dir
            dd = Path(data_dir())
            cand_roots.append(dd / "Parties")
            cand_roots.append(dd / "parties")
        except Exception:
            pass
        roots: List[Path] = []
        seen_roots = set()
        for cr in cand_roots:
            try:
                if cr.is_dir():
                    rk = _norm_path_key(str(cr))
                    if rk not in seen_roots:
                        seen_roots.add(rk)
                        roots.append(cr)
            except Exception:
                continue
        for r_idx, root in enumerate(roots):
            is_primary = (r_idx == 0)
            active_id = ""
            lib_file = root / "library.json"
            if lib_file.is_file():
                try:
                    lib_data = json.loads(lib_file.read_text(encoding="utf-8"))
                    active_id = str(lib_data.get("active") or "") if (parties_enabled and is_primary) else ""
                except Exception:
                    active_id = ""
            for pjson in sorted(root.glob("*/party.json")):
                try:
                    pdata = json.loads(pjson.read_text(encoding="utf-8"))
                except Exception:
                    continue
                pname = str(pdata.get("name") or "").strip()
                sid = str(pdata.get("seed_id") or "").strip()
                pid = str(pdata.get("id") or pjson.parent.name)
                rev = str(pdata.get("revision") or "").strip()
                mods_dir = str(pdata.get("mods") or "").strip()
                mod_name = str(pdata.get("mod_name") or "").strip()
                if not pname:
                    continue
                snap_seed = pjson.parent / "snapshots" / rev / "seed" if rev else None
                live_seed = (Path(mods_dir) / mod_name) if (mods_dir and mod_name) else None
                if snap_seed and snap_seed.is_dir():
                    lookup.setdefault(_norm_path_key(str(snap_seed)), pname)
                if live_seed:
                    lookup.setdefault(_norm_path_key(str(live_seed)), pname)
                if sid:
                    lookup.setdefault("sid:" + sid, pname)
                    lookup.setdefault("sid16:" + sid[:16], pname)
                if mod_name.startswith("OoT_Randomizer_"):
                    lookup.setdefault("sid16:" + mod_name[len("OoT_Randomizer_"):][:16], pname)
                if is_primary:
                    is_act = bool(active_id and pid == active_id)
                    if is_act and sid:
                        self._active_party_seed_id = sid
                    chosen_dir = None
                    if is_act and live_seed and (live_seed / "manifest.json").is_file():
                        chosen_dir = str(live_seed)
                    elif snap_seed and (snap_seed / "manifest.json").is_file():
                        chosen_dir = str(snap_seed)
                    elif live_seed and (live_seed / "manifest.json").is_file():
                        chosen_dir = str(live_seed)
                    if chosen_dir:
                        self._party_records_cache.append({
                            "party_name": pname,
                            "seed_id": sid,
                            "path": chosen_dir,
                            "is_active_party": is_act,
                            "updated": str(pdata.get("updated") or ""),
                        })
        return lookup

    def _party_title_for_seed(self, seed_path: str, lookup: Optional[Dict[str, str]] = None) -> str:
        if not seed_path:
            return ""
        table = lookup if lookup is not None else self._party_title_lookup()
        by_path = table.get(_norm_path_key(str(seed_path)))
        if by_path:
            return by_path
        meta = self._read_seed_manifest_meta(str(seed_path))
        sid = meta.get("seed_id") or ""
        short_id = meta.get("short_id") or ""
        if sid and ("sid:" + sid) in table:
            return table["sid:" + sid]
        if short_id and ("sid16:" + short_id) in table:
            return table["sid16:" + short_id]
        return ""

    def _open_overlap_inspector(self) -> None:
        from oot_rando.midnas_devotion.ui.conflict_inspector_dialog import ConflictInspectorDialog
        enabled = self._enabled_standalone_mods()
        rows = self.cfg.build_overlap_breakdown(
            enabled,
            char_path=self.char_combo.currentData(),
            rando_path=self.seed_combo.currentData(),
        )
        dlg = ConflictInspectorDialog(rows, parent=self, plain=self._is_plain_ui())
        dlg.exec()

    def _capture_current_loadout(self) -> Dict:
        enabled_names = [m.name for m in self._enabled_standalone_mods()]
        party_name = ""
        seed_path = self.seed_combo.currentData()
        if seed_path:
            party_name = self._party_title_for_seed(str(seed_path))
        existing = self.cfg.get_preset(self._active_preset_name) if self._active_preset_name else None
        linked_out = str((existing or {}).get("linked_out_preset") or "")
        return {
            "party_name": party_name,
            "selected_char_path": self.char_combo.currentData(),
            "prefer_rando_logo": bool(self.cb_prefer_rando_logo.isChecked()),
            "enabled_standalone": enabled_names,
            "mod_order": list(self._mod_order),
            "linked_out_preset": linked_out,
        }

    def _refresh_loadout_pills(self) -> None:
        if not hasattr(self, "_loadout_pills_lay"):
            return
        while self._loadout_pills_lay.count():
            child = self._loadout_pills_lay.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()

        presets = self.cfg.list_presets()
        plain = self._is_plain_ui()
        names = sorted(presets.keys(), key=str.casefold)
        if self._active_preset_name and self._active_preset_name not in presets:
            self._active_preset_name = ""

        for pname in names[:4]:
            is_cur = (pname == self._active_preset_name)
            btn = QPushButton(("★ " + pname) if is_cur else pname, self._loadout_pills_host)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if is_cur:
                btn.setStyleSheet(
                    "QPushButton { background: " + ("#dcebe0" if plain else "rgba(13, 148, 136, 175)") + "; "
                    "color: " + ("#1b5e3c" if plain else "#ecfdf5") + "; "
                    "border: 1px solid " + ("#2f7a55" if plain else "#2dd4bf") + "; "
                    "border-radius: 11px; padding: 3px 10px; font-size: 11px; font-weight: 700; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: " + ("#f4efe2" if plain else "rgba(30, 41, 59, 175)") + "; "
                    "color: " + ("#3b463f" if plain else "#cbd5e1") + "; "
                    "border: 1px solid " + ("#cfc5ad" if plain else "#475569") + "; "
                    "border-radius: 11px; padding: 3px 10px; font-size: 11px; font-weight: 600; }"
                    "QPushButton:hover { border-color: " + ("#2f7a55" if plain else "#38bdf8") + "; }"
                )
            btn.clicked.connect(lambda _c=False, n=pname: self._apply_loadout_preset(n))
            self._loadout_pills_lay.addWidget(btn)

        if hasattr(self, "_btn_update_loadout"):
            self._btn_update_loadout.setEnabled(bool(self._active_preset_name))
            self._btn_update_loadout.setText(("Save " + SQ + self._active_preset_name[:14] + SQ) if self._active_preset_name else "Save")

    def _save_or_update_active_loadout(self) -> None:
        if self._active_preset_name and self._active_preset_name in self.cfg.list_presets():
            self.cfg.save_preset(self._active_preset_name, self._capture_current_loadout())
            self.cfg.save_settings({"active_preset_name": self._active_preset_name})
            self._refresh_loadout_pills()
            self._set_status_style("ok")
            self.status_lbl.setText("✓ Updated loadout: " + self._active_preset_name)
        else:
            self._prompt_new_loadout()

    def _prompt_new_loadout(self) -> None:
        name, ok = self._prompt_text_input("New Mod Loadout", "Loadout name (e.g. QoL + HD Pack, Vanilla Cosmetics):")
        if ok and name.strip():
            clean = name.strip()
            self.cfg.save_preset(clean, self._capture_current_loadout())
            self._active_preset_name = clean
            self.cfg.save_settings({"active_preset_name": clean})
            self._refresh_loadout_pills()
            self._set_status_style("ok")
            self.status_lbl.setText("✓ Saved loadout: " + clean)

    def _apply_loadout_preset(self, name: str) -> None:
        preset = self.cfg.get_preset(name)
        if not preset:
            return
        self._active_preset_name = name
        enabled_list = list(preset.get("enabled_standalone") or [])
        order_list = list(preset.get("mod_order") or [])
        updates = {
            "active_preset_name": name,
            "selected_char_path": preset.get("selected_char_path"),
            "prefer_rando_logo": bool(preset.get("prefer_rando_logo", True)),
            "enabled_standalone": enabled_list,
            "mod_order": order_list,
        }
        self.cfg.save_settings(updates)
        self._mod_order = list(order_list)
        self._mod_enabled = {m.name: (m.name in enabled_list) for m in self.standalone_mods}
        for n in enabled_list:
            self._mod_enabled[n] = True
        self.char_combo.blockSignals(True)
        if updates["selected_char_path"]:
            if not self._select_combo_by_path(self.char_combo, updates["selected_char_path"]):
                self.char_combo.setCurrentIndex(0)
        else:
            self.char_combo.setCurrentIndex(0)
        self.char_combo.blockSignals(False)
        self.cb_prefer_rando_logo.blockSignals(True)
        self.cb_prefer_rando_logo.setChecked(updates["prefer_rando_logo"])
        self.cb_prefer_rando_logo.blockSignals(False)
        linked_out = str(preset.get("linked_out_preset") or "").strip()
        if linked_out and self.cfg.get_out_folder_preset(linked_out):
            self.cfg.apply_out_folder_preset(linked_out)
            self._active_out_preset_name = linked_out
        self.refresh_all()
        self._set_status_style("ok")
        suffix = ("  [Out: " + linked_out + "]") if linked_out and self._active_out_preset_name == linked_out else ""
        self.status_lbl.setText("★ Applied loadout: " + name + suffix)

    def _open_presets_menu(self) -> None:
        menu = QMenu(self)
        act_new = menu.addAction("+ Save Current as New Loadout…")
        act_new.triggered.connect(self._prompt_new_loadout)
        presets = self.cfg.list_presets()
        if presets:
            menu.addSeparator()
            apply_menu = menu.addMenu("Apply Loadout")
            ren_menu = menu.addMenu("Rename Loadout")
            del_menu = menu.addMenu("Delete Loadout")
            for pname in sorted(presets.keys(), key=str.casefold):
                pdata = presets.get(pname) or {}
                linked_party = str(pdata.get("party_name") or "").strip()
                linked_out = str(pdata.get("linked_out_preset") or "").strip()
                tags = []
                if linked_party:
                    tags.append("Party: " + linked_party)
                if linked_out:
                    tags.append("Out: " + linked_out)
                lbl = (pname + "  ·  " + " · ".join(tags)) if tags else pname
                a = apply_menu.addAction(lbl)
                a.triggered.connect(lambda _c=False, n=pname: self._apply_loadout_preset(n))
                r = ren_menu.addAction(pname + "…")
                def _do_ren(_c=False, n=pname):
                    new_n, ok = self._prompt_text_input("Rename Mod Loadout", "New name for loadout:", n)
                    if ok and new_n.strip():
                        try:
                            self.cfg.rename_preset(n, new_n.strip())
                            if self._active_preset_name == n:
                                self._active_preset_name = new_n.strip()
                            self._refresh_loadout_pills()
                            self.status_lbl.setText("✓ Renamed loadout to: " + new_n.strip())
                        except Exception as exc:
                            QMessageBox.warning(self, "Rename Loadout", str(exc))
                r.triggered.connect(_do_ren)
                d = del_menu.addAction(pname)
                def _do_del(_c=False, n=pname):
                    self.cfg.delete_preset(n)
                    if self._active_preset_name == n:
                        self._active_preset_name = ""
                    self._refresh_loadout_pills()
                    self.status_lbl.setText("Deleted loadout: " + n)
                d.triggered.connect(_do_del)
            out_presets = self.cfg.list_out_folder_presets()
            if self._active_preset_name and self._active_preset_name in presets and out_presets:
                menu.addSeparator()
                pair_menu = menu.addMenu("Link '" + self._active_preset_name[:18] + "' to Out Folder Loadout")
                cur_link = str((presets.get(self._active_preset_name) or {}).get("linked_out_preset") or "")
                act_none = pair_menu.addAction(("✓ " if not cur_link else "") + "(None — Keep Independent)")
                def _unlink_out(_c=False):
                    d_cur = dict(presets.get(self._active_preset_name) or {})
                    d_cur["linked_out_preset"] = ""
                    self.cfg.save_preset(self._active_preset_name, d_cur)
                    self.status_lbl.setText("Unlinked Out Folder Loadout from " + self._active_preset_name)
                act_none.triggered.connect(_unlink_out)
                pair_menu.addSeparator()
                for oname in sorted(out_presets.keys(), key=str.casefold):
                    oa = pair_menu.addAction(("✓ " if cur_link == oname else "") + oname)
                    def _link_out(_c=False, target_out=oname):
                        d_cur = dict(presets.get(self._active_preset_name) or {})
                        d_cur["linked_out_preset"] = target_out
                        self.cfg.save_preset(self._active_preset_name, d_cur)
                        self._set_status_style("ok")
                        self.status_lbl.setText("✓ Linked loadout '" + self._active_preset_name + "' to Out Folder '" + target_out + "'")
                    oa.triggered.connect(_link_out)
        else:
            empty_act = menu.addAction("(No saved loadouts yet)")
            empty_act.setEnabled(False)
        menu.exec(self.btn_presets.mapToGlobal(self.btn_presets.rect().bottomLeft()))

    def _activate_standard_live_mode(self) -> None:
        if getattr(self.cfg, "custom_out_dir", ""):
            self.cfg.custom_out_dir = ""
            self._active_out_preset_name = ""
            try:
                self.cfg.save_settings({"active_out_preset_name": ""})
            except OSError:
                pass
        if self.cfg.sandbox_mode:
            self._toggle_mode()
            return
        self._update_mode_ui()
        self._rebuild_mod_lists()
        self._update_setup_summary()

    def _choose_custom_out_folder(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        start = self.cfg.custom_out_dir or self.cfg.live_mods_dir or os.path.expanduser("~")
        if start and not os.path.isdir(start):
            parent = os.path.dirname(start)
            start = parent if os.path.isdir(parent) else os.path.expanduser("~")
        chosen = ask_directory("Select Custom Output Mods Folder", start, qt_parent=self)
        if not chosen:
            return
        from oot_rando.path_safety import SEED_ROMFS_HEADROOM, validate_path_headroom
        try:
            validate_path_headroom(chosen, max_relative_len=SEED_ROMFS_HEADROOM, label="Custom output mods folder", enforce_win_classic=True)
        except ValueError as exc:
            QMessageBox.warning(self, "Output Path Too Long", str(exc))
            return
        self.cfg.custom_out_dir = os.path.abspath(os.path.expanduser(chosen))
        self.cfg.sandbox_mode = False
        self._active_out_preset_name = ""
        try:
            self.cfg.save_settings({"active_out_preset_name": ""})
        except OSError:
            pass
        self._update_mode_ui()
        self._rebuild_mod_lists()
        self._update_setup_summary()
        self._set_status_style("ok")
        self.status_lbl.setText("✓ Custom output folder set: " + self.cfg.custom_out_dir)

    def _prompt_new_out_folder_loadout(self) -> None:
        name, ok = self._prompt_text_input(
            "New Out Folder Loadout",
            "Save your current output target (" + (self.cfg.target_mods_dir or "unconfigured") + ") as a reusable Out Folder Loadout:",
        )
        if not ok or not name.strip():
            return
        clean = name.strip()
        try:
            self.cfg.save_out_folder_preset(clean)
            self._active_out_preset_name = clean
            self._update_mode_ui()
            self._set_status_style("ok")
            self.status_lbl.setText("✓ Saved Out Folder Loadout: " + clean)
        except Exception as exc:
            QMessageBox.warning(self, "Could Not Save Out Loadout", str(exc))

    def _apply_out_folder_loadout(self, name: str) -> None:
        preset = self.cfg.apply_out_folder_preset(name)
        if not preset:
            return
        self._active_out_preset_name = name
        self.refresh_all()
        self._set_status_style("ok")
        self.status_lbl.setText("★ Applied Out Folder Loadout: " + name + "  →  " + (self.cfg.target_mods_dir or ""))

    def _open_out_folders_menu(self) -> None:
        menu = QMenu(self)
        cur_target = self.cfg.target_mods_dir or "(not configured)"
        hdr_act = menu.addAction("Active Output: " + cur_target)
        hdr_act.setEnabled(False)
        menu.addSeparator()

        mode = self.cfg.active_out_mode
        live_lbl = ("✓ " if mode == "live" else "") + "Live Game Mods Folder" + (" (" + self.cfg.live_mods_dir + ")" if self.cfg.live_mods_dir else "")
        act_live = menu.addAction(live_lbl)
        act_live.triggered.connect(self._activate_standard_live_mode)

        sb_lbl = ("✓ " if mode == "sandbox" else "") + "Sandbox Preview Folder (" + self.cfg.sandbox_mods_dir + ")"
        act_sb = menu.addAction(sb_lbl)
        act_sb.triggered.connect(lambda: self._set_sandbox_mode(True))

        cust_lbl = ("✓ " if mode == "custom" else "") + "Choose Custom Output Folder…"
        if self.cfg.custom_out_dir:
            cust_lbl += " (" + os.path.basename(os.path.normpath(self.cfg.custom_out_dir)) + ")"
        act_cust = menu.addAction(cust_lbl)
        act_cust.triggered.connect(self._choose_custom_out_folder)

        menu.addSeparator()
        act_save_new = menu.addAction("+ Save Current Output as Out Folder Loadout…")
        act_save_new.triggered.connect(self._prompt_new_out_folder_loadout)

        out_presets = self.cfg.list_out_folder_presets()
        if self._active_out_preset_name and self._active_out_preset_name in out_presets:
            act_upd = menu.addAction("Update '" + self._active_out_preset_name[:20] + "' with Current Output")
            def _do_upd(_c=False):
                self.cfg.save_out_folder_preset(self._active_out_preset_name)
                self._update_mode_ui()
                self._set_status_style("ok")
                self.status_lbl.setText("✓ Updated Out Folder Loadout: " + self._active_out_preset_name)
            act_upd.triggered.connect(_do_upd)

        if out_presets:
            menu.addSeparator()
            for oname in sorted(out_presets.keys(), key=str.casefold):
                pdata = out_presets[oname]
                tgt = str(pdata.get("custom_out_dir") or pdata.get("target_mods_dir") or pdata.get("live_mods_dir") or "")
                mark = "★ " if oname == self._active_out_preset_name else ""
                a = menu.addAction(mark + oname + ("  →  " + tgt if tgt else ""))
                a.triggered.connect(lambda _c=False, n=oname: self._apply_out_folder_loadout(n))
            menu.addSeparator()
            ren_m = menu.addMenu("Rename Out Folder Loadout")
            del_m = menu.addMenu("Delete Out Folder Loadout")
            for oname in sorted(out_presets.keys(), key=str.casefold):
                ra = ren_m.addAction(oname + "…")
                def _ren_out(_c=False, n=oname):
                    nn, ok = self._prompt_text_input("Rename Out Folder Loadout", "New name:", n)
                    if ok and nn.strip():
                        try:
                            self.cfg.rename_out_folder_preset(n, nn.strip())
                            if self._active_out_preset_name == n:
                                self._active_out_preset_name = nn.strip()
                            self._update_mode_ui()
                        except Exception as exc:
                            QMessageBox.warning(self, "Rename Out Loadout", str(exc))
                ra.triggered.connect(_ren_out)
                da = del_m.addAction(oname)
                def _del_out(_c=False, n=oname):
                    self.cfg.delete_out_folder_preset(n)
                    if self._active_out_preset_name == n:
                        self._active_out_preset_name = ""
                    self._update_mode_ui()
                    self.status_lbl.setText("Deleted Out Folder Loadout: " + n)
                da.triggered.connect(_del_out)

        menu.addSeparator()
        act_open_out = menu.addAction("Open Active Output Folder")
        act_open_out.triggered.connect(self._open_target_dir)
        act_cfg = menu.addAction("Configure All Paths (⚙ Paths)…")
        act_cfg.triggered.connect(self._open_settings)

        anchor_btn = self.sender() if isinstance(self.sender(), QPushButton) else getattr(self, "out_folders_btn", self.folders_btn)
        menu.exec(anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft()))

    def _open_selected_mod_folder(self) -> None:
        """Open the selected mod's folder on disk using the OS file manager."""
        mod = self._selected_standalone_mod()
        if not mod:
            return
        if os.path.isdir(mod.source_path):
            try:
                open_in_file_manager(mod.source_path, env=clean_subprocess_env())
            except OSError as exc:
                QMessageBox.warning(self, "Could Not Open Folder", str(exc))
        else:
            QMessageBox.warning(self, "Folder Not Found", f"Folder no longer exists:\n{mod.source_path}")
            self.refresh_all()

    def _rename_selected_mod(self) -> None:
        mod = self._selected_standalone_mod()
        if not mod:
            return
        if mod.origin == "linked":
            return
        if mod.origin == "live" and self.cfg.sandbox_mode:
            QMessageBox.information(
                self,
                "Protected in Test Mode",
                f"'{mod.name}' is currently inside your live game folder.\n\n"
                "Test Mode never modifies your live game. Switch to Live Mode at the top to rename it.",
            )
            return

        new_raw, ok = self._prompt_text_input(
            "Rename Mod",
            f"Enter a new folder name for '{mod.name}':",
            mod.name,
        )
        if not ok or not new_raw.strip():
            return

        try:
            new_name = self.cfg.rename_standalone_mod(mod, new_raw)
        except Exception as exc:
            QMessageBox.warning(self, "Rename Failed", str(exc))
            return

        cur_item = self.mod_list.currentItem()
        if cur_item and cur_item.data(Qt.ItemDataRole.UserRole) == mod.name:
            cur_item.setData(Qt.ItemDataRole.UserRole, new_name)

        self.refresh_all()
        for i in range(self.mod_list.count()):
            it = self.mod_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == new_name:
                self.mod_list.setCurrentItem(it)
                break
        self._set_status_style("ok")
        self.status_lbl.setText(f"✓  Renamed '{mod.name}' to '{new_name}'.")

    def _delete_selected_mod(self) -> None:
        mod = self._selected_standalone_mod()
        if not mod:
            return

        if mod.origin == "linked":
            ans = QMessageBox.question(
                self,
                "Remove from Mod List?",
                f"Remove '{pretty_mod_name(mod.name)}' from your active Mod List?\n\n"
                f"Your original files in:\n{mod.source_path}\nwill NOT be deleted — you can add it back anytime from Step 2.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            try:
                self.cfg.delete_standalone_mod(mod)
            except Exception as exc:
                QMessageBox.critical(self, "Remove Failed", str(exc))
                return
            self.refresh_all()
            self._set_status_style("warn")
            self.status_lbl.setText(f"Removed '{pretty_mod_name(mod.name)}' from the Mod List (files kept intact).")
            return

        if mod.origin == "live" and self.cfg.sandbox_mode:
            QMessageBox.information(
                self,
                "Protected in Test Mode",
                f"'{mod.name}' is currently inside your live game folder.\n\n"
                "Test Mode never modifies your live game. Just uncheck it to test without it, "
                "or switch to Live Mode at the top to permanently delete it.",
            )
            return

        origin_desc = {
            "live": "your LIVE game mods folder",
            "staged": "your added mods workspace",
            "disabled": "your disabled mods workspace",
        }.get(mod.origin, mod.origin)

        ans = QMessageBox.warning(
            self,
            "Delete Mod?",
            f"Permanently delete '{mod.name}' from {origin_desc}?\n\n"
            f"Folder: {mod.source_path}\n"
            f"Files: {mod.file_count}\n\n"
            "This cannot be undone. (Tip: if you only want to turn it off temporarily, just uncheck it instead.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        try:
            removed = self.cfg.delete_standalone_mod(mod)
        except Exception as exc:
            QMessageBox.critical(self, "Delete Failed", str(exc))
            return

        self.refresh_all()
        self._set_status_style("warn")
        self.status_lbl.setText(f"Deleted '{mod.name}' ({len(removed)} folder copy(s) removed).")

    # --- Window-Wide Drag-and-Drop ---
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if (self.worker and self.worker.isRunning()) or not self.cfg.is_configured:
            event.ignore()
            return
        if _extract_archive_paths(event.mimeData()):
            self.drop_zone.set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if _extract_archive_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.drop_zone.set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.drop_zone.set_drag_active(False)
        paths = _extract_archive_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._handle_dropped_archives(paths)

    def _handle_dropped_archives(self, paths: List[str]) -> None:
        if self.worker and self.worker.isRunning():
            return
        if not self.cfg.is_configured:
            QMessageBox.warning(self, "Folders Not Configured", "Please configure your base romfs/ folder first.")
            self._open_settings()
            return
        from oot_rando.party_health import preflight_mods_operation
        pf = preflight_mods_operation(self.cfg.target_mods_dir)
        if not pf["ok"]:
            QMessageBox.warning(self, "Preflight Check Failed", chr(10).join(pf["errors"]))
            return
        for path in paths:
            self._open_preflight(initial_archive=path)

    def _browse_and_preflight(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        if not self.cfg.is_configured:
            QMessageBox.warning(self, "Folders Not Configured", "Please configure your base romfs/ folder first.")
            self._open_settings()
            return
        start_dir = os.path.expanduser("~/Downloads")
        if not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~")
        path = ask_open_file(
            "Select Mod Archive",
            start_dir,
            qt_filter=MOD_ARCHIVE_QT_FILTER,
            qt_parent=self,
        )
        if path:
            self._open_preflight(initial_archive=path)

    def _toggle_log_view(self, checked: bool) -> None:
        self.log_view.setVisible(checked)
        self.log_toggle_btn.setText("Log ▴" if checked else "Log ▾")

    def _restore_initial_selections(self) -> None:
        st = self.cfg.saved_state
        self.cb_prefer_rando_logo.blockSignals(True)
        self.cb_prefer_rando_logo.setChecked(bool(st.get("prefer_rando_logo", False)))
        self.cb_prefer_rando_logo.blockSignals(False)
        saved_char = st.get("selected_char_path")
        if saved_char:
            if not self._select_combo_by_path(self.char_combo, saved_char):
                self.char_combo.setCurrentIndex(0)
        else:
            self.char_combo.setCurrentIndex(0)

    def _set_sandbox_mode(self, sandbox: bool) -> None:
        if sandbox:
            if not self.cfg.sandbox_mode:
                self.cfg.sandbox_mode = True
                self._active_out_preset_name = ""
                self._update_mode_ui()
                self._rebuild_mod_lists()
                self._update_setup_summary()
            return
        self._activate_standard_live_mode()

    def _style_mode_segment_buttons(self) -> None:
        if not hasattr(self, "_live_mode_btn"):
            return
        plain = self._is_plain_ui()
        mode = self.cfg.active_out_mode
        inactive_qss = (
            "QPushButton { background: transparent; color: " + ("#6c766d" if plain else "#94a3b8") + "; "
            "border: 1px solid " + ("#cfc5ad" if plain else "#334155") + "; "
            "border-radius: 5px; padding: 5px 10px; font-weight: 600; }"
        )
        if mode == "live":
            self._live_mode_btn.setStyleSheet(
                "QPushButton { background: " + ("#dcebe0" if plain else "rgba(22, 101, 52, 200)") + "; "
                "color: " + ("#1b5e3c" if plain else "#86efac") + "; "
                "border: 1px solid " + ("#2f7a55" if plain else "#22c55e") + "; "
                "border-radius: 5px; padding: 5px 11px; font-weight: 800; }"
            )
            self._sandbox_mode_btn.setStyleSheet(inactive_qss)
            if hasattr(self, "_custom_out_btn"):
                self._custom_out_btn.setStyleSheet(inactive_qss)
        elif mode == "sandbox":
            self._live_mode_btn.setStyleSheet(inactive_qss)
            self._sandbox_mode_btn.setStyleSheet(
                "QPushButton { background: " + ("#faecc8" if plain else "rgba(146, 64, 14, 200)") + "; "
                "color: " + ("#7a4d0e" if plain else "#fcd34d") + "; "
                "border: 1px solid " + ("#d5a62b" if plain else "#f59e0b") + "; "
                "border-radius: 5px; padding: 5px 10px; font-weight: 800; }"
            )
            if hasattr(self, "_custom_out_btn"):
                self._custom_out_btn.setStyleSheet(inactive_qss)
        else:
            self._live_mode_btn.setStyleSheet(inactive_qss)
            self._sandbox_mode_btn.setStyleSheet(inactive_qss)
            if hasattr(self, "_custom_out_btn"):
                self._custom_out_btn.setStyleSheet(
                    "QPushButton { background: " + ("#ddebf7" if plain else "rgba(3, 105, 161, 205)") + "; "
                    "color: " + ("#1d4f7a" if plain else "#bae6fd") + "; "
                    "border: 1px solid " + ("#2f5f8f" if plain else "#38bdf8") + "; "
                    "border-radius: 5px; padding: 5px 10px; font-weight: 800; }"
                )

    def _update_mode_ui(self) -> None:
        configured = self.cfg.is_configured
        plain = self._is_plain_ui()
        busy = bool(self.worker and self.worker.isRunning())
        if not configured:
            self.settings_btn.setStyleSheet(
                "QPushButton { background: " + ("#d5a62b" if plain else "rgba(239, 108, 0, 210)") + "; "
                "color: #ffffff; font-weight: bold; padding: 5px 10px; border-radius: 5px; }"
            )
            self._set_status_style("warn")
            self.status_lbl.setText("⚠ Click [⚙ Paths] to point Midna to your Longshot folder.")
        else:
            self.settings_btn.setStyleSheet("")
        self._style_mode_segment_buttons()
        out_presets = self.cfg.list_out_folder_presets()
        if self._active_out_preset_name and self._active_out_preset_name not in out_presets:
            self._active_out_preset_name = ""
        if hasattr(self, "out_folders_btn"):
            if self._active_out_preset_name:
                self.out_folders_btn.setText("Out Folders: " + self._active_out_preset_name[:14] + " ▾")
            elif self.cfg.custom_out_dir:
                self.out_folders_btn.setText("Out Folders: Custom ▾")
            else:
                self.out_folders_btn.setText("Out Folders ▾")
        target_str = self.cfg.target_mods_dir or "(not set)"
        mode_prefix = "Sandbox" if self.cfg.sandbox_mode else ("Custom Out" if self.cfg.custom_out_dir else "Live")
        if self._active_out_preset_name:
            mode_prefix = mode_prefix + " · " + self._active_out_preset_name
        self.path_label.setText("Output [" + mode_prefix + "]: " + target_str)
        self.path_label.setToolTip("Active merge destination: " + target_str)
        self.build_btn.setEnabled(configured and not busy)
        if hasattr(self, "_live_mode_btn"):
            self._live_mode_btn.setEnabled(not busy)
            self._sandbox_mode_btn.setEnabled(not busy)
        if hasattr(self, "_custom_out_btn"):
            self._custom_out_btn.setEnabled(not busy)
        self._update_mod_action_buttons()
        self._update_visual_picker_buttons()
        self._refresh_responsive_labels()

    def _toggle_mode(self) -> None:
        if self.cfg.sandbox_mode:
            if not self.cfg.live_mods_dir:
                QMessageBox.warning(
                    self,
                    "Live Mods Folder Not Set",
                    "Set your Live Mods Folder in [⚙ Paths] before switching to Live Mode.",
                )
                self._open_settings()
                return
            ans = QMessageBox.question(
                self,
                "Switch to Live Game Mode?",
                "Live Mode applies your merged build directly to:" + chr(10)
                + str(self.cfg.live_mods_dir) + chr(10) + chr(10)
                + "• Disabled mods stay safely preserved in your Library." + chr(10)
                + "• Base Randomizer seed logic & item placements are always protected." + chr(10) + chr(10)
                + "Switch to Live Mode?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            self.cfg.sandbox_mode = False
        else:
            self.cfg.sandbox_mode = True
        self._update_mode_ui()
        self._rebuild_mod_lists()
        self._update_setup_summary()

    def _current_build_signature(self) -> tuple:
        return (
            _norm_path_key(str(self.char_combo.currentData() or "")),
            _norm_path_key(str(self.seed_combo.currentData() or "")),
            bool(self.cb_prefer_rando_logo.isChecked()),
            tuple(m.name for m in self._enabled_standalone_mods()),
            bool(self.cfg.sandbox_mode),
            _norm_path_key(str(self.cfg.target_mods_dir or "")),
        )

    def refresh_all(self) -> None:
        if self.worker and self.worker.isRunning():
            self._pending_refresh = True
            return
        self._pending_refresh = False
        if hasattr(self, "midna_dancer") and getattr(self.midna_dancer, "state", "idle") == "idle":
            self.midna_dancer.set_state("scanning")

        # 1. Playable Character dropdown (100% dynamic from disk; zero hardcoded character mods)
        prev_char = self.char_combo.currentData()
        self.char_mods = self.cfg.find_core_mods("character")
        self.char_combo.blockSignals(True)
        self.char_combo.clear()
        self.char_combo.addItem("Vanilla Link (Default)", None)
        for entry in self.char_mods:
            self.char_combo.addItem(pretty_mod_name(entry.name), entry.path)
        if self._initial_restored and prev_char:
            if not self._select_combo_by_path(self.char_combo, prev_char):
                self.char_combo.setCurrentIndex(0)
        self.char_combo.blockSignals(False)

        if not self._initial_restored:
            self._initial_restored = True
            self._restore_initial_selections()

        # 2. Randomizer Seeds + My Games Parties dropdown (deduplicated by seed_id, with Party & Seed names)
        prev_seed = self.seed_combo.currentData()
        self.seeds = self.cfg.find_seeds()
        party_titles = self._party_title_lookup()
        active_party_sid = getattr(self, "_active_party_seed_id", "") or ""
        live_mods_norm = _norm_path_key(self.cfg.live_mods_dir) if self.cfg.live_mods_dir else ""

        merged_entries: Dict[str, Dict] = {}
        def _register_seed(path_str: str, source_prio: int, forced_party: str = "", is_active_party: bool = False, fallback_ts: float = 0.0) -> None:
            if not path_str or not os.path.isdir(path_str):
                return
            if os.path.basename(path_str) in MANAGED_MOD_NAMES:
                return
            if "staged_for_generation" in path_str.replace(chr(92), "/"):
                source_prio = max(source_prio, 9)
            meta = self._read_seed_manifest_meta(path_str)
            dedupe_key = meta["seed_id"] or meta["short_id"] or _norm_path_key(path_str)
            pname = forced_party or self._party_title_for_seed(path_str, party_titles)
            is_act = bool(is_active_party or (active_party_sid and meta["seed_id"] == active_party_sid))
            mtime = float(meta["mtime"] or fallback_ts or 0.0)
            parent_norm = _norm_path_key(os.path.dirname(os.path.abspath(path_str)))
            is_live_installed = bool(live_mods_norm and parent_norm == live_mods_norm)
            if is_live_installed:
                source_prio = min(source_prio, 0)
            cand = {
                "path": path_str,
                "seed_id": meta["seed_id"],
                "short_id": meta["short_id"],
                "seed_name": meta["seed_name"],
                "party_name": pname,
                "is_active_party": is_act,
                "is_live": is_live_installed,
                "mtime": mtime,
                "prio": source_prio,
            }
            existing = merged_entries.get(dedupe_key)
            if existing is None:
                merged_entries[dedupe_key] = cand
            else:
                if cand["prio"] < existing["prio"]:
                    cand["party_name"] = cand["party_name"] or existing["party_name"]
                    cand["is_active_party"] = cand["is_active_party"] or existing["is_active_party"]
                    cand["mtime"] = max(cand["mtime"], existing["mtime"])
                    merged_entries[dedupe_key] = cand
                else:
                    existing["party_name"] = existing["party_name"] or cand["party_name"]
                    existing["is_active_party"] = existing["is_active_party"] or cand["is_active_party"]
                    existing["mtime"] = max(existing["mtime"], cand["mtime"])

        for prec in getattr(self, "_party_records_cache", []):
            ts_val = 0.0
            if prec.get("updated"):
                try:
                    ts_val = datetime.fromisoformat(str(prec["updated"])).timestamp()
                except Exception:
                    ts_val = 0.0
            _register_seed(
                prec["path"],
                1 if prec.get("is_active_party") else 2,
                forced_party=prec.get("party_name", ""),
                is_active_party=bool(prec.get("is_active_party")),
                fallback_ts=ts_val,
            )

        for seed in self.seeds:
            _register_seed(seed.path, 3, fallback_ts=float(getattr(seed, "mtime", 0.0) or 0.0))

        ordered_seeds = sorted(
            merged_entries.values(),
            key=lambda e: (
                0 if e["is_active_party"] else (1 if e["is_live"] else (2 if e["party_name"] else 3)),
                -e["mtime"],
                (e["party_name"] or e["seed_name"] or e["short_id"]).casefold(),
            ),
        )

        self.seed_combo.blockSignals(True)
        self.seed_combo.clear()
        newest_mtime = max((e["mtime"] for e in ordered_seeds), default=0.0)
        for e in ordered_seeds:
            pname = e["party_name"]
            sname = e["seed_name"] or e["short_id"]
            short8 = (e["short_id"] or "")[:8]
            dt_txt = datetime.fromtimestamp(e["mtime"]).strftime("%b %d, %H:%M") if e["mtime"] > 0 else ""
            suffix = ("  (" + dt_txt + ")") if dt_txt else ""
            if pname:
                prefix = "🟢 Active Party: " if e["is_active_party"] else "Party: "
                if pname.casefold() == sname.casefold():
                    id_tag = (" [" + short8 + "]") if short8 else ""
                    lbl = prefix + pname + id_tag + suffix
                else:
                    lbl = prefix + pname + "  ·  Seed: " + sname + suffix
            else:
                star = "★ Newest · " if (e["mtime"] == newest_mtime and not active_party_sid) else ""
                id_tag = (" [" + short8 + "]") if (short8 and short8.casefold() not in sname.casefold()) else ""
                lbl = star + "Seed: " + sname + id_tag + suffix
            self.seed_combo.addItem(lbl, e["path"])
        self.seed_combo.addItem("Vanilla Story (No Randomizer)", None)
        if prev_seed:
            self.select_seed_for_artifact(str(prev_seed))
        else:
            from oot_rando.midnas_devotion.core.config import read_randomizer_state
            last_art = str(read_randomizer_state().get("last_artifact") or "").strip()
            if last_art:
                self.select_seed_for_artifact(last_art)
        self.seed_combo.blockSignals(False)

        # 3. Standalone + Library Mods state
        self.standalone_mods = self.cfg.find_standalone_mods()
        self.library_visual_mods = self.cfg.find_library_visual_mods()

        saved_order = list(self.cfg.saved_state.get("mod_order") or [])
        base_order = saved_order if saved_order else list(self._mod_order)
        present_names = [m.name for m in self.standalone_mods]
        present_set = set(present_names)
        merged_order = [n for n in base_order if n in present_set]
        for n in present_names:
            if n not in merged_order:
                merged_order.append(n)
        self._mod_order = merged_order

        saved_enabled = self.cfg.saved_state.get("enabled_standalone")
        for mod in self.standalone_mods:
            if saved_enabled is not None:
                self._mod_enabled[mod.name] = mod.name in saved_enabled
            elif mod.name not in self._mod_enabled:
                self._mod_enabled[mod.name] = mod.origin in ("live", "staged", "linked")
        for stale in [k for k in list(self._mod_enabled.keys()) if k not in present_set]:
            self._mod_enabled.pop(stale, None)

        self._refresh_loadout_pills()
        self._rebuild_mod_lists()
        if self._last_merged_sig is None:
            self._last_merged_sig = self._current_build_signature()
        self._update_mode_ui()
        self._update_setup_summary()
        self.launch_btn.setEnabled(bool(self.cfg.longshot_binary and os.path.isfile(self.cfg.longshot_binary)))
        if hasattr(self, "midna_dancer") and getattr(self.midna_dancer, "state", "") == "scanning" and not (self.worker and self.worker.isRunning()):
            self.midna_dancer.set_state("idle")

    def _on_mod_toggled(self) -> None:
        self._rebuild_mod_lists()
        self._update_setup_summary()

    def _enabled_standalone_mods(self) -> List[StandaloneMod]:
        by_name = {m.name: m for m in getattr(self, "standalone_mods", [])}
        return [by_name[n] for n in self._mod_order if self._mod_enabled.get(n) and n in by_name]

    def _update_setup_summary(self) -> None:
        if not self._ui_ready:
            return
        char_path = self.char_combo.currentData()
        seed_path = self.seed_combo.currentData()
        parts = [pretty_mod_name(os.path.basename(char_path)) if char_path else "Vanilla Link"]
        parts.append(self._describe_seed_short(str(seed_path)) if seed_path else "Vanilla Story")
        enabled = self._enabled_standalone_mods()
        active_mods = [m for m in enabled if not self.cfg.is_malon_skeleton_conflict(char_path, m.source_path)]
        parts.append(str(len(active_mods)) + (" Active Mod" if len(active_mods) == 1 else " Active Mods"))
        summary_str = "  ·  ".join(parts)
        self.summary_label.setText(summary_str)
        self.build_btn.setToolTip("Merge & Apply: " + summary_str)
        if self.cfg.is_configured and not (self.worker and self.worker.isRunning()):
            cur_sig = self._current_build_signature()
            if self._last_merged_sig is not None and cur_sig != self._last_merged_sig:
                diffs = sum(1 for a, b in zip(cur_sig, self._last_merged_sig) if a != b)
                self._set_status_style("warn")
                self.status_lbl.setText(
                    "Status: ● " + str(max(1, diffs)) + " unmerged change(s) — Click MERGE NOW   [" + summary_str + "]"
                )
            else:
                self._set_status_style("ok")
                self.status_lbl.setText("Status: ✓ Build synced   [" + summary_str + "]")

    def _update_overlap_panel(self) -> None:
        self._rebuild_mod_lists()

    def _rebuild_mod_lists(self) -> None:
        if not getattr(self, "_ui_ready", False):
            return
        from oot_rando.midnas_devotion.core.dedupe import find_internal_duplicates
        from oot_rando.midnas_devotion.ui.midna_studio_widgets import ActiveModRowWidget, InactiveModRowWidget

        plain = self._is_plain_ui()
        char_path = self.char_combo.currentData()
        rando_path = self.seed_combo.currentData()
        enabled = self._enabled_standalone_mods()
        overlaps, auto_merged = self.cfg.classify_overlaps(enabled, char_path=char_path, rando_path=rando_path)

        # Update Protected Base Seed footer bar
        if rando_path:
            disp_seed = self._describe_seed_short(str(rando_path))
            self._protected_seed_lbl.setText(
                "🔒 Base Seed Protected: " + disp_seed + " — Logic, Checks, Actors & Item Placements Always Preserved"
            )
        else:
            self._protected_seed_lbl.setText(
                "🔒 Vanilla Story Mode — Base Game Logic & Actors Preserved (Select a Randomizer Seed above if playing rando)"
            )

        # Compute per-mod overlap winners vs losers based on active priority order (later index wins)
        active_order_idx = {m.name: i for i, m in enumerate(enabled)}
        wins_map: Dict[str, Tuple[int, List[str]]] = {}
        loses_map: Dict[str, Tuple[int, List[str]]] = {}
        for _rel, owners in overlaps.items():
            ranked = [o for o in owners if o in active_order_idx]
            if len(ranked) >= 2:
                ranked.sort(key=lambda o: active_order_idx[o])
                winner = ranked[-1]
                for loser in ranked[:-1]:
                    w_cnt, w_targets = wins_map.get(winner, (0, []))
                    if loser not in w_targets:
                        w_targets.append(loser)
                    wins_map[winner] = (w_cnt + 1, w_targets)

                    l_cnt, l_winners = loses_map.get(loser, (0, []))
                    if winner not in l_winners:
                        l_winners.append(winner)
                    loses_map[loser] = (l_cnt + 1, l_winners)
            elif len(owners) >= 2:
                for o in owners:
                    if o in active_order_idx:
                        other = [x for x in owners if x != o]
                        l_cnt, l_w = loses_map.get(o, (0, []))
                        for x in other:
                            if x not in l_w:
                                l_w.append(x)
                        loses_map[o] = (l_cnt + 1, l_w)

        mod_auto_count: Dict[str, int] = {}
        for _rel, (owners, _reasons) in auto_merged.items():
            for o in owners:
                mod_auto_count[o] = mod_auto_count.get(o, 0) + 1

        internal_dupes = find_internal_duplicates(self.standalone_mods)

        # Populate Tier A: ACTIVE IN THIS BUILD
        prev_role = self.mod_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.mod_list.currentItem() else None
        self.mod_list.blockSignals(True)
        self.mod_list.clear()

        slot_num = 1
        skipped_count = 0
        if char_path:
            ent = self._selected_char_entry()
            raw_cname = ent.name if (ent and getattr(ent, "name", None)) else os.path.basename(str(char_path))
            c_disp = pretty_mod_name(raw_cname)
            c_item = QListWidgetItem()
            c_item.setData(Qt.ItemDataRole.UserRole, "__step1_character__")
            c_item.setSizeHint(QSize(0, 50))
            self.mod_list.addItem(c_item)
            c_row = ActiveModRowWidget(
                rank_text="#" + str(slot_num),
                title=c_disp,
                type_badge="CHARACTER",
                guard_badge="Auto-Woven",
                guard_tone="ok",
                subtitle="In Effect · Playable character model & animations woven safely with seed",
                accent_hex="#14b8a6" if not plain else "#1b7a6e",
                plain=plain,
                is_character=True,
                on_disable=lambda: self.char_combo.setCurrentIndex(0),
            )
            self.mod_list.setItemWidget(c_item, c_row)
            slot_num += 1

        for idx, mod in enumerate(enabled):
            disp = pretty_mod_name(mod.name)
            mkind = self.cfg.mod_merge_kind(mod)
            f_word = "file" if mod.file_count == 1 else "files"
            type_badge = {
                "ui_merge": "UI / BLARC · Auto-Merge",
                "model_merge": "Model · Auto-Merge",
                "audio_merge": "Audio / BARS · Auto-Merge",
            }.get(mkind, "RomFS · " + str(mod.file_count) + " " + f_word)

            guard_badge = ""
            guard_tone = "ok"
            accent = "#22c55e" if not plain else "#2f7a55"

            if self.cfg.is_malon_skeleton_conflict(char_path, mod.source_path):
                skipped_count += 1
                guard_badge = "⛔ Auto-Skipped"
                guard_tone = "skip"
                accent = "#ef4444" if not plain else "#c62828"
                subtitle = "Skipped automatically · Incompatible NPC skeleton/rig with selected Playable Character"
            elif mod.name in internal_dupes:
                others = ", ".join(pretty_mod_name(x) for x in internal_dupes[mod.name])
                guard_badge = "⚠ Duplicate"
                guard_tone = "warn"
                accent = "#f59e0b" if not plain else "#c67c12"
                subtitle = "Identical files to " + others + " — disable one copy to clean up"
            elif mod.name in loses_map:
                cnt, winners = loses_map[mod.name]
                w_disp = ", ".join(pretty_mod_name(w) for w in winners[:2])
                guard_badge = "⚡ " + str(cnt) + " overridden"
                guard_tone = "warn"
                accent = "#f59e0b" if not plain else "#c67c12"
                subtitle = "In Effect · Losing " + str(cnt) + " shared file(s) to " + w_disp + " (move ▼ to override)"
            elif mod.name in wins_map:
                cnt, losers = wins_map[mod.name]
                l_disp = ", ".join(pretty_mod_name(l) for l in losers[:2])
                guard_badge = "⚡ Wins " + str(cnt) + " file" + ("" if cnt == 1 else "s")
                guard_tone = "warn"
                accent = "#38bdf8" if not plain else "#245d8c"
                subtitle = "In Effect · Overrides " + str(cnt) + " shared file(s) in " + l_disp
            elif mkind != "standalone" or mod.name in mod_auto_count:
                accent = "#14b8a6" if not plain else "#1b7a6e"
                guard_badge = "Auto-Merged"
                subtitle = "In Effect · Safely weaves shared UI/memory/audio tables on Merge (" + str(mod.file_count) + " " + f_word + ")"
            else:
                subtitle = "In Effect · Clean drop-in mod — zero file overlaps (" + str(mod.file_count) + " " + f_word + ")"

            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, mod.name)
            it.setSizeHint(QSize(0, 50))
            self.mod_list.addItem(it)

            m_name = mod.name
            row_w = ActiveModRowWidget(
                rank_text="#" + str(slot_num),
                title=disp,
                type_badge=type_badge,
                guard_badge=guard_badge,
                guard_tone=guard_tone,
                subtitle=subtitle,
                accent_hex=accent,
                plain=plain,
                can_move_up=(idx > 0),
                can_move_down=(idx < len(enabled) - 1),
                on_move_up=lambda n=m_name: self._move_mod_by_name(n, -1),
                on_move_down=lambda n=m_name: self._move_mod_by_name(n, +1),
                on_disable=lambda n=m_name: self._set_mod_enabled(n, False),
                on_menu=lambda pt, n=m_name: self._open_row_menu_for_mod(n, pt, True),
            )
            self.mod_list.setItemWidget(it, row_w)
            if prev_role == m_name:
                self.mod_list.setCurrentItem(it)
            slot_num += 1

        if self.mod_list.count() == 0:
            empty_it = QListWidgetItem("No extra mods enabled yet — click [+ Enable] on any mod below or [+ Add Mod ▾] above.")
            empty_it.setFlags(Qt.ItemFlag.NoItemFlags)
            empty_it.setForeground(QBrush(QColor("#6c766d" if plain else "#94a3b8")))
            self.mod_list.addItem(empty_it)

        self.mod_list.blockSignals(False)
        total_active = len(enabled) + (1 if char_path else 0)
        self._active_hdr_lbl.setText("3. ACTIVE IN THIS BUILD (" + str(total_active) + ")")

        # Populate Tier B: LIBRARY — NOT IN EFFECT (disabled standalone mods + unlinked UserModLibrary mods)
        by_name = {m.name: m for m in self.standalone_mods}
        disabled_mods = [by_name[n] for n in self._mod_order if not self._mod_enabled.get(n) and n in by_name]
        in_standalone_paths = {_norm_path_key(m.source_path) for m in self.standalone_mods}
        unlinked_lib = [e for e in getattr(self, "library_visual_mods", []) if _norm_path_key(e.path) not in in_standalone_paths]

        self.visual_lib_list.blockSignals(True)
        self.visual_lib_list.clear()

        for mod in disabled_mods:
            disp = pretty_mod_name(mod.name)
            f_word = "file" if mod.file_count == 1 else "files"
            lit = QListWidgetItem()
            lit.setData(Qt.ItemDataRole.UserRole, ("standalone", mod.name))
            lit.setSizeHint(QSize(0, 34))
            self.visual_lib_list.addItem(lit)
            m_name = mod.name
            l_row = InactiveModRowWidget(
                title=disp,
                badge_text="Disabled · " + str(mod.file_count) + " " + f_word,
                plain=plain,
                on_enable=lambda n=m_name: self._set_mod_enabled(n, True),
                on_menu=lambda pt, n=m_name: self._open_row_menu_for_mod(n, pt, False),
            )
            self.visual_lib_list.setItemWidget(lit, l_row)

        for entry in unlinked_lib:
            disp = pretty_mod_name(entry.name)
            lit = QListWidgetItem()
            lit.setData(Qt.ItemDataRole.UserRole, ("library", entry.path))
            lit.setSizeHint(QSize(0, 34))
            self.visual_lib_list.addItem(lit)
            e_path = entry.path
            l_row = InactiveModRowWidget(
                title=disp,
                badge_text="Mod Library",
                plain=plain,
                on_enable=lambda p=e_path: self._enable_library_payload(("library", p)),
                on_menu=lambda pt, p=e_path: self._open_library_folder_menu(p, pt),
            )
            self.visual_lib_list.setItemWidget(lit, l_row)

        avail_count = len(disabled_mods) + len(unlinked_lib)
        self._lib_hdr_lbl.setText("LIBRARY — NOT IN EFFECT (" + str(avail_count) + " Available)")

        if avail_count == 0:
            empty_lib = QListWidgetItem("Library empty — drop a .zip/.7z/.rar archive anywhere or click [+ Import Archive…].")
            empty_lib.setFlags(Qt.ItemFlag.NoItemFlags)
            empty_lib.setForeground(QBrush(QColor("#6c766d" if plain else "#64748b")))
            self.visual_lib_list.addItem(empty_lib)

        self.visual_lib_list.blockSignals(False)
        self._update_visual_picker_buttons()

        # Update Single-Line Auto-Guard Bar
        auto_cnt = len(mod_auto_count)
        ov_cnt = len(overlaps)
        if ov_cnt == 0:
            self.overlap_card.setStyleSheet(
                "QFrame#autoGuardBar { background: " + ("#e4efe7" if plain else "rgba(16, 48, 34, 185)") + "; "
                "border: 1px solid " + ("#2f7a55" if plain else "#10b981") + "; border-radius: 6px; }"
            )
            self.overlap_title.setStyleSheet("border: none; background: transparent; color: " + ("#1b5e3c" if plain else "#6ee7b7") + ";")
            self.overlap_detail.setStyleSheet("border: none; background: transparent; color: " + ("#2f5e46" if plain else "#cbd5e1") + "; font-size: 11.5px;")
            self.overlap_title.setText("🛡 AUTO-GUARD:")
            bits = ["✓ Seed Protected"]
            if auto_cnt:
                bits.append(str(auto_cnt) + " Auto-Merged")
            if skipped_count:
                bits.append(str(skipped_count) + " Incompatible Skipped")
            bits.append("0 Unresolved Overlaps")
            self.overlap_detail.setText("  ·  ".join(bits))
        else:
            self.overlap_card.setStyleSheet(
                "QFrame#autoGuardBar { background: " + ("#faecc8" if plain else "rgba(56, 36, 12, 195)") + "; "
                "border: 1px solid " + ("#c67c12" if plain else "#f59e0b") + "; border-radius: 6px; }"
            )
            self.overlap_title.setStyleSheet("border: none; background: transparent; color: " + ("#7a4d0e" if plain else "#fcd34d") + ";")
            self.overlap_detail.setStyleSheet("border: none; background: transparent; color: " + ("#6e4c1b" if plain else "#fde68a") + "; font-size: 11.5px;")
            self.overlap_title.setText("🛡 AUTO-GUARD:")
            bits = ["✓ Seed Protected"]
            if auto_cnt:
                bits.append(str(auto_cnt) + " Auto-Merged")
            bits.append("⚡ " + str(ov_cnt) + " Shared File Overlap" + ("" if ov_cnt == 1 else "s") + " (Lower mod in list wins)")
            self.overlap_detail.setText("  ·  ".join(bits))

    def _open_preflight(self, initial_archive: Optional[str] = None) -> None:
        dlg = PreflightDialog(self.cfg, self._enabled_standalone_mods(), self, initial_archive=initial_archive)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()
            if dlg.installed_mod_name:
                self._check_and_select_mods_in_list([dlg.installed_mod_name])

    def _open_target_dir(self) -> None:
        """Create (if needed) and open the active Sandbox or Live mods directory in the file manager."""
        target = self.cfg.target_mods_dir
        if not target:
            QMessageBox.warning(self, "Folder Not Set", "Configure your folders first.")
            return
        try:
            os.makedirs(target, exist_ok=True)
            open_in_file_manager(target, env=clean_subprocess_env())
        except OSError as exc:
            QMessageBox.warning(self, "Could Not Open Folder", str(exc))

    def _launch_longshot(self) -> None:
        """Spawn the configured Longshot executable with a sanitized subprocess environment."""
        binary = self.cfg.longshot_binary
        if not binary or not os.path.isfile(binary):
            QMessageBox.warning(self, "Longshot Not Set", "Set your Longshot executable in 'Configure Folders…'.")
            return
        if self.cfg.sandbox_mode:
            res = QMessageBox.information(
                self,
                "Test Mode Reminder",
                "You are currently in Test Mode, so Longshot will launch using your LIVE mods folder "
                "(not the Test Mode preview).\n\nLaunch Longshot anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        try:
            subprocess.Popen([binary], cwd=self.cfg.launch_cwd, env=clean_subprocess_env(), close_fds=True)
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Launch Failed",
                f"Could not start Longshot:\n{binary}\n\n{exc}",
            )
            return
        self._set_status_style("ok")
        self.status_lbl.setText("▶  Launched Longshot!")
        self.log_view.appendPlainText(f"Launched: {binary}")

    def _start_build(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        ok, issues = self.cfg.validate_paths()
        if not ok:
            QMessageBox.warning(self, "Configure Folders First", "\n• ".join(issues))
            self._open_settings()
            return

        enabled_names = [m.name for m in self._enabled_standalone_mods()]
        all_order = list(self._mod_order)
        opts = BuildOptions(
            char_path=self.char_combo.currentData(),
            rando_path=self.seed_combo.currentData(),
            prefer_rando_logo=self.cb_prefer_rando_logo.isChecked(),
            enabled_standalone_names=enabled_names,
        )
        try:
            self.cfg.save_settings(
                {
                    "selected_char_path": opts.char_path,
                    "prefer_rando_logo": opts.prefer_rando_logo,
                    "enabled_standalone": enabled_names,
                    "mod_order": all_order,
                }
            )
        except OSError as exc:
            QMessageBox.warning(self, "Could Not Save Settings", str(exc))

        self.log_view.clear()
        self._build_log_view.clear()
        self._build_log_toggle.setChecked(False)
        self._build_back_btn.setVisible(False)
        self.progress.setValue(0)
        self._set_status_style("info")
        self.status_lbl.setText("Building your mod setup…")
        plain = self._is_plain_ui()
        self._style_build_page(plain, getattr(self, "_compact_mode", False))
        self._build_title_lbl.setText("Weaving Your Mods Together…")
        self._build_step_lbl.setText("Preparing build…")
        self.build_btn.setEnabled(False)
        self.mode_btn.setEnabled(False)
        self.drop_zone.setEnabled(False)

        worker = BuildWorker(self.cfg, opts)
        self.worker = worker
        worker.log_line.connect(self._on_log_line)
        worker.progress_val.connect(self.progress.setValue)
        worker.finished_ok.connect(self._on_build_ok)
        worker.failed.connect(self._on_build_failed)
        worker.finished.connect(worker.deleteLater)
        self._view_stack.setCurrentWidget(self._build_page)
        self.midna_dancer.set_state("merging")
        self.midna_dancer.start()
        worker.start()
        self._update_mod_action_buttons()
        self._update_visual_picker_buttons()

    def _on_log_line(self, line: str) -> None:
        """Append a worker log line to both log views and update the friendly step caption."""
        self.log_view.appendPlainText(line)
        self._build_log_view.appendPlainText(line)
        friendly = _friendly_step_from_log(line)
        if friendly:
            self.status_lbl.setText(friendly)
            self._build_step_lbl.setText(friendly)

    def _on_build_ok(self) -> None:
        """Finalize UI state after ``BuildWorker`` succeeds and refresh discovered mods."""
        self.worker = None
        self.midna_dancer.set_state("success")
        self.midna_dancer.stop()
        if hasattr(self, "party_banner"):
            self.party_banner.setVisible(False)
        self._view_stack.setCurrentWidget(self._main_page)
        self.build_btn.setEnabled(True)
        self.mode_btn.setEnabled(True)
        self.drop_zone.setEnabled(True)
        self._set_status_style("ok")
        if self.cfg.sandbox_mode:
            self.status_lbl.setText("✓  Test build complete! Your live game was not modified.")
        else:
            self.status_lbl.setText("✓  Live mods updated! Click 'Play Longshot' whenever you're ready.")
        self._last_merged_sig = self._current_build_signature()
        self.refresh_all()
        self._last_merged_sig = self._current_build_signature()
        self._update_setup_summary()

    def _on_build_failed(self, err: str) -> None:
        """Surface build failure details on the build page with theme-accessible error contrast."""
        self.worker = None
        self.midna_dancer.set_state("warning")
        self.midna_dancer.stop()
        self.build_btn.setEnabled(True)
        self.mode_btn.setEnabled(True)
        self.drop_zone.setEnabled(True)
        self._set_status_style("error")
        self.status_lbl.setText("✕  Build failed — see details below.")
        self.log_view.appendPlainText(f"\nERROR: {err}")
        self._build_log_view.appendPlainText(f"\nERROR: {err}")
        self._build_title_lbl.setText("✕  Build Failed")
        err_fg = "#b71c1c" if self._is_plain_ui() else "#ef9a9a"
        self._build_title_lbl.setStyleSheet(
            f"border: none; background: transparent; color: {err_fg}; font-size: 19px; font-weight: bold;"
        )
        self._build_step_lbl.setText(err)
        self._build_log_toggle.setChecked(True)
        self._build_back_btn.setVisible(True)
        if self._pending_refresh:
            self.refresh_all()
        else:
            self._update_mod_action_buttons()
            self._update_visual_picker_buttons()

    def closeEvent(self, event) -> None:
        """Prevent closing mid-build (avoiding Qt QThread abort) and stop animations on clean exit."""
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(
                self,
                "Build In Progress",
                "Wait for Midna's Devotion to finish applying mods before closing.",
            )
            event.ignore()
            return
        if hasattr(self, "midna_dancer"):
            self.midna_dancer.stop()
        super().closeEvent(event)

    @staticmethod
    def _read_seed_manifest_meta(seed_path: str) -> Dict:
        import json
        p = os.path.abspath(str(seed_path))
        mf = os.path.join(p, "manifest.json")
        base = os.path.basename(p)
        short_fallback = base[len("OoT_Randomizer_"):] if base.startswith("OoT_Randomizer_") else base
        out = {
            "path": p,
            "seed_id": "",
            "short_id": short_fallback[:16],
            "seed_name": "",
            "mtime": 0.0,
        }
        try:
            if os.path.isfile(mf):
                out["mtime"] = os.path.getmtime(mf)
                with open(mf, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    sid = str(data.get("seed_id") or "").strip()
                    if sid:
                        out["seed_id"] = sid
                        out["short_id"] = sid[:16]
                    settings = data.get("settings") if isinstance(data.get("settings"), dict) else {}
                    sname = str(settings.get("seed") or "").strip()
                    if sname:
                        out["seed_name"] = sname
            elif os.path.isdir(p):
                out["mtime"] = os.path.getmtime(p)
        except Exception:
            pass
        return out

    def _describe_seed_short(self, seed_path: str, lookup: Optional[Dict[str, str]] = None) -> str:
        if not seed_path:
            return "Vanilla Story"
        meta = self._read_seed_manifest_meta(str(seed_path))
        ptitle = self._party_title_for_seed(str(seed_path), lookup)
        sname = meta.get("seed_name") or meta.get("short_id") or os.path.basename(str(seed_path))
        short8 = (meta.get("short_id") or "")[:8]
        if ptitle:
            if ptitle.casefold() == sname.casefold():
                return "Party: " + ptitle + (" [" + short8 + "]" if short8 else "")
            return "Party: " + ptitle + " · Seed: " + sname
        if short8 and short8.casefold() not in sname.casefold():
            return "Seed: " + sname + " [" + short8 + "]"
        return "Seed: " + sname

    def select_seed_for_artifact(self, artifact_path: Optional[str]) -> bool:
        if not artifact_path or not hasattr(self, "seed_combo"):
            return False
        if self._select_combo_by_path(self.seed_combo, artifact_path):
            return True
        target_meta = self._read_seed_manifest_meta(str(artifact_path))
        target_sid = target_meta.get("seed_id") or ""
        target_short = target_meta.get("short_id") or ""
        if not target_sid and not target_short:
            return False
        for i in range(self.seed_combo.count()):
            cand = self.seed_combo.itemData(i)
            if not cand:
                continue
            cmeta = self._read_seed_manifest_meta(str(cand))
            if (target_sid and cmeta.get("seed_id") == target_sid) or (target_short and cmeta.get("short_id") == target_short):
                self.seed_combo.setCurrentIndex(i)
                return True
        return False
