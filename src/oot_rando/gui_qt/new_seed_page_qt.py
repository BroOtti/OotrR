# Classic New seed page ported 1:1 to native PySide6 with categorized Starting Items pop-out.
import secrets
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
import json

from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from oot_rando import __version__, native_dialogs
from oot_rando.gui_qt.starting_items_dialog_qt import StartingItemsDialog
from oot_rando.gui_qt.state import ARCHIVE, QtAppState
from oot_rando.gui_qt.theme_qt import COLORS
from oot_rando.logic import rando_options
from oot_rando.randomizer import mods_folder as randomizer_services, settings_string
from oot_rando.randomizer.randomizer_core import GENERATOR_VERSION, Settings
from oot_rando.seed_loadouts import (
    SeedLoadoutStore,
    apply_midna_preset_headless_or_live,
    coerce_full_options,
    list_available_midna_presets,
)

PRESET_CARDS = [
    ("prudent", "Chests only", "A gentle first run: chests are shuffled, keys and enemies stay as usual."),
    ("ap_defaults", "Classic", "The standard Archipelago rules. The recommended balance."),
    ("everything", "Everything", "Shops, songs, pots, crates, grass, rocks and enemy souls join in."),
]

SETTING_GROUPS = (
    ("Open world", "Zones and quests open from the start.",
     ["game:open_forest", "starting_age", "open_kakariko", "open_door_of_time", "door_of_time_requirement",
      "spiritual_stones", "zora_fountain", "gerudo_fortress", "open_gerudo_valley_bridge", "skip_child_zelda"]),
    ("Logic and accessibility", "",
     ["accessibility", "logic_no_night_tokens_without_suns_song", "game:skulltulas_always_present"]),
    ("Item pool", "What is shuffled and what you start with.",
     ["item_pool_value", "start_inventory_from_pool", "shuffle_kokiri_sword",
      "shuffle_master_sword", "shuffle_gerudo_card", "shuffle_remake_items", "blue_fire_arrows"]),
    ("Shuffled locations", "Where items can be found.",
     ["shuffle_chests", "chest_matching", "tokensanity", "shuffle_freestanding_items", "shuffle_npc_gifts",
      "shuffle_quest_rewards", "shuffle_boss_rewards", "shuffle_great_fairies", "shuffle_song_items",
      "shopsanity", "shuffle_scrubs"]),
    ("Pots, crates and scenery", "The first item of each source is shuffled, then the vanilla loot.",
     ["shuffle_pots", "shuffle_crates", "shuffle_beehives", "shuffle_bushes", "shuffle_rocks", "shuffle_trees"]),
    ("Dungeon contents", "",
     ["shuffle_mapcompass", "shuffle_smallkeys", "key_rings", "key_rings_list", "shuffle_bosskeys"]),
    ("Enemy souls", "", ["shuffle_enemy_spawns"]),
    ("Minigames", "", ["big_poe_count", "chicken_count"]),
)

HIDDEN_OPTIONS = ("progressive_order", "progressive_strict", "fast_chests")

GAME_OPTION_COPY = {
    "open_forest": "Open the way from Kokiri Forest to Hyrule Field",
    "skulltulas_always_present": "Night-only gold skulltulas present day and night",
}

SKIP_OPTIONS = [
    ("skip_locked_cutscenes", "Skippable cutscenes: intro, title screen demo and end credits"),
    ("skip_auto_dialogues", "Automatic dialogues skippable with + (minigames, Navi: 12 sequences)"),
    ("skip_chest_cutscenes", "Chests (big and small) without cutscene: the lid opens and the item is obtained"),
]


class TriforceSpinnerWidget(QWidget):
    """Animated Triforce that highlights one piece at a time in a clockwise loop."""

    def __init__(self, size: int = 34, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._size = size
        self._active_idx = 0
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.setInterval(260)
        self._timer.timeout.connect(self._advance)
        self.hide()

    def start(self) -> None:
        self._active_idx = 0
        self.show()
        self.update()
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _advance(self) -> None:
        self._active_idx = (self._active_idx + 1) % 3
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = float(self._size)
        pad = 2.0
        w = s - 2.0 * pad
        h = w * 0.8660254
        x0 = pad
        y0 = (s - h) / 2.0

        mx = x0 + w / 2.0
        my = y0 + h / 2.0
        q_w = w / 4.0

        tris = [
            QPolygonF([QPointF(mx, y0), QPointF(mx + q_w, my), QPointF(mx - q_w, my)]),
            QPolygonF([QPointF(mx + q_w, my), QPointF(x0 + w, y0 + h), QPointF(mx, y0 + h)]),
            QPolygonF([QPointF(mx - q_w, my), QPointF(mx, y0 + h), QPointF(x0, y0 + h)]),
        ]

        lit_fill = QColor(COLORS["gold"])
        lit_edge = QColor("#8f6717")
        dim_fill = QColor("#e3d8b8")
        dim_edge = QColor("#c5b790")

        for idx, poly in enumerate(tris):
            if idx == self._active_idx:
                p.setBrush(QBrush(lit_fill))
                p.setPen(QPen(lit_edge, 1.4))
            else:
                p.setBrush(QBrush(dim_fill))
                p.setPen(QPen(dim_edge, 1.0))
            p.drawPolygon(poly)
        p.end()


class _PresetCard(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, title: str, desc: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key = key
        self._selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        self.banner = QFrame(self)
        self.banner.setFixedHeight(46)
        b_lay = QHBoxLayout(self.banner)
        b_lay.setContentsMargins(12, 0, 12, 0)
        badge_text = {"prudent": "Gentle", "ap_defaults": "Recommended", "everything": "Max Chaos"}.get(key, key)
        self.badge_lbl = QLabel(badge_text.upper(), self.banner)
        self.badge_lbl.setObjectName("FieldLabel")
        b_lay.addWidget(self.badge_lbl)
        b_lay.addStretch(1)
        lay.addWidget(self.banner)

        t_lbl = QLabel(title, self)
        t_lbl.setObjectName("CardHeading")
        lay.addWidget(t_lbl)

        d_lbl = QLabel(desc, self)
        d_lbl.setObjectName("SmallLabel")
        d_lbl.setWordWrap(True)
        lay.addWidget(d_lbl)
        lay.addStretch(1)

        self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        border = COLORS["gold"] if selected else COLORS["line"]
        bw = "2px" if selected else "1px"
        banner_bg = COLORS["gold_soft"] if selected else COLORS["green_soft"]
        self.setStyleSheet(
            "_PresetCard { background-color: " + COLORS["surface"] + "; border: " + bw + " solid " + border + "; border-radius: 10px; }"
        )
        self.banner.setStyleSheet("background-color: " + banner_bg + "; border-radius: 6px; border: none;")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)


class _GenerateThread(QThread):
    progress = Signal(str)
    finished_ok = Signal(str)
    finished_party = Signal(dict, str, str)
    finished_err = Signal(str)

    def __init__(
        self,
        nup: Path,
        mods: Path,
        settings: Settings,
        party_job: Optional[Callable[[Callable[[str], None]], Any]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._nup = nup
        self._mods = mods
        self._settings = settings
        self._party_job = party_job

    def run(self) -> None:
        try:
            if self._party_job is not None:
                party, seed_dir, note = self._party_job(lambda msg: self.progress.emit(str(msg)))
                self.finished_party.emit(party, str(seed_dir), str(note or ""))
                return
            from oot_rando.gui.generation_worker import generate_isolated
            self.progress.emit("Running upfront preflight checks…")
            randomizer_services.preflight_plain_generation(
                self._nup,
                self._mods,
                self._settings,
                archive=ARCHIVE,
                check_nup=True,
                check_game_closed=False,
            )
            self.progress.emit("Generating and installing seed into " + str(self._mods) + "…")
            result = generate_isolated(
                self._nup,
                self._mods,
                self._settings,
                ARCHIVE,
                lambda msg: self.progress.emit(str(msg)),
            )
            installed_dir = result[0] if isinstance(result, tuple) else result
            self.finished_ok.emit(str(installed_dir))
        except Exception as exc:
            self.finished_err.emit(str(exc))


class NewSeedPageQt(QWidget):
    seed_generated = Signal(str)
    party_generated = Signal(dict, str, str)

    def __init__(
        self,
        state: QtAppState,
        *,
        parties_page: Any = None,
        get_midna_window: Optional[Callable[[], Any]] = None,
        on_pause_services: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._parties_page = parties_page
        self._get_midna_window = get_midna_window
        self._on_pause_services = on_pause_services
        self._worker: Optional[_GenerateThread] = None
        self._updating = False
        self._loadout_store = SeedLoadoutStore()
        self._active_seed_loadout: str = self._loadout_store.active_name()

        self._full_values: Dict[str, Any] = dict(rando_options.preset("ap_defaults"))
        self._option_widgets: Dict[str, Tuple[str, Any]] = {}
        self._game_cbs: Dict[str, QCheckBox] = {}
        self._skip_cbs: Dict[str, QCheckBox] = {}
        self._key_ring_cbs: Dict[str, QCheckBox] = {}
        self._key_rings_container: Optional[QWidget] = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget(scroll)
        body.setObjectName("PageScrollBody")
        self._lay = QVBoxLayout(body)
        self._lay.setContentsMargins(0, 0, 6, 16)
        self._lay.setSpacing(14)
        scroll.setWidget(body)

        # 0. Seed Generation Loadouts & Optional Mod Loadout Pairing Bar
        loadout_card = QFrame(body)
        loadout_card.setObjectName("Card")
        lo_outer = QVBoxLayout(loadout_card)
        lo_outer.setContentsMargins(20, 14, 20, 14)
        lo_outer.setSpacing(6)

        lo_row = QHBoxLayout()
        lo_row.setSpacing(8)

        lo_hdr = QLabel("SEED LOADOUTS", loadout_card)
        lo_hdr.setObjectName("FieldLabel")
        lo_hdr.setToolTip(
            "Save and reuse your favorite randomizer rule sets. Optionally pair a seed loadout with a Midna mod loadout."
        )
        lo_row.addWidget(lo_hdr)

        self._seed_loadout_pills_host = QWidget(loadout_card)
        self._seed_loadout_pills_lay = QHBoxLayout(self._seed_loadout_pills_host)
        self._seed_loadout_pills_lay.setContentsMargins(0, 0, 0, 0)
        self._seed_loadout_pills_lay.setSpacing(6)
        lo_row.addWidget(self._seed_loadout_pills_host)

        self.btn_save_seed_loadout = QPushButton("Save", loadout_card)
        self.btn_save_seed_loadout.setObjectName("SecondaryButton")
        self.btn_save_seed_loadout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_seed_loadout.setToolTip("Update the active seed loadout with your current settings.")
        self.btn_save_seed_loadout.clicked.connect(self._save_or_update_seed_loadout)
        lo_row.addWidget(self.btn_save_seed_loadout)

        self.btn_new_seed_loadout = QPushButton("+ New Loadout…", loadout_card)
        self.btn_new_seed_loadout.setObjectName("SecondaryButton")
        self.btn_new_seed_loadout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_seed_loadout.setToolTip("Save your current randomizer settings (and starting items) as a named loadout.")
        self.btn_new_seed_loadout.clicked.connect(self._prompt_new_seed_loadout)
        lo_row.addWidget(self.btn_new_seed_loadout)

        self.btn_manage_seed_loadouts = QPushButton("Manage ▾", loadout_card)
        self.btn_manage_seed_loadouts.setObjectName("SecondaryButton")
        self.btn_manage_seed_loadouts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manage_seed_loadouts.setToolTip(
            "Apply, rename, duplicate, delete, or pair a seed loadout with a Midna mod loadout."
        )
        self.btn_manage_seed_loadouts.clicked.connect(self._open_seed_loadouts_menu)
        lo_row.addWidget(self.btn_manage_seed_loadouts)

        lo_row.addStretch(1)

        self.btn_import_settings_file = QPushButton("Import file / YAML…", loadout_card)
        self.btn_import_settings_file.setObjectName("SecondaryButton")
        self.btn_import_settings_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_settings_file.setToolTip("Import randomizer settings from a .json file or an Archipelago .yaml/.yml file.")
        self.btn_import_settings_file.clicked.connect(self._import_settings_or_yaml_file)
        lo_row.addWidget(self.btn_import_settings_file)

        self.btn_export_settings_file = QPushButton("Export file…", loadout_card)
        self.btn_export_settings_file.setObjectName("SecondaryButton")
        self.btn_export_settings_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_settings_file.setToolTip("Export your current randomizer settings to a .json file or Archipelago .yaml.")
        self.btn_export_settings_file.clicked.connect(self._export_settings_or_yaml_file)
        lo_row.addWidget(self.btn_export_settings_file)

        lo_outer.addLayout(lo_row)

        self.seed_loadout_pair_lbl = QLabel("", loadout_card)
        self.seed_loadout_pair_lbl.setObjectName("SmallLabel")
        self.seed_loadout_pair_lbl.setWordWrap(True)
        self.seed_loadout_pair_lbl.hide()
        lo_outer.addWidget(self.seed_loadout_pair_lbl)
        self._lay.addWidget(loadout_card)

        # 1. Preset Cards (3-column row)
        presets_grid = QGridLayout()
        presets_grid.setHorizontalSpacing(12)
        self._preset_cards: Dict[str, _PresetCard] = {}
        for col, (key, title, desc) in enumerate(PRESET_CARDS):
            presets_grid.setColumnStretch(col, 1)
            card = _PresetCard(key, title, desc, body)
            card.clicked.connect(self._apply_preset)
            presets_grid.addWidget(card, 0, col)
            self._preset_cards[key] = card
        self._lay.addLayout(presets_grid)

        # 2. Seed Name Card
        seed_card, s_lay = self._make_card(
            body,
            "Seed name",
            "The same seed name and settings reproduce the same game.",
        )
        s_row = QHBoxLayout()
        s_row.setSpacing(8)
        self.seed_edit = QLineEdit(secrets.token_hex(8), seed_card)
        s_row.addWidget(self.seed_edit, 1)

        rand_btn = QPushButton("Random", seed_card)
        rand_btn.setObjectName("SecondaryButton")
        rand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rand_btn.clicked.connect(lambda: self.seed_edit.setText(secrets.token_hex(8)))
        s_row.addWidget(rand_btn)
        s_lay.addLayout(s_row)

        str_row = QHBoxLayout()
        str_row.setContentsMargins(0, 4, 0, 0)
        str_lbl = QLabel("Seed string: the seed name and every setting in one text to share.", seed_card)
        str_lbl.setObjectName("MutedLabel")
        str_row.addWidget(str_lbl, 1)

        copy_btn = QPushButton("Copy seed string", seed_card)
        copy_btn.setObjectName("SecondaryButton")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_seed_string)
        str_row.addWidget(copy_btn)

        paste_btn = QPushButton("Paste a seed string…", seed_card)
        paste_btn.setObjectName("SecondaryButton")
        paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        paste_btn.clicked.connect(self._import_seed_string)
        str_row.addWidget(paste_btn)
        s_lay.addLayout(str_row)
        self._lay.addWidget(seed_card)

        # 3. Customize toggle row
        toggle_row = QHBoxLayout()
        toggle_row.setContentsMargins(4, 0, 4, 0)
        self.customize_btn = QPushButton("Customize settings  ▸", body)
        self.customize_btn.setObjectName("LinkButton")
        self.customize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.customize_btn.clicked.connect(self._toggle_details)
        toggle_row.addWidget(self.customize_btn)

        self.customize_hint = QLabel("", body)
        self.customize_hint.setObjectName("MutedLabel")
        toggle_row.addWidget(self.customize_hint)
        toggle_row.addStretch(1)
        self._lay.addLayout(toggle_row)

        # 4. Collapsible Customize Details
        self.details_widget = QWidget(body)
        d_lay = QVBoxLayout(self.details_widget)
        d_lay.setContentsMargins(0, 0, 0, 0)
        d_lay.setSpacing(12)
        self._build_option_groups(d_lay)
        self.details_widget.hide()
        self._lay.addWidget(self.details_widget)

        # 5. Generate & Install Card
        gen_card = QFrame(body)
        gen_card.setObjectName("Card")
        g_lay = QVBoxLayout(gen_card)
        g_lay.setContentsMargins(24, 20, 24, 22)
        g_lay.setSpacing(10)

        g_row = QHBoxLayout()
        g_row.addStretch(1)
        g_note = QLabel("Close the game first. The previous seed is archived.", gen_card)
        g_note.setObjectName("MutedLabel")
        g_row.addWidget(g_note)

        self.gen_btn = QPushButton("Generate and install", gen_card)
        self.gen_btn.setObjectName("GoldButton")
        self.gen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gen_btn.clicked.connect(self._start_generate)
        g_row.addWidget(self.gen_btn)
        g_lay.addLayout(g_row)

        self.log_box = QPlainTextEdit(gen_card)
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(120)
        self.log_box.setStyleSheet(
            "QPlainTextEdit { background-color: " + COLORS["field"] + "; color: " + COLORS["text"] + "; "
            "border: 1px solid " + COLORS["line"] + "; border-radius: 6px; padding: 8px; }"
        )
        self.log_box.hide()
        g_lay.addWidget(self.log_box)
        self._lay.addWidget(gen_card)
        self._lay.addStretch(1)

        if self._active_seed_loadout and self._loadout_store.get_loadout(self._active_seed_loadout):
            self._apply_seed_loadout(self._active_seed_loadout, apply_paired_mod=False, silent_status=True)
        else:
            self._apply_preset("ap_defaults")
        self._refresh_seed_loadout_pills()

    def _make_card(self, parent: QWidget, heading: str, subtitle: str):
        card = QFrame(parent)
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 18, 24, 20)
        lay.setSpacing(8)
        h = QLabel(heading, card)
        h.setObjectName("CardHeading")
        lay.addWidget(h)
        if subtitle:
            sub = QLabel(subtitle, card)
            sub.setObjectName("MutedLabel")
            sub.setWordWrap(True)
            lay.addWidget(sub)
        return card, lay

    def _build_option_groups(self, parent_lay: QVBoxLayout) -> None:
        visible: Dict[str, Any] = {}
        for opt in rando_options.OPTIONS:
            if opt.name in HIDDEN_OPTIONS:
                continue
            if opt.kind in ("items", "list"):
                visible[opt.name] = opt
            elif opt.kind == "bool":
                if len([v for v in (False, True) if opt.supported(v)]) > 1:
                    visible[opt.name] = opt
            elif opt.kind == "int":
                if len(list(opt.supported_ints)) > 1:
                    visible[opt.name] = opt
            else:
                sup = [v for v, _lbl, reason in opt.values if reason is None]
                if len(sup) > 1:
                    visible[opt.name] = opt

        placed = {n for _, _, names in SETTING_GROUPS for n in names}
        groups = [
            (title, note, [n for n in names if n.startswith("game:") or n in visible])
            for title, note, names in SETTING_GROUPS
        ]
        leftovers: Dict[str, List[str]] = {}
        for name, opt in visible.items():
            if name not in placed:
                leftovers.setdefault(opt.tab, []).append(name)
        for tab, names in leftovers.items():
            groups.append((tab, "", names))

        for title, note, names in groups:
            if not names:
                continue
            card, c_lay = self._make_card(self.details_widget, title, note)
            for name in names:
                if name.startswith("game:"):
                    key = name[5:]
                    cb = QCheckBox(GAME_OPTION_COPY.get(key, key), card)
                    cb.setChecked(key == "open_forest" or (key == "skulltulas_always_present" and self.state.skulltulas_always_present))
                    if key == "skulltulas_always_present":
                        cb.toggled.connect(lambda v: self.state.write_app_state(skulltulas_always_present=bool(v)))
                    self._game_cbs[key] = cb
                    c_lay.addWidget(cb)
                else:
                    self._add_option_row(c_lay, card, visible[name])
            parent_lay.addWidget(card)

        # Quality of life skips card
        qol_card, q_lay = self._make_card(
            self.details_widget,
            "Quality of life",
            "Choose each option for your game.",
        )
        for key, label in SKIP_OPTIONS:
            cb = QCheckBox(label, qol_card)
            cb.setChecked(True)
            self._skip_cbs[key] = cb
            q_lay.addWidget(cb)
        self.turbo_qol_cb = QCheckBox("Turbo A: hold A in a dialogue", qol_card)
        self.turbo_qol_cb.setToolTip("While the app is open, holding A advances dialogue rapidly and pressing X skips cutscenes.")
        self.turbo_qol_cb.setChecked(self.state.turbo_enabled)
        self.turbo_qol_cb.toggled.connect(self.state.set_turbo_enabled)
        self.state.state_changed.connect(self._sync_turbo_qol)
        q_lay.addWidget(self.turbo_qol_cb)
        parent_lay.addWidget(qol_card)

    def _add_option_row(self, parent_lay: QVBoxLayout, card: QWidget, opt: Any) -> None:
        if opt.kind == "items":
            row = QHBoxLayout()
            row.setSpacing(10)
            lbl = QLabel(opt.label, card)
            lbl.setToolTip(opt.help or "")
            row.addWidget(lbl)

            preview = QLabel("None", card)
            preview.setObjectName("SmallLabel")
            preview.setWordWrap(True)
            row.addWidget(preview, 1)

            btn = QPushButton("Choose items…", card)
            btn.setObjectName("SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self._open_starting_items_dialog)
            row.addWidget(btn)
            parent_lay.addLayout(row)
            self._option_widgets[opt.name] = ("items", preview)
            return

        if opt.kind == "list":
            container = QWidget(card)
            c_lay = QVBoxLayout(container)
            c_lay.setContentsMargins(0, 4, 0, 2)
            c_lay.setSpacing(6)
            lbl = QLabel(opt.label, container)
            lbl.setToolTip(opt.help or "")
            c_lay.addWidget(lbl)
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(4)
            cbs: Dict[str, QCheckBox] = {}
            for idx, (val, text, reason) in enumerate(opt.values):
                if reason is not None:
                    continue
                cb = QCheckBox(text, container)
                cb.toggled.connect(lambda _=False, n=opt.name: self._on_list_changed(n))
                grid.addWidget(cb, idx // 2, idx % 2)
                cbs[val] = cb
            c_lay.addLayout(grid)
            parent_lay.addWidget(container)
            if opt.name == "key_rings_list":
                self._key_rings_container = container
            self._key_ring_cbs = cbs
            self._option_widgets[opt.name] = ("list", cbs)
            return

        if opt.kind == "bool":
            cb = QCheckBox(opt.label, card)
            cb.setToolTip(opt.help or "")
            cb.toggled.connect(lambda v, n=opt.name: self._on_option_changed(n, bool(v)))
            parent_lay.addWidget(cb)
            self._option_widgets[opt.name] = ("bool", cb)
            return

        row = QHBoxLayout()
        row.setSpacing(12)
        lbl = QLabel(opt.label, card)
        lbl.setToolTip(opt.help or "")
        row.addWidget(lbl, 1)

        if opt.kind == "int":
            spin = QSpinBox(card)
            min_v = max(1, int(opt.minimum)) if opt.name == "chicken_count" else int(opt.minimum)
            spin.setRange(min_v, int(opt.maximum))
            spin.setFixedWidth(90)
            spin.valueChanged.connect(lambda v, n=opt.name: self._on_option_changed(n, int(v)))
            row.addWidget(spin)
            self._option_widgets[opt.name] = ("int", spin)
        else:
            combo = QComboBox(card)
            combo.setMinimumWidth(240)
            for val, text, reason in opt.values:
                if reason is not None:
                    continue
                if opt.name == "spiritual_stones" and val == "door":
                    continue
                combo.addItem(text, val)
            combo.currentIndexChanged.connect(
                lambda _idx, n=opt.name, c=combo: self._on_option_changed(n, c.currentData())
            )
            row.addWidget(combo)
            self._option_widgets[opt.name] = ("choice", combo)
        parent_lay.addLayout(row)

    def _toggle_details(self) -> None:
        showing = not self.details_widget.isVisible()
        self.details_widget.setVisible(showing)
        self.customize_btn.setText("Customize settings  ▾" if showing else "Customize settings  ▸")

    def _open_starting_items_dialog(self) -> None:
        current = dict(self._full_values.get("start_inventory_from_pool") or {})
        dlg = StartingItemsDialog(current, parent=self)
        if dlg.exec() == StartingItemsDialog.DialogCode.Accepted:
            chosen = dlg.selected_items()
            self._full_values["start_inventory_from_pool"] = chosen
            self._refresh_starting_items_preview()
            self._update_preset_highlight()

    def _refresh_starting_items_preview(self) -> None:
        entry = self._option_widgets.get("start_inventory_from_pool")
        if entry is None:
            return
        preview_lbl = entry[1]
        items = self._full_values.get("start_inventory_from_pool") or {}
        if not items:
            preview_lbl.setText("None")
        else:
            preview_lbl.setText(rando_options.format_items(items))

    def _sync_key_rings_visibility(self) -> None:
        if self._key_rings_container is None:
            return
        val = str(self._full_values.get("key_rings") or "").strip().lower()
        self._key_rings_container.setVisible(val == "choose")

    def _on_option_changed(self, name: str, value: Any) -> None:
        if self._updating:
            return
        self._full_values[name] = value
        if name == "key_rings":
            self._sync_key_rings_visibility()
        self._update_preset_highlight()

    def _on_list_changed(self, name: str) -> None:
        if self._updating:
            return
        entry = self._option_widgets.get(name)
        if entry is None:
            return
        cbs = entry[1]
        self._full_values[name] = tuple(val for val, cb in cbs.items() if cb.isChecked())
        self._update_preset_highlight()

    def _apply_preset(self, key: str) -> None:
        self._active_seed_loadout = ""
        self._loadout_store.set_active_name("")
        self._apply_full_dict(rando_options.preset(key))
        self._refresh_seed_loadout_pills()

    def _apply_full_dict(self, values: Dict[str, Any]) -> None:
        self._updating = True
        try:
            self._full_values = dict(rando_options.validate(values))
            for name, (kind, widget) in self._option_widgets.items():
                val = self._full_values.get(name)
                if kind == "bool":
                    widget.setChecked(bool(val))
                elif kind == "int":
                    clamped = max(widget.minimum(), min(widget.maximum(), int(val)))
                    widget.setValue(clamped)
                    self._full_values[name] = clamped
                elif kind == "choice":
                    idx = widget.findData(val)
                    if idx >= 0:
                        widget.setCurrentIndex(idx)
                elif kind == "list":
                    chosen = set(val or ())
                    for item_val, cb in widget.items():
                        cb.setChecked(item_val in chosen)
            self._refresh_starting_items_preview()
        finally:
            self._updating = False
        self._sync_key_rings_visibility()
        self._update_preset_highlight()

    def _update_preset_highlight(self) -> None:
        try:
            current_vals = rando_options.validate(self._full_values)
        except Exception:
            return
        matched = None
        for key, _title, _desc in PRESET_CARDS:
            p_vals = dict(rando_options.validate(rando_options.preset(key)), fast_chests=current_vals["fast_chests"])
            if p_vals == current_vals:
                matched = key
                break
        for key, card in self._preset_cards.items():
            card.set_selected(key == matched)
        self.customize_hint.setText("" if matched else "Custom settings")

    def build_settings(self) -> Settings:
        seed_text = self.seed_edit.text().strip() or secrets.token_hex(8)
        self.seed_edit.setText(seed_text)
        full = dict(rando_options.validate(self._full_values))
        return Settings(
            seed=seed_text,
            randomize_chests=False,
            avoid_vanilla=True,
            open_forest=self._game_cbs["open_forest"].isChecked() if "open_forest" in self._game_cbs else True,
            skip_locked_cutscenes=self._skip_cbs["skip_locked_cutscenes"].isChecked(),
            skip_auto_dialogues=self._skip_cbs["skip_auto_dialogues"].isChecked(),
            skip_chest_cutscenes=self._skip_cbs["skip_chest_cutscenes"].isChecked(),
            skulltulas_always_present=self._game_cbs["skulltulas_always_present"].isChecked() if "skulltulas_always_present" in self._game_cbs else False,
            full=full,
        )

    def _copy_seed_string(self) -> None:
        try:
            text = settings_string.encode(self.build_settings())
            QApplication.clipboard().setText(text)
            self.state.status_changed.emit(
                "Seed string copied (" + str(len(text)) + " characters). Share it with version " + __version__ + "."
            )
        except Exception as exc:
            QMessageBox.warning(self, "Copy seed string", str(exc))

    def _import_seed_string(self) -> None:
        clip = (QApplication.clipboard().text() or "").strip()
        initial = clip if clip.upper().startswith(settings_string.PREFIX) else ""
        text, ok = QInputDialog.getText(
            self,
            "Paste a seed string",
            "Seed string (starts with " + settings_string.PREFIX + "):",
            text=initial,
        )
        if not ok or not text.strip():
            return
        try:
            settings, version = settings_string.decode(text)
            if version != GENERATOR_VERSION:
                ans = QMessageBox.question(
                    self,
                    "Other randomizer version",
                    "This seed string comes from generator " + str(version)
                    + "; this application uses " + str(GENERATOR_VERSION)
                    + ". Import anyway?",
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
            self.apply_settings(settings)
            self.state.status_changed.emit("Seed string imported: " + settings.seed)
        except Exception as exc:
            QMessageBox.warning(self, "Import seed string", str(exc))

    def _midna_win(self) -> Any:
        if self._get_midna_window is None:
            return None
        try:
            return self._get_midna_window()
        except Exception:
            return None

    def _refresh_seed_loadout_pills(self) -> None:
        if not hasattr(self, "_seed_loadout_pills_lay"):
            return
        while self._seed_loadout_pills_lay.count():
            child = self._seed_loadout_pills_lay.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()

        loadouts = self._loadout_store.list_loadouts()
        if self._active_seed_loadout and self._active_seed_loadout not in loadouts:
            self._active_seed_loadout = ""

        names = sorted(loadouts.keys(), key=str.casefold)
        for lname in names[:4]:
            is_cur = (lname == self._active_seed_loadout)
            pdata = loadouts.get(lname) or {}
            mod_link = str(pdata.get("linked_mod_loadout") or "").strip()
            lbl = ("★ " + lname) if is_cur else lname
            btn = QPushButton(lbl, self._seed_loadout_pills_host)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tip = "Apply seed loadout: " + lname
            if mod_link:
                tip += " (Paired with Midna mod loadout: " + mod_link + ")"
            btn.setToolTip(tip)
            if is_cur:
                btn.setStyleSheet(
                    "QPushButton { background-color: " + COLORS["gold_soft"] + "; color: " + COLORS["gold_text"] + "; "
                    "border: 1px solid " + COLORS["gold"] + "; border-radius: 11px; padding: 3px 11px; font-weight: 700; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background-color: " + COLORS["field"] + "; color: " + COLORS["text"] + "; "
                    "border: 1px solid " + COLORS["line_strong"] + "; border-radius: 11px; padding: 3px 11px; font-weight: 600; }"
                    "QPushButton:hover { background-color: " + COLORS["field_hover"] + "; border-color: " + COLORS["green"] + "; }"
                )
            btn.clicked.connect(lambda _c=False, n=lname: self._apply_seed_loadout(n))
            self._seed_loadout_pills_lay.addWidget(btn)

        if not names:
            empty_lbl = QLabel("(None saved yet)", self._seed_loadout_pills_host)
            empty_lbl.setObjectName("SmallLabel")
            self._seed_loadout_pills_lay.addWidget(empty_lbl)

        self.btn_save_seed_loadout.setEnabled(bool(self._active_seed_loadout))
        if self._active_seed_loadout:
            short_n = self._active_seed_loadout[:14]
            self.btn_save_seed_loadout.setText("Save " + chr(39) + short_n + chr(39))
            cur_entry = loadouts.get(self._active_seed_loadout) or {}
            linked_mod = str(cur_entry.get("linked_mod_loadout") or "").strip()
            if linked_mod:
                self.seed_loadout_pair_lbl.setText(
                    "Paired with Midna Mod Loadout: " + linked_mod + " (applied automatically when this seed loadout is chosen)"
                )
                self.seed_loadout_pair_lbl.show()
            else:
                self.seed_loadout_pair_lbl.setText(
                    "Active seed loadout: " + self._active_seed_loadout + " · Mod loadout kept independent (use Manage ▾ to pair)"
                )
                self.seed_loadout_pair_lbl.show()
        else:
            self.btn_save_seed_loadout.setText("Save")
            self.seed_loadout_pair_lbl.hide()

    def _capture_seed_loadout_kwargs(self) -> Dict[str, Any]:
        coerced, _ = coerce_full_options(self._full_values)
        return {
            "open_forest": self._game_cbs["open_forest"].isChecked() if "open_forest" in self._game_cbs else True,
            "skulltulas_always_present": self._game_cbs["skulltulas_always_present"].isChecked() if "skulltulas_always_present" in self._game_cbs else False,
            "skip_locked_cutscenes": self._skip_cbs["skip_locked_cutscenes"].isChecked(),
            "skip_auto_dialogues": self._skip_cbs["skip_auto_dialogues"].isChecked(),
            "skip_chest_cutscenes": self._skip_cbs["skip_chest_cutscenes"].isChecked(),
            "full_values": coerced,
        }

    def _save_or_update_seed_loadout(self) -> None:
        if self._active_seed_loadout and self._loadout_store.get_loadout(self._active_seed_loadout):
            try:
                self._loadout_store.save_loadout(self._active_seed_loadout, **self._capture_seed_loadout_kwargs())
                self._refresh_seed_loadout_pills()
                self.state.status_changed.emit("Updated seed loadout: " + self._active_seed_loadout)
            except Exception as exc:
                QMessageBox.warning(self, "Save seed loadout", str(exc))
        else:
            self._prompt_new_seed_loadout()

    def _prompt_new_seed_loadout(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            "New Seed Loadout",
            "Seed loadout name (e.g. Fast Adult Keysanity, Chill Co-op):",
        )
        if not ok or not name.strip():
            return
        clean = name.strip()
        try:
            self._loadout_store.save_loadout(clean, **self._capture_seed_loadout_kwargs())
            self._active_seed_loadout = clean
            self._refresh_seed_loadout_pills()
            self.state.status_changed.emit("Saved seed loadout: " + clean)
        except Exception as exc:
            QMessageBox.warning(self, "New seed loadout", str(exc))

    def _apply_seed_loadout(
        self,
        name: str,
        *,
        apply_paired_mod: bool = True,
        silent_status: bool = False,
    ) -> bool:
        resolved = self._loadout_store.resolve_loadout_payload(name)
        if resolved is None:
            return False
        payload, notes = resolved
        self._active_seed_loadout = name
        self._loadout_store.set_active_name(name)

        if "open_forest" in self._game_cbs:
            self._game_cbs["open_forest"].setChecked(bool(payload["open_forest"]))
        if "skulltulas_always_present" in self._game_cbs:
            self._game_cbs["skulltulas_always_present"].setChecked(bool(payload["skulltulas_always_present"]))
        for k in ("skip_locked_cutscenes", "skip_auto_dialogues", "skip_chest_cutscenes"):
            if k in self._skip_cbs:
                self._skip_cbs[k].setChecked(bool(payload[k]))
        self._apply_full_dict(payload["full"])

        paired_mod = str(payload.get("linked_mod_loadout") or "").strip()
        mod_applied = False
        if apply_paired_mod and paired_mod:
            mod_applied = apply_midna_preset_headless_or_live(paired_mod, self._midna_win())

        self._refresh_seed_loadout_pills()
        if not silent_status:
            msg = "Applied seed loadout: " + name
            if mod_applied:
                msg += " + Mod Loadout: " + paired_mod
            elif notes:
                msg += " (" + str(len(notes)) + " legacy option(s) updated)"
            self.state.status_changed.emit(msg)
        return True

    def _open_seed_loadouts_menu(self) -> None:
        menu = QMenu(self)
        act_new = menu.addAction("+ Save Current Settings as New Loadout…")
        act_new.triggered.connect(self._prompt_new_seed_loadout)

        loadouts = self._loadout_store.list_loadouts()
        if loadouts:
            menu.addSeparator()
            apply_m = menu.addMenu("Apply Seed Loadout")
            ren_m = menu.addMenu("Rename Seed Loadout")
            dup_m = menu.addMenu("Duplicate Seed Loadout")
            del_m = menu.addMenu("Delete Seed Loadout")

            for lname in sorted(loadouts.keys(), key=str.casefold):
                pdata = loadouts.get(lname) or {}
                linked_mod = str(pdata.get("linked_mod_loadout") or "").strip()
                disp = (lname + "  ·  Mods: " + linked_mod) if linked_mod else lname
                a = apply_m.addAction(disp)
                a.triggered.connect(lambda _c=False, n=lname: self._apply_seed_loadout(n))

                r = ren_m.addAction(lname + "…")
                def _do_ren(_c=False, n=lname):
                    nn, ok = QInputDialog.getText(self, "Rename Seed Loadout", "New name:", text=n)
                    if ok and nn.strip():
                        try:
                            self._loadout_store.rename_loadout(n, nn.strip())
                            if self._active_seed_loadout == n:
                                self._active_seed_loadout = nn.strip()
                            self._refresh_seed_loadout_pills()
                        except Exception as exc:
                            QMessageBox.warning(self, "Rename seed loadout", str(exc))
                r.triggered.connect(_do_ren)

                dup = dup_m.addAction(lname + "…")
                def _do_dup(_c=False, n=lname):
                    nn, ok = QInputDialog.getText(self, "Duplicate Seed Loadout", "Copy name:", text=n + " (Copy)")
                    if ok and nn.strip():
                        try:
                            self._loadout_store.duplicate_loadout(n, nn.strip())
                            self._active_seed_loadout = nn.strip()
                            self._refresh_seed_loadout_pills()
                        except Exception as exc:
                            QMessageBox.warning(self, "Duplicate seed loadout", str(exc))
                dup.triggered.connect(_do_dup)

                d = del_m.addAction(lname)
                def _do_del(_c=False, n=lname):
                    self._loadout_store.delete_loadout(n)
                    if self._active_seed_loadout == n:
                        self._active_seed_loadout = ""
                    self._refresh_seed_loadout_pills()
                    self.state.status_changed.emit("Deleted seed loadout: " + n)
                d.triggered.connect(_do_del)

            if self._active_seed_loadout and self._active_seed_loadout in loadouts:
                menu.addSeparator()
                pair_m = menu.addMenu("Pair " + chr(39) + self._active_seed_loadout[:18] + chr(39) + " with Midna Mod Loadout")
                cur_link = str((loadouts.get(self._active_seed_loadout) or {}).get("linked_mod_loadout") or "").strip()
                act_indep = pair_m.addAction(("✓ " if not cur_link else "") + "(None — Keep Mod Loadout Independent)")
                def _clear_pair(_c=False):
                    self._loadout_store.set_linked_mod_loadout(self._active_seed_loadout, "")
                    self._refresh_seed_loadout_pills()
                    self.state.status_changed.emit("Unpaired mod loadout from " + self._active_seed_loadout)
                act_indep.triggered.connect(_clear_pair)

                mod_names = list_available_midna_presets(self._midna_win())
                if mod_names:
                    pair_m.addSeparator()
                    for mname in mod_names:
                        ma = pair_m.addAction(("✓ " if cur_link == mname else "") + mname)
                        def _set_pair(_c=False, target_m=mname):
                            self._loadout_store.set_linked_mod_loadout(self._active_seed_loadout, target_m)
                            self._refresh_seed_loadout_pills()
                            self.state.status_changed.emit(
                                "Paired seed loadout " + chr(39) + self._active_seed_loadout + chr(39) + " with mod loadout " + chr(39) + target_m + chr(39)
                            )
                        ma.triggered.connect(_set_pair)
                else:
                    no_m = pair_m.addAction("(Save a Mod Loadout in Midna" + chr(39) + "s Devotion first)")
                    no_m.setEnabled(False)
        else:
            empty_act = menu.addAction("(No saved seed loadouts yet)")
            empty_act.setEnabled(False)

        menu.exec(self.btn_manage_seed_loadouts.mapToGlobal(self.btn_manage_seed_loadouts.rect().bottomLeft()))

    def _import_settings_or_yaml_file(self) -> None:
        chosen = native_dialogs.ask_open_file(
            title="Import settings (.json) or Archipelago YAML (.yaml / .yml)",
            initialdir="",
            filetypes=[
                ("Settings or YAML", "*.json *.yaml *.yml"),
                ("JSON settings", "*.json"),
                ("Archipelago YAML", "*.yaml *.yml"),
                ("All files", "*.*"),
            ],
            qt_parent=self,
        )
        if not chosen:
            return
        p = Path(chosen)
        try:
            text = p.read_text(encoding="utf-8")
            if p.suffix.lower() in (".yaml", ".yml"):
                vals, ignored = rando_options.from_ap_yaml(text)
                coerced, c_notes = coerce_full_options(vals)
                self._active_seed_loadout = ""
                self._apply_full_dict(coerced)
                self._refresh_seed_loadout_pills()
                all_notes = list(ignored) + list(c_notes)
                if all_notes:
                    preview = chr(10).join("• " + n for n in all_notes[:10])
                    QMessageBox.information(
                        self,
                        "YAML imported with notes",
                        "Imported YAML settings." + chr(10) + chr(10) + preview,
                    )
                self.state.status_changed.emit("Imported Archipelago YAML: " + p.name)
            else:
                raw = json.loads(text)
                if not isinstance(raw, dict):
                    raise ValueError("Invalid JSON settings file.")
                s_dict = raw.get("settings") if isinstance(raw.get("settings"), dict) else raw
                if "full" in s_dict and isinstance(s_dict.get("full"), dict):
                    coerced, _ = coerce_full_options(s_dict["full"])
                    s_copy = dict(s_dict)
                    s_copy["full"] = coerced
                    settings = Settings.from_dict(s_copy)
                    self._active_seed_loadout = ""
                    self.apply_settings(settings)
                else:
                    coerced, _ = coerce_full_options(s_dict)
                    self._active_seed_loadout = ""
                    self._apply_full_dict(coerced)
                self._refresh_seed_loadout_pills()
                self.state.status_changed.emit("Imported settings file: " + p.name)
        except Exception as exc:
            QMessageBox.warning(self, "Import settings", str(exc))

    def _export_settings_or_yaml_file(self) -> None:
        chosen = native_dialogs.ask_save_file(
            title="Export settings (.json) or Archipelago YAML (.yaml)",
            initialdir="",
            initialfile="oot_rando_settings.json",
            defaultextension=".json",
            filetypes=[
                ("JSON settings", "*.json"),
                ("Archipelago YAML", "*.yaml"),
            ],
            qt_parent=self,
        )
        if not chosen:
            return
        p = Path(chosen)
        try:
            settings = self.build_settings()
            if p.suffix.lower() in (".yaml", ".yml"):
                yaml_txt = rando_options.to_ap_yaml(
                    settings.full or rando_options.defaults(),
                    name=self.state.slot or "Player",
                    open_forest=settings.open_forest,
                )
                p.write_text(yaml_txt, encoding="utf-8")
                self.state.status_changed.emit("Exported Archipelago YAML: " + str(p))
            else:
                p.write_text(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                self.state.status_changed.emit("Exported settings JSON: " + str(p))
        except Exception as exc:
            QMessageBox.warning(self, "Export settings", str(exc))

    def apply_settings(self, settings: Settings) -> None:
        self.seed_edit.setText(settings.seed)
        if "open_forest" in self._game_cbs:
            self._game_cbs["open_forest"].setChecked(bool(settings.open_forest))
        if "skulltulas_always_present" in self._game_cbs:
            self._game_cbs["skulltulas_always_present"].setChecked(bool(settings.skulltulas_always_present))
        for key, cb in self._skip_cbs.items():
            cb.setChecked(bool(getattr(settings, key, False)))
        if settings.full is not None:
            self._apply_full_dict(settings.full)

    def start_regeneration(self, settings: Settings, suggested_party_name: str = "") -> None:
        self.apply_settings(settings)
        self._suggested_party_name = suggested_party_name.strip()
        try:
            self._start_generate()
        finally:
            self._suggested_party_name = ""

    def _start_generate(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if not self.state.nup or not Path(self.state.nup).is_file():
            QMessageBox.warning(self, "Game file missing", "Choose your OoT Remake .nup file in Setup first.")
            return
        if not self.state.mods or not Path(self.state.mods).is_dir():
            QMessageBox.warning(self, "Mods folder missing", "Choose your Mods folder in Setup first.")
            return
        try:
            settings = self.build_settings()
            settings.validate_supported()
        except Exception as exc:
            QMessageBox.warning(self, "Invalid settings", str(exc))
            return

        party_job = None
        pp = self._parties_page
        if pp is not None and getattr(pp, "_parties_enabled", False) and getattr(pp, "party_library", None) is not None:
            from PySide6.QtWidgets import QInputDialog
            from oot_rando.gui_qt.midna_bridge import generate_for_party

            default_party = getattr(self, "_suggested_party_name", "") or settings.seed
            party_name, ok = QInputDialog.getText(self, "New party", "Party name:", text=default_party)
            if not ok or not party_name.strip():
                return
            party_name = party_name.strip()
            saves_root = pp.resolve_save_destination(Path(self.state.mods), parent=self)
            if saves_root is None:
                return
            if self._on_pause_services is not None:
                try:
                    self._on_pause_services()
                except Exception:
                    pass
            lib = pp.party_library
            ap_addr = self.state.ap_address
            out_addr = ap_addr if self.state.party_context else None
            midna_win = self._get_midna_window() if self._get_midna_window is not None else None
            nup_p = Path(self.state.nup)
            mods_p = Path(self.state.mods)

            def _party_job(progress):
                return generate_for_party(
                    lib,
                    party_name,
                    nup_p,
                    mods_p,
                    saves_root,
                    settings,
                    progress,
                    ap_address=ap_addr,
                    outgoing_address=out_addr,
                    midna_window=midna_win,
                )

            party_job = _party_job

        self.log_box.clear()
        self.log_box.show()
        self.gen_btn.setEnabled(False)
        self.state.busy_changed.emit(True)
        self.state.status_changed.emit("Generating seed " + settings.seed + "…")

        self._worker = _GenerateThread(Path(self.state.nup), Path(self.state.mods), settings, party_job=party_job, parent=self)
        self._worker.progress.connect(self._on_generate_progress)
        self._worker.finished_ok.connect(self._on_generate_ok)
        self._worker.finished_party.connect(self._on_generate_party_ok)
        self._worker.finished_err.connect(self._on_generate_err)
        self._worker.start()

    def _on_generate_progress(self, line: str) -> None:
        text = str(line or "").strip()
        if not text:
            return
        self.log_box.appendPlainText(text)
        self.state.status_changed.emit(text)

    def _on_generate_ok(self, installed_dir: str) -> None:
        self.state.busy_changed.emit(False)
        self.gen_btn.setEnabled(True)
        self.log_box.appendPlainText("Done! Installed to: " + installed_dir)
        self.state.status_changed.emit("Seed generated and installed.")
        self.seed_generated.emit(installed_dir)

    def _on_generate_party_ok(self, party: dict, seed_dir: str, note: str) -> None:
        self.state.busy_changed.emit(False)
        self.gen_btn.setEnabled(True)
        self.log_box.appendPlainText("Done! Party ready: " + str(party.get("name", "")))
        self.party_generated.emit(party, seed_dir, note)

    def _on_generate_err(self, message: str) -> None:
        self.state.busy_changed.emit(False)
        self.gen_btn.setEnabled(True)
        self.log_box.appendPlainText("Error: " + message)
        self.state.status_changed.emit("Generation failed.")
        QMessageBox.warning(self, "Generation failed", message)

    def _sync_turbo_qol(self) -> None:
        if hasattr(self, "turbo_qol_cb"):
            self.turbo_qol_cb.blockSignals(True)
            self.turbo_qol_cb.setChecked(self.state.turbo_enabled)
            self.turbo_qol_cb.blockSignals(False)
