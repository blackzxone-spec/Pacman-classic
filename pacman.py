import array
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import wave

import pygame

CELL = 32
COLS = 15
ROWS = 17
GAME_W = COLS * CELL
GAME_H = ROWS * CELL
TOP_BAR = 48
BOTTOM_BAR = 92
WIDTH = GAME_W
HEIGHT = TOP_BAR + GAME_H + BOTTOM_BAR

MAZE = [
    "###############",
    "#o...........o#",
    "#.##.#####.##.#",
    "#....#...#....#",
    "#.##...#...##.#",
    "#.#...###...#.#",
    "###.#######.###",
    "#.............#",
    "#.###########.#",
    "#.............#",
    "###.#######.###",
    "#.#...###...#.#",
    "#.##...#...##.#",
    "#....#...#....#",
    "#.##.#####.##.#",
    "#o...........o#",
    "###############",
]

assert len(MAZE) == ROWS
for row in MAZE:
    assert len(row) == COLS, f"bad row length: {row!r}"

PACMAN_START = (7, 9)
GHOST_SPAWNS = [(6, 3), (7, 3), (8, 3)]

# Классическая палитра Pac-Man (аркада 1980): чёрный фон, синий лабиринт, жёлтый герой
BG = (0, 0, 0)
WALL = (33, 33, 222)
WALL_EDGE = WALL
PELLET = (255, 184, 174)
POWER = PELLET
PACMAN_COLOR = (255, 255, 0)
GHOST_COLORS = [(255, 0, 0), (255, 184, 255), (0, 255, 255)]  # Blinky / Pinky / Inky
WHITE = (255, 255, 255)
GRAY = (110, 105, 140)
BUTTON_BG = (0, 0, 0)
BUTTON_HOVER = (25, 25, 60)
TEXT_DIM = (160, 160, 180)
AMBER = (255, 255, 0)
PACMAN_YELLOW = (255, 255, 0)

FONT_PATH = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"
try:
    pygame.font.init()
    FONT_BIG = pygame.font.Font(FONT_PATH, 40)
    FONT_MED = pygame.font.Font(FONT_PATH, 22)
    FONT_SMALL = pygame.font.Font(FONT_PATH, 16)
except Exception:
    FONT_BIG = pygame.font.SysFont(None, 40)
    FONT_MED = pygame.font.SysFont(None, 22)
    FONT_SMALL = pygame.font.SysFont(None, 16)

PACMAN_SPEED = 165.0
GHOST_SPEED = 105.0
POWER_DURATION = 6.0
START_LIVES = 3
HIGHSCORE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "highscore.json")

DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]
GHOST_TARGET_MODE = ["chase", "ambush", "patrol"]


def load_highscore():
    try:
        with open(HIGHSCORE_FILE, "r") as f:
            return int(json.load(f).get("best", 0))
    except Exception:
        return 0


def save_highscore(value):
    try:
        with open(HIGHSCORE_FILE, "w") as f:
            json.dump({"best": int(value)}, f)
    except Exception:
        pass


def make_tone(freq=440.0, dur=0.08, vol=0.35, wave="square", slide_to=None):
    rate = 22050
    n = max(1, int(rate * dur))
    buf = array.array("h", [0] * n)
    for i in range(n):
        t = i / rate
        f = freq if slide_to is None else freq + (slide_to - freq) * (i / n)
        s = math.sin(2 * math.pi * f * t)
        v = 1.0 if s >= 0 else -1.0 if wave == "square" else s
        env = min(1.0, i / (rate * 0.005), (n - i) / (rate * 0.01))
        buf[i] = int(v * vol * 32767 * max(0.0, env))
    return buf.tobytes(), rate


class Sounds:
    """Классические звуки Пакмана: синтез чистым Python + воспроизведение
    через системный плеер (pw-play/aplay/paplay — что найдётся).
    shortcut: без pygame.mixer (его нет в системной сборке pygame);
    при появлении полного pygame можно вернуть mixer-бэкенд."""

    PLAYERS = ("pw-play", "aplay", "paplay")

    def __init__(self):
        self.enabled = False
        self._eat_flip = False
        self._player = next((p for p in self.PLAYERS if shutil.which(p)), None)
        if not self._player:
            return
        self._dir = tempfile.mkdtemp(prefix="pacman_snd_")
        tones = {
            "eat_a": make_tone(520, 0.06, 0.25, "square", 760),   # классическое «ва»
            "eat_b": make_tone(760, 0.06, 0.25, "square", 520),   # классическое «ка»
            "power": make_tone(300, 0.35, 0.3, "sine", 1200),
            "ghost_eaten": make_tone(900, 0.18, 0.3, "square", 200),
            "death": make_tone(400, 0.5, 0.35, "sine", 80),
            "win": make_tone(660, 0.12, 0.3, "square", 990),
        }
        self._files = {}
        for name, (data, rate) in tones.items():
            path = os.path.join(self._dir, name + ".wav")
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(data)
            self._files[name] = path
        self.enabled = True

    def play(self, name):
        if not self.enabled:
            return
        if name == "eat":
            # классическое вука-вука: чередуем два тона на каждую точку
            self._eat_flip = not self._eat_flip
            name = "eat_a" if self._eat_flip else "eat_b"
        path = self._files.get(name)
        if not path:
            return
        try:
            subprocess.Popen(
                [self._player, path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass


def cell_center(col, row):
    return (col * CELL + CELL / 2, row * CELL + CELL / 2)


def walkable(col, row):
    if col < 0 or col >= COLS or row < 0 or row >= ROWS:
        return False
    ch = MAZE[row][col]
    return ch != "#"


def load_pellets():
    pellets = {}
    for r in range(ROWS):
        for c in range(COLS):
            ch = MAZE[r][c]
            if ch == "." or ch == "P":
                pellets[(c, r)] = False
            elif ch == "o":
                pellets[(c, r)] = True
    return pellets


class Entity:
    def __init__(self, col, row, color, speed):
        self.col = col
        self.row = row
        self.px, self.py = cell_center(col, row)
        self.dir = (1, 0)
        self.next_dir = None
        self.color = color
        self.speed = speed
        self.mode = None
        self.target_cell = None

    def target_center(self):
        return cell_center(self.col, self.row)

    def move_towards_target(self, dt):
        tx, ty = self.target_center()
        dx, dy = tx - self.px, ty - self.py
        dist = math.hypot(dx, dy)
        step = self.speed * dt
        if dist <= step:
            self.px, self.py = tx, ty
            return True
        self.px += dx / dist * step
        self.py += dy / dist * step
        return False

    def cell_at(self):
        return (int(self.px // CELL), int(self.py // CELL))


class Game:
    def __init__(self):
        self.state = "menu"
        self.score = 0
        self.lives = START_LIVES
        self.pellets = load_pellets()
        self.power_timer = 0.0
        self.dying_timer = 0.0
        self.time = 0.0
        self.sounds = Sounds()
        self.best = load_highscore()
        self.particles = []
        self.pacman = Entity(*PACMAN_START, PACMAN_COLOR, PACMAN_SPEED)
        self.ghosts = []
        for i, (c, r) in enumerate(GHOST_SPAWNS):
            g = Entity(c, r, GHOST_COLORS[i % len(GHOST_COLORS)], GHOST_SPEED)
            g.dir = random.choice([(1, 0), (-1, 0)])
            g.mode = GHOST_TARGET_MODE[i % len(GHOST_TARGET_MODE)]
            self.ghosts.append(g)
        self.buttons = [
            {"label": "Старт", "rect": None},
            {"label": "Пауза", "rect": None},
            {"label": "Рестарт", "rect": None},
        ]
        self.hover_button = -1
        self.layout_buttons()

    def layout_buttons(self):
        bar_y = TOP_BAR + GAME_H
        n = len(self.buttons)
        gap = 12
        total_gap = gap * (n - 1)
        btn_w = (WIDTH - 40 - total_gap) // n
        btn_h = 48
        start_x = 20 + (WIDTH - 40 - (btn_w * n + total_gap)) // 2
        for i, b in enumerate(self.buttons):
            x = start_x + i * (btn_w + gap)
            y = bar_y + (BOTTOM_BAR - btn_h) // 2
            b["rect"] = pygame.Rect(x, y, btn_w, btn_h)

    def reset(self):
        self.score = 0
        self.lives = START_LIVES
        self.pellets = load_pellets()
        self.power_timer = 0.0
        self.dying_timer = 0.0
        self.pacman = Entity(*PACMAN_START, PACMAN_COLOR, PACMAN_SPEED)
        self.ghosts = []
        for i, (c, r) in enumerate(GHOST_SPAWNS):
            g = Entity(c, r, GHOST_COLORS[i % len(GHOST_COLORS)], GHOST_SPEED)
            g.dir = random.choice([(1, 0), (-1, 0)])
            g.mode = GHOST_TARGET_MODE[i % len(GHOST_TARGET_MODE)]
            self.ghosts.append(g)
        self.state = "playing"

    def start_game(self):
        self.reset()

    def toggle_pause(self):
        if self.state == "playing":
            self.state = "paused"
        elif self.state == "paused":
            self.state = "playing"

    def ghost_target(self, ghost):
        p = self.pacman
        if ghost.mode == "ambush":
            dx, dy = p.dir if p.dir != (0, 0) else (1, 0)
            tx = min(max(p.col + dx * 4, 1), COLS - 2)
            ty = min(max(p.row + dy * 4, 1), ROWS - 2)
            if not walkable(tx, ty):
                tx, ty = p.col, p.row
            return (tx, ty)
        if ghost.mode == "patrol":
            if ghost.target_cell is None or (ghost.target_cell[0] == ghost.col and ghost.target_cell[1] == ghost.row):
                cells = [(c, r) for r in range(ROWS) for c in range(COLS) if walkable(c, r)]
                ghost.target_cell = random.choice(cells)
            return ghost.target_cell
        return (p.col, p.row)

    def choose_ghost_dir(self, ghost):
        reverse = (-ghost.dir[0], -ghost.dir[1])
        options = [d for d in DIRS if walkable(ghost.col + d[0], ghost.row + d[1]) and d != reverse]
        if not options:
            options = [d for d in DIRS if walkable(ghost.col + d[0], ghost.row + d[1])]
        if not options:
            return
        if self.power_timer > 0:
            ghost.dir = random.choice(options)
            return
        tx, ty = self.ghost_target(ghost)
        best = None
        best_dist = float("inf")
        for d in options:
            nc, nr = ghost.col + d[0], ghost.row + d[1]
            dist = (tx - nc) ** 2 + (ty - nr) ** 2
            if dist < best_dist:
                best_dist = dist
                best = d
        ghost.dir = best if best is not None else random.choice(options)

    def update_pacman(self, dt):
        p = self.pacman
        self.eat_pellet()
        arrived = p.move_towards_target(dt)
        if arrived:
            candidate = p.next_dir if p.next_dir else p.dir
            if walkable(p.col + candidate[0], p.row + candidate[1]):
                p.dir = candidate
            elif walkable(p.col + p.dir[0], p.row + p.dir[1]):
                pass
            else:
                p.dir = (0, 0)
            if p.dir != (0, 0):
                p.col += p.dir[0]
                p.row += p.dir[1]
                p.next_dir = None
        self.eat_pellet()

    def eat_pellet(self):
        p = self.pacman
        cell = (p.col, p.row)
        if cell in self.pellets:
            power = self.pellets[cell]
            del self.pellets[cell]
            if power:
                self.score += 50
                self.power_timer = POWER_DURATION
                self.sounds.play("power")
            else:
                self.score += 10
                self.sounds.play("eat")

    def update_ghost(self, ghost, dt):
        arrived = ghost.move_towards_target(dt)
        if arrived:
            self.choose_ghost_dir(ghost)
            if walkable(ghost.col + ghost.dir[0], ghost.row + ghost.dir[1]):
                ghost.col += ghost.dir[0]
                ghost.row += ghost.dir[1]
            else:
                self.choose_ghost_dir(ghost)
                if walkable(ghost.col + ghost.dir[0], ghost.row + ghost.dir[1]):
                    ghost.col += ghost.dir[0]
                    ghost.row += ghost.dir[1]

    def update_collisions(self):
        p = self.pacman
        for g in self.ghosts:
            dist = math.hypot(p.px - g.px, p.py - g.py)
            if dist < CELL * 0.55:
                if self.power_timer > 0:
                    self.score += 200
                    self.spawn_explosion(g.px, g.py, 14)
                    g.col, g.row = GHOST_SPAWNS[self.ghosts.index(g)]
                    g.px, g.py = cell_center(g.col, g.row)
                    g.dir = random.choice([(1, 0), (-1, 0)])
                    g.target_cell = None
                    self.sounds.play("ghost_eaten")
                else:
                    self.lives -= 1
                    self.spawn_explosion(p.px, p.py, 30)
                    self.sounds.play("death")
                    if self.lives <= 0:
                        self.state = "gameover"
                        self._finish_game()
                    else:
                        self.dying_timer = 1.0
                    return

    def spawn_explosion(self, x, y, count):
        for _ in range(count):
            a = random.uniform(0, math.pi * 2)
            sp = random.uniform(60, 230)
            self.particles.append({
                "x": x, "y": y,
                "vx": math.cos(a) * sp, "vy": math.sin(a) * sp,
                "life": random.uniform(0.4, 0.9),
                "max": 0.9,
                "color": random.choice([(255, 255, 255), (170, 220, 255), (0, 255, 255), (255, 184, 255)]),
            })

    def update_particles(self, dt):
        for pt in self.particles:
            pt["x"] += pt["vx"] * dt
            pt["y"] += pt["vy"] * dt
            pt["life"] -= dt
        self.particles = [pt for pt in self.particles if pt["life"] > 0]

    def update(self, dt):
        self.time += dt
        if self.state == "menu" or self.state == "gameover" or self.state == "win":
            self.update_particles(dt)
            return
        if self.state == "paused":
            return
        self.update_particles(dt)
        if self.dying_timer > 0:
            self.dying_timer -= dt
            if self.dying_timer <= 0:
                self.reset_positions()
            return
        if self.power_timer > 0:
            self.power_timer -= dt
        self.update_pacman(dt)
        for g in self.ghosts:
            self.update_ghost(g, dt)
        self.update_collisions()
        if not self.pellets and self.state == "playing":
            self.state = "win"
            self.sounds.play("win")
            self._finish_game()

    def _finish_game(self):
        if self.score > self.best:
            self.best = self.score
            save_highscore(self.best)

    def reset_positions(self):
        self.pacman = Entity(*PACMAN_START, PACMAN_COLOR, PACMAN_SPEED)
        for i, g in enumerate(self.ghosts):
            c, r = GHOST_SPAWNS[i]
            g.col, g.row = c, r
            g.px, g.py = cell_center(c, r)
            g.dir = random.choice([(1, 0), (-1, 0)])
        self.power_timer = 0.0

    def handle_key(self, key):
        if key == pygame.K_SPACE:
            if self.state in ("playing", "paused"):
                self.toggle_pause()
            return
        if key == pygame.K_RETURN or key == pygame.K_KP_ENTER:
            if self.state != "playing":
                self.start_game()
            return
        dirs = {
            pygame.K_LEFT: (-1, 0),
            pygame.K_a: (-1, 0),
            pygame.K_d: (1, 0),
            pygame.K_RIGHT: (1, 0),
            pygame.K_w: (0, -1),
            pygame.K_UP: (0, -1),
            pygame.K_s: (0, 1),
            pygame.K_DOWN: (0, 1),
        }
        if key in dirs and self.state == "playing":
            self.pacman.next_dir = dirs[key]

    def handle_click(self, pos):
        for i, b in enumerate(self.buttons):
            if b["rect"].collidepoint(pos):
                label = b["label"]
                if label == "Старт":
                    self.start_game()
                elif label == "Пауза":
                    self.toggle_pause()
                elif label == "Рестарт":
                    self.start_game()
                return

    def handle_mouse_move(self, pos):
        self.hover_button = -1
        for i, b in enumerate(self.buttons):
            if b["rect"].collidepoint(pos):
                self.hover_button = i
                break


def _wall_neighbour_open(c, r):
    """Сосед стены — коридор или внешний край лабиринта (для внешней рамки)."""
    if 0 <= c < COLS and 0 <= r < ROWS:
        return MAZE[r][c] != "#"
    return True


def draw_maze(screen, game):
    screen.fill(BG)
    # Классические стены: тонкие двойные синие линии по границам стен (между ними — чёрный)
    for r in range(ROWS):
        for c in range(COLS):
            if MAZE[r][c] != "#":
                continue
            x0, y0 = c * CELL, TOP_BAR + r * CELL
            x1, y1 = x0 + CELL, y0 + CELL
            if _wall_neighbour_open(c, r - 1):
                pygame.draw.rect(screen, WALL, (x0, y0 - 1, CELL, 2))
                pygame.draw.rect(screen, WALL, (x0, y0 + 6, CELL, 2))
            if _wall_neighbour_open(c, r + 1):
                pygame.draw.rect(screen, WALL, (x0, y1 - 1, CELL, 2))
                pygame.draw.rect(screen, WALL, (x0, y1 - 8, CELL, 2))
            if _wall_neighbour_open(c - 1, r):
                pygame.draw.rect(screen, WALL, (x0 - 1, y0, 2, CELL))
                pygame.draw.rect(screen, WALL, (x0 + 6, y0, 2, CELL))
            if _wall_neighbour_open(c + 1, r):
                pygame.draw.rect(screen, WALL, (x1 - 1, y0, 2, CELL))
                pygame.draw.rect(screen, WALL, (x1 - 8, y0, 2, CELL))
    for (c, r), power in game.pellets.items():
        cx, cy = cell_center(c, r)
        cy += TOP_BAR
        if power:
            if int(game.time * 4) % 2 == 0:  # классическое мигание больших пеллет
                pygame.draw.circle(screen, POWER, (int(cx), int(cy)), 8)
        else:
            pygame.draw.circle(screen, PELLET, (int(cx), int(cy)), 4)


def draw_pacman_shape(screen, cx, cy, r, angle, mouth=0.35, color=PACMAN_YELLOW):
    a1 = angle + mouth
    sweep = 2 * math.pi - 2 * mouth
    points = [(cx, cy)]
    steps = 32
    for i in range(steps + 1):
        a = a1 + sweep * i / steps
        points.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pygame.draw.polygon(screen, color, points)


def draw_pacman(screen, game):
    p = game.pacman
    cx, cy = p.px, p.py + TOP_BAR
    if game.dying_timer > 0 and int(game.time * 12) % 2 == 0:
        return
    angle = math.atan2(p.dir[1], p.dir[0]) if p.dir != (0, 0) else 0.0
    mouth = 0.15 + 0.35 * abs(math.sin(game.time * 12))
    draw_pacman_shape(screen, cx, cy, CELL * 0.42, angle, mouth)


def draw_ghost(screen, game, ghost):
    cx, cy = ghost.px, ghost.py + TOP_BAR
    r = CELL * 0.42
    edible = game.power_timer > 0
    if edible:
        # Классика: напуганный призрак синий; в последние 2 секунды мигает белым
        color = WHITE if (game.power_timer <= 2.0 and int(game.time * 6) % 2 == 0) else (33, 33, 222)
    else:
        color = ghost.color
    points = []
    steps = 20
    for i in range(steps + 1):
        a = math.pi + math.pi * i / steps
        points.append((cx + r * math.cos(a), cy - r * 0.15 + r * math.sin(a)))
    bottom_y = cy + r * 0.75
    points.append((cx + r, bottom_y))
    bumps = 3
    for i in range(bumps + 1):
        bx = cx + r - (2 * r) * i / bumps
        by = bottom_y if i % 2 == 0 else bottom_y - r * 0.35
        points.append((bx, by))
    points.append((cx - r, cy - r * 0.15 + r * math.sin(math.pi)))
    pygame.draw.polygon(screen, color, points)
    eye_dx = ghost.dir[0] * 3 if ghost.dir != (0, 0) else 0
    eye_dy = ghost.dir[1] * 3 if ghost.dir != (0, 0) else 0
    for ex in (-r * 0.38, r * 0.38):
        pygame.draw.circle(screen, WHITE, (int(cx + ex + eye_dx), int(cy - r * 0.25 + eye_dy)), int(r * 0.28))
        pygame.draw.circle(screen, (33, 33, 222), (int(cx + ex + eye_dx * 1.4), int(cy - r * 0.25 + eye_dy * 1.4)), int(r * 0.15))
    if edible:
        # Классический волнистый рот напуганного призрака
        face = (33, 33, 222) if color == WHITE else WHITE
        zig = [(cx - r * 0.6 + i * r * 0.3, cy + r * 0.35 - (r * 0.18 if i % 2 else 0)) for i in range(5)]
        pygame.draw.lines(screen, face, False, zig, 2)


def draw_top_bar(screen, game):
    pygame.draw.rect(screen, BG, pygame.Rect(0, 0, WIDTH, TOP_BAR))
    pygame.draw.line(screen, WALL, (0, TOP_BAR - 2), (WIDTH, TOP_BAR - 2), 2)
    title = FONT_MED.render("PAC-MAN", True, AMBER)
    screen.blit(title, (14, (TOP_BAR - title.get_height()) // 2))
    best = max(game.best, game.score)
    record_text = FONT_SMALL.render(f"Рекорд: {best}", True, TEXT_DIM)
    screen.blit(record_text, (WIDTH // 2 - record_text.get_width() // 2, 8))
    score_text = FONT_SMALL.render(f"Счёт: {game.score}", True, WHITE)
    screen.blit(score_text, (WIDTH - score_text.get_width() - 14, 8))
    for i in range(game.lives):
        cx = WIDTH - 18 - i * 22
        cy = TOP_BAR - 15
        draw_pacman_shape(screen, cx, cy, 8, 0.0, 0.4)


def draw_buttons(screen, game):
    bar_y = TOP_BAR + GAME_H
    pygame.draw.rect(screen, BG, pygame.Rect(0, bar_y, WIDTH, BOTTOM_BAR))
    pygame.draw.line(screen, WALL, (0, bar_y), (WIDTH, bar_y), 2)
    for i, b in enumerate(game.buttons):
        label = b["label"]
        if label == "Пауза" and game.state == "paused":
            label = "Продолжить"
        rect = b["rect"]
        hovered = game.hover_button == i
        color = BUTTON_HOVER if hovered else BUTTON_BG
        pygame.draw.rect(screen, color, rect, border_radius=10)
        pygame.draw.rect(screen, AMBER if hovered else WALL_EDGE, rect, 2, border_radius=10)
        text = FONT_MED.render(label, True, WHITE)
        screen.blit(text, (rect.centerx - text.get_width() // 2, rect.centery - text.get_height() // 2))


def draw_overlay(screen, game, title, hint=None):
    overlay = pygame.Surface((GAME_W, GAME_H), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 160))
    screen.blit(overlay, (0, TOP_BAR))
    t = FONT_BIG.render(title, True, AMBER)
    tx = GAME_W // 2 - t.get_width() // 2
    ty = TOP_BAR + GAME_H // 2 - 50
    shadow = FONT_BIG.render(title, True, (90, 90, 0))
    screen.blit(shadow, (tx + 3, ty + 3))
    screen.blit(t, (tx, ty))
    if hint:
        h = FONT_SMALL.render(hint, True, TEXT_DIM)
        screen.blit(h, (GAME_W // 2 - h.get_width() // 2, TOP_BAR + GAME_H // 2 + 10))


def draw_particles(screen, game):
    for pt in game.particles:
        frac = max(0.0, pt["life"] / pt["max"])
        r, g, b = pt["color"]
        col = (int(r * frac), int(g * frac), int(b * frac))
        pygame.draw.circle(screen, col, (int(pt["x"]), int(TOP_BAR + pt["y"])), max(1, int(3 * frac)))


def draw(screen, game):
    draw_maze(screen, game)
    for g in game.ghosts:
        draw_ghost(screen, game, g)
    if game.state != "gameover":
        draw_pacman(screen, game)
    draw_particles(screen, game)
    draw_top_bar(screen, game)
    draw_buttons(screen, game)
    if game.state == "menu":
        draw_overlay(screen, game, "PAC-MAN", "Классический Пакман — нажмите «Старт» или Enter")
    elif game.state == "paused":
        draw_overlay(screen, game, "ПАУЗА", "Пробел — продолжить")
    elif game.state == "gameover":
        draw_overlay(screen, game, "ИГРА ОКОНЧЕНА", f"Счёт: {game.score} — нажмите «Рестарт»")
    elif game.state == "win":
        draw_overlay(screen, game, "ПОБЕДА!", f"Счёт: {game.score} — нажмите «Рестарт»")


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("PAC-MAN — классика")
    clock = pygame.time.Clock()
    game = Game()
    running = True
    while running:
        dt = min(clock.tick(60) / 1000.0, 0.05)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                else:
                    game.handle_key(event.key)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                game.handle_click(event.pos)
            elif event.type == pygame.MOUSEMOTION:
                game.handle_mouse_move(event.pos)
        game.update(dt)
        draw(screen, game)
        pygame.display.flip()
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
