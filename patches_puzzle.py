import asyncio
import random
import sys
import time
from datetime import date
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pygame


# ----------------------------
# Configuration
# ----------------------------

@dataclass(frozen=True)
class Config:
    initial_width: int = 1000
    initial_height: int = 760
    min_width: int = 420
    min_height: int = 520
    fps: int = 60
    bg_color: Tuple[int, int, int] = (244, 246, 250)
    panel_color: Tuple[int, int, int] = (232, 236, 244)
    grid_bg: Tuple[int, int, int] = (255, 255, 255)
    grid_line: Tuple[int, int, int] = (191, 198, 212)
    text_primary: Tuple[int, int, int] = (39, 45, 62)
    text_secondary: Tuple[int, int, int] = (103, 113, 133)
    preview_valid: Tuple[int, int, int] = (80, 176, 120)
    preview_invalid: Tuple[int, int, int] = (220, 93, 93)
    button_bg: Tuple[int, int, int] = (255, 255, 255)
    button_hover: Tuple[int, int, int] = (245, 248, 255)
    button_border: Tuple[int, int, int] = (166, 177, 199)
    completion_color: Tuple[int, int, int] = (65, 158, 104)
    place_anim_duration: float = 0.16


CFG = Config()


# ----------------------------
# Core Data Models
# ----------------------------


@dataclass
class Cell:
    row: int
    col: int
    clue: Optional[int] = None
    covered_by: Optional[int] = None

    @property
    def is_covered(self) -> bool:
        return self.covered_by is not None


@dataclass
class RectanglePatch:
    patch_id: int
    top: int
    left: int
    bottom: int
    right: int
    clue_value: int
    color: Tuple[int, int, int]
    placed_at: float

    @property
    def width(self) -> int:
        return self.right - self.left + 1

    @property
    def height(self) -> int:
        return self.bottom - self.top + 1

    @property
    def area(self) -> int:
        return self.width * self.height

    def cells(self):
        for r in range(self.top, self.bottom + 1):
            for c in range(self.left, self.right + 1):
                yield r, c


# ----------------------------
# Grid Logic
# ----------------------------


class Grid:
    palette: List[Tuple[int, int, int]] = [
        (98, 158, 247),
        (245, 166, 92),
        (120, 193, 139),
        (234, 132, 169),
        (155, 138, 255),
        (115, 193, 208),
        (241, 204, 92),
        (214, 141, 117),
        (131, 168, 110),
        (143, 157, 199),
    ]

    def __init__(self, rows: int, cols: int, clues: Dict[Tuple[int, int], int]):
        self.rows = rows
        self.cols = cols
        self._clues = dict(clues)
        self.cells: List[List[Cell]] = []
        self.rectangles: List[RectanglePatch] = []
        self._next_patch_id = 1
        self._palette_index = 0
        self.reset()

    def reset(self) -> None:
        self.cells = [[Cell(r, c, self._clues.get((r, c))) for c in range(self.cols)] for r in range(self.rows)]
        self.rectangles.clear()
        self._next_patch_id = 1
        self._palette_index = 0

    def in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < self.rows and 0 <= col < self.cols

    def normalized_bounds(self, start: Tuple[int, int], end: Tuple[int, int]) -> Tuple[int, int, int, int]:
        r1, c1 = start
        r2, c2 = end
        top, bottom = sorted((r1, r2))
        left, right = sorted((c1, c2))
        return top, left, bottom, right

    def _clues_in_bounds(self, top: int, left: int, bottom: int, right: int) -> List[int]:
        clues = []
        for r in range(top, bottom + 1):
            for c in range(left, right + 1):
                clue = self.cells[r][c].clue
                if clue is not None:
                    clues.append(clue)
        return clues

    def _has_overlap(self, top: int, left: int, bottom: int, right: int) -> bool:
        for r in range(top, bottom + 1):
            for c in range(left, right + 1):
                if self.cells[r][c].is_covered:
                    return True
        return False

    def validate_bounds(self, bounds: Tuple[int, int, int, int]) -> Tuple[bool, str, Optional[int]]:
        top, left, bottom, right = bounds
        if not self.in_bounds(top, left) or not self.in_bounds(bottom, right):
            return False, "Out of bounds", None

        area = (bottom - top + 1) * (right - left + 1)
        clues = self._clues_in_bounds(top, left, bottom, right)

        if self._has_overlap(top, left, bottom, right):
            return False, "Overlaps existing rectangle", None
        if len(clues) != 1:
            return False, "Rectangle must contain exactly one clue", None
        if area != clues[0]:
            return False, f"Area must equal clue ({clues[0]})", clues[0]

        return True, "Valid", clues[0]

    def place_rectangle(self, bounds: Tuple[int, int, int, int], now: float) -> bool:
        is_valid, _, clue = self.validate_bounds(bounds)
        if not is_valid or clue is None:
            return False

        top, left, bottom, right = bounds
        color = self.palette[self._palette_index % len(self.palette)]
        self._palette_index += 1

        patch = RectanglePatch(
            patch_id=self._next_patch_id,
            top=top,
            left=left,
            bottom=bottom,
            right=right,
            clue_value=clue,
            color=color,
            placed_at=now,
        )
        self._next_patch_id += 1

        for r, c in patch.cells():
            self.cells[r][c].covered_by = patch.patch_id

        self.rectangles.append(patch)
        return True

    def undo(self) -> bool:
        if not self.rectangles:
            return False
        patch = self.rectangles.pop()
        for r, c in patch.cells():
            self.cells[r][c].covered_by = None
        return True

    def is_complete(self) -> bool:
        for row in self.cells:
            for cell in row:
                if not cell.is_covered:
                    return False
        return True


# ----------------------------
# Input Handling
# ----------------------------


class InputHandler:
    def __init__(self):
        self.dragging = False
        self.drag_start: Optional[Tuple[int, int]] = None
        self.drag_current: Optional[Tuple[int, int]] = None
        self.pointer_id: Optional[int] = None  # None means no active pointer

    def clear_drag(self) -> None:
        self.dragging = False
        self.drag_start = None
        self.drag_current = None
        self.pointer_id = None

    def begin_drag(self, cell: Optional[Tuple[int, int]], pointer_id: int) -> None:
        if cell is None:
            return
        self.dragging = True
        self.drag_start = cell
        self.drag_current = cell
        self.pointer_id = pointer_id

    def update_drag(self, cell: Optional[Tuple[int, int]]) -> None:
        if not self.dragging or cell is None:
            return
        self.drag_current = cell

    def end_drag(self) -> Optional[Tuple[int, int, int, int]]:
        if not self.dragging or self.drag_start is None or self.drag_current is None:
            self.clear_drag()
            return None
        r1, c1 = self.drag_start
        r2, c2 = self.drag_current
        bounds = (min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2))
        self.clear_drag()
        return bounds

    def get_preview_bounds(self) -> Optional[Tuple[int, int, int, int]]:
        if not self.dragging or self.drag_start is None or self.drag_current is None:
            return None
        r1, c1 = self.drag_start
        r2, c2 = self.drag_current
        return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


# ----------------------------
# UI / Rendering
# ----------------------------


class UIManager:
    def __init__(self):
        pygame.font.init()
        self.layout_cache = None
        self.layout_dirty = True
        self.title_font = pygame.font.SysFont("segoeui", 24, bold=True)
        self.ui_font = pygame.font.SysFont("segoeui", 20)
        self.cell_font = pygame.font.SysFont("segoeui", 22, bold=True)
        self.small_font = pygame.font.SysFont("segoeui", 16)
        self.buttons: Dict[str, pygame.Rect] = {}
        self.base_grid_surface: Optional[pygame.Surface] = None
        self.base_grid_key: Optional[Tuple[int, int, int, int]] = None

    def invalidate_layout(self):
        self.layout_dirty = True

    def _rescale_fonts(self, window_w: int, window_h: int):
        ref = max(14, int(min(window_w, window_h) * 0.028))
        self.title_font = pygame.font.SysFont("segoeui", ref + 6, bold=True)
        self.ui_font = pygame.font.SysFont("segoeui", ref)
        self.cell_font = pygame.font.SysFont("segoeui", ref + 2, bold=True)
        self.small_font = pygame.font.SysFont("segoeui", max(12, ref - 4))

    def compute_layout(self, surface: pygame.Surface, grid: Grid) -> Dict[str, pygame.Rect]:
        w, h = surface.get_size()
        key = (w, h, grid.rows, grid.cols)
        if not self.layout_dirty and self.layout_cache and self.layout_cache.get("_key") == key:
            return self.layout_cache

        self._rescale_fonts(w, h)

        top_h = int(h * 0.14)
        bottom_h = int(h * 0.16)
        usable_h = h - top_h - bottom_h

        max_grid_w = int(w * 0.92)
        max_grid_h = int(usable_h * 0.94)

        cell_size = max(18, min(max_grid_w // grid.cols, max_grid_h // grid.rows))
        grid_w = cell_size * grid.cols
        grid_h = cell_size * grid.rows

        grid_x = (w - grid_w) // 2
        grid_y = top_h + (usable_h - grid_h) // 2

        panel_top = pygame.Rect(0, 0, w, top_h)
        panel_bottom = pygame.Rect(0, h - bottom_h, w, bottom_h)
        grid_rect = pygame.Rect(grid_x, grid_y, grid_w, grid_h)

        btn_w = int(w * 0.2)
        btn_h = max(38, int(bottom_h * 0.45))
        gap = int(w * 0.03)
        total = btn_w * 2 + gap
        left = (w - total) // 2
        y = panel_bottom.y + (bottom_h - btn_h) // 2

        self.buttons = {
            "undo": pygame.Rect(left, y, btn_w, btn_h),
            "reset": pygame.Rect(left + btn_w + gap, y, btn_w, btn_h),
        }

        self.layout_cache = {
            "_key": key,
            "panel_top": panel_top,
            "panel_bottom": panel_bottom,
            "grid_rect": grid_rect,
            "cell_size": cell_size,
            "window": pygame.Rect(0, 0, w, h),
        }
        self.layout_dirty = False
        return self.layout_cache

    def screen_to_cell(self, pos: Tuple[int, int], layout: Dict[str, pygame.Rect], grid: Grid) -> Optional[Tuple[int, int]]:
        x, y = pos
        g = layout["grid_rect"]
        cell_size = layout["cell_size"]
        if not g.collidepoint(x, y):
            return None
        col = (x - g.x) // cell_size
        row = (y - g.y) // cell_size
        if 0 <= row < grid.rows and 0 <= col < grid.cols:
            return int(row), int(col)
        return None

    def cell_to_rect(self, row: int, col: int, layout: Dict[str, pygame.Rect]) -> pygame.Rect:
        g = layout["grid_rect"]
        size = layout["cell_size"]
        return pygame.Rect(g.x + col * size, g.y + row * size, size, size)

    def bounds_to_rect(self, bounds: Tuple[int, int, int, int], layout: Dict[str, pygame.Rect]) -> pygame.Rect:
        top, left, bottom, right = bounds
        g = layout["grid_rect"]
        s = layout["cell_size"]
        return pygame.Rect(g.x + left * s, g.y + top * s, (right - left + 1) * s, (bottom - top + 1) * s)

    def button_at(self, pos: Tuple[int, int]) -> Optional[str]:
        for name, rect in self.buttons.items():
            if rect.collidepoint(pos):
                return name
        return None

    def _build_base_grid_surface(self, layout: Dict[str, pygame.Rect], grid: Grid):
        grid_rect = layout["grid_rect"]
        key = (grid_rect.w, grid_rect.h, grid.rows, grid.cols)
        if self.base_grid_surface is not None and self.base_grid_key == key:
            return

        surf = pygame.Surface((grid_rect.w, grid_rect.h))
        surf.fill(CFG.grid_bg)

        s = layout["cell_size"]

        # Grid lines
        for c in range(grid.cols + 1):
            x = c * s
            width = 2 if c in (0, grid.cols) else 1
            pygame.draw.line(surf, CFG.grid_line, (x, 0), (x, grid_rect.h), width)
        for r in range(grid.rows + 1):
            y = r * s
            width = 2 if r in (0, grid.rows) else 1
            pygame.draw.line(surf, CFG.grid_line, (0, y), (grid_rect.w, y), width)

        self.base_grid_surface = surf
        self.base_grid_key = key

    @staticmethod
    def _blend_color(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
        t = max(0.0, min(1.0, t))
        return (
            int(c1[0] + (c2[0] - c1[0]) * t),
            int(c1[1] + (c2[1] - c1[1]) * t),
            int(c1[2] + (c2[2] - c1[2]) * t),
        )

    @staticmethod
    def _shape_hint(value: int, clue_row: int, clue_col: int, rows: int, cols: int) -> str:
        has_square = False
        has_rect = False
        for h in range(1, value + 1):
            if value % h != 0:
                continue
            w = value // h

            orientations = [(h, w)] if h == w else [(h, w), (w, h)]
            for hh, ww in orientations:
                if hh > rows or ww > cols:
                    continue

                # Check whether any placement of hh x ww can include the clue cell.
                top_min = max(0, clue_row - hh + 1)
                top_max = min(clue_row, rows - hh)
                left_min = max(0, clue_col - ww + 1)
                left_max = min(clue_col, cols - ww)
                if top_min > top_max or left_min > left_max:
                    continue

                if hh == ww:
                    has_square = True
                else:
                    has_rect = True

        if has_square and has_rect:
            return "B"
        if has_square:
            return "SQ"
        return "RC"

    def _draw_clues(self, surface: pygame.Surface, layout: Dict[str, pygame.Rect], grid: Grid):
        s = layout["cell_size"]
        for r in range(grid.rows):
            for c in range(grid.cols):
                clue = grid.cells[r][c].clue
                if clue is None:
                    continue
                cell_rect = self.cell_to_rect(r, c, layout)
                covered = grid.cells[r][c].is_covered

                number_bg = pygame.Rect(0, 0, int(s * 0.54), int(s * 0.54))
                number_bg.center = cell_rect.center
                badge_surface = pygame.Surface(number_bg.size, pygame.SRCALPHA)
                badge_color = (245, 248, 255, 210) if not covered else (255, 255, 255, 220)
                pygame.draw.rect(
                    badge_surface,
                    badge_color,
                    badge_surface.get_rect(),
                    border_radius=max(6, int(s * 0.14)),
                )
                surface.blit(badge_surface, number_bg.topleft)
                pygame.draw.rect(
                    surface,
                    (180, 188, 205),
                    number_bg,
                    width=1,
                    border_radius=max(6, int(s * 0.14)),
                )

                num_text = self.cell_font.render(str(clue), True, CFG.text_primary)
                num_rect = num_text.get_rect(center=number_bg.center)
                surface.blit(num_text, num_rect)

                hint = self._shape_hint(clue, r, c, grid.rows, grid.cols)
                hint_text = self.small_font.render(hint, True, (90, 100, 122))
                hint_rect = hint_text.get_rect(midtop=(number_bg.centerx, number_bg.bottom + max(1, int(s * 0.02))))
                surface.blit(hint_text, hint_rect)

    def draw(
        self,
        surface: pygame.Surface,
        grid: Grid,
        preview: Optional[Tuple[int, int, int, int]],
        preview_valid: bool,
        elapsed_seconds: float,
        completed: bool,
        level_name: str,
        now: float,
    ):
        layout = self.compute_layout(surface, grid)
        self._build_base_grid_surface(layout, grid)

        surface.fill(CFG.bg_color)

        panel_top = layout["panel_top"]
        panel_bottom = layout["panel_bottom"]
        pygame.draw.rect(surface, CFG.panel_color, panel_top)
        pygame.draw.rect(surface, CFG.panel_color, panel_bottom)

        # Header
        title = self.title_font.render(f"Patches Puzzle  -  {level_name}", True, CFG.text_primary)
        timer_text = self.ui_font.render(f"Time: {int(elapsed_seconds // 60):02d}:{int(elapsed_seconds % 60):02d}", True, CFG.text_secondary)
        surface.blit(title, (panel_top.x + 20, panel_top.y + 16))
        surface.blit(timer_text, (panel_top.right - timer_text.get_width() - 20, panel_top.y + 20))

        # Grid base
        grid_rect = layout["grid_rect"]
        surface.blit(self.base_grid_surface, grid_rect.topleft)

        # Placed rectangles
        for patch in grid.rectangles:
            age = now - patch.placed_at
            t = min(1.0, age / CFG.place_anim_duration)
            px = self.bounds_to_rect((patch.top, patch.left, patch.bottom, patch.right), layout)
            inset = max(2, int(layout["cell_size"] * 0.08))
            inner = px.inflate(-inset, -inset)
            color = patch.color
            alpha = int(82 + 70 * t)
            fill = pygame.Surface((inner.w, inner.h), pygame.SRCALPHA)
            fill.fill((color[0], color[1], color[2], alpha))
            surface.blit(fill, inner.topleft)
            border_color = self._blend_color(color, (34, 44, 65), 0.2)
            pygame.draw.rect(surface, border_color, inner, width=2, border_radius=max(4, inset))

        # Clues drawn after patches to keep numbers readable through overlays.
        self._draw_clues(surface, layout, grid)

        # Preview rectangle while dragging
        if preview is not None:
            rect = self.bounds_to_rect(preview, layout)
            fill = CFG.preview_valid if preview_valid else CFG.preview_invalid
            inset = max(2, int(layout["cell_size"] * 0.1))
            inner = rect.inflate(-inset, -inset)
            preview_surf = pygame.Surface((inner.w, inner.h), pygame.SRCALPHA)
            preview_surf.fill((fill[0], fill[1], fill[2], 90))
            surface.blit(preview_surf, inner.topleft)
            pygame.draw.rect(surface, fill, inner, width=3, border_radius=max(4, inset))

        # Buttons
        mouse_pos = pygame.mouse.get_pos()
        for name, button in self.buttons.items():
            hovered = button.collidepoint(mouse_pos)
            bg = CFG.button_hover if hovered else CFG.button_bg
            pygame.draw.rect(surface, bg, button, border_radius=12)
            pygame.draw.rect(surface, CFG.button_border, button, width=2, border_radius=12)
            label = "Undo" if name == "undo" else "Reset"
            text = self.ui_font.render(label, True, CFG.text_primary)
            t_rect = text.get_rect(center=button.center)
            surface.blit(text, t_rect)

        help_text = self.small_font.render(
            "Drag to place patches | Z: Undo | R: Reset | N: Next Level | Hints: SQ square, RC rectangle, B both",
            True,
            CFG.text_secondary,
        )
        surface.blit(help_text, (20, panel_bottom.y + 10))

        if completed:
            msg = self.title_font.render("Completed!", True, CFG.completion_color)
            glow = self.title_font.render("Completed!", True, CFG.grid_bg)
            center = (grid_rect.centerx, panel_top.bottom + 6)
            glow_rect = glow.get_rect(center=(center[0] + 1, center[1] + 1))
            msg_rect = msg.get_rect(center=center)
            surface.blit(glow, glow_rect)
            surface.blit(msg, msg_rect)


# ----------------------------
# Game Controller
# ----------------------------


class Game:
    DAILY_LEVEL_COUNT = 15

    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Patches Grid Puzzle")
        self._set_window_icon()

        self.screen = pygame.display.set_mode(
            (CFG.initial_width, CFG.initial_height),
            pygame.RESIZABLE,
        )
        self.clock = pygame.time.Clock()

        self.ui = UIManager()
        self.input_handler = InputHandler()

        self.levels = self._generate_daily_levels(self.DAILY_LEVEL_COUNT)
        self.level_index = 0
        self.grid = self._build_level(self.level_index)

        self.running = True
        self.completed = False
        self.level_start_time = time.perf_counter()

    @staticmethod
    def _set_window_icon() -> None:
        icon_path = Path(__file__).resolve().parent / "assets" / "icon.png"
        if not icon_path.exists():
            return
        try:
            icon = pygame.image.load(str(icon_path))
            pygame.display.set_icon(icon)
        except pygame.error:
            # Keep startup resilient if icon format/driver support differs.
            pass

    def _build_level(self, index: int) -> Grid:
        level = self.levels[index]
        clues = self._build_clues_from_solution(level["rows"], level["cols"], level["solution"])
        return Grid(level["rows"], level["cols"], clues)

    def _generate_daily_levels(self, count: int) -> List[Dict[str, object]]:
        daily_seed = int(date.today().strftime("%Y%m%d"))
        rng = random.Random(daily_seed)
        levels: List[Dict[str, object]] = []

        size_choices = [(6, 6), (6, 7), (7, 6), (7, 7), (5, 7), (7, 5), (6, 8), (8, 6)]

        for i in range(count):
            # Keep a few classic boards, then diversify.
            if i < 3:
                rows, cols = (6, 6)
            else:
                rows, cols = rng.choice(size_choices)

            solution = self._build_random_solution(rows, cols, rng)
            levels.append(
                {
                    "name": f"Daily {i + 1:02d}/{count:02d} ({rows}x{cols})",
                    "rows": rows,
                    "cols": cols,
                    "solution": solution,
                }
            )
        return levels

    def _build_random_solution(
        self,
        rows: int,
        cols: int,
        rng: random.Random,
    ) -> List[Dict[str, Tuple[int, int, int, int]]]:
        max_singletons = max(1, (rows * cols) // 16)
        preferred_areas = [9, 6, 8, 10, 12, 5, 7, 4, 3, 2, 1]

        for _ in range(80):
            occupied = [[False for _ in range(cols)] for _ in range(rows)]
            rects: List[Tuple[int, int, int, int]] = []
            area_hist: Dict[int, int] = {}

            def first_empty() -> Optional[Tuple[int, int]]:
                for rr in range(rows):
                    for cc in range(cols):
                        if not occupied[rr][cc]:
                            return rr, cc
                return None

            def can_place(top: int, left: int, h: int, w: int) -> bool:
                if top + h > rows or left + w > cols:
                    return False
                for rr in range(top, top + h):
                    for cc in range(left, left + w):
                        if occupied[rr][cc]:
                            return False
                return True

            def paint(top: int, left: int, h: int, w: int, value: bool):
                for rr in range(top, top + h):
                    for cc in range(left, left + w):
                        occupied[rr][cc] = value

            def options_for(top: int, left: int) -> List[Tuple[int, int]]:
                opts: List[Tuple[int, int]] = []
                max_h = min(5, rows - top)
                max_w = min(5, cols - left)
                for h in range(1, max_h + 1):
                    for w in range(1, max_w + 1):
                        area = h * w
                        if area > 12:
                            continue
                        if min(h, w) == 1 and max(h, w) > 4:
                            continue
                        if can_place(top, left, h, w):
                            opts.append((h, w))

                scored: List[Tuple[float, Tuple[int, int]]] = []
                for h, w in opts:
                    area = h * w
                    area_rank = preferred_areas.index(area) if area in preferred_areas else len(preferred_areas)
                    repetition_penalty = area_hist.get(area, 0) * 1.8
                    singleton_penalty = 6.0 if area == 1 else 0.0
                    square_bonus = 0.8 if h == w and area > 1 else 0.0
                    jitter = rng.random() * 1.5
                    score = (12 - area_rank) + square_bonus + jitter - repetition_penalty - singleton_penalty
                    scored.append((score, (h, w)))

                scored.sort(key=lambda item: item[0], reverse=True)
                return [hw for _, hw in scored]

            def backtrack(singletons: int) -> bool:
                start = first_empty()
                if start is None:
                    return True
                top, left = start
                for h, w in options_for(top, left):
                    add_singleton = 1 if h == 1 and w == 1 else 0
                    if singletons + add_singleton > max_singletons:
                        continue
                    area = h * w
                    paint(top, left, h, w, True)
                    rects.append((top, left, top + h - 1, left + w - 1))
                    area_hist[area] = area_hist.get(area, 0) + 1
                    if backtrack(singletons + add_singleton):
                        return True
                    area_hist[area] -= 1
                    if area_hist[area] == 0:
                        del area_hist[area]
                    rects.pop()
                    paint(top, left, h, w, False)
                return False

            if backtrack(0):
                solution: List[Dict[str, Tuple[int, int, int, int]]] = []
                for top, left, bottom, right in rects:
                    clue_r = rng.randint(top, bottom)
                    clue_c = rng.randint(left, right)
                    solution.append({"bounds": (top, left, bottom, right), "clue": (clue_r, clue_c)})
                return solution

        # Deterministic fallback (always solvable) if random generation misses repeatedly.
        fallback: List[Dict[str, Tuple[int, int, int, int]]] = []
        for r in range(0, rows, 2):
            bottom = min(rows - 1, r + 1)
            for c in range(0, cols, 2):
                right = min(cols - 1, c + 1)
                clue_r = r
                clue_c = c
                fallback.append({"bounds": (r, c, bottom, right), "clue": (clue_r, clue_c)})
        return fallback

    @staticmethod
    def _build_clues_from_solution(
        rows: int,
        cols: int,
        solution: List[Dict[str, Tuple[int, int, int, int]]],
    ) -> Dict[Tuple[int, int], int]:
        occupied = [[False for _ in range(cols)] for _ in range(rows)]
        clues: Dict[Tuple[int, int], int] = {}

        for part in solution:
            top, left, bottom, right = part["bounds"]
            clue_r, clue_c = part["clue"]

            if not (0 <= top <= bottom < rows and 0 <= left <= right < cols):
                raise ValueError("Level has rectangle out of bounds.")
            if not (top <= clue_r <= bottom and left <= clue_c <= right):
                raise ValueError("Clue position must be inside its rectangle.")

            area = (bottom - top + 1) * (right - left + 1)
            clue_pos = (clue_r, clue_c)
            if clue_pos in clues:
                raise ValueError("Duplicate clue cell in level definition.")
            clues[clue_pos] = area

            for r in range(top, bottom + 1):
                for c in range(left, right + 1):
                    if occupied[r][c]:
                        raise ValueError("Level rectangles overlap.")
                    occupied[r][c] = True

        for r in range(rows):
            for c in range(cols):
                if not occupied[r][c]:
                    raise ValueError("Level definition does not fully cover the grid.")

        return clues

    def reset_current_level(self):
        self.grid.reset()
        self.input_handler.clear_drag()
        self.completed = False
        self.level_start_time = time.perf_counter()

    def next_level(self):
        self.level_index = (self.level_index + 1) % len(self.levels)
        self.grid = self._build_level(self.level_index)
        self.ui.invalidate_layout()
        self.ui.base_grid_surface = None
        self.completed = False
        self.level_start_time = time.perf_counter()
        self.input_handler.clear_drag()

    def undo(self):
        if self.grid.undo():
            self.completed = False

    def _window_pos_from_touch(self, fx: float, fy: float) -> Tuple[int, int]:
        w, h = self.screen.get_size()
        return int(fx * w), int(fy * h)

    def handle_events(self):
        layout = self.ui.compute_layout(self.screen, self.grid)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False

            elif event.type == pygame.VIDEORESIZE:
                width = max(CFG.min_width, event.w)
                height = max(CFG.min_height, event.h)
                self.screen = pygame.display.set_mode((width, height), pygame.RESIZABLE)
                self.ui.invalidate_layout()
                self.ui.base_grid_surface = None

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_z:
                    self.undo()
                elif event.key == pygame.K_r:
                    self.reset_current_level()
                elif event.key == pygame.K_n:
                    self.next_level()

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                action = self.ui.button_at(event.pos)
                if action == "undo":
                    self.undo()
                elif action == "reset":
                    self.reset_current_level()
                else:
                    cell = self.ui.screen_to_cell(event.pos, layout, self.grid)
                    self.input_handler.begin_drag(cell, pointer_id=-1)

            elif event.type == pygame.MOUSEMOTION:
                if self.input_handler.dragging and self.input_handler.pointer_id == -1:
                    cell = self.ui.screen_to_cell(event.pos, layout, self.grid)
                    self.input_handler.update_drag(cell)

            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if self.input_handler.dragging and self.input_handler.pointer_id == -1:
                    bounds = self.input_handler.end_drag()
                    if bounds is not None and not self.completed:
                        if self.grid.place_rectangle(bounds, time.perf_counter()):
                            if self.grid.is_complete():
                                self.completed = True

            elif event.type == pygame.FINGERDOWN:
                pos = self._window_pos_from_touch(event.x, event.y)
                action = self.ui.button_at(pos)
                if action == "undo":
                    self.undo()
                elif action == "reset":
                    self.reset_current_level()
                else:
                    cell = self.ui.screen_to_cell(pos, layout, self.grid)
                    self.input_handler.begin_drag(cell, pointer_id=event.finger_id)

            elif event.type == pygame.FINGERMOTION:
                if self.input_handler.dragging and self.input_handler.pointer_id == event.finger_id:
                    pos = self._window_pos_from_touch(event.x, event.y)
                    cell = self.ui.screen_to_cell(pos, layout, self.grid)
                    self.input_handler.update_drag(cell)

            elif event.type == pygame.FINGERUP:
                if self.input_handler.dragging and self.input_handler.pointer_id == event.finger_id:
                    bounds = self.input_handler.end_drag()
                    if bounds is not None and not self.completed:
                        if self.grid.place_rectangle(bounds, time.perf_counter()):
                            if self.grid.is_complete():
                                self.completed = True

    def run(self):
        while self.running:
            dt = self.clock.tick(CFG.fps) / 1000.0
            _ = dt  # kept for future per-frame motion extensions

            self.handle_events()

            preview = self.input_handler.get_preview_bounds()
            preview_valid = False
            if preview is not None and not self.completed:
                preview_valid, _, _ = self.grid.validate_bounds(preview)

            level_name = self.levels[self.level_index]["name"]
            elapsed = time.perf_counter() - self.level_start_time
            now = time.perf_counter()

            self.ui.draw(
                surface=self.screen,
                grid=self.grid,
                preview=preview,
                preview_valid=preview_valid,
                elapsed_seconds=elapsed,
                completed=self.completed,
                level_name=level_name,
                now=now,
            )

            pygame.display.flip()

        pygame.quit()

    async def run_async(self):
        while self.running:
            dt = self.clock.tick(CFG.fps) / 1000.0
            _ = dt  # kept for future per-frame motion extensions

            self.handle_events()

            preview = self.input_handler.get_preview_bounds()
            preview_valid = False
            if preview is not None and not self.completed:
                preview_valid, _, _ = self.grid.validate_bounds(preview)

            level_name = self.levels[self.level_index]["name"]
            elapsed = time.perf_counter() - self.level_start_time
            now = time.perf_counter()

            self.ui.draw(
                surface=self.screen,
                grid=self.grid,
                preview=preview,
                preview_valid=preview_valid,
                elapsed_seconds=elapsed,
                completed=self.completed,
                level_name=level_name,
                now=now,
            )

            pygame.display.flip()
            await asyncio.sleep(0)

        pygame.quit()


async def _run_web():
    game = Game()
    await game.run_async()


if __name__ == "__main__":
    if sys.platform == "emscripten":
        asyncio.run(_run_web())
    else:
        Game().run()





