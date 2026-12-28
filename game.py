from __future__ import annotations
import json
import math
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import pygame
WIDTH, HEIGHT, FPS = 960, 540, 60
FIXED_DT = 1.0 / 60.0
GRAVITY, MAX_FALL_SPEED = 1800.0, 900.0
WALK_ACCELERATION, WALK_MAX_SPEED, RUN_MAX_SPEED = 1600.0, 220.0, 340.0
GROUND_DECELERATION, AIR_DECELERATION, JUMP_SPEED = 2000.0, 600.0, 720.0
PLAYER_FORM_SIZES = {"small": (32, 40), "big": (32, 56), "fire": (32, 56)}
STARTING_LIVES, INVULNERABILITY_TIME, DEATH_DELAY = 3, 1.5, 1.2
COMPLETION_LIFE_BONUS, FIREBALL_COOLDOWN, MAX_FIREBALLS = 100, 0.35, 2
COIN_SCORE, ENEMY_SCORE, POWERUP_SCORE, BRICK_SCORE = 100, 200, 500, 50
ROOT = Path(__file__).resolve().parent
LEVEL_PATH = ROOT / "level1.json"

@dataclass(frozen=True)
class Action:
    left: bool = False; right: bool = False; jump: bool = False; run: bool = False; fire: bool = False

class GameState(Enum):
    PLAYING = "playing"
    DEAD = "dead"
    COMPLETED = "completed"
    GAME_OVER = "game_over"

class Bounds:
    left = property(lambda self: self.x); right = property(lambda self: self.x + self.width)
    top = property(lambda self: self.y); bottom = property(lambda self: self.y + self.height)
    center_x = property(lambda self: self.x + self.width / 2.0)

@dataclass
class Platform(Bounds):
    x: float; y: float; width: float; height: float; kind: str = "platform"

@dataclass
class Player(Bounds):
    x: float; y: float
    width: int = 32; height: int = 40
    vx: float = 0.0; vy: float = 0.0
    on_ground: bool = False; alive: bool = True
    form: str = "small"; facing: int = 1
    invulnerable: float = 0.0; hurt_timer: float = 0.0; attack_cooldown: float = 0.0
    def reset(self, x: float, y: float) -> None:
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.on_ground = False; self.alive = True
        self.form = "small"; self.width, self.height = PLAYER_FORM_SIZES["small"]
        self.facing = 1
        self.invulnerable = self.hurt_timer = self.attack_cooldown = 0.0
    def set_form(self, form: str) -> None:
        bottom = self.bottom
        self.form = form
        self.width, self.height = PLAYER_FORM_SIZES[form]
        self.y = bottom - self.height

@dataclass
class Enemy(Bounds):
    kind: str; x: float; y: float
    width: int = 26; height: int = 20
    vx: float = 0.0; vy: float = 0.0
    alive: bool = True; on_ground: bool = False
    spawn_x: float = 0.0; base_y: float = 0.0; phase: float = 0.0; facing: int = 1

@dataclass
class Coin(Bounds):
    x: float; y: float
    width: int = 20; height: int = 20; alive: bool = True

@dataclass
class PowerUp(Bounds):
    kind: str; x: float; y: float
    width: int = 24; height: int = 24; alive: bool = True

@dataclass
class Projectile(Bounds):
    x: float; y: float; vx: float
    vy: float = 0.0; width: int = 12; height: int = 12
    alive: bool = True; age: float = 0.0; direction: int = 1

@dataclass
class Block(Bounds):
    kind: str; x: float; y: float
    width: int = 20; height: int = 20
    used: bool = False; broken: bool = False; bump_timer: float = 0.0
    def __post_init__(self) -> None:
        if self.kind == "used":
            self.used = True

@dataclass
class Level:
    width: float; height: float; ground_top: float; death_y: float
    finish_x: float; spawn_x: float
    platforms: list[Platform]; obstacles: list[Platform]
    tile_map: tuple[str, ...]; tile_size: int; theme: str; name: str
    completion_bonus: int
    block_specs: list[dict]; coin_spawns: list[tuple[float, float]]
    powerup_spawns: list[dict]; enemy_spawns: list[dict]

BLOCK_KINDS = {"B": "brick", "?": "question_coin", "!": "question_power", "U": "used"}
SOLID_CATEGORIES = {
    "#": "ground", "D": "ground", "=": "platform", "S": "obstacle",
    "1": "pipe", "2": "pipe", "3": "pipe", "4": "pipe",
}

def _overlaps(a: Bounds, b: Bounds) -> bool:
    return a.left < b.right and a.right > b.left and a.top < b.bottom and a.bottom > b.top

def _category_spans(row: str, category: str) -> list[tuple[int, int]]:
    spans, c = [], 0
    while c < len(row):
        if SOLID_CATEGORIES.get(row[c]) != category: c += 1; continue
        start = c
        while c < len(row) and SOLID_CATEGORIES.get(row[c]) == category: c += 1
        spans.append((start, c))
    return spans

def _merge_category(rows: list[str], category: str, tile: int) -> list[Platform]:
    active, rects = {}, []
    for r in range(len(rows) + 1):
        spans = set(_category_spans(rows[r], category)) if r < len(rows) else set()
        for span in list(active):
            if span not in spans:
                start = active.pop(span)
                x, y = span[0] * tile, start * tile
                rects.append(Platform(x, y, (span[1] - span[0]) * tile, (r - start) * tile, category))
        for span in spans:
            active.setdefault(span, r)
    return rects

def load_level(path: str | Path = LEVEL_PATH) -> Level:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tile = int(data.get("tile_size", 20))
    width, height = float(data["width"]), float(data["height"])
    ground_top = float(data.get("ground_top", 460.0))
    cols = round(width / tile); rows = [row.ljust(cols)[:cols] for row in data["map"]]
    platforms = _merge_category(rows, "ground", tile) + _merge_category(rows, "platform", tile)
    obstacles = _merge_category(rows, "obstacle", tile) + _merge_category(rows, "pipe", tile)
    platforms.sort(key=lambda p: (p.y, p.x)); obstacles.sort(key=lambda p: (p.y, p.x))
    blocks, coins, powerups, enemies = [], [], [], []
    spawn_x = finish_x = None
    for r, row in enumerate(rows):
        for c, char in enumerate(row):
            x, y = float(c * tile), float(r * tile)
            if char == "@": spawn_x = x
            elif char == "X": finish_x = x
            elif char == "c": coins.append((x, y))
            elif char in ("m", "F"): powerups.append({"kind": "mushroom" if char == "m" else "flower", "x": x, "y": y})
            elif char in ("w", "f"): enemies.append({"kind": "walker" if char == "w" else "flyer", "x": x, "y": y})
            elif char in BLOCK_KINDS: blocks.append({"kind": BLOCK_KINDS[char], "x": x, "y": y})
    if spawn_x is None: spawn_x = float(data.get("spawn_x", 60.0))
    if finish_x is None: finish_x = float(data.get("finish_x", width - 200.0))
    return Level(
        width, height, ground_top, height + 100.0, finish_x, spawn_x,
        platforms, obstacles, tuple(rows), tile, str(data.get("theme", "day")),
        str(data.get("name", "Level 1")), int(data.get("completion_bonus", 1000)),
        blocks, coins, powerups, enemies,
    )

def _point_in_solids(x: float, y: float, solids: list[Bounds]) -> bool:
    return any(s.left <= x <= s.right and s.top <= y <= s.bottom for s in solids)

def spawn_enemy(spec: dict, ground_top: float) -> Enemy:
    kind, x = str(spec["kind"]), float(spec["x"])
    if kind == "flyer":
        base_y = min(float(spec.get("y", ground_top - 20.0)), ground_top - 80.0)
        return Enemy("flyer", x, base_y, vx=72.0, spawn_x=x, base_y=base_y, phase=(x * 0.02) % math.tau)
    y = ground_top - 20.0
    return Enemy("walker", x, y, vx=68.0, on_ground=True, spawn_x=x, base_y=y)

def update_enemy(enemy: Enemy, solids: list[Bounds], dt: float) -> None:
    if not enemy.alive:
        return
    if enemy.kind == "flyer":
        enemy.x += enemy.vx * dt
        low, high = enemy.spawn_x - 90.0, enemy.spawn_x + 90.0
        if enemy.x <= low: enemy.x, enemy.vx = low, abs(enemy.vx)
        elif enemy.x >= high: enemy.x, enemy.vx = high, -abs(enemy.vx)
        enemy.facing = 1 if enemy.vx >= 0 else -1
        enemy.phase += dt * 2.4
        enemy.vy = math.cos(enemy.phase) * 24.0 * 2.4
        enemy.y = enemy.base_y + math.sin(enemy.phase) * 24.0
        return
    probe_x = enemy.right + 2.0 if enemy.vx > 0 else enemy.left - 2.0
    if enemy.on_ground and not _point_in_solids(probe_x, enemy.bottom + 4.0, solids): enemy.vx = -enemy.vx
    enemy.x += enemy.vx * dt
    for solid in solids:
        if _overlaps(enemy, solid): enemy.x = solid.left - enemy.width if enemy.vx > 0 else solid.right; enemy.vx = -enemy.vx
    enemy.facing = 1 if enemy.vx >= 0 else -1
    enemy.vy = min(enemy.vy + GRAVITY * dt, MAX_FALL_SPEED)
    enemy.on_ground = False; enemy.y += enemy.vy * dt
    for solid in solids:
        if _overlaps(enemy, solid):
            if enemy.vy > 0: enemy.y, enemy.on_ground = solid.top - enemy.height, True
            else: enemy.y = solid.bottom
            enemy.vy = 0.0

def update_projectile(shot: Projectile, solids: list[Bounds], enemies: list[Enemy], dt: float) -> Enemy | None:
    if not shot.alive: return None
    shot.age += dt
    if shot.age > 2.5: shot.alive = False; return None
    shot.x += shot.vx * dt
    for solid in solids:
        if _overlaps(shot, solid): shot.alive = False; return None
    shot.vy += 1200.0 * dt
    shot.y += shot.vy * dt
    for solid in solids:
        if _overlaps(shot, solid):
            if shot.vy > 0: shot.y, shot.vy = solid.top - shot.height, -300.0
            else: shot.y, shot.vy = solid.bottom, 0.0
    for enemy in enemies:
        if enemy.alive and _overlaps(shot, enemy): shot.alive = False; return enemy
    return None

def _move_toward(current: float, target: float, max_delta: float) -> float:
    if current < target: return min(current + max_delta, target)
    if current > target: return max(current - max_delta, target)
    return current

class Game:
    def __init__(self, level_path: str | Path = LEVEL_PATH):
        self.level = load_level(level_path)
        self.player = Player(self.level.spawn_x, 0.0)
        self.camera_x, self.state = 0.0, GameState.PLAYING
        self.lives, self.score, self.coins, self.time = STARTING_LIVES, 0, 0, 0.0
        self.popups: list[dict] = []; self.effects: list[dict] = []
        self.enemies: list[Enemy] = []; self.coins_collectible: list[Coin] = []
        self.powerups: list[PowerUp] = []; self.projectiles: list[Projectile] = []
        self.blocks: list[Block] = []
        self._jump_held = False; self._death_timer = 0.0
        self.reset()
    @property
    def progress(self) -> float:
        if self.state is GameState.COMPLETED: return 1.0
        span = (self.level.finish_x - self.player.width) - self.level.spawn_x
        if span <= 0: return 1.0
        return max(0.0, min(1.0, (self.player.x - self.level.spawn_x) / span))
    def reset(self) -> None:
        self.lives, self.score, self.coins, self.time = STARTING_LIVES, 0, 0, 0.0
        self.popups, self.effects = [], []
        self._start_level(keep_form=False)
    def restart_level(self) -> None:
        if self.state is GameState.GAME_OVER:
            self.reset()
        else:
            self._start_level(keep_form=True)
    def _start_level(self, keep_form: bool = False) -> None:
        form = self.player.form if keep_form else "small"
        self.camera_x = 0.0; self.player.reset(self.level.spawn_x, self.level.ground_top - 40)
        if form != "small":
            self.player.set_form(form)
            self.player.y = self.level.ground_top - self.player.height
        self.player.on_ground = True
        self.state, self._jump_held, self._death_timer = GameState.PLAYING, False, 0.0
        self._spawn_entities()
        self._update_camera()
    def _spawn_entities(self) -> None:
        self.enemies = [spawn_enemy(s, self.level.ground_top) for s in self.level.enemy_spawns]
        self.coins_collectible = [Coin(x, y) for x, y in self.level.coin_spawns]
        self.powerups = [PowerUp(str(s["kind"]), float(s["x"]), float(s["y"])) for s in self.level.powerup_spawns]
        self.projectiles = []
        self.blocks = [Block(str(s["kind"]), float(s["x"]), float(s["y"])) for s in self.level.block_specs]
        self.effects = []
    def _solids(self) -> list[Bounds]:
        return [*self.level.platforms, *self.level.obstacles, *(b for b in self.blocks if not b.broken)]
    def _update_camera(self) -> None:
        self.camera_x = max(0.0, min(max(0.0, self.level.width - WIDTH), self.player.center_x - WIDTH / 2.0))
    def _add_effect(self, kind: str, x: float, y: float) -> None:
        self.effects.append({"kind": kind, "x": x, "y": y, "age": 0.0})
    def _add_popup(self, text: str, x: float, y: float) -> None:
        self.popups.append({"text": text, "x": x, "y": y, "age": 0.0})
    def _collect_coin(self, x: float | None = None, y: float | None = None) -> None:
        self.coins += 1; self.score += COIN_SCORE
        if x is not None and y is not None: self._add_effect("sparkle", x, y)
    def _collect_powerup(self, kind: str, x: float | None = None, y: float | None = None) -> None:
        if kind == "mushroom" and self.player.form == "small": self.player.set_form("big")
        elif kind == "flower": self.player.set_form("fire")
        self.score += POWERUP_SCORE
        if x is not None and y is not None: self._add_effect("sparkle", x, y)
    def damage(self) -> bool:
        if self.state is not GameState.PLAYING or self.player.invulnerable > 0.0: return False
        if self.player.form in ("big", "fire"):
            self.player.set_form("small"); self.player.invulnerable, self.player.hurt_timer = INVULNERABILITY_TIME, 0.35
            return True
        self._kill_player()
        return True
    def _kill_player(self) -> None:
        self.player.alive = False
        self.lives = max(0, self.lives - 1)
        self._death_timer = 0.0
        self.state = GameState.GAME_OVER if self.lives <= 0 else GameState.DEAD
    def step(self, action: Action | None = None, dt: float = FIXED_DT) -> None:
        action = action or Action()
        self.time += dt
        if self.state is not GameState.PLAYING:
            if self.state is GameState.DEAD:
                self._death_timer += dt
                if self._death_timer >= DEATH_DELAY:
                    self._start_level(keep_form=False); self.player.invulnerable = INVULNERABILITY_TIME
            self._jump_held = action.jump
            return
        jump_pressed = action.jump and not self._jump_held
        self._jump_held = action.jump
        if jump_pressed and self.player.on_ground:
            self.player.vy, self.player.on_ground = -JUMP_SPEED, False
        self._handle_attack(action)
        self._horizontal_movement(action, dt)
        if self.player.vx > 1.0: self.player.facing = 1
        elif self.player.vx < -1.0: self.player.facing = -1
        self.player.vy = min(self.player.vy + GRAVITY * dt, MAX_FALL_SPEED)
        solids = self._solids()
        self._move_x(solids, self.player.vx * dt)
        dy = self.player.vy * dt
        self._handle_block_hits(self._move_y(solids, dy), dy < 0.0)
        self._update_enemies(dt)
        self._update_projectiles(dt)
        self._handle_enemy_collisions()
        self._handle_items()
        self._update_timers(dt)
        self._clamp_to_level()
        self._update_state()
        self._update_camera()
    def _horizontal_movement(self, action: Action, dt: float) -> None:
        direction = int(action.right) - int(action.left)
        max_speed = RUN_MAX_SPEED if action.run else WALK_MAX_SPEED
        player = self.player
        if direction != 0:
            player.vx += direction * WALK_ACCELERATION * dt
            if abs(player.vx) > max_speed: player.vx = math.copysign(max_speed, player.vx)
        else:
            decel = GROUND_DECELERATION if player.on_ground else AIR_DECELERATION
            player.vx = _move_toward(player.vx, 0.0, decel * dt)
    def _move_x(self, solids: list[Bounds], dx: float) -> None:
        if dx == 0: return
        player = self.player
        player.x += dx
        for solid in solids:
            if _overlaps(player, solid): player.x = solid.left - player.width if dx > 0 else solid.right; player.vx = 0.0
    def _move_y(self, solids: list[Bounds], dy: float) -> list[Bounds]:
        player = self.player
        player.on_ground = False
        if dy == 0: return []
        player.y += dy
        hits = [solid for solid in solids if _overlaps(player, solid)]
        if not hits: return hits
        if dy > 0:
            player.y, player.vy, player.on_ground = min(solid.top for solid in hits) - player.height, 0.0, True
        else:
            player.y, player.vy = max(solid.bottom for solid in hits), 0.0
        return hits
    def _handle_block_hits(self, hits: list[Bounds], moving_up: bool) -> None:
        if not moving_up or self.state is not GameState.PLAYING:
            return
        block_hits = [hit for hit in hits if isinstance(hit, Block)]
        if not block_hits:
            return
        hit = min(block_hits, key=lambda b: abs(b.x + b.width / 2.0 - self.player.center_x))
        hit.bump_timer = 0.22
        center_x = hit.x + hit.width / 2.0
        if hit.kind == "question_coin" and not hit.used:
            hit.used = True; self._collect_coin(center_x, hit.y); self._add_popup(f"+{COIN_SCORE}", center_x, hit.y)
        elif hit.kind == "question_power" and not hit.used:
            hit.used = True; kind = "mushroom" if self.player.form == "small" else "flower"
            self.powerups.append(PowerUp(kind, hit.x + (hit.width - 24) / 2.0, hit.y - 24.0))
        elif hit.kind == "brick" and self.player.form != "small":
            hit.broken = hit.used = True; self.score += BRICK_SCORE
            self._add_popup(f"+{BRICK_SCORE}", center_x, hit.y)
    def _update_enemies(self, dt: float) -> None:
        solids = self._solids()
        for enemy in self.enemies:
            update_enemy(enemy, solids, dt)
            if enemy.alive and enemy.y > self.level.death_y:
                enemy.alive = False
    def _handle_enemy_collisions(self) -> None:
        if self.state is not GameState.PLAYING:
            return
        player = self.player
        for enemy in self.enemies:
            if not enemy.alive or not _overlaps(player, enemy):
                continue
            if player.vy > 0.0 and player.bottom - enemy.top <= 18.0:
                enemy.alive = False; player.vy, player.on_ground = -JUMP_SPEED * 0.65, False
                self.score += ENEMY_SCORE; self._add_effect("poof", enemy.center_x, enemy.top + enemy.height / 2.0)
                self._add_popup(f"+{ENEMY_SCORE}", enemy.center_x, enemy.top)
                continue
            self.damage()
            if self.state is not GameState.PLAYING:
                break
    def _handle_attack(self, action: Action) -> None:
        player = self.player
        if not action.fire or player.form != "fire" or player.attack_cooldown > 0.0: return
        if sum(shot.alive for shot in self.projectiles) >= MAX_FIREBALLS: return
        direction = player.facing
        x = player.right if direction > 0 else player.left - 12
        self.projectiles.append(Projectile(x, player.top + player.height * 0.4, vx=direction * 380.0, direction=direction))
        player.attack_cooldown = FIREBALL_COOLDOWN
    def _update_projectiles(self, dt: float) -> None:
        solids = self._solids()
        for shot in self.projectiles:
            hit = update_projectile(shot, solids, self.enemies, dt)
            if hit is not None:
                hit.alive = False; self.score += ENEMY_SCORE
                self._add_effect("poof", hit.center_x, hit.top + hit.height / 2.0)
                self._add_popup(f"+{ENEMY_SCORE}", hit.center_x, hit.top)
        self.projectiles = [shot for shot in self.projectiles if shot.alive]
    def _handle_items(self) -> None:
        if self.state is not GameState.PLAYING: return
        for coin in self.coins_collectible:
            if coin.alive and _overlaps(self.player, coin):
                coin.alive = False; self._collect_coin(coin.x + coin.width / 2.0, coin.y + coin.height / 2.0)
                self._add_popup(f"+{COIN_SCORE}", coin.x, coin.y)
        for item in self.powerups:
            if item.alive and _overlaps(self.player, item):
                item.alive = False; self._collect_powerup(item.kind, item.x + item.width / 2.0, item.y + item.height / 2.0)
                self._add_popup(f"+{POWERUP_SCORE}", item.x, item.y)
    def _update_timers(self, dt: float) -> None:
        player = self.player
        player.invulnerable = max(0.0, player.invulnerable - dt)
        player.hurt_timer = max(0.0, player.hurt_timer - dt)
        player.attack_cooldown = max(0.0, player.attack_cooldown - dt)
        for block in self.blocks: block.bump_timer = max(0.0, block.bump_timer - dt)
        for popup in self.popups: popup["age"] += dt
        self.popups = [p for p in self.popups if p["age"] < 0.9]
        for effect in self.effects: effect["age"] += dt
        self.effects = [e for e in self.effects if e["age"] < 0.5]
    def _clamp_to_level(self) -> None:
        player = self.player
        if player.x < 0.0: player.x, player.vx = 0.0, max(player.vx, 0.0)
        max_x = self.level.width - player.width
        if player.x > max_x: player.x, player.vx = max_x, min(player.vx, 0.0)
    def _update_state(self) -> None:
        if self.state is not GameState.PLAYING: return
        if self.player.y > self.level.death_y:
            self._kill_player()
            return
        if self.player.right < self.level.finish_x: return
        bonus = self.level.completion_bonus + self.lives * COMPLETION_LIFE_BONUS
        self.score += bonus; self._add_popup(f"+{bonus}", self.level.finish_x, self.level.ground_top - 160.0)
        self.state = GameState.COMPLETED

GOLD, CREAM, SHADOW = (255, 214, 90), (255, 246, 206), (30, 18, 36)
RED, GREEN, CYAN = (232, 70, 70), (112, 220, 118), (132, 230, 255)
PLAYER_SHEETS = {"small": "player_small", "big": "player_big", "fire": "player_fire"}
PLAYER_ANIM = {
    "idle": ((0, 1), 3.0), "walk": ((2, 3, 4, 5), 10.0), "run": ((6, 7, 8, 9), 14.0),
    "jump": ((10,), 1.0), "fall": ((11,), 1.0), "hurt": ((12,), 1.0),
    "death": ((13, 14), 6.0), "victory": ((15,), 4.0),
}
ENEMY_ANIM = {"walker": (((0, 0), (16, 0)), 7.0), "flyer": (((0, 16), (16, 16)), 9.0)}
BACKGROUNDS = {"day_sky", "day_clouds", "day_far", "day_mid", "day_near"}
_GLYPH_DATA = """
A .###. #...# #...# ##### #...# #...# #...#|B ####. #...# #...# ####. #...# #...# ####.|C .###. #...# #.... #.... #.... #...# .###.
D ####. #...# #...# #...# #...# #...# ####.|E ##### #.... #.... ####. #.... #.... #####|F ##### #.... #.... ####. #.... #.... #....
G .###. #...# #.... #.### #...# #...# .###.|H #...# #...# #...# ##### #...# #...# #...#|I ##### ..#.. ..#.. ..#.. ..#.. ..#.. #####
J ..### ...#. ...#. ...#. ...#. #..#. .##..|K #...# #..#. #.#.. ##... #.#.. #..#. #...#|L #.... #.... #.... #.... #.... #.... #####
M #...# ##.## #.#.# #.#.# #...# #...# #...#|N #...# ##..# #.#.# #..## #...# #...# #...#|O .###. #...# #...# #...# #...# #...# .###.
P ####. #...# #...# ####. #.... #.... #....|Q .###. #...# #...# #...# #.#.# #..#. .##.#|R ####. #...# #...# ####. #.#.. #..#. #...#
S .#### #.... #.... .###. ....# ....# ####.|T ##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..|U #...# #...# #...# #...# #...# #...# .###.
V #...# #...# #...# #...# #...# .#.#. ..#..|W #...# #...# #...# #.#.# #.#.# ##.## #...#|X #...# #...# .#.#. ..#.. .#.#. #...# #...#
Y #...# #...# .#.#. ..#.. ..#.. ..#.. ..#..|Z ##### ....# ...#. ..#.. .#... #.... #####|0 .###. #...# #..## #.#.# ##..# #...# .###.
1 ..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.|2 .###. #...# ....# ...#. ..#.. .#... #####|3 ####. ....# ....# .###. ....# ....# ####.
4 ...#. ..##. .#.#. #..#. ##### ...#. ...#.|5 ##### #.... ####. ....# ....# #...# .###.|6 .###. #.... #.... ####. #...# #...# .###.
7 ##### ....# ...#. ..#.. .#... .#... .#...|8 .###. #...# #...# .###. #...# #...# .###.|9 .###. #...# #...# .#### ....# ....# .###.
: ..... ..#.. ..#.. ..... ..#.. ..#.. .....|+ ..... ..#.. ..#.. ##### ..#.. ..#.. .....|- ..... ..... ..... ##### ..... ..... .....
! ..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..|? .###. #...# ....# ...#. ..#.. ..... ..#..|. ..... ..... ..... ..... ..... ..... ..#..
/ ....# ....# ...#. ..#.. .#... #.... #....
"""
GLYPHS = {}
for _entry in _GLYPH_DATA.replace("\n", "|").split("|"):
    if _entry.strip():
        _char, _rows = _entry.strip().split(None, 1)
        GLYPHS[_char] = tuple(tuple(p == "#" for p in row) for row in _rows.split())
GLYPHS[" "] = tuple((False,) * 3 for _ in range(7))

class PixelFont:
    def __init__(self, scale=2): self.scale = scale
    def width(self, text, scale=None):
        scale = self.scale if scale is None else scale
        text = text.upper()
        return 0 if not text else (sum(len(GLYPHS.get(c, GLYPHS["?"])[0]) + 1 for c in text) - 1) * scale
    def height(self, scale=None): return 7 * (self.scale if scale is None else scale)
    def render(self, text, color, scale=None):
        scale = self.scale if scale is None else scale
        surface = pygame.Surface((max(1, self.width(text, scale)), self.height(scale)), pygame.SRCALPHA)
        cursor = 0
        for char in text.upper():
            glyph = GLYPHS.get(char, GLYPHS["?"])
            for row, pixels in enumerate(glyph):
                for col, lit in enumerate(pixels):
                    if lit: surface.fill((*color, 255), (cursor + col * scale, row * scale, scale, scale))
            cursor += (len(glyph[0]) + 1) * scale
        return surface
    def draw(self, target, text, x, y, color, scale=None, shadow=None, center=False):
        scale = self.scale if scale is None else scale
        rect = self.render(text, color, scale).get_rect()
        if center: rect.midtop = (x, y)
        else: rect.topleft = (x, y)
        if shadow is not None: target.blit(self.render(text, shadow, scale), rect.move(scale, scale))
        target.blit(self.render(text, color, scale), rect)
        return rect

class SpriteBank:
    def __init__(self): self.raw_surfaces, self.cache = {}, {}
    def raw(self, name):
        if name not in self.raw_surfaces:
            folder = "tiles" if name == "tileset" else "backgrounds" if name in BACKGROUNDS else "sprites"
            self.raw_surfaces[name] = pygame.image.load(str(ROOT / "assets" / folder / f"{name}.png"))
        return self.raw_surfaces[name]
    def frame(self, name, x, y, width, height, scale):
        key = (name, x, y, width, height, scale)
        if key not in self.cache:
            surface = self.raw(name).subsurface(pygame.Rect(x, y, width, height)).copy()
            self.cache[key] = pygame.transform.scale(surface, (round(width * scale), round(height * scale)))
        return self.cache[key]
    def tile(self, index, size): return self.frame("tileset", (index % 4) * 16, (index // 4) * 16, 16, 16, size / 16.0)
    def background(self, name):
        key = ("bg", name)
        if key not in self.cache: self.cache[key] = pygame.transform.scale(self.raw(name), (WIDTH, HEIGHT))
        return self.cache[key]
    def player_frame(self, sheet, index, scale=2):
        height = 16 if sheet == "player_small" else 24
        return self.frame(sheet, (index % 4) * 12, (index // 4) * height, 12, height, scale)

def _frame(anim, time):
    frames, fps = anim
    return frames[int(time * fps) % len(frames)]
def _player_frame(anim, time): return _frame(PLAYER_ANIM[anim], time)
def _enemy_frame(kind, time): return _frame(ENEMY_ANIM[kind], time)
def _player_pose(player, state):
    if state == "completed": return "victory"
    if not player.alive: return "death"
    if player.hurt_timer > 0.0: return "hurt"
    if not player.on_ground: return "jump" if player.vy < 0.0 else "fall"
    speed = abs(player.vx)
    return "run" if speed > 240.0 else "walk" if speed > 10.0 else "idle"

class Renderer:
    def __init__(self, screen):
        self.screen, self.sprites = screen, SpriteBank()
        self.fonts = {scale: PixelFont(scale) for scale in range(1, 6)}
    def _text(self, text, x, y, color, scale=2, center=False, shadow=SHADOW):
        return self.fonts[scale].draw(self.screen, text, x, y, color, scale=scale, shadow=shadow, center=center)
    def _panel(self, rect, fill=(28, 22, 44, 232), border=GOLD):
        shadow = pygame.Surface(rect.size, pygame.SRCALPHA); shadow.fill((0, 0, 0, 120)); self.screen.blit(shadow, (rect.x + 4, rect.y + 5))
        surface = pygame.Surface(rect.size, pygame.SRCALPHA); surface.fill(fill)
        pygame.draw.rect(surface, border, surface.get_rect(), 2); pygame.draw.rect(surface, (255, 248, 190), (2, 2, rect.width - 4, 2))
        self.screen.blit(surface, rect.topleft)
    def draw(self, game):
        self._draw_world(game); self._draw_hud(game)
        if game.state is GameState.DEAD: self._draw_dead(game)
        elif game.state is GameState.COMPLETED: self._draw_complete(game)
        elif game.state is GameState.GAME_OVER: self._draw_game_over(game)
    def draw_pause(self, game):
        self._draw_world(game); self._draw_hud(game); self._overlay(165)
        self._panel(pygame.Rect(WIDTH // 2 - 280, 96, 560, 350))
        self._text("PAUSED", WIDTH // 2, 118, GOLD, 4, center=True)
        for index, line in enumerate(("ENTER / ESC: RESUME", "R: RESTART STAGE", "Q: QUIT")):
            self._text(line, WIDTH // 2, 178 + index * 38, CREAM, 2, center=True)
    def _draw_world(self, game):
        draws = (self._draw_background, self._draw_tiles, self._draw_blocks, self._draw_goal,
                 self._draw_coins, self._draw_powerups, self._draw_projectiles, self._draw_enemies,
                 self._draw_player, self._draw_effects, self._draw_popups)
        for draw in draws: draw(game)
    def _draw_background(self, game):
        theme = game.level.theme
        self.screen.blit(self.sprites.background(f"{theme}_sky"), (0, 0))
        for layer, factor in (("clouds", 0.15), ("far", 0.25), ("mid", 0.42), ("near", 0.62)):
            image = self.sprites.background(f"{theme}_{layer}")
            offset = int(game.camera_x * factor) % WIDTH
            self.screen.blit(image, (-offset, 0)); self.screen.blit(image, (WIDTH - offset, 0))
    def _draw_tiles(self, game):
        level, camera_x = game.level, game.camera_x
        tile = level.tile_size
        first_col = max(0, int(camera_x // tile))
        last_col = min(len(level.tile_map[0]) if level.tile_map else 0, int((camera_x + WIDTH) // tile) + 1)
        static = {"#": (0, 11), "D": (1, 12), "S": (2,), "=": (3,), "1": (7,), "2": (8,), "3": (9,), "4": (10,),
                  ",": (13,), '"': (14,), "^": (15,)}
        for r, row in enumerate(level.tile_map):
            if r * tile > HEIGHT + tile: break
            for c in range(first_col, min(last_col, len(row))):
                choices = static.get(row[c])
                if choices:
                    index = choices[(c * 7 + r * 3) % len(choices)]
                    self.screen.blit(self.sprites.tile(index, tile), (round(c * tile - camera_x), r * tile))
    def _draw_blocks(self, game):
        for block in game.blocks:
            if block.broken: continue
            sx = round(block.x - game.camera_x)
            if sx < -block.width or sx > WIDTH: continue
            index = 6 if block.used else 5 if block.kind.startswith("question") else 4
            offset = -math.sin(max(0.0, min(1.0, 1.0 - block.bump_timer / 0.22)) * math.pi) * 8.0 if block.bump_timer > 0.0 else 0.0
            self.screen.blit(self.sprites.tile(index, game.level.tile_size), (sx, round(block.y + offset)))
    def _draw_goal(self, game):
        sx = round(game.level.finish_x - game.camera_x)
        if sx < -90 or sx > WIDTH + 90: return
        image = self.sprites.frame("goal", (int(game.time * 5.0) % 2) * 32, 0, 32, 112, 2)
        self.screen.blit(image, (sx - 29, round(game.level.ground_top) - image.get_height()))
    def _draw_coins(self, game):
        image = self.sprites.frame("items", (int(game.time * 10.0) % 4) * 16, 0, 16, 16, 1.5)
        for coin in game.coins_collectible:
            if not coin.alive: continue
            sx = round(coin.x - game.camera_x)
            if sx < -30 or sx > WIDTH + 30: continue
            bob = round(math.sin(game.time * 4.0 + coin.x * 0.04) * 2.0)
            self.screen.blit(image, (sx - 2, round(coin.y) - 3 + bob))
    def _draw_powerups(self, game):
        for item in game.powerups:
            if not item.alive: continue
            sx = round(item.x - game.camera_x)
            if sx < -30 or sx > WIDTH + 30: continue
            if item.kind == "mushroom": image = self.sprites.frame("items", (int(game.time * 5.0) % 2) * 16, 16, 16, 16, 1.5)
            else: image = self.sprites.frame("items", (int(game.time * 8.0) % 4) * 16, 32, 16, 16, 1.5)
            bob = round(math.sin(game.time * 5.0 + item.x * 0.05) * 2.0)
            self.screen.blit(image, (sx, round(item.y) + bob))
    def _draw_projectiles(self, game):
        image = self.sprites.frame("items", (int(game.time * 14.0) % 2) * 16, 48, 16, 16, 1.5)
        for shot in game.projectiles:
            if not shot.alive: continue
            sx = round(shot.x - game.camera_x)
            if sx < -30 or sx > WIDTH + 30: continue
            sprite = pygame.transform.flip(image, True, False) if shot.direction < 0 else image
            self.screen.blit(sprite, (sx - 6, round(shot.y) - 6))
    def _draw_enemies(self, game):
        for enemy in game.enemies:
            if not enemy.alive: continue
            sx = round(enemy.x - game.camera_x)
            if sx < -40 or sx > WIDTH + 40: continue
            fx, fy = _enemy_frame(enemy.kind, game.time)
            sprite = self.sprites.frame("enemies", fx, fy, 16, 16, 1.5)
            if enemy.facing < 0: sprite = pygame.transform.flip(sprite, True, False)
            self.screen.blit(sprite, (round(enemy.x - game.camera_x + enemy.width / 2.0 - 12), round(enemy.bottom - 24)))
    def _draw_player(self, game):
        player = game.player
        if round(player.x - game.camera_x) < -60 or round(player.x - game.camera_x) > WIDTH + 60: return
        frame = _player_frame(_player_pose(player, game.state.value), game.time)
        sprite = self.sprites.player_frame(PLAYER_SHEETS.get(player.form, "player_small"), frame, 2)
        if player.facing < 0: sprite = pygame.transform.flip(sprite, True, False)
        if game.state is GameState.PLAYING and player.invulnerable > 0.0 and player.hurt_timer <= 0.0 and int(game.time * 20.0) % 2 == 0:
            return
        draw_x = round(player.x - game.camera_x + player.width / 2.0 - sprite.get_width() / 2.0)
        self.screen.blit(sprite, (draw_x, round(player.bottom - sprite.get_height())))
    def _draw_effects(self, game):
        for effect in game.effects:
            progress = max(0.0, min(1.0, effect["age"] / 0.5))
            x, y = round(effect["x"] - game.camera_x), round(effect["y"])
            size = max(1, round(4 * (1.0 - progress)))
            sparkle = effect["kind"] == "sparkle"
            for puff in range(6):
                angle = puff * math.tau / 6.0 + (effect["age"] * 4.0 if sparkle else 0.0)
                distance = 5.0 + progress * 20.0 if sparkle else progress * 20.0
                px = round(x + math.cos(angle) * distance)
                py = round(y + math.sin(angle) * distance - (0.0 if sparkle else progress * 10.0))
                if sparkle:
                    color = (255, 246, 170) if puff % 2 == 0 else (255, 198, 72)
                    pygame.draw.rect(self.screen, color, (px, py, size, size))
                else:
                    shade = 245 - puff * 18
                    pygame.draw.rect(self.screen, (shade, shade, shade), (px, py, size + 2, size + 2))
    def _draw_popups(self, game):
        for popup in game.popups:
            x, y = round(popup["x"] - game.camera_x), round(popup["y"] - popup["age"] * 38.0)
            if -80 <= x <= WIDTH + 80: self._text(popup["text"], x, y, (255, 240, 150), 2, center=True, shadow=(80, 34, 18))
    def _draw_hud(self, game):
        for rect in (pygame.Rect(12, 10, 288, 68), pygame.Rect(316, 8, 330, 78), pygame.Rect(660, 10, 288, 68)): self._panel(rect)
        self._text(f"SCORE {game.score:06d}", 24, 19, CREAM, 2)
        self.screen.blit(self.sprites.frame("items", 0, 0, 16, 16, 1.25), (24, 40))
        self._text(f"x{game.coins:02d}", 50, 43, GOLD, 2)
        self._text("COINS", 108, 43, CREAM, 2)
        self._text("STAGE 1-1", WIDTH // 2, 16, GOLD, 2, center=True)
        self._text(game.level.name, WIDTH // 2, 35, CYAN, 1, center=True)
        self._draw_progress(392, 65, 178, game.progress)
        self._text(f"LIVES x{game.lives}", 674, 19, CREAM, 2)
        self._text(f"FORM {game.player.form.upper()}", 674, 43, GREEN, 2)
    def _draw_progress(self, x, y, width, progress):
        pygame.draw.rect(self.screen, (84, 62, 48), (x, y + 3, width, 2))
        for dot in range(0, width, 12): pygame.draw.rect(self.screen, (220, 186, 112), (x + dot, y + 2, 5, 4))
        flag_x = x + width + 6
        pygame.draw.rect(self.screen, (235, 235, 235), (flag_x, y - 6, 2, 16))
        pygame.draw.polygon(self.screen, GOLD, [(flag_x + 2, y - 6), (flag_x + 12, y - 2), (flag_x + 2, y + 2)])
        marker_x = x + round((width - 8) * max(0.0, min(1.0, progress)))
        markers = (((marker_x + 1, y - 4, 9, 11), SHADOW), ((marker_x, y - 4, 8, 4), RED),
                   ((marker_x, y, 8, 3), (255, 220, 178)), ((marker_x, y + 3, 8, 4), (52, 108, 220)))
        for rect, color in markers: pygame.draw.rect(self.screen, color, rect)
    def _overlay(self, alpha=150):
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA); overlay.fill((10, 8, 24, alpha)); self.screen.blit(overlay, (0, 0))
    def _draw_dead(self, game):
        self._overlay(90)
        self._text("OUCH!", WIDTH // 2, 150, RED, 4, center=True)
        self._text(f"LIVES LEFT: {game.lives}", WIDTH // 2, 200, CREAM, 2, center=True)
    def _draw_complete(self, game):
        self._overlay(155); self._panel(pygame.Rect(WIDTH // 2 - 290, 120, 580, 320))
        self._text("STAGE CLEAR!", WIDTH // 2, 142, GOLD, 4, center=True)
        self._text(game.level.name, WIDTH // 2, 186, CYAN, 2, center=True)
        self._text(f"SCORE {game.score:06d}   COINS x{game.coins:02d}", WIDTH // 2, 230, CREAM, 2, center=True)
        self._text("NEXT: THE END", WIDTH // 2, 274, GREEN, 2, center=True)
        if int(game.time * 3.0) % 2 == 0: self._text("PRESS ENTER TO PLAY AGAIN", WIDTH // 2, 354, (255, 248, 200), 2, center=True)
    def _draw_game_over(self, game):
        self._overlay(175); self._panel(pygame.Rect(WIDTH // 2 - 280, 130, 560, 300), border=RED)
        self._text("GAME OVER", WIDTH // 2, 154, RED, 4, center=True)
        self._text(f"FINAL SCORE {game.score:06d}", WIDTH // 2, 208, CREAM, 2, center=True)
        self._text("STAGE 1-1", WIDTH // 2, 246, CYAN, 2, center=True)
        self._text("ENTER: NEW ADVENTURE", WIDTH // 2, 310, GOLD, 2, center=True)
        self._text("ESC: QUIT", WIDTH // 2, 348, CREAM, 2, center=True)
