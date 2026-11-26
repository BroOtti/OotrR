# Hyrule parchment and forest-green Qt theme matching the classic OoT Randomizer palette.
from pathlib import Path

from PySide6.QtCore import QDir
from PySide6.QtGui import QFont, QFontDatabase

COLORS = {
    "page": "#f2eee3",
    "surface": "#fffdf8",
    "field": "#f7f3ea",
    "field_hover": "#efe9db",
    "line": "#e3dccb",
    "line_strong": "#cfc5ad",
    "border_control": "#8a806d",
    "text": "#1f2a24",
    "muted": "#6c766d",
    "faint": "#a3a99f",
    "green": "#2f7a55",
    "green_dark": "#245a45",
    "green_soft": "#e4efe7",
    "gold": "#d5a62b",
    "gold_hover": "#e2b746",
    "gold_pressed": "#c0921c",
    "gold_text": "#2b2108",
    "blue": "#2f5f8f",
    "sidebar": "#163a2d",
    "sidebar_hover": "#1e4a3a",
    "sidebar_active": "#245a45",
    "sidebar_text": "#b9d2c2",
    "sidebar_muted": "#7f9e8d",
    "track_off": "#d8d0bd",
    "amber": "#b3741a",
    "gold_soft": "#f8eecf",
    "hero_line": "#2c5a48",
}

MIDNA_DARK_SIDEBAR = {
    "bg": "#121824",
    "fg": "#dce8f5",
    "muted": "#8da4be",
    "hover_bg": "#1b2538",
    "active_bg": "#233552",
    "accent": "#64b5f6",
    "action_bg": "#172030",
    "action_fg": "#90caf9",
    "brand_fg": "#eef5fc",
}

STATE_COLORS = {
    "done": "#9aa197",
    "available": "#2f7a55",
    "partial": "#9a7412",
    "blocked": "#a3562e",
    "unknown": "#4d6c8c",
}

NAV_ICONS = {
    "home": chr(0xE80F),
    "parties": chr(0xE8F1),
    "newseed": chr(0xE710),
    "setup": chr(0xE713),
    "tracker": chr(0xE707),
    "multiworld": chr(0xE774),
    "spoiler": chr(0xE890),
    "help": chr(0xE897),
}


def register_theme_assets() -> None:
    asset_dir = str(Path(__file__).resolve().parent)
    if asset_dir not in QDir.searchPaths("guiqt"):
        QDir.addSearchPath("guiqt", asset_dir)


def _q(value: str) -> str:
    return chr(34) + value + chr(34)


def pick_font_family(*candidates: str) -> str:
    available = set(QFontDatabase.families())
    for name in candidates:
        if name in available:
            return name
    return QFont().defaultFamily()


class FontsQt:
    def __init__(self) -> None:
        register_theme_assets()
        self.ui = pick_font_family("Segoe UI", "Noto Sans", "DejaVu Sans", "Helvetica")
        self.strong = pick_font_family("Segoe UI Semibold", self.ui)
        self.display = pick_font_family("Georgia", "Cambria", "DejaVu Serif", "Times New Roman", self.ui)
        self.mono = pick_font_family("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New")
        available = set(QFontDatabase.families())
        self.icons = next((n for n in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if n in available), "")
        self.has_icons = bool(self.icons)

    def make(self, family: str, point_size: int, bold: bool = False) -> QFont:
        font = QFont(family, point_size)
        font.setBold(bold)
        return font


def build_shell_stylesheet(fonts: FontsQt) -> str:
    register_theme_assets()
    c = COLORS
    ui = _q(fonts.ui)
    strong = _q(fonts.strong)
    display = _q(fonts.display)
    rules = [
        "QWidget#ShellContent { background-color: " + c["page"] + "; color: " + c["text"] + "; font-family: " + ui + "; font-size: 10pt; }",
        "QScrollArea#PageScroll, QWidget#PageScrollBody { background: transparent; border: none; }",
        "QLabel { color: " + c["text"] + "; background: transparent; }",
        "QLabel#PageTitle { font-family: " + display + "; font-size: 22pt; font-weight: 700; color: " + c["text"] + "; }",
        "QLabel#PageSubtitle { font-family: " + ui + "; font-size: 10pt; color: " + c["muted"] + "; }",
        "QLabel#SeedChip { font-family: " + strong + "; font-size: 9pt; color: " + c["green"] + "; background-color: " + c["green_soft"] + "; border: 1px solid " + c["line"] + "; border-radius: 12px; padding: 4px 12px; }",
        "QFrame#HeroCard { background-color: " + c["sidebar"] + "; border: 1px solid " + c["hero_line"] + "; border-radius: 12px; }",
        "QLabel#HeroField { font-family: " + strong + "; font-size: 8.5pt; font-weight: 600; color: " + c["sidebar_text"] + "; letter-spacing: 0.5px; }",
        "QLabel#HeroTitle { font-family: " + display + "; font-size: 19pt; font-weight: 700; color: #f4eedc; }",
        "QLabel#HeroProgress { font-family: " + strong + "; font-size: 10pt; font-weight: 600; color: #f4eedc; }",
        "QLabel#HeroMuted { font-family: " + ui + "; font-size: 10pt; color: " + c["sidebar_text"] + "; }",
        "QProgressBar#HeroBar { background-color: " + c["hero_line"] + "; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; }",
        "QProgressBar#HeroBar::chunk { background-color: " + c["gold"] + "; border-radius: 4px; }",
        "QPushButton#HeroSecondary { background-color: " + c["sidebar_hover"] + "; color: #f4eedc; font-family: " + strong + "; font-weight: 600; border: 1px solid " + c["hero_line"] + "; border-radius: 8px; padding: 8px 16px; }",
        "QPushButton#HeroSecondary:hover { background-color: " + c["sidebar_active"] + "; }",
        "QFrame#Card { background-color: " + c["surface"] + "; border: 1px solid " + c["line"] + "; border-radius: 10px; }",
        "QLabel#CardHeading { font-family: " + strong + "; font-size: 12pt; font-weight: 600; color: " + c["text"] + "; }",
        "QLabel#FieldLabel { font-family: " + strong + "; font-size: 8.5pt; font-weight: 600; color: " + c["muted"] + "; letter-spacing: 0.4px; }",
        "QLabel#ValueLabel { font-family: " + strong + "; font-size: 10pt; font-weight: 600; color: " + c["text"] + "; }",
        "QLabel#MutedLabel { color: " + c["muted"] + "; }",
        "QLabel#SmallLabel { color: " + c["muted"] + "; font-size: 9pt; }",
        "QLabel#StatusLabel { color: " + c["muted"] + "; font-size: 9pt; }",
        "QFrame#RuleLine { background-color: " + c["line"] + "; max-height: 1px; min-height: 1px; border: none; }",
        "QLineEdit, QSpinBox, QComboBox { background-color: " + c["field"] + "; color: " + c["text"] + "; border: 1px solid " + c["line_strong"] + "; border-radius: 6px; padding: 6px 10px; selection-background-color: " + c["green"] + "; selection-color: #ffffff; }",
        "QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid " + c["green"] + "; background-color: " + c["surface"] + "; }",
        "QComboBox::drop-down { border: none; width: 24px; }",
        "QComboBox::down-arrow { image: url(guiqt:chevron_down.svg); width: 14px; height: 14px; }",
        "QComboBox QAbstractItemView { background-color: " + c["surface"] + "; color: " + c["text"] + "; border: 1px solid " + c["line_strong"] + "; selection-background-color: " + c["green_soft"] + "; selection-color: " + c["text"] + "; }",
        "QCheckBox, QRadioButton { color: " + c["text"] + "; spacing: 9px; background: transparent; padding: 2px 0px; }",
        "QCheckBox::indicator { width: 18px; height: 18px; border-radius: 5px; background-color: " + c["field"] + "; border: 2px solid " + c["border_control"] + "; }",
        "QCheckBox::indicator:hover { background-color: " + c["field_hover"] + "; border: 2px solid " + c["green"] + "; }",
        "QCheckBox::indicator:checked { background-color: " + c["green"] + "; border: 2px solid " + c["green_dark"] + "; image: url(guiqt:check_mark.svg); }",
        "QCheckBox::indicator:checked:hover { background-color: " + c["green_dark"] + "; border: 2px solid " + c["sidebar"] + "; }",
        "QCheckBox::indicator:disabled { background-color: " + c["line"] + "; border: 2px solid " + c["line_strong"] + "; }",
        "QRadioButton::indicator { width: 18px; height: 18px; border-radius: 9px; background-color: " + c["field"] + "; border: 2px solid " + c["border_control"] + "; }",
        "QRadioButton::indicator:hover { background-color: " + c["field_hover"] + "; border: 2px solid " + c["green"] + "; }",
        "QRadioButton::indicator:checked { background-color: " + c["green"] + "; border: 2px solid " + c["green_dark"] + "; image: url(guiqt:radio_dot.svg); }",
        "QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 0px; }",
        "QScrollBar::handle:vertical { background: " + c["line_strong"] + "; border-radius: 5px; min-height: 28px; }",
        "QScrollBar::handle:vertical:hover { background: " + c["border_control"] + "; }",
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }",
        "QPushButton#GoldButton { background-color: " + c["gold"] + "; color: " + c["gold_text"] + "; font-family: " + strong + "; font-weight: 600; border: none; border-radius: 8px; padding: 8px 20px; }",
        "QPushButton#GoldButton:hover { background-color: " + c["gold_hover"] + "; }",
        "QPushButton#GoldButton:pressed { background-color: " + c["gold_pressed"] + "; }",
        "QPushButton#SecondaryButton { background-color: " + c["field"] + "; color: " + c["text"] + "; border: 1px solid " + c["line_strong"] + "; border-radius: 8px; padding: 7px 14px; }",
        "QPushButton#SecondaryButton:hover { background-color: " + c["field_hover"] + "; }",
        "QPushButton#LinkButton { background: transparent; border: none; color: " + c["blue"] + "; font-family: " + strong + "; font-weight: 600; padding: 2px 4px; text-align: left; }",
        "QPushButton#LinkButton:hover { color: " + c["green"] + "; text-decoration: underline; }",
        "QTreeWidget { background-color: " + c["surface"] + "; color: " + c["text"] + "; border: 1px solid " + c["line"] + "; border-radius: 6px; alternate-background-color: " + c["field"] + "; outline: none; }",
        "QTreeWidget::item { padding: 4px 6px; }",
        "QTreeWidget::item:selected { background-color: " + c["green_soft"] + "; color: " + c["text"] + "; }",
        "QHeaderView::section { background-color: " + c["field"] + "; color: " + c["muted"] + "; font-family: " + strong + "; font-size: 8.5pt; font-weight: 600; border: none; border-bottom: 1px solid " + c["line"] + "; padding: 6px 8px; }",
        "QTabWidget::pane { border: 1px solid " + c["line"] + "; background: " + c["surface"] + "; border-radius: 8px; }",
        "QTabBar::tab { background: " + c["field"] + "; color: " + c["muted"] + "; border: 1px solid " + c["line"] + "; border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; padding: 7px 14px; margin-right: 3px; }",
        "QTabBar::tab:selected { background: " + c["surface"] + "; color: " + c["text"] + "; font-weight: 600; }",
        "QPlainTextEdit { background-color: " + c["field"] + "; color: " + c["text"] + "; border: 1px solid " + c["line"] + "; border-radius: 6px; padding: 8px; }",
        "QComboBox { combobox-popup: 0; }",
        "QComboBoxPrivateContainer { background-color: " + c["surface"] + "; border: 1px solid " + c["line_strong"] + "; padding: 0px; margin: 0px; }",
        "QComboBox QAbstractItemView { background-color: " + c["surface"] + "; color: " + c["text"] + "; border: none; outline: none; selection-background-color: " + c["green"] + "; selection-color: #ffffff; padding: 2px 0px; }",
        "QComboBox QAbstractItemView::item { padding: 5px 10px; min-height: 22px; }",
        "QMessageBox, QInputDialog { background-color: " + c["page"] + "; color: " + c["text"] + "; }",
        "QMessageBox QLabel, QInputDialog QLabel { color: " + c["text"] + "; background: transparent; }",
        "QMessageBox QPushButton, QInputDialog QPushButton { background-color: " + c["field"] + "; color: " + c["text"] + "; border: 1px solid " + c["line_strong"] + "; border-radius: 7px; padding: 6px 16px; min-width: 72px; }",
        "QMessageBox QPushButton:hover, QInputDialog QPushButton:hover { background-color: " + c["field_hover"] + "; }",
        "QMessageBox QPushButton:default, QInputDialog QPushButton:default { background-color: " + c["gold"] + "; color: " + c["gold_text"] + "; border: none; font-weight: 600; }",
    ]
    return chr(10).join(rules)
