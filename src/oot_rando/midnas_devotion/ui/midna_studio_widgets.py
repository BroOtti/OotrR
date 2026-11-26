# Clean studio row widgets for Midna Devotion (Active Build rows & Library drawer rows).
from typing import Callable, Optional

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def _pill_label(text: str, bg: str, fg: str, border: str, parent: QWidget) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setStyleSheet(
        "QLabel { background-color: " + bg + "; color: " + fg + "; "
        "border: 1px solid " + border + "; border-radius: 4px; "
        "padding: 1px 6px; font-size: 10px; font-weight: 700; }"
    )
    return lbl


class ActiveModRowWidget(QFrame):
    def __init__(
        self,
        *,
        rank_text: str,
        title: str,
        type_badge: str,
        guard_badge: str,
        guard_tone: str,
        subtitle: str,
        accent_hex: str,
        plain: bool,
        is_character: bool = False,
        can_move_up: bool = False,
        can_move_down: bool = False,
        on_move_up: Optional[Callable[[], None]] = None,
        on_move_down: Optional[Callable[[], None]] = None,
        on_disable: Optional[Callable[[], None]] = None,
        on_menu: Optional[Callable[[QPoint], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ActiveModCard")
        bg = "#fffdf8" if plain else "rgba(20, 26, 36, 195)"
        border = "#dcd3be" if plain else "#334155"
        if guard_tone == "warn":
            bg = "#fdf6e4" if plain else "rgba(52, 38, 14, 185)"
            border = "#d9a33a" if plain else "#b45309"
        elif guard_tone == "skip":
            bg = "#fbeaea" if plain else "rgba(58, 22, 26, 185)"
            border = "#d98282" if plain else "#b91c1c"

        self.setStyleSheet(
            "QFrame#ActiveModCard { background-color: " + bg + "; "
            "border: 1px solid " + border + "; border-radius: 6px; }"
        )

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 8, 0)
        outer.setSpacing(8)

        stripe = QFrame(self)
        stripe.setFixedWidth(4)
        stripe.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        stripe.setStyleSheet(
            "background-color: " + accent_hex + "; border: none; "
            "border-top-left-radius: 5px; border-bottom-left-radius: 5px;"
        )
        outer.addWidget(stripe)

        body = QVBoxLayout()
        body.setContentsMargins(2, 5, 2, 5)
        body.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        rank_lbl = QLabel(rank_text, self)
        rank_lbl.setStyleSheet(
            "color: " + ("#6c766d" if plain else "#94a3b8") + "; "
            "font-size: 10.5px; font-weight: 700; background: transparent; border: none;"
        )
        top.addWidget(rank_lbl)

        title_lbl = QLabel(title, self)
        title_lbl.setStyleSheet(
            "color: " + ("#1f2a24" if plain else "#f8fafc") + "; "
            "font-size: 12.5px; font-weight: 700; background: transparent; border: none;"
        )
        top.addWidget(title_lbl)

        if type_badge:
            if is_character:
                t_bg = "#dff3ef" if plain else "rgba(13, 148, 136, 65)"
                t_fg = "#155e54" if plain else "#5eead4"
                t_bd = "#99d5ca" if plain else "#0d9488"
            else:
                t_bg = "#eae4d3" if plain else "rgba(51, 65, 85, 165)"
                t_fg = "#3b463f" if plain else "#cbd5e1"
                t_bd = "#cfc5ad" if plain else "#475569"
            top.addWidget(_pill_label(type_badge, t_bg, t_fg, t_bd, self))

        if guard_badge:
            if guard_tone == "warn":
                g_bg = "#faecc8" if plain else "rgba(180, 83, 9, 85)"
                g_fg = "#7a4d0e" if plain else "#fcd34d"
                g_bd = "#d9a33a" if plain else "#d97706"
            elif guard_tone == "skip":
                g_bg = "#f8d7da" if plain else "rgba(185, 28, 28, 85)"
                g_fg = "#842029" if plain else "#fca5a5"
                g_bd = "#dc8a92" if plain else "#dc2626"
            else:
                g_bg = "#e1f0e6" if plain else "rgba(22, 101, 52, 85)"
                g_fg = "#1f5c3e" if plain else "#86efac"
                g_bd = "#a7d3b6" if plain else "#16a34a"
            top.addWidget(_pill_label(guard_badge, g_bg, g_fg, g_bd, self))

        top.addStretch(1)
        body.addLayout(top)

        sub_lbl = QLabel(subtitle, self)
        sub_lbl.setStyleSheet(
            "color: " + ("#526056" if plain else "#94a3b8") + "; "
            "font-size: 11px; background: transparent; border: none;"
        )
        body.addWidget(sub_lbl)
        outer.addLayout(body, 1)

        btn_qss = (
            "QPushButton { background: " + ("#f4efe2" if plain else "rgba(30, 41, 59, 200)") + "; "
            "color: " + ("#1f2a24" if plain else "#e2e8f0") + "; "
            "border: 1px solid " + ("#cfc5ad" if plain else "#475569") + "; "
            "border-radius: 4px; padding: 2px 7px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: " + ("#e7dfd0" if plain else "rgba(51, 65, 85, 230)") + "; }"
            "QPushButton:disabled { color: " + ("#b0b5ad" if plain else "#475569") + "; "
            "border-color: " + ("#e3dccb" if plain else "#1e293b") + "; }"
        )

        if is_character:
            if on_disable is not None:
                rst_btn = QPushButton("Use Vanilla Link", self)
                rst_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                rst_btn.setStyleSheet(btn_qss)
                rst_btn.setToolTip("Switch Playable Character back to Vanilla Link")
                rst_btn.clicked.connect(on_disable)
                outer.addWidget(rst_btn)
            return

        if on_move_up is not None:
            up_btn = QPushButton("▲", self)
            up_btn.setFixedSize(24, 24)
            up_btn.setEnabled(can_move_up)
            up_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            up_btn.setStyleSheet(btn_qss)
            up_btn.setToolTip("Move up (lower override priority)")
            up_btn.clicked.connect(on_move_up)
            outer.addWidget(up_btn)

        if on_move_down is not None:
            dn_btn = QPushButton("▼", self)
            dn_btn.setFixedSize(24, 24)
            dn_btn.setEnabled(can_move_down)
            dn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            dn_btn.setStyleSheet(btn_qss)
            dn_btn.setToolTip("Move down (higher override priority — wins shared files)")
            dn_btn.clicked.connect(on_move_down)
            outer.addWidget(dn_btn)

        if on_disable is not None:
            dis_btn = QPushButton("Disable", self)
            dis_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            dis_btn.setStyleSheet(btn_qss)
            dis_btn.setToolTip("Disable this mod for the current build (moves to Library below)")
            dis_btn.clicked.connect(on_disable)
            outer.addWidget(dis_btn)

        if on_menu is not None:
            menu_btn = QPushButton("⋮", self)
            menu_btn.setFixedSize(24, 24)
            menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            menu_btn.setStyleSheet(btn_qss)
            menu_btn.setToolTip("Inspect files, open folder, rename, or remove")
            menu_btn.clicked.connect(lambda: on_menu(menu_btn.mapToGlobal(menu_btn.rect().bottomLeft())))
            outer.addWidget(menu_btn)


class InactiveModRowWidget(QFrame):
    def __init__(
        self,
        *,
        title: str,
        badge_text: str,
        plain: bool,
        on_enable: Callable[[], None],
        on_menu: Optional[Callable[[QPoint], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InactiveModCard")
        bg = "#f7f3ea" if plain else "rgba(15, 20, 28, 155)"
        border = "#e3dccb" if plain else "#283242"
        self.setStyleSheet(
            "QFrame#InactiveModCard { background-color: " + bg + "; "
            "border: 1px solid " + border + "; border-radius: 5px; }"
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 8, 4)
        lay.setSpacing(8)

        dot = QLabel("○", self)
        dot.setStyleSheet(
            "color: " + ("#8c9489" if plain else "#64748b") + "; font-size: 11px; border: none; background: transparent;"
        )
        lay.addWidget(dot)

        t_lbl = QLabel(title, self)
        t_lbl.setStyleSheet(
            "color: " + ("#3b463f" if plain else "#cbd5e1") + "; "
            "font-size: 12px; font-weight: 600; border: none; background: transparent;"
        )
        lay.addWidget(t_lbl)

        if badge_text:
            b_bg = "#ebe5d5" if plain else "rgba(30, 41, 59, 170)"
            b_fg = "#5c665e" if plain else "#94a3b8"
            b_bd = "#d5ccb7" if plain else "#334155"
            lay.addWidget(_pill_label(badge_text, b_bg, b_fg, b_bd, self))

        lay.addStretch(1)

        en_btn = QPushButton("+ Enable", self)
        en_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        en_btn.setStyleSheet(
            "QPushButton { background: " + ("#e4efe7" if plain else "rgba(16, 82, 62, 185)") + "; "
            "color: " + ("#1f5c3e" if plain else "#6ee7b7") + "; "
            "border: 1px solid " + ("#9ec9ad" if plain else "#10b981") + "; "
            "border-radius: 4px; padding: 2px 9px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover { background: " + ("#d2e6d8" if plain else "rgba(20, 108, 80, 220)") + "; }"
        )
        en_btn.clicked.connect(on_enable)
        lay.addWidget(en_btn)

        if on_menu is not None:
            m_btn = QPushButton("⋮", self)
            m_btn.setFixedSize(24, 24)
            m_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            m_btn.setStyleSheet(
                "QPushButton { background: transparent; color: " + ("#5c665e" if plain else "#94a3b8") + "; "
                "border: 1px solid " + ("#d5ccb7" if plain else "#334155") + "; border-radius: 4px; font-weight: 700; }"
                "QPushButton:hover { background: " + ("#ebe5d5" if plain else "rgba(51, 65, 85, 190)") + "; }"
            )
            m_btn.clicked.connect(lambda: on_menu(m_btn.mapToGlobal(m_btn.rect().bottomLeft())))
            lay.addWidget(m_btn)
