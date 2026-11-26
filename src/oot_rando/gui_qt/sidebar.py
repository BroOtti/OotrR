"""Classic fixed-width vertical left sidebar matching OoT Randomizer 1:1."""
from typing import Callable, Dict, Optional, Set

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from oot_rando.gui_qt.theme_qt import COLORS, MIDNA_DARK_SIDEBAR, NAV_ICONS, FontsQt


class TriforceMark(QWidget):
    def __init__(self, color: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(30, 27)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        w, h = 28.0, 24.5
        ox, oy = 1.0, 1.0
        half = w / 2.0
        mid_y = oy + h / 2.0
        tris = (
            ((ox + half, oy), (ox + w * 0.25, mid_y), (ox + w * 0.75, mid_y)),
            ((ox + w * 0.25, mid_y), (ox, oy + h), (ox + half, oy + h)),
            ((ox + w * 0.75, mid_y), (ox + half, oy + h), (ox + w, oy + h)),
        )
        for pts in tris:
            poly = QPolygonF([QPointF(x, y) for x, y in pts])
            painter.drawPolygon(poly)


class SidebarRow(QFrame):
    def __init__(
        self,
        key: str,
        text: str,
        fonts: FontsQt,
        on_click: Callable[[], None],
        is_action: bool = False,
        icon_pixmap: Optional[QPixmap] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self.is_action = is_action
        self._fonts = fonts
        self._on_click = on_click
        self._hovered = False
        self._selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(0)

        self.bar = QFrame(self)
        self.bar.setFixedWidth(3)
        self.bar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        lay.addWidget(self.bar)

        self.icon_lbl = QLabel(self)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon_pixmap is not None and not icon_pixmap.isNull():
            self.icon_lbl.setPixmap(icon_pixmap)
            self.icon_lbl.setContentsMargins(8, 7, 5, 7)
        else:
            glyph = NAV_ICONS.get(key, "") if fonts.has_icons else ""
            self.icon_lbl.setText(glyph)
            if fonts.has_icons:
                self.icon_lbl.setFont(fonts.make(fonts.icons, 12))
            self.icon_lbl.setFixedWidth(32 if glyph else 14)
            self.icon_lbl.setContentsMargins(8, 8, 4, 8)
        lay.addWidget(self.icon_lbl)

        self.text_lbl = QLabel(text, self)
        self.text_lbl.setContentsMargins(2, 9, 4, 9)
        lay.addWidget(self.text_lbl, 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.apply_palette(self._last_palette)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.apply_palette(self._last_palette)
        super().leaveEvent(event)

    def set_selected(self, selected: bool, palette: Dict[str, str]) -> None:
        self._selected = selected
        self.apply_palette(palette)

    def apply_palette(self, p: Dict[str, str]) -> None:
        self._last_palette = p
        if self.is_action:
            bg = p["active_bg"] if self._selected else (p["hover_bg"] if self._hovered else p["bg"])
            fg = "#ffffff" if (self._selected or self._hovered) else p["action_fg"]
            bar_color = p["accent"] if self._selected else bg
            font = self._fonts.make(self._fonts.strong if self._selected else self._fonts.ui, 10, bold=self._selected)
        else:
            bg = p["active_bg"] if self._selected else (p["hover_bg"] if self._hovered else p["bg"])
            fg = "#ffffff" if self._selected else p["fg"]
            bar_color = p["accent"] if self._selected else bg
            font = self._fonts.make(self._fonts.strong if self._selected else self._fonts.ui, 10, bold=self._selected)

        self.setStyleSheet(f"SidebarRow {{ background-color: {bg}; border-radius: 4px; }}")
        self.bar.setStyleSheet(f"background-color: {bar_color}; margin-top: 6px; margin-bottom: 6px;")
        icon_fg = p["accent"] if (self._selected or self.is_action) else fg
        self.icon_lbl.setStyleSheet(f"background: transparent; color: {icon_fg};")
        self.text_lbl.setFont(font)
        self.text_lbl.setStyleSheet(f"background: transparent; color: {fg};")


class Sidebar(QFrame):
    """Dark green navigation column with the Triforce mark and optional Dark Midna sync."""

    def __init__(
        self,
        fonts: FontsQt,
        on_select: Callable[[str], None],
        footer: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.fonts = fonts
        self.on_select = on_select
        self.items: Dict[str, SidebarRow] = {}
        self.current: Optional[str] = None
        self._midna_active = False
        self._action_keys: Set[str] = set()

        self.setFixedWidth(230)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(2)

        brand = QWidget(self)
        brand_lay = QHBoxLayout(brand)
        brand_lay.setContentsMargins(20, 28, 20, 28)
        brand_lay.setSpacing(12)

        self._mark = TriforceMark(COLORS["gold"], brand)
        brand_lay.addWidget(self._mark, 0, Qt.AlignmentFlag.AlignVCenter)

        names = QWidget(brand)
        names_lay = QVBoxLayout(names)
        names_lay.setContentsMargins(0, 0, 0, 0)
        names_lay.setSpacing(1)

        self._brand_title = QLabel("OoT Randomizer", names)
        self._brand_title.setFont(fonts.make(fonts.display, 12, bold=True))
        names_lay.addWidget(self._brand_title)

        self._brand_sub = QLabel("Remake edition", names)
        self._brand_sub.setFont(fonts.make(fonts.ui, 9))
        names_lay.addWidget(self._brand_sub)

        brand_lay.addWidget(names, 1)
        self._layout.addWidget(brand)

        self._menu_lbl = QLabel("MENU", self)
        self._menu_lbl.setFont(fonts.make(fonts.strong, 8, bold=True))
        self._menu_lbl.setContentsMargins(26, 0, 12, 6)
        self._layout.addWidget(self._menu_lbl)

        self._nav_container = QWidget(self)
        self._nav_layout = QVBoxLayout(self._nav_container)
        self._nav_layout.setContentsMargins(12, 0, 12, 0)
        self._nav_layout.setSpacing(2)
        self._layout.addWidget(self._nav_container, 1)

        self.footer = QLabel(footer, self)
        self.footer.setFont(fonts.make(fonts.ui, 9))
        self.footer.setWordWrap(True)
        self.footer.setStyleSheet("padding: 12px 20px 20px 26px;")
        self._layout.addWidget(self.footer)

        self._apply_theme()

    def _palette(self) -> Dict[str, str]:
        if self._midna_active:
            return MIDNA_DARK_SIDEBAR
        c = COLORS
        return {
            "bg": c["sidebar"],
            "fg": c["sidebar_text"],
            "muted": c["sidebar_muted"],
            "hover_bg": c["sidebar_hover"],
            "active_bg": c["sidebar_active"],
            "accent": c["gold"],
            "action_bg": c["sidebar_hover"],
            "action_fg": "#fbf6e6",
            "brand_fg": "#f4eedc",
        }

    def add(self, key: str, text: str) -> None:
        row = SidebarRow(key, text, self.fonts, lambda k=key: self.on_select(k), is_action=False, parent=self._nav_container)
        row.apply_palette(self._palette())
        self._nav_layout.addWidget(row)
        self.items[key] = row

    def add_action(self, key: str, text: str, command: Callable[[], None], icon_pixmap: Optional[QPixmap] = None) -> None:
        row = SidebarRow(key, text, self.fonts, command, is_action=True, icon_pixmap=icon_pixmap, parent=self._nav_container)
        row.apply_palette(self._palette())
        self._nav_layout.addSpacing(4)
        self._nav_layout.addWidget(row)
        self._nav_layout.addSpacing(2)
        self.items[key] = row
        self._action_keys.add(key)

    def gap(self) -> None:
        self._nav_layout.addStretch(1)

    def select(self, key: str) -> None:
        p = self._palette()
        if self.current in self.items:
            self.items[self.current].set_selected(False, p)
        self.current = key
        if key in self.items:
            self.items[key].set_selected(True, p)

    def set_midna_style(self, active: bool) -> None:
        active = bool(active)
        if self._midna_active == active:
            return
        self._midna_active = active
        self._apply_theme()

    def _apply_theme(self) -> None:
        p = self._palette()
        self.setStyleSheet("Sidebar { background-color: " + p["bg"] + "; border: none; }")
        self._mark.set_color(p["accent"])
        self._brand_title.setStyleSheet("background: transparent; color: " + p["brand_fg"] + ";")
        self._brand_sub.setStyleSheet("background: transparent; color: " + p["muted"] + ";")
        self._menu_lbl.setStyleSheet("background: transparent; color: " + p["muted"] + ";")
        self.footer.setStyleSheet("background: transparent; color: " + p["muted"] + "; padding: 12px 20px 20px 26px;")
        for key, row in self.items.items():
            row.set_selected(key == self.current, p)
