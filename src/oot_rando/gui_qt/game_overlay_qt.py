import ctypes
# Native PySide6 translucent in-game live item & check tracking HUD for Linux (Wayland/X11) and Windows.
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from oot_rando.gui.party_save_card import _icon_search_dirs
from oot_rando.gui_qt.state import QtAppState
from oot_rando.gui_qt.theme_qt import FontsQt
from oot_rando.paths import state_dir
from oot_rando.tracker import game_overlay, live_memory

_HUD_PIXMAP_CACHE: Dict[Tuple[str, int, bool], QPixmap] = {}
_DISPLAY_RENAMES = {
    "Stone of Agony": "Echo Gem",
    "Lens of Truth": "Goggles of Truth",
}


def _resolve_hud_icon(token: Optional[str], search_dirs: List[Path], size: int, owned: bool) -> QPixmap:
    if not token:
        return QPixmap()
    cand_names = [token] if token.lower().endswith(".png") else [token + ".png", token]
    found: Optional[Path] = None
    for d in search_dirs:
        if not d.is_dir():
            continue
        for c in cand_names:
            p = d / c
            if p.is_file():
                found = p
                break
        if found is not None:
            break
    if found is None:
        return QPixmap()

    cache_key = (str(found), size, bool(owned))
    cached = _HUD_PIXMAP_CACHE.get(cache_key)
    if cached is not None:
        return cached

    pm = QPixmap(str(found))
    if pm.isNull():
        return QPixmap()
    pm = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if not owned:
        img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        for y in range(img.height()):
            for x in range(img.width()):
                col = img.pixelColor(x, y)
                if col.alpha() == 0:
                    continue
                lum = int((0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()) * 0.62)
                img.setPixelColor(x, y, QColor(lum, lum, lum, int(col.alpha() * 0.34)))
        pm = QPixmap.fromImage(img)
    _HUD_PIXMAP_CACHE[cache_key] = pm
    return pm


class _LayerShellBridge:
    """Binds a QWindow to Wayland wlr-layer-shell OVERLAY layer via libLayerShellQtInterface.so.6."""

    _lib = None
    _checked = False
    _fn_screen_cfg = None

    class _QMargins(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_int),
            ("top", ctypes.c_int),
            ("right", ctypes.c_int),
            ("bottom", ctypes.c_int),
        ]

    @classmethod
    def _load(cls):
        if cls._checked:
            return cls._lib
        cls._checked = True
        if not sys.platform.startswith("linux"):
            return None
        for cand in ("/usr/lib/libLayerShellQtInterface.so.6", "libLayerShellQtInterface.so.6"):
            try:
                lib = ctypes.CDLL(cand)
                lib._ZN12LayerShellQt6Window3getEP7QWindow.argtypes = [ctypes.c_void_p]
                lib._ZN12LayerShellQt6Window3getEP7QWindow.restype = ctypes.c_void_p
                lib._ZN12LayerShellQt6Window8setLayerENS0_5LayerE.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib._ZN12LayerShellQt6Window10setAnchorsE6QFlagsINS0_6AnchorEE.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib._ZN12LayerShellQt6Window16setExclusiveZoneEi.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib._ZN12LayerShellQt6Window24setKeyboardInteractivityENS0_21KeyboardInteractivityE.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib._ZN12LayerShellQt6Window10setMarginsERK8QMargins.argtypes = [ctypes.c_void_p, ctypes.POINTER(cls._QMargins)]
                fn_sc = getattr(lib, "_ZN12LayerShellQt6Window22setScreenConfigurationENS0_19ScreenConfigurationE", None)
                if fn_sc is not None:
                    fn_sc.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    cls._fn_screen_cfg = fn_sc
                cls._lib = lib
                return lib
            except OSError:
                continue
        return None

    @classmethod
    def configure(cls, widget: QWidget, left: int = 16, top: int = 16, target_screen=None) -> Optional[int]:
        lib = cls._load()
        if lib is None:
            return None
        try:
            import shiboken6
            widget.winId()
            wh = widget.windowHandle()
            if wh is None:
                return None
            if target_screen is not None:
                wh.setScreen(target_screen)
            ptr = shiboken6.getCppPointer(wh)[0]
            lw = lib._ZN12LayerShellQt6Window3getEP7QWindow(ctypes.c_void_p(ptr))
            if not lw:
                return None
            if cls._fn_screen_cfg is not None:
                cls._fn_screen_cfg(lw, 0)  # ScreenFromQWindow
            lib._ZN12LayerShellQt6Window8setLayerENS0_5LayerE(lw, 3)  # LayerOverlay
            lib._ZN12LayerShellQt6Window10setAnchorsE6QFlagsINS0_6AnchorEE(lw, 5)  # Top | Left
            lib._ZN12LayerShellQt6Window16setExclusiveZoneEi(lw, -1)
            lib._ZN12LayerShellQt6Window24setKeyboardInteractivityENS0_21KeyboardInteractivityE(lw, 0)  # None
            m = cls._QMargins(max(0, int(left)), max(0, int(top)), 0, 0)
            lib._ZN12LayerShellQt6Window10setMarginsERK8QMargins(lw, ctypes.byref(m))
            return int(lw)
        except Exception:
            return None

    @classmethod
    def set_margins(cls, lw_ptr: Optional[int], left: int, top: int) -> None:
        if not lw_ptr or cls._lib is None:
            return
        try:
            m = cls._QMargins(max(0, int(left)), max(0, int(top)), 0, 0)
            cls._lib._ZN12LayerShellQt6Window10setMarginsERK8QMargins(ctypes.c_void_p(lw_ptr), ctypes.byref(m))
        except Exception:
            pass


def _apply_kwin_keep_above(window_title: str, offset_x: int = 16, offset_y: int = 16) -> None:
    if not sys.platform.startswith("linux"):
        return
    if "KDE" not in (os.environ.get("XDG_CURRENT_DESKTOP") or "").upper():
        return
    qdbus_bin = shutil.which("qdbus6") or shutil.which("qdbus")
    if not qdbus_bin:
        return
    js = (
        "var wins = workspace.windowList ? workspace.windowList() : workspace.clientList();"
        "var hud = null, game = null;"
        "for (var i = 0; i < wins.length; ++i) {"
        "  var w = wins[i];"
        "  var cap = String(w.caption || '');"
        "  var cls = String(w.resourceClass || '').toLowerCase();"
        "  var rname = String(w.resourceName || '').toLowerCase();"
        "  if (cap.indexOf(" + json.dumps(window_title) + ") !== -1) { hud = w; }"
        "  if (cls.indexOf('longshot') !== -1 || rname.indexOf('longshot') !== -1 || cap.toLowerCase().indexOf('longshot') !== -1 || cap.toLowerCase().indexOf('ocarina') !== -1) { game = w; }"
        "}"
        "if (hud) {"
        "  hud.keepAbove = true;"
        "  hud.skipTaskbar = true;"
        "  hud.skipPager = true;"
        "  hud.onAllDesktops = true;"
        "  if (game) {"
        "    var g = game.frameGeometry;"
        "    var h = hud.frameGeometry;"
        "    hud.frameGeometry = { x: Math.round(g.x + " + str(int(offset_x)) + "), y: Math.round(g.y + " + str(int(offset_y)) + "), width: h.width, height: h.height };"
        "  }"
        "}"
    )
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
            tf.write(js)
            tmp_path = tf.name
        subprocess.run([qdbus_bin, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "oot_hud_keepabove"], capture_output=True, timeout=1.0)
        out = subprocess.run(
            [qdbus_bin, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", tmp_path, "oot_hud_keepabove"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        script_id = out.stdout.strip()
        if script_id.isdigit():
            for script_path in ("/Scripting/Script" + script_id, "/" + script_id):
                subprocess.run([qdbus_bin, "org.kde.KWin", script_path, "org.kde.kwin.Script.run"], capture_output=True, timeout=1.0)
            subprocess.run([qdbus_bin, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "oot_hud_keepabove"], capture_output=True, timeout=1.0)
    except Exception:
        pass
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class _HudCanvas(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.model: Dict[str, Any] = game_overlay.overlay_model({}, set(), set(), [], {})
        self.scale_factor: float = 1.0
        self.search_dirs: List[Path] = [Path(d) for d in _icon_search_dirs(state_dir() / "icons")]
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._recompute_size()

    def set_data(self, model: Dict[str, Any], scale: float, search_dirs: List[Path]) -> None:
        self.model = model
        self.scale_factor = scale
        self.search_dirs = search_dirs
        self._recompute_size()
        self.update()

    def _recompute_size(self) -> None:
        s = self.scale_factor
        cell = int(round(32 * s))
        gap = max(2, int(round(4 * s)))
        cols = 9
        rows = len(self.model.get("cells") or []) or 4
        keys = self.model.get("keys") or []
        w = cols * cell + (cols - 1) * gap + int(round(12 * s))
        h = rows * cell + (rows - 1) * gap + int(round(8 * s))
        if keys:
            h += int(round(28 * s))
        self.setFixedSize(max(180, w), max(110, h))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        s = self.scale_factor
        cell = int(round(32 * s))
        gap = max(2, int(round(4 * s)))
        icon_px = max(16, int(round(24 * s)))
        ox = int(round(6 * s))
        oy = int(round(4 * s))

        badge_font = QFont()
        badge_font.setPointSizeF(max(6.5, 7.5 * s))
        badge_font.setBold(True)

        abbr_font = QFont()
        abbr_font.setPointSizeF(max(6.5, 7.5 * s))
        abbr_font.setBold(True)

        cells = self.model.get("cells") or []
        for r_idx, row in enumerate(cells):
            y = oy + r_idx * (cell + gap)
            for c_idx, item in enumerate(row):
                x = ox + c_idx * (cell + gap)
                owned = item.get("state") == "owned"
                col_hex = str(item.get("colour") or "#7da6d8")
                shape = item.get("shape")
                rect = QRectF(x, y, cell, cell)

                # Slot tile
                bg = QColor(24, 32, 42, 205) if owned else QColor(16, 20, 26, 130)
                border = QColor(col_hex) if owned else QColor(255, 255, 255, 34)
                p.setPen(QPen(border, 1.4 if owned else 1.0))
                p.setBrush(QBrush(bg))
                p.drawRoundedRect(rect, 5.0 * s, 5.0 * s)

                pm = _resolve_hud_icon(item.get("icon"), self.search_dirs, icon_px, owned)
                cx = x + cell / 2.0
                cy = y + cell / 2.0

                if not pm.isNull():
                    p.drawPixmap(int(round(cx - pm.width() / 2.0)), int(round(cy - pm.height() / 2.0)), pm)
                elif shape == "stone":
                    r_gem = cell * 0.34
                    fill = QColor(col_hex) if owned else QColor(90, 98, 108, 95)
                    out = QColor("#ffffff") if owned else QColor(140, 148, 158, 90)
                    p.setPen(QPen(out, 1.2))
                    p.setBrush(QBrush(fill))
                    gem = QPolygonF([
                        QPointF(cx, cy - r_gem),
                        QPointF(cx + r_gem * 0.92, cy - r_gem * 0.18),
                        QPointF(cx + r_gem * 0.62, cy + r_gem * 0.92),
                        QPointF(cx - r_gem * 0.62, cy + r_gem * 0.92),
                        QPointF(cx - r_gem * 0.92, cy - r_gem * 0.18),
                    ])
                    p.drawPolygon(gem)
                    p.setFont(abbr_font)
                    p.setPen(QColor("#ffffff") if owned else QColor(190, 196, 204, 120))
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(item.get("abbr") or "")[:2])
                elif shape == "medallion":
                    r_med = cell * 0.33
                    fill = QColor(col_hex) if owned else QColor(90, 98, 108, 95)
                    out = QColor("#ffffff") if owned else QColor(140, 148, 158, 90)
                    p.setPen(QPen(out, 1.3))
                    p.setBrush(QBrush(fill))
                    p.drawEllipse(QPointF(cx, cy), r_med, r_med)
                    p.setFont(abbr_font)
                    p.setPen(QColor("#ffffff") if owned else QColor(190, 196, 204, 120))
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(item.get("abbr") or "")[:2])
                else:
                    p.setFont(abbr_font)
                    p.setPen(QColor(col_hex) if owned else QColor(150, 158, 168, 120))
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(item.get("abbr") or "")[:3])

                # Progressive level badge
                lvl = int(item.get("level") or 0)
                max_lvls = int(item.get("levels") or 1)
                if owned and max_lvls > 1:
                    p.setFont(badge_font)
                    b_rect = QRectF(x + cell - 13 * s, y + cell - 12 * s, 12 * s, 11 * s)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(0, 0, 0, 185))
                    p.drawRoundedRect(b_rect, 2.5, 2.5)
                    p.setPen(QColor("#a2e2b8") if lvl >= max_lvls else QColor("#f7d57c"))
                    p.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, str(lvl))

        # Optional Dungeon Keys row
        keys = self.model.get("keys") or []
        if keys:
            ky = oy + len(cells) * (cell + gap) + int(round(4 * s))
            avail_w = self.width() - 2 * ox
            kw = max(24, int((avail_w - (len(keys) - 1) * gap) / max(1, len(keys))))
            kh = int(round(22 * s))
            p.setFont(badge_font)
            for idx, kc in enumerate(keys):
                kx = ox + idx * (kw + gap)
                krect = QRectF(kx, ky, kw, kh)
                comp = bool(kc.get("complete"))
                small = kc.get("small")
                boss = kc.get("boss")
                has_any = bool((small and small[0] > 0) or boss is True)
                border_c = QColor("#5ec488") if comp else (QColor("#d9ad4c") if has_any else QColor(255, 255, 255, 38))
                bg_c = QColor(22, 42, 32, 200) if comp else QColor(18, 22, 28, 175)
                p.setPen(QPen(border_c, 1.1))
                p.setBrush(QBrush(bg_c))
                p.drawRoundedRect(krect, 4.0, 4.0)
                s_txt = str(kc.get("abbr") or "")
                if small is not None:
                    s_txt += " " + str(small[0]) + "/" + str(small[1])
                if boss is True:
                    s_txt += "★"
                p.setPen(QColor("#e8edf2") if (comp or has_any) else QColor("#8b95a1"))
                p.drawText(krect, Qt.AlignmentFlag.AlignCenter, s_txt)
        p.end()


class QtGameHud(QWidget):
    closed_hud = Signal()

    def __init__(self, state: QtAppState, fonts: FontsQt, position_file: Optional[Path] = None) -> None:
        super().__init__(None)
        self.state = state
        self.fonts = fonts
        self.position_file = Path(position_file) if position_file else (state_dir() / "overlay_position.json")
        self.setWindowTitle("OoT Randomizer HUD")
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if not self._is_wayland():
            flags |= Qt.WindowType.Tool
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.enabled: bool = False
        self.auto_follow_game: bool = False
        self.scale_factor: float = 1.0
        self._saved_pos: Optional[Tuple[int, int]] = None
        self._drag_offset: Optional[QPoint] = None
        self._kwin_applied: bool = False
        self._layer_win: Optional[int] = None
        self._target_screen_idx: int = 0
        self._ls_drag_anchor: Optional[Tuple[float, float]] = None
        self._ls_pending_pos: Optional[Tuple[int, int]] = None
        self._ls_applied_pos: Optional[Tuple[int, int]] = None
        self._ls_drag_timer = QTimer(self)
        self._ls_drag_timer.setSingleShot(True)
        self._ls_drag_timer.setInterval(40)
        self._ls_drag_timer.timeout.connect(self._flush_ls_margins)
        self.status: str = "Overlay hidden"
        self.icons: Optional[game_overlay.IconCache] = None
        self._load_prefs()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.panel = QFrame(self)
        self.panel.setObjectName("HudGlassPanel")
        self.panel.setStyleSheet(
            "QFrame#HudGlassPanel { background-color: rgba(12, 16, 22, 182); "
            "border: 1px solid rgba(255, 255, 255, 42); border-radius: 10px; }"
            "QLabel { color: #e8edf2; background: transparent; border: none; }"
            "QPushButton { color: #cfd8e3; background: rgba(255, 255, 255, 18); "
            "border: 1px solid rgba(255, 255, 255, 32); border-radius: 4px; font-size: 8pt; font-weight: 700; padding: 1px 5px; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 42); color: #ffffff; }"
        )
        outer.addWidget(self.panel)

        p_lay = QVBoxLayout(self.panel)
        p_lay.setContentsMargins(6, 5, 6, 6)
        p_lay.setSpacing(3)

        # Header strip (drag handle + live dot + check count + scale/mode/close buttons)
        hdr = QHBoxLayout()
        hdr.setContentsMargins(4, 0, 2, 0)
        hdr.setSpacing(5)

        self.live_dot = QLabel("●", self.panel)
        self.live_dot.setStyleSheet("color: #6bd490; font-size: 9pt;")
        hdr.addWidget(self.live_dot)

        self.checks_lbl = QLabel("0 / 0 checks", self.panel)
        self.checks_lbl.setStyleSheet("font-size: 8.5pt; font-weight: 700; color: #e8edf2;")
        hdr.addWidget(self.checks_lbl, 1)

        self.mode_btn = QPushButton("Pin", self.panel)
        self.mode_btn.setToolTip("Toggle Pin (always visible) vs Auto (only visible while Longshot is running)")
        self.mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_btn.clicked.connect(self._toggle_auto_mode)
        hdr.addWidget(self.mode_btn)

        self.mon_btn = QPushButton("M1", self.panel)
        self.mon_btn.setToolTip("Switch overlay monitor (defaults to Primary monitor)")
        self.mon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mon_btn.clicked.connect(self._cycle_monitor)
        hdr.addWidget(self.mon_btn)

        self._corner_idx: int = 0
        self.corner_btn = QPushButton("↖", self.panel)
        self.corner_btn.setToolTip("Snap overlay to Top-Left / Top-Right / Bottom-Left / Bottom-Right")
        self.corner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.corner_btn.clicked.connect(self._cycle_corner)
        hdr.addWidget(self.corner_btn)

        minus_btn = QPushButton("−", self.panel)
        minus_btn.setToolTip("Shrink overlay")
        minus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        minus_btn.clicked.connect(lambda: self._step_scale(-0.1))
        hdr.addWidget(minus_btn)

        plus_btn = QPushButton("+", self.panel)
        plus_btn.setToolTip("Enlarge overlay")
        plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        plus_btn.clicked.connect(lambda: self._step_scale(+0.1))
        hdr.addWidget(plus_btn)

        close_btn = QPushButton("×", self.panel)
        close_btn.setToolTip("Hide in-game overlay")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self._close_clicked)
        hdr.addWidget(close_btn)

        p_lay.addLayout(hdr)

        self.canvas = _HudCanvas(self.panel)
        p_lay.addWidget(self.canvas)

        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(750)
        self._watch_timer.timeout.connect(self._sync_visibility)
        self._sync_mode_btn()

    def _load_prefs(self) -> None:
        try:
            raw = json.loads(self.position_file.read_text(encoding="utf-8"))
            if "x" in raw and "y" in raw:
                self._saved_pos = (int(raw["x"]), int(raw["y"]))
            if "scale" in raw:
                self.scale_factor = max(0.75, min(1.6, float(raw["scale"])))
            if "auto_follow" in raw:
                self.auto_follow_game = bool(raw["auto_follow"])
        except Exception:
            pass

    def _save_prefs(self) -> None:
        try:
            payload: Dict[str, Any] = {
                "scale": round(self.scale_factor, 2),
                "auto_follow": self.auto_follow_game,
            }
            if not self._is_wayland():
                payload["x"] = int(self.x())
                payload["y"] = int(self.y())
            elif self._saved_pos is not None:
                payload["x"] = self._saved_pos[0]
                payload["y"] = self._saved_pos[1]
            self.position_file.parent.mkdir(parents=True, exist_ok=True)
            self.position_file.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass

    @staticmethod
    def _is_wayland() -> bool:
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            return bool(app and "wayland" in app.platformName().lower())
        except Exception:
            return False

    def _game_running_now(self) -> bool:
        if sys.platform.startswith("linux"):
            try:
                return bool(live_memory.linux_port_pids())
            except Exception:
                return False
        if os.name == "nt":
            try:
                win = game_overlay._Win32()
                hwnd, _pid = win.find_game()
                return bool(hwnd)
            except Exception:
                return False
        return False

    def _toggle_auto_mode(self) -> None:
        self.auto_follow_game = not self.auto_follow_game
        self._sync_mode_btn()
        self._save_prefs()
        self._sync_visibility()

    def _sync_mode_btn(self) -> None:
        self.mode_btn.setText("Auto" if self.auto_follow_game else "Pin")

    def _step_scale(self, delta: float) -> None:
        self.scale_factor = max(0.75, min(1.6, round(self.scale_factor + delta, 2)))
        self._save_prefs()
        dirs = [Path(d) for d in _icon_search_dirs(state_dir() / "icons")]
        self.canvas.set_data(self.canvas.model, self.scale_factor, dirs)
        self.adjustSize()

    def _close_clicked(self) -> None:
        if self.enabled:
            self.toggle()
        self.closed_hud.emit()

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        if self.enabled:
            self._watch_timer.start()
            self._sync_visibility()
        else:
            self._watch_timer.stop()
            self.hide()
            self.status = "Overlay hidden"
        return self.enabled

    def _resolve_target_screen(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return None
        screens = app.screens()
        prim = app.primaryScreen()
        if prim is not None and prim in screens:
            ordered = [prim] + [s for s in screens if s is not prim]
        else:
            ordered = list(screens)
        if not ordered:
            return None
        self._target_screen_idx = self._target_screen_idx % len(ordered)
        if hasattr(self, "mon_btn"):
            self.mon_btn.setVisible(len(ordered) > 1)
            self.mon_btn.setText("M" + str(self._target_screen_idx + 1))
        return ordered[self._target_screen_idx]

    def _cycle_monitor(self) -> None:
        self._target_screen_idx += 1
        was_vis = self.isVisible()
        if was_vis:
            self.hide()
            self._layer_win = None
            self._ls_applied_pos = None
            self._sync_visibility()

    def _cycle_corner(self) -> None:
        self._corner_idx = (self._corner_idx + 1) % 4
        icons = ("↖", "↗", "↙", "↘")
        self.corner_btn.setText(icons[self._corner_idx])
        scr = self._resolve_target_screen() or self.screen()
        if scr is not None:
            geo = scr.geometry()
            sw, sh = geo.width(), geo.height()
            ox, oy = geo.x(), geo.y()
        else:
            sw, sh, ox, oy = 1920, 1080, 0, 0
        pad = 16
        w, h = max(200, self.width()), max(120, self.height())
        positions = (
            (pad, pad),
            (max(pad, sw - w - pad), pad),
            (pad, max(pad, sh - h - pad)),
            (max(pad, sw - w - pad), max(pad, sh - h - pad)),
        )
        nx, ny = positions[self._corner_idx]
        self._saved_pos = (nx, ny)
        self._ls_pending_pos = (nx, ny)
        if self._layer_win:
            self._ls_applied_pos = None
            self._flush_ls_margins()
        else:
            self.move(ox + nx, oy + ny)
        self._save_prefs()

    def _sync_visibility(self) -> None:
        if not self.enabled:
            if self.isVisible():
                self.hide()
            self.status = "Overlay hidden"
            return

        game_up = self._game_running_now()
        if self.auto_follow_game and not game_up:
            if self.isVisible():
                self.hide()
            self.status = "Overlay waiting for Longshot / Hookshot to start (click Pin to keep visible)"
            return

        if not self.isVisible():
            sx, sy = self._saved_pos if self._saved_pos is not None else (16, 16)
            target_scr = self._resolve_target_screen()
            if self._is_wayland():
                self._layer_win = _LayerShellBridge.configure(self, sx, sy, target_screen=target_scr)
                self._ls_applied_pos = (sx, sy)
            else:
                if target_scr is not None and self._saved_pos is None:
                    geo = target_scr.geometry()
                    sx, sy = geo.x() + 16, geo.y() + 16
                self.move(sx, sy)
            self.show()
            self.raise_()
            if self._is_wayland() and not self._layer_win:
                self._kwin_applied = True
                QTimer.singleShot(120, lambda: _apply_kwin_keep_above(self.windowTitle(), sx, sy))
        self.status = "Overlay on (drag header to position)" if game_up else "Overlay pinned (drag header to position)"

    def update_model(self, model: Dict[str, Any], live_active: bool = False) -> None:
        dirs = [Path(d) for d in _icon_search_dirs(state_dir() / "icons")]
        self.canvas.set_data(model, self.scale_factor, dirs)
        done = int(model.get("done") or 0)
        total = int(model.get("total") or 0)
        souls = model.get("souls")
        txt = str(done) + " / " + str(total) + " checks"
        if souls:
            txt += " · Souls " + str(souls[0]) + "/" + str(souls[1])
        self.checks_lbl.setText(txt)
        self.live_dot.setStyleSheet("color: " + ("#5ce08e" if live_active else "#e0b84c") + "; font-size: 9pt;")
        self.live_dot.setToolTip("Real-time RAM connected" if live_active else "Tracking from progress.sav")
        self.adjustSize()

    def _flush_ls_margins(self) -> None:
        if not self._layer_win or self._ls_pending_pos is None:
            return
        nx, ny = self._ls_pending_pos
        if self._ls_applied_pos == (nx, ny):
            return
        self._ls_applied_pos = (nx, ny)
        self._saved_pos = (nx, ny)
        _LayerShellBridge.set_margins(self._layer_win, nx, ny)
        wh = self.windowHandle()
        if wh is not None:
            wh.requestUpdate()
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._layer_win:
                lp = event.position()
                self._ls_drag_anchor = (float(lp.x()), float(lp.y()))
                if self._ls_applied_pos is None:
                    self._ls_applied_pos = self._saved_pos if self._saved_pos is not None else (16, 16)
                self._ls_pending_pos = self._ls_applied_pos
                event.accept()
                return
            wh = self.windowHandle()
            if wh is not None and self._is_wayland():
                wh.startSystemMove()
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._ls_drag_anchor is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            ax, ay = self._ls_drag_anchor
            lp = event.position()
            dx = int(round(lp.x() - ax))
            dy = int(round(lp.y() - ay))
            if dx != 0 or dy != 0:
                bx, by = self._ls_applied_pos if self._ls_applied_pos is not None else (16, 16)
                scr = self._resolve_target_screen() or self.screen()
                if scr is not None:
                    geo = scr.geometry()
                    max_x = max(0, geo.width() - self.width())
                    max_y = max(0, geo.height() - self.height())
                else:
                    max_x, max_y = 3840, 2160
                nx = max(0, min(max_x, bx + dx))
                ny = max(0, min(max_y, by + dy))
                self._ls_pending_pos = (nx, ny)
                if not self._ls_drag_timer.isActive():
                    self._ls_drag_timer.start()
            event.accept()
            return
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            self.move(target)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._ls_drag_anchor is not None:
            self._ls_drag_anchor = None
            if self._ls_drag_timer.isActive():
                self._ls_drag_timer.stop()
            self._flush_ls_margins()
            self._save_prefs()
            event.accept()
            return
        if self._drag_offset is not None:
            self._drag_offset = None
            self._saved_pos = (int(self.x()), int(self.y()))
            self._save_prefs()
        super().mouseReleaseEvent(event)
