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
    @property
    def left(self): return self.x
    @property
    def right(self): return self.x + self.width
    @property
    def top(self): return self.y
    @property
    def bottom(self): return self.y + self.height
    @property
    def center_x(self): return self.x + self.width / 2.0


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
        if SOLID_CATEGORIES.get(row[c]) != category:
            c += 1
            continue
        start = c
        while c < len(row) and SOLID_CATEGORIES.get(row[c]) == category:
            c += 1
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
    cols = round(width / tile)
    rows = [row.ljust(cols)[:cols] for row in data["map"]]
    platforms = _merge_category(rows, "ground", tile) + _merge_category(rows, "platform", tile)
    obstacles = _merge_category(rows, "obstacle", tile) + _merge_category(rows, "pipe", tile)
    platforms.sort(key=lambda p: (p.y, p.x))
    obstacles.sort(key=lambda p: (p.y, p.x))
    blocks, coins, powerups, enemies = [], [], [], []
    spawn_x = finish_x = None
    for r, row in enumerate(rows):
        for c, char in enumerate(row):
            x, y = float(c * tile), float(r * tile)
            if char == "@": spawn_x = x
            elif char == "X": finish_x = x
            elif char == "c": coins.append((x, y))
            elif char in ("m", "F"):
                powerups.append({"kind": "mushroom" if char == "m" else "flower", "x": x, "y": y})
            elif char in ("w", "f"):
                enemies.append({"kind": "walker" if char == "w" else "flyer", "x": x, "y": y})
            elif char in BLOCK_KINDS:
                blocks.append({"kind": BLOCK_KINDS[char], "x": x, "y": y})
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
    y = float(spec.get("y", ground_top - 20.0))
    if kind == "flyer":
        base_y = min(y, ground_top - 80.0)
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
    if enemy.on_ground:
        probe_x = enemy.right + 2.0 if enemy.vx > 0 else enemy.left - 2.0
        if not _point_in_solids(probe_x, enemy.bottom + 4.0, solids):
            enemy.vx = -enemy.vx
    enemy.x += enemy.vx * dt
    for solid in solids:
        if _overlaps(enemy, solid):
            enemy.x = solid.left - enemy.width if enemy.vx > 0 else solid.right
            enemy.vx = -enemy.vx
    enemy.facing = 1 if enemy.vx >= 0 else -1
    enemy.vy = min(enemy.vy + GRAVITY * dt, MAX_FALL_SPEED)
    enemy.on_ground = False
    enemy.y += enemy.vy * dt
    for solid in solids:
        if _overlaps(enemy, solid):
            if enemy.vy > 0:
                enemy.y = solid.top - enemy.height
                enemy.on_ground = True
            else:
                enemy.y = solid.bottom
            enemy.vy = 0.0


def update_projectile(shot: Projectile, solids: list[Bounds], enemies: list[Enemy], dt: float) -> Enemy | None:
    if not shot.alive:
        return None
    shot.age += dt
    if shot.age > 2.5:
        shot.alive = False
        return None
    shot.x += shot.vx * dt
    for solid in solids:
        if _overlaps(shot, solid):
            shot.alive = False
            return None
    shot.vy += 1200.0 * dt
    shot.y += shot.vy * dt
    for solid in solids:
        if _overlaps(shot, solid):
            if shot.vy > 0:
                shot.y = solid.top - shot.height
                shot.vy = -300.0
            else:
                shot.y = solid.bottom
                shot.vy = 0.0
    for enemy in enemies:
        if enemy.alive and _overlaps(shot, enemy):
            shot.alive = False
            return enemy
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
        if self.state is GameState.COMPLETED:
            return 1.0
        span = (self.level.finish_x - self.player.width) - self.level.spawn_x
        if span <= 0:
            return 1.0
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
        self.camera_x = 0.0
        self.player.reset(self.level.spawn_x, self.level.ground_top - 40)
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
        if x is not None and y is not None:
            self._add_effect("sparkle", x, y)

    def _collect_powerup(self, kind: str, x: float | None = None, y: float | None = None) -> None:
        if kind == "mushroom":
            if self.player.form == "small":
                self.player.set_form("big")
        elif kind == "flower":
            self.player.set_form("fire")
        self.score += POWERUP_SCORE
        if x is not None and y is not None:
            self._add_effect("sparkle", x, y)

    def damage(self) -> bool:
        if self.state is not GameState.PLAYING or self.player.invulnerable > 0.0:
            return False
        if self.player.form in ("big", "fire"):
            self.player.set_form("small")
            self.player.invulnerable, self.player.hurt_timer = INVULNERABILITY_TIME, 0.35
            return True
        self._kill_player()
        return True

    def _kill_player(self) -> None:
        self.player.alive = False
        self.lives = max(0, self.lives - 1)
        self._death_timer = 0.0
        self.state = GameState.GAME_OVER if self.lives <= 0 else GameState.DEAD

    def _respawn(self) -> None:
        self._start_level(keep_form=False)
        self.player.invulnerable = INVULNERABILITY_TIME

    def step(self, action: Action | None = None, dt: float = FIXED_DT) -> None:
        action = action or Action()
        self.time += dt
        if self.state is not GameState.PLAYING:
            if self.state is GameState.DEAD:
                self._death_timer += dt
                if self._death_timer >= DEATH_DELAY:
                    self._respawn()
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
            if abs(player.vx) > max_speed:
                player.vx = math.copysign(max_speed, player.vx)
        else:
            decel = GROUND_DECELERATION if player.on_ground else AIR_DECELERATION
            player.vx = _move_toward(player.vx, 0.0, decel * dt)

    def _move_x(self, solids: list[Bounds], dx: float) -> None:
        if dx == 0:
            return
        player = self.player
        player.x += dx
        for solid in solids:
            if _overlaps(player, solid):
                player.x = solid.left - player.width if dx > 0 else solid.right
                player.vx = 0.0

    def _move_y(self, solids: list[Bounds], dy: float) -> list[Bounds]:
        player = self.player
        player.on_ground = False
        if dy == 0:
            return []
        player.y += dy
        hits = [solid for solid in solids if _overlaps(player, solid)]
        if not hits:
            return hits
        if dy > 0:
            player.y = min(solid.top for solid in hits) - player.height
            player.vy, player.on_ground = 0.0, True
        else:
            player.y = max(solid.bottom for solid in hits)
            player.vy = 0.0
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
            hit.used = True
            self._collect_coin(center_x, hit.y)
            self._add_popup(f"+{COIN_SCORE}", center_x, hit.y)
        elif hit.kind == "question_power" and not hit.used:
            hit.used = True
            kind = "mushroom" if self.player.form == "small" else "flower"
            self.powerups.append(PowerUp(kind, hit.x + (hit.width - 24) / 2.0, hit.y - 24.0))
        elif hit.kind == "brick" and self.player.form != "small":
            hit.broken = hit.used = True
            self.score += BRICK_SCORE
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
                enemy.alive = False
                player.vy, player.on_ground = -JUMP_SPEED * 0.65, False
                self.score += ENEMY_SCORE
                self._add_effect("poof", enemy.center_x, enemy.top + enemy.height / 2.0)
                self._add_popup(f"+{ENEMY_SCORE}", enemy.center_x, enemy.top)
                continue
            self.damage()
            if self.state is not GameState.PLAYING:
                break

    def _handle_attack(self, action: Action) -> None:
        player = self.player
        if not action.fire or player.form != "fire" or player.attack_cooldown > 0.0:
            return
        if sum(shot.alive for shot in self.projectiles) >= MAX_FIREBALLS:
            return
        direction = player.facing
        x = player.right if direction > 0 else player.left - 12
        self.projectiles.append(Projectile(x, player.top + player.height * 0.4, vx=direction * 380.0, direction=direction))
        player.attack_cooldown = FIREBALL_COOLDOWN

    def _update_projectiles(self, dt: float) -> None:
        solids = self._solids()
        for shot in self.projectiles:
            hit = update_projectile(shot, solids, self.enemies, dt)
            if hit is not None:
                hit.alive = False
                self.score += ENEMY_SCORE
                self._add_effect("poof", hit.center_x, hit.top + hit.height / 2.0)
                self._add_popup(f"+{ENEMY_SCORE}", hit.center_x, hit.top)
        self.projectiles = [shot for shot in self.projectiles if shot.alive]

    def _handle_items(self) -> None:
        if self.state is not GameState.PLAYING:
            return
        for coin in self.coins_collectible:
            if coin.alive and _overlaps(self.player, coin):
                coin.alive = False
                self._collect_coin(coin.x + coin.width / 2.0, coin.y + coin.height / 2.0)
                self._add_popup(f"+{COIN_SCORE}", coin.x, coin.y)
        for item in self.powerups:
            if item.alive and _overlaps(self.player, item):
                item.alive = False
                self._collect_powerup(item.kind, item.x + item.width / 2.0, item.y + item.height / 2.0)
                self._add_popup(f"+{POWERUP_SCORE}", item.x, item.y)

    def _update_timers(self, dt: float) -> None:
        player = self.player
        player.invulnerable = max(0.0, player.invulnerable - dt)
        player.hurt_timer = max(0.0, player.hurt_timer - dt)
        player.attack_cooldown = max(0.0, player.attack_cooldown - dt)
        for block in self.blocks:
            block.bump_timer = max(0.0, block.bump_timer - dt)
        for popup in self.popups: popup["age"] += dt
        self.popups = [p for p in self.popups if p["age"] < 0.9]
        for effect in self.effects: effect["age"] += dt
        self.effects = [e for e in self.effects if e["age"] < 0.5]

    def _clamp_to_level(self) -> None:
        player = self.player
        if player.x < 0.0:
            player.x = 0.0
            if player.vx < 0.0: player.vx = 0.0
        max_x = self.level.width - player.width
        if player.x > max_x:
            player.x = max_x
            if player.vx > 0.0: player.vx = 0.0

    def _update_state(self) -> None:
        if self.state is not GameState.PLAYING:
            return
        if self.player.y > self.level.death_y:
            self._kill_player()
            return
        if self.player.right < self.level.finish_x:
            return
        bonus = self.level.completion_bonus + self.lives * COMPLETION_LIFE_BONUS
        self.score += bonus
        self._add_popup(f"+{bonus}", self.level.finish_x, self.level.ground_top - 160.0)
        self.state = GameState.COMPLETED
