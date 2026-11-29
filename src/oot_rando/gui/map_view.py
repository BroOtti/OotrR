"""The tracker's Map tab: every check of one area as a coloured square at its place in the world.

What to draw comes from ``tracker/map_model.py`` (statuses, colours, shapes, grouping, view);
this module only draws it and turns clicks into tracker actions:

* hover: name and status of the check(s) under the pointer, and the item noted there;
* click: tick / untick a check by hand (a marker of several checks opens a menu);
* right-click: note the item seen at a check (an "inspectable" shop item…), or clear the note;
* drag: move the map; wheel: zoom where the pointer is; Fit: show the whole area again.

Pin editor (for the team, started with ``OOTRR_MAP_EDITOR=1``): an "Edit pins" switch shows every
check as its own square; drag one to move it, right-click to reset it, put it on another floor or
hide it. A check listed beside the map (no place in the game) can be dragged from the list onto
the map, or right-clicked there and placed with the next click. Changes go to ``tracker/map_pins.json`` at once (map_pins.py) and ship with OotrR.

Checks that stand nowhere on a map (NPC gifts, songs, rewards) are listed beside the map for
the area shown. Under the squares: the area's pause-screen map, read from the player's own game
the first time the area is opened (tracker/map_images.py); a dungeon shows one floor at a time
(floor buttons), each check on the floor it was placed on (map_model.assign_floors). Any area
whose map cannot be read keeps a plain grid at true relative positions (top-down: x across, z down).
"""
import os
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog, ttk

from oot_rando.gui import theme
from oot_rando.tracker import map_images as mi
from oot_rando.tracker import map_model as mm
from oot_rando.tracker import map_pins

DARK = '#2b2b2b'     # the canvas when there is no map image (grid)
SQUARE = 15          # pixels, whatever the zoom: markers stay readable
GRID_METRES = 10


class MapView:
    def __init__(self, parent, app):
        self.app = app
        self.frame = ttk.Frame(parent)
        self.frame.pack(fill='both', expand=True)
        self.rows, self.states, self.notes = [], {}, {}
        self.maps, self.current, self.views = [], None, {}
        self.found, self.hover, self.drag = [], None, None
        self.show_filler = tk.BooleanVar(value=False)
        self.map_images, self.photo, self.photo_key, self.framed = None, None, None, set()
        self.waiting = False             # a redraw is planned for a map being extracted
        self.floor, self.floor_var = {}, tk.StringVar()      # dungeon -> floor shown
        self.floor_names, self.floor_key, self.floor_cache = [], None, (None, None)
        self.pins = map_pins.Pins()
        self.editor = os.environ.get('OOTRR_MAP_EDITOR', '').strip() not in ('', '0')
        self.editing = tk.BooleanVar(value=False)
        self.pin_drag, self.pinned = None, (None, [])
        self.placing, self.side_drag = None, None       # pin editor: a listed check to put on the map
        state = getattr(app, 'app_state', {}) or {}
        self.icons = tk.BooleanVar(value=bool(state.get('map_icons', False)))   # shapes in the squares
        self.adult = tk.BooleanVar(value=bool(state.get('map_adult', False)))   # adult maps, not young
        self.into = {}                   # adult map -> its child map (links are kept on the child's)
        self.link_boxes, self.floor_boxes, self.link_drag = [], [], None
        self.ui_photos = {}              # (art, size) -> PhotoImage of pause-screen art (kept alive)
        self.build()

    # ---- layout --------------------------------------------------------------------------
    def build(self):
        colors = self.app.colors
        bar = ttk.Frame(self.frame)
        bar.pack(fill='x', pady=(0, 8))
        ttk.Label(bar, text='Area', style='Small.TLabel').pack(side='left', padx=(0, 6))
        self.picker = ttk.Combobox(bar, state='readonly', width=34)
        self.picker.pack(side='left')
        self.picker.bind('<<ComboboxSelected>>', lambda event: self.select(self.picker.current()))
        ttk.Checkbutton(bar, text='Accessibility icons', variable=self.icons,
                        command=self.toggle_icons).pack(side='left', padx=(14, 0))
        ttk.Checkbutton(bar, text='Show filler-only checks', variable=self.show_filler,
                        command=self.reload).pack(side='left', padx=(14, 0))
        if self.editor:
            ttk.Checkbutton(bar, text='Edit pins', variable=self.editing,
                            command=self.draw).pack(side='left', padx=(14, 0))
        for text, command in (('Fit', self.fit), ('−', lambda: self.zoom(1 / 1.4)), ('+', lambda: self.zoom(1.4))):
            ttk.Button(bar, text=text, width=3 if text != 'Fit' else 5, command=command).pack(side='right', padx=(4, 0))

        self.legend = tk.Canvas(self.frame, height=24, highlightthickness=0, background=colors['surface'])
        self.legend.pack(fill='x', pady=(0, 6))

        body = ttk.Frame(self.frame)
        body.pack(fill='both', expand=True)
        side = ttk.Frame(body, width=250)
        side.pack(side='right', fill='y', padx=(10, 0))
        side.pack_propagate(False)
        ttk.Label(side, text='Not on the map', style='Small.TLabel').pack(anchor='w')
        self.side = ttk.Treeview(side, columns=('state',), show='tree', selectmode='browse')
        self.side.column('#0', width=170, stretch=True)
        self.side.column('state', width=70, stretch=False)
        for status, colour in mm.COLOURS.items():
            self.side.tag_configure(status, foreground=colour)
        self.side.pack(fill='both', expand=True)
        self.side.bind('<Double-1>', self.toggle_side)
        for button in ('<Button-3>', '<Button-2>'):
            self.side.bind(button, self.on_side_menu)
        self.side.bind('<ButtonPress-1>', self.on_side_press, add='+')
        self.side.bind('<ButtonRelease-1>', self.on_side_release, add='+')

        self.canvas = tk.Canvas(body, highlightthickness=1, highlightbackground=colors['line'],
                                background=DARK, cursor='crosshair')   # dark, like the pause screen
        self.canvas.pack(side='left', fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda event: self.draw())
        self.canvas.bind('<Motion>', self.on_motion)
        self.canvas.bind('<Leave>', lambda event: self.set_hover(None))
        self.canvas.bind('<ButtonPress-1>', self.on_press)
        self.canvas.bind('<B1-Motion>', self.on_drag)
        self.canvas.bind('<ButtonRelease-1>', self.on_release)
        for button in ('<Button-3>', '<Button-2>'):        # right click (Button-2 on macOS)
            self.canvas.bind(button, self.on_menu)
        for event in theme.WHEEL_EVENTS:
            self.canvas.bind(event, self.on_wheel)

    # ---- data in -------------------------------------------------------------------------
    def update(self, rows, states, notes):
        """Called by the tracker on every refresh: new states, maybe a new seed."""
        new_seed = rows is not self.rows
        self.rows, self.states, self.notes = rows, states, notes or {}
        if new_seed:
            self.views.clear()
            self.reload()
        else:
            self.draw()

    def toggle_icons(self):
        if hasattr(self.app, 'write_app_state'):
            self.app.write_app_state(map_icons=bool(self.icons.get()))
        self.draw()

    def toggle_age(self):
        """Young <-> adult maps: the same area (or dungeon) stays on screen."""
        if hasattr(self.app, 'write_app_state'):
            self.app.write_app_state(map_adult=bool(self.adult.get()))
        key = mm.AGE.sub('', self.current or '')
        self.reload()
        match = next((i for i, (name, _, _) in enumerate(self.maps) if mm.AGE.sub('', name) == key), None)
        if match is not None:
            self.select(match)

    def for_age(self, map_name):
        """``map_name``, or its other-age map when that is the one the age switch shows."""
        key = mm.AGE.sub('', map_name)
        return next((name for name, _, _ in self.maps if mm.AGE.sub('', name) == key), map_name)

    def link_map(self, map_name=None):
        """Where a map's links are kept: young and adult maps of an area share them."""
        map_name = map_name or self.current
        return self.into.get(map_name, map_name)

    def shown(self):
        """The rows with the team's pin corrections applied (cached until either changes)."""
        key = (id(self.rows), self.pins.version)
        if self.pinned[0] != key:
            rows, self.into = mm.one_age(self.rows)      # one map per area: young and adult together
            if self.pins.rename_maps(self.into):         # links and placed checks move to that map
                self.save_pins()
            self.pinned = ((id(self.rows), self.pins.version), mm.one_age(self.pins.apply(rows))[0])
        return self.pinned[1]

    def reload(self):
        """The list of areas (after a new seed or the filler toggle), keeping the area shown."""
        self.maps = mm.map_list(self.shown(), self.show_filler.get(), ages=False)
        self.picker.configure(values=[f'{label}  ({count})' for _, label, count in self.maps])
        names = [name for name, _, _ in self.maps]
        if self.current in names:
            self.picker.current(names.index(self.current))
        elif names:
            self.select(0)
            return
        else:
            self.current = None
            self.picker.set('')
        self.draw()

    def select(self, index):
        if 0 <= index < len(self.maps):
            self.current = self.maps[index][0]
            self.picker.current(index)
            self.set_hover(None)
            self.draw()

    # ---- drawing -------------------------------------------------------------------------
    def images(self):
        """The area maps of the game file set in Settings (recreated if it changes)."""
        nup = self.app.nup.get() if hasattr(self.app, 'nup') else ''
        wanted = Path(nup) if nup else None           # Path: "D:/x" and "D:\\x" are the same file
        if self.map_images is None or self.map_images.nup != wanted:
            from oot_rando.paths import state_dir
            self.map_images = mi.MapImages(state_dir() / 'maps', nup or None)
            self.framed.clear()
            self.map_images.prefetch()      # every map in one pass: later area switches are instant
        return self.map_images

    def background(self):
        """(PIL image, calibration) of the area shown, or (None, None): grid."""
        if not self.current:
            return None, None
        images = self.images()
        calibration = images.calibration(self.current)
        if not calibration:
            return None, None
        return images.image(self.current, floor=self.floor.get(self.current)), calibration

    def floors(self):
        """For a dungeon: (floor_of(check), floor shown, whether the floor shapes are there yet);
        (None, None, True) for an overworld map."""
        images = self.images()
        names = images.floors(self.current)
        if not names:
            self.set_floor_buttons([], {})
            return None, None, True
        shapes = images.floor_shapes(self.current)
        key = (self.current, id(self.rows), self.pins.version, shapes is not None)
        if self.floor_cache[0] != key:
            every = mm.map_checks(self.shown(), self.current, True)   # filler too: same floors either way
            self.floor_cache = (key, mm.assign_floors(every, shapes or [(n, None) for n in names]))
        assignment = self.floor_cache[1]

        def floor_of(check):
            if check.floor in names:                     # put on its floor by hand (map_pins)
                return check.floor
            return assignment.get((check.x, check.z, check.y), names[0])
        totals = mm.floor_counts(mm.map_checks(self.shown(), self.current, self.show_filler.get()), floor_of)
        floor = self.floor.get(self.current)
        if floor not in names:                     # first visit: the way in (1F), else the busiest floor
            floor = '1F' if totals.get('1F') else max(names, key=lambda n: totals.get(n, 0))
            self.floor[self.current] = floor
        self.set_floor_buttons(names, totals)
        self.floor_var.set(floor)
        return floor_of, floor, shapes is not None

    def set_floor_buttons(self, names, totals):
        """The dungeon's floors, top floor first, as drawn in the floor column on the map."""
        self.floor_key = [(name, f'{name} ({totals.get(name, 0)})') for name in reversed(names)]

    def set_floor(self, name):
        if self.current:
            self.floor[self.current] = name
            self.set_hover(None)
            self.draw()

    def view(self):
        width, height = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
        image, calibration = self.background()
        if image is not None and self.current not in self.framed:
            self.views.pop(self.current, None)          # the map just arrived: frame the whole area
            self.framed.add(self.current)
        view = self.views.get(self.current)
        if view is None:
            if image is not None:
                rect = mi.world_rect(calibration, image.size)
                view = mm.View(width, height, rect, margin=6)
            else:
                view = mm.View.around(self.found, width, height)
            self.views[self.current] = view
        view.resize(width, height)
        return view

    def draw(self):
        canvas = self.canvas
        canvas.delete('all')
        floor_of, floor, shapes_ready = self.floors() if self.current else (None, None, True)
        radius = -1 if self.editing.get() else mm.GROUP_RADIUS
        self.found = mm.markers(self.shown(), self.states, self.current, self.notes, self.show_filler.get(),
                                floor=floor, floor_of=floor_of, radius=radius) if self.current else []
        self.draw_legend()
        self.fill_side()
        if not self.current:
            canvas.create_text(20, 20, anchor='nw', fill='#d0d0d0',
                               text='No check of this seed has a place on a map.\n'
                                    'Generate the seed again with this version to get map positions.')
            return
        view = self.view()
        image, calibration = self.background()
        if image is None or not self.draw_image(view, image, calibration):
            self.draw_grid(view)
        preparing = bool(getattr(self.images(), '_prefetching', False) and self.images().status)
        if (image is None and calibration or not shapes_ready or preparing) and not self.waiting:
            self.waiting = True                          # being extracted: look again shortly
            self.canvas.after(700 if preparing else 250, self.recheck)
        status = self.images().status
        if status:
            canvas.create_text(8, view.height - 8, anchor='sw', text=status, fill='#d0d0d0',
                               font=self.app.fonts.small)
        self.draw_links(view, floor)
        for marker in mm.draw_order(self.found):
            self.draw_marker(marker, view)
        self.draw_floor_column(view, floor)
        if self.hover is not None:
            self.draw_tooltip(self.hover, view)

    def recheck(self):
        self.waiting = False
        self.draw()

    def draw_image(self, view, image, calibration):
        """The visible part of the area map, scaled to the view; False if it cannot be drawn."""
        try:
            from PIL import Image, ImageTk
        except ImportError:
            return False
        key = (self.current, self.floor.get(self.current), round(view.zoom, 4), round(view.pan_x), round(view.pan_y), view.width, view.height)
        if key != self.photo_key:
            left, top = view.to_world(0, 0)
            right, bottom = view.to_world(view.width, view.height)
            box, world = mi.crop_box(calibration, image.size, (left, top, right, bottom))
            if box is None:
                self.photo, self.photo_key = None, key
                return True                                  # the map is off screen: nothing to draw
            x0, y0 = view.to_screen(world[0], world[1])
            x1, y1 = view.to_screen(world[2], world[3])
            size = (max(1, min(int(x1 - x0), 6000)), max(1, min(int(y1 - y0), 6000)))
            part = image.crop(box).resize(size, Image.BILINEAR)
            self.photo, self.photo_key, self.photo_at = ImageTk.PhotoImage(part), key, (x0, y0)
        paper = self.images().paper_image(self.current)
        self.canvas.configure(background=mi.paper_colour(paper if paper is not None else image))
        if self.photo is not None:
            self.canvas.create_image(*self.photo_at, anchor='nw', image=self.photo)
        return True

    def draw_grid(self, view):
        self.canvas.configure(background=DARK)
        colour = '#3d3d3d'                               # faint on the dark canvas
        left, top = view.to_world(0, 0)
        right, bottom = view.to_world(view.width, view.height)
        step = GRID_METRES
        while step * view.scale < 18:            # never denser than one line every 18 px
            step *= 2
        x = left - left % step
        while x <= right:
            px, _ = view.to_screen(x, 0)
            self.canvas.create_line(px, 0, px, view.height, fill=colour)
            x += step
        z = top - top % step
        while z <= bottom:
            _, py = view.to_screen(0, z)
            self.canvas.create_line(0, py, view.width, py, fill=colour)
            z += step

    # ---- links and floors (drawn on the map) ----------------------------------------------
    def label_of(self, map_name):
        return next((label for name, label, _ in self.maps if name == map_name), None) or mm.map_label(map_name)

    def ui_photo(self, key, make):
        """A PhotoImage of pause-screen art, made once by ``make()`` (None while the art is missing)."""
        if key not in self.ui_photos:
            try:
                from PIL import ImageTk
                image = make()
            except Exception:
                image = None
            if image is None:
                return None
            self.ui_photos[key] = ImageTk.PhotoImage(image)
        return self.ui_photos[key]

    def draw_links(self, view, floor):
        """Buttons that open the map the game moves on to (map_pins links): the game's exit arrow
        and the name of the map."""
        self.link_boxes = []
        for index, link in enumerate(self.pins.links_on(self.link_map())):
            if link.get('floor') and floor and link['floor'] != floor:
                continue
            angle = link.get('angle', 0)
            arrow = self.ui_photo(('arrow', 26, angle), lambda: turned(self.art('MapIconArrow_00', (26, 26)), angle))
            shadow = self.ui_photo(('arrow-sh', 30, angle), lambda: turned(
                self.art('MapIconArrowSh_00', (30, 30), (0, 0, 0, 150)), angle))
            x, y = view.to_screen(link['x'], link['z'])
            item = self.canvas.create_text(x + (14 if arrow else 0), y, text=('' if arrow else '➜ ') + self.label_of(self.for_age(link['to'])),
                                           fill='#fff4d6', font=(self.app.fonts.small[0], 9, 'bold'))
            x0, y0, x1, y1 = self.canvas.bbox(item) or (x - 40, y - 8, x + 40, y + 8)
            box = (x0 - (34 if arrow else 7), y0 - 5, x1 + 8, y1 + 5)
            back = self.canvas.create_rectangle(*box, fill='#3a2615', outline='#c9a25a', width=2)
            self.canvas.tag_lower(back, item)
            if arrow:
                if shadow:
                    self.canvas.create_image(box[0] + 16, (box[1] + box[3]) / 2 + 1, image=shadow)
                self.canvas.create_image(box[0] + 15, (box[1] + box[3]) / 2, image=arrow)
            status = mm.map_status(self.shown(), self.states, self.for_age(link['to']), self.show_filler.get())
            if status:                      # how much is left to get there, pinned to the button's end
                draw_square(self.canvas, box[2], box[1], SQUARE, status, self.icons.get())
            self.link_boxes.append((index, box, link))

    def art(self, name, size, colour=None, opacity=1.0):
        """Pause-screen art from the player's game, sized; masks are tinted with ``colour``."""
        from PIL import Image
        image = self.images().ui_image(name)
        if image is None:
            return None
        if colour is not None:
            return mi.tinted(image, colour, size, opacity)
        return image.convert('RGBA').resize(size, Image.LANCZOS)

    def link_at(self, event):
        for index, (x0, y0, x1, y1), link in reversed(self.link_boxes):
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                return index, link
        return None

    def go_to(self, link):
        names = [name for name, _, _ in self.maps]
        to = self.for_age(link['to'])                     # the adult map of it with "Adult maps" on
        if to not in names:
            self.app.status.set(f'No check of this seed is on {self.label_of(to)}.')
            return
        if link.get('to_floor'):
            self.floor[to] = link['to_floor']
        self.select(names.index(to))

    def draw_floor_column(self, view, floor):
        """The dungeon's floors as a column on the left of the map, like the pause screen's."""
        self.floor_boxes = []
        if not floor or not self.floor_key:
            return
        x0, y0, width, height = 14, 14, 92, 40
        total = len(self.floor_key) * height + 28
        images = self.images()

        def panel():
            back, shape = images.ui_image('LocalMapFloorBg'), images.ui_image('LocalMapFloorBg_Mask')
            return mi.floor_panel(back, shape, (width, total)) if back is not None and shape is not None else None
        art = self.ui_photo(('floor-panel', width, total), panel)
        if art is not None:
            self.canvas.create_image(x0, y0, anchor='nw', image=art)
        else:
            self.canvas.create_rectangle(x0, y0, x0 + width, y0 + total, fill='#2a1d12', outline='#8a6a3a', width=2)
        size = (width - 6, height + 4)
        glow = self.ui_photo(('floor-glow',) + size, lambda: self.art('FloorTabBtnCursorGlow_00', size, (255, 205, 110, 255), 0.55))
        line = self.ui_photo(('floor-line',) + size, lambda: self.art('FloorTabBtnCursorLine_00', size, (255, 236, 170, 255), 0.35))
        for row, (name, label) in enumerate(self.floor_key):
            top = y0 + 14 + row * height
            box = (x0 + 6, top, x0 + width - 6, top + height - 6)
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            selected = name == floor
            if selected:
                if glow is not None and line is not None:
                    self.canvas.create_image(cx, cy, image=glow)
                    self.canvas.create_image(cx, cy, image=line)
                self.canvas.create_rectangle(*box, outline='#f2d48a', width=2)
            self.canvas.create_text(cx, cy, text=name, fill='#fff4d6' if selected else '#d8c49a',
                                    font=(self.app.fonts.small[0], 14 if selected else 12, 'bold'))
            self.floor_boxes.append((name, box))

    def floor_at(self, event):
        for name, (x0, y0, x1, y1) in self.floor_boxes:
            if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                return name
        return None

    def draw_marker(self, marker, view):
        x, y = view.to_screen(marker.x, marker.z)
        draw_square(self.canvas, x, y, SQUARE, marker.status, self.icons.get())
        if marker.by_hand:                     # no save flag here: only a click clears it
            r = 3
            cx, cy = x - SQUARE / 2, y - SQUARE / 2
            self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill='#ffffff', outline='#1f2a24')
        if len(marker.checks) > 1:
            self.canvas.create_text(x + SQUARE / 2 + 1, y - SQUARE / 2 - 1, anchor='sw', text=str(len(marker.checks)),
                                    fill='#ffffff', font=self.app.fonts.small)
        if marker.notes:
            text = ', '.join(dict.fromkeys(marker.notes.values()))
            self.canvas.create_text(x, y + SQUARE / 2 + 2, anchor='n', text=text, fill='#9cc3ff',
                                    font=self.app.fonts.small)

    def draw_tooltip(self, marker, view):
        x, y = view.to_screen(marker.x, marker.z)
        lines = [marker.title()] + (marker.lines() if len(marker.checks) > 1 else [mm.LABELS[marker.status]] +
                                    ([f'Item seen: {n}' for n in marker.notes.values()]))
        if marker.by_hand:
            lines.append('Not saved by the game: tick it yourself')
        lines.append('Click: tick by hand · Right-click: note the item')
        text = self.canvas.create_text(x + 14, y + 12, anchor='nw', text='\n'.join(lines),
                                       fill=self.app.colors['text'], font=self.app.fonts.small)
        box = self.canvas.bbox(text)
        if box[2] > view.width - 4:                          # keep it on screen
            self.canvas.move(text, -(box[2] - box[0]) - 28, 0)
        if box[3] > view.height - 4:
            self.canvas.move(text, 0, -(box[3] - box[1]) - 24)
        box = self.canvas.bbox(text)
        back = self.canvas.create_rectangle(box[0] - 6, box[1] - 4, box[2] + 6, box[3] + 4,
                                            fill=self.app.colors['surface'], outline=self.app.colors['line_strong'])
        self.canvas.tag_lower(back, text)

    def draw_legend(self):
        legend = self.legend
        legend.delete('all')
        totals = mm.counts(self.found)
        x = 8
        for status in mm.STATUSES:
            draw_square(legend, x + 7, 12, 13, status, self.icons.get())
            label = f'{mm.LABELS[status]} {totals.get(status, 0)}'
            item = legend.create_text(x + 18, 12, anchor='w', text=label, fill=self.app.colors['text'],
                                      font=self.app.fonts.small)
            x = legend.bbox(item)[2] + 16
        legend.create_oval(x + 4, 9, x + 10, 15, fill='#ffffff', outline='#1f2a24')
        legend.create_text(x + 16, 12, anchor='w', text='Tick by hand (no save flag)',
                           fill=self.app.colors['text'], font=self.app.fonts.small)

    def fill_side(self):
        """Checks of the area shown that stand nowhere on a map (NPC gifts, songs, rewards…)."""
        selected = self.side.selection()
        self.side.delete(*self.side.get_children())
        if not self.current:
            return
        regions = {}
        rows = self.shown()
        for row in self.rows:
            for place in row.get('places') or ():
                if place.get('map') == self.current:
                    regions[row.get('region')] = True
        for row in rows:
            if row.get('places') or row.get('region') not in regions:
                continue
            if mm.is_filler_only(row) and not self.show_filler.get():
                continue
            status = mm.check_status(row, self.states.get(row['id'], {}))
            self.side.insert('', 'end', iid=row['id'], text=row.get('name') or row['id'],
                             values=(mm.LABELS[status],), tags=(status,))
        if selected and self.side.exists(selected[0]):
            self.side.selection_set(selected[0])

    # ---- pointer -------------------------------------------------------------------------
    def marker_at(self, event):
        if not self.current:
            return None
        return mm.hit(self.found, self.view(), event.x, event.y, SQUARE)

    def set_hover(self, marker):
        same = (marker is None and self.hover is None) or (
            marker is not None and self.hover is not None and marker.checks == self.hover.checks)
        if not same:
            self.hover = marker
            self.draw()

    def on_motion(self, event):
        if self.drag is None:
            marker = self.marker_at(event)
            self.set_hover(marker)
            button = marker is not None or self.floor_at(event) is not None or self.link_at(event) is not None
            if self.placing is None:                   # placing a listed check keeps its own cursor
                self.canvas.configure(cursor='hand2' if button else 'crosshair')

    def on_press(self, event):
        self.drag = (event.x, event.y, False)
        self.link_drag = None
        floor = self.floor_at(event)
        if floor is not None:
            self.drag = None
            self.set_floor(floor)
            return
        link = self.link_at(event)
        if link is not None:
            if self.editing.get():
                self.link_drag = link[0]                     # drag it, or a click does nothing
            else:
                self.drag = None
                self.go_to(link[1])
            return
        if self.editing.get() and self.placing is not None:      # the click that places a listed check
            row, self.placing = self.placing, None
            self.canvas.configure(cursor='crosshair')
            self.place(row, event.x, event.y)
            self.drag = None
            return
        if self.editing.get():
            marker = self.marker_at(event)
            self.pin_drag = marker.checks[0] if marker is not None else None

    def on_drag(self, event):
        if self.drag is None or not self.current:
            return
        x0, y0, moved = self.drag
        if not moved and abs(event.x - x0) + abs(event.y - y0) < 5:
            return                                           # still a click
        view = self.view()
        if self.link_drag is not None:                       # pin editor: move this link
            x, z = view.to_world(event.x, event.y)
            self.pins.move_link(self.link_map(), self.link_drag, x, z)
            self.drag = (event.x, event.y, True)
            self.draw()
            return
        if self.pin_drag is not None:                        # pin editor: move this check
            x, z = view.to_world(event.x, event.y)
            self.pins.set(self.pin_drag.area, self.pin_drag.name, x=x, z=z)
            self.drag = (event.x, event.y, True)
            self.hover = None
            self.draw()
            return
        view.pan_x += event.x - x0
        view.pan_y += event.y - y0
        self.drag = (event.x, event.y, True)
        self.hover = None
        self.draw()

    def on_release(self, event):
        drag, self.drag = self.drag, None
        moved_pin, self.pin_drag = self.pin_drag, None
        moved_link, self.link_drag = self.link_drag, None
        if moved_link is not None and drag is not None and drag[2]:
            self.save_pins()
            return
        if moved_pin is not None and drag is not None and drag[2]:
            self.save_pins()
            return
        if self.editing.get() or drag is None or drag[2]:
            return
        marker = self.marker_at(event)
        if marker is None:
            return
        if len(marker.checks) == 1:
            self.toggle(marker.checks[0].id)
        else:
            menu = tk.Menu(self.canvas, tearoff=False)
            for check in marker.checks:
                done = marker.statuses[check.id] == 'cleared'
                menu.add_command(label=('✓ ' if done else '    ') + check.name,
                                 command=lambda ident=check.id: self.toggle(ident))
            menu.tk_popup(event.x_root, event.y_root)

    def on_menu(self, event):
        if self.editing.get() and self.current:
            link = self.link_at(event)
            if link is not None:
                self.link_menu(link, event)
                return
        marker = self.marker_at(event)
        if marker is None:
            if self.editing.get() and self.current:
                self.add_link_menu(event)
            return
        if self.editing.get():
            self.pin_menu(marker.checks[0], event)
            return
        menu = tk.Menu(self.canvas, tearoff=False)
        for check in marker.checks:
            prefix = '' if len(marker.checks) == 1 else check.name + ': '
            menu.add_command(label=prefix + 'Note the item seen here…', command=lambda c=check: self.ask_note(c))
            if marker.notes.get(check.id):
                menu.add_command(label=prefix + f'Clear the note ({marker.notes[check.id]})',
                                 command=lambda c=check: self.set_note(c.id, ''))
        menu.tk_popup(event.x_root, event.y_root)

    # ---- pin editor ----------------------------------------------------------------------
    def pin_menu(self, check, event):
        menu = tk.Menu(self.canvas, tearoff=False)
        menu.add_command(label=check.name, state='disabled')
        fix = self.pins.get(check.area, check.name)
        added = bool(fix.get('maps'))                     # placed by hand: no game position to go back to
        menu.add_command(label='Take off the map (back to the list)' if added else 'Reset to the game position',
                         state='normal' if fix else 'disabled', command=lambda: self.change_pin(check, reset=True))
        floors = self.images().floors(self.current)
        if floors:
            sub = tk.Menu(menu, tearoff=False)
            for name in reversed(floors):
                mark = '✓ ' if fix.get('floor') == name else '    '
                sub.add_command(label=mark + name, command=lambda n=name: self.change_pin(check, floor=n))
            sub.add_command(label='Worked out (no floor set)', command=lambda: self.change_pin(check, floor=None))
            menu.add_cascade(label='Show on floor', menu=sub)
        if not added:
            menu.add_command(label='Hide from the map (list it beside the map)',
                             command=lambda: self.change_pin(check, hidden=True))
        menu.tk_popup(event.x_root, event.y_root)

    def link_menu(self, link, event):
        index, data = link
        menu = tk.Menu(self.canvas, tearoff=False)
        menu.add_command(label='Link to ' + self.label_of(self.for_age(data['to'])), state='disabled')
        menu.add_command(label='Go there', command=lambda: self.go_to(data))
        point = tk.Menu(menu, tearoff=False)
        for name, angle in DIRECTIONS:
            point.add_command(label=('● ' if data.get('angle', 0) == angle else '    ') + name, command=lambda a=angle: (
                self.pins.point_link(self.link_map(), index, a), self.save_pins(), self.draw()))
        menu.add_cascade(label='Point the arrow', menu=point)
        menu.add_command(label='Remove this link', command=lambda: (
            self.pins.remove_link(self.link_map(), index), self.save_pins(), self.draw()))
        menu.tk_popup(event.x_root, event.y_root)

    def add_link_menu(self, event):
        """Pin editor: right-click on the map, outside any pin: add a link to another map here."""
        x, z = self.view().to_world(event.x, event.y)
        floor = self.floor.get(self.current) if self.images().floors(self.current) else None
        menu = tk.Menu(self.canvas, tearoff=False)
        sub = tk.Menu(menu, tearoff=False)
        for name, label, _ in self.maps:
            if name != self.current:
                sub.add_command(label=label, command=lambda n=name: (
                    self.pins.add_link(self.link_map(), self.link_map(n), x, z, floor), self.save_pins(), self.draw()))
        menu.add_cascade(label='Add a link here to', menu=sub)
        menu.tk_popup(event.x_root, event.y_root)

    def change_pin(self, check, reset=False, **fields):
        if reset:
            self.pins.reset(check.area, check.name)
        else:
            self.pins.set(check.area, check.name, **fields)
        self.save_pins()
        self.reload()

    def on_side_menu(self, event):
        """Pin editor: put a listed check on the map, or bring a hidden one back."""
        if not self.editing.get() or not self.current:
            return
        ident = self.side.identify_row(event.y)
        row = next((r for r in self.rows if r['id'] == ident), None)
        if row is None:
            return
        hidden = [p.get('area') for p in row.get('places') or ()
                  if self.pins.get(p.get('area'), row.get('name')).get('hidden')]
        menu = tk.Menu(self.side, tearoff=False)
        if not hidden:
            def start():
                self.placing = row
                self.canvas.configure(cursor='plus')
                self.app.status.set(f'Click on the map where {row.get("name")} is.')
            menu.add_command(label='Put on this map (then click where it is)', command=start)
            menu.tk_popup(event.x_root, event.y_root)
            return
        menu.add_command(label='Show on the map again', command=lambda: [
            self.pins.set(area, row.get('name'), hidden=None) for area in dict.fromkeys(hidden)
        ] and (self.save_pins(), self.reload()))
        menu.tk_popup(event.x_root, event.y_root)

    def on_side_press(self, event):
        self.side_drag = self.side.identify_row(event.y) if self.editing.get() else None

    def on_side_release(self, event):
        """Pin editor: a listed check dropped on the map gets its place there."""
        ident, self.side_drag = self.side_drag, None
        if not ident or not self.current:
            return
        try:
            target = self.side.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):
            target = None
        if target is not self.canvas:
            return
        row = next((r for r in self.rows if r['id'] == ident), None)
        if row is not None:
            self.place(row, event.x_root - self.canvas.winfo_rootx(), event.y_root - self.canvas.winfo_rooty())

    def map_area(self):
        """The area of the map shown (KokiriForest for KokiriForest_Child…), from its checks."""
        for row in self.rows:
            for place in row.get('places') or ():
                if place.get('map') == self.current and place.get('area'):
                    return place['area']
        return self.current.split('_')[0]

    def place(self, row, sx, sy):
        """Give a check with no place in the game a place on the map shown, at screen (sx, sy)."""
        x, z = self.view().to_world(sx, sy)
        floor = self.floor.get(self.current) if self.images().floors(self.current) else None
        self.pins.set(self.map_area(), row.get('name') or row['id'], maps=[self.current], x=x, z=z, floor=floor)
        self.save_pins()
        self.reload()

    def save_pins(self):
        try:
            self.pins.save()
            self.app.status.set(f'Pin corrections saved to {self.pins.path.name}.')
        except OSError as error:
            self.app.error(error)

    def on_wheel(self, event):
        steps = theme.wheel_units(getattr(event, 'num', 0), getattr(event, 'delta', 0))
        if self.current and steps:
            self.view().zoom_at(event.x, event.y, 1.25 ** (-steps))
            self.draw()

    def zoom(self, factor):
        if self.current:
            view = self.view()
            view.zoom_at(view.width / 2, view.height / 2, factor)
            self.draw()

    def fit(self):
        if self.current:
            self.views.pop(self.current, None)
            self.draw()

    # ---- tracker actions -----------------------------------------------------------------
    def toggle(self, ident):
        tracker = self.app.tracker
        if tracker is None or self.app.busy:
            return
        try:
            state = tracker.check_state(ident)
            if state.get('observed'):
                self.app.status.set('This collection is confirmed by the save; its state updates automatically.')
                return
            tracker.set_completed(ident, not state.get('completed', False))
            self.app.render_tracker()
        except Exception as error:
            self.app.error(error)

    def toggle_side(self, event=None):
        selection = self.side.selection()
        if selection:
            self.toggle(selection[0])

    def ask_note(self, check):
        current = self.notes.get(check.id, '')
        item = simpledialog.askstring('Item seen', f'What did you see at\n{check.name}?',
                                      initialvalue=current, parent=self.canvas)
        if item is not None:
            self.set_note(check.id, item)

    def set_note(self, ident, item):
        tracker = self.app.tracker
        if tracker is None:
            return
        try:
            tracker.set_note(ident, item)
            self.app.render_tracker()
        except Exception as error:
            self.app.error(error)


DIRECTIONS = (('Up', 0), ('Up right', 45), ('Right', 90), ('Down right', 135),
              ('Down', 180), ('Down left', 225), ('Left', 270), ('Up left', 315))


def turned(image, angle):
    """``image`` turned ``angle`` degrees clockwise (None stays None)."""
    if image is None or not angle:
        return image
    from PIL import Image
    return image.rotate(-angle, resample=Image.BICUBIC)


def draw_square(canvas, x, y, size, status, shapes=True):
    """A status square; with ``shapes`` (the accessibility icons), its own shape inside too, so it
    reads without colours."""
    half = size / 2
    colour = mm.COLOURS[status]
    canvas.create_rectangle(x - half, y - half, x + half, y + half, fill=colour, outline='#1f2a24', width=1)
    if not shapes:
        return
    shape, white, q = mm.SHAPES[status], '#ffffff', size / 4
    if shape == 'dot':
        canvas.create_oval(x - q / 1.4, y - q / 1.4, x + q / 1.4, y + q / 1.4, fill=white, outline='')
    elif shape == 'cross':
        canvas.create_line(x - q, y - q, x + q, y + q, fill=white, width=2)
        canvas.create_line(x - q, y + q, x + q, y - q, fill=white, width=2)
    elif shape == 'tick':
        canvas.create_line(x - q, y, x - q / 3, y + q * 0.8, x + q, y - q, fill=white, width=2)
    elif shape == 'eye':
        canvas.create_oval(x - q * 1.3, y - q * 0.7, x + q * 1.3, y + q * 0.7, outline=white, width=1.5)
        canvas.create_oval(x - q / 3, y - q / 3, x + q / 3, y + q / 3, fill=white, outline='')
    elif shape == 'half':
        canvas.create_polygon(x + half - 1, y - half + 1, x + half - 1, y + half - 1, x - half + 1, y + half - 1,
                              fill='#fbd3a8', outline='')      # light lower half: "some of them" (no stipple: macOS)
    elif shape == 'question':
        canvas.create_text(x, y, text='?', fill='#1f2a24', font=('TkDefaultFont', max(int(size * 0.6), 7), 'bold'))
