"""A lightweight sandbox game inspired by Minecraft.

This module implements an infinite, procedurally generated world made up of
square chunks. Players can walk around, break blocks, place blocks from a hotbar
and tweak the render distance while the engine streams in new terrain.

Run the module directly to play the game:

    python game.py

"""
from __future__ import annotations

import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple

import pygame

# --- Configuration constants -------------------------------------------------

SCREEN_WIDTH = 960
SCREEN_HEIGHT = 540
BLOCK_SIZE = 32  # Pixels per block when rendered on screen.
CHUNK_SIZE = 16  # Number of blocks per chunk side.
INITIAL_RENDER_DISTANCE = 3  # In chunks.
WORLD_SEED = 1337
PLAYER_SPEED = 6.5  # Blocks per second.
INTERACT_DISTANCE = 6.0  # Maximum reach in blocks for breaking/placing.
MAX_RENDER_DISTANCE = 7
MIN_RENDER_DISTANCE = 1

# Hotbar order (indexes align with number keys 1..len(HOTBAR_BLOCKS)).
HOTBAR_BLOCKS: Tuple[str, ...] = (
    "grass",
    "dirt",
    "stone",
    "wood",
    "sand",
    "water",
    "flower",
)


# --- Utility helpers ---------------------------------------------------------


def fade(t: float) -> float:
    """Smoothing curve used for value noise interpolation."""

    return t * t * (3.0 - 2.0 * t)


def lerp(a: float, b: float, t: float) -> float:
    """Linear interpolation."""

    return a + (b - a) * t


def random_value(ix: int, iy: int, seed: int) -> float:
    """Deterministic pseudo random value in range [0, 1]."""

    # Use an integer hash function (xorshift-based) for consistent noise.
    n = ix * 374_761_393 + iy * 668_265_263 + seed * 690_69
    n = (n ^ (n >> 13)) & 0xFFFFFFFF
    n = (n * (n * n * 1_5731 + 789_221) + 1_376_312_589) & 0x7FFFFFFF
    return n / 0x7FFFFFFF


def smooth_value_noise(x: float, y: float, seed: int) -> float:
    """Continuous value noise with bilinear interpolation."""

    x0 = math.floor(x)
    y0 = math.floor(y)
    x_frac = x - x0
    y_frac = y - y0

    v00 = random_value(x0, y0, seed)
    v10 = random_value(x0 + 1, y0, seed)
    v01 = random_value(x0, y0 + 1, seed)
    v11 = random_value(x0 + 1, y0 + 1, seed)

    i1 = lerp(v00, v10, fade(x_frac))
    i2 = lerp(v01, v11, fade(x_frac))
    return lerp(i1, i2, fade(y_frac))


def fbm(x: float, y: float, seed: int, *, octaves: int = 4) -> float:
    """Fractal Brownian motion built from value noise."""

    value = 0.0
    amplitude = 1.0
    frequency = 1.0 / 64.0
    max_amplitude = 0.0

    for octave in range(octaves):
        noise = smooth_value_noise(x * frequency, y * frequency, seed + octave * 101)
        value += noise * amplitude
        max_amplitude += amplitude
        amplitude *= 0.5
        frequency *= 2.0

    return value / max_amplitude if max_amplitude else 0.0


# --- Block definitions -------------------------------------------------------


@dataclass(frozen=True)
class BlockType:
    name: str
    color: Tuple[int, int, int]
    walkable: bool = True


BLOCK_TYPES: Dict[str, BlockType] = {
    "air": BlockType("Air", (0, 0, 0), True),
    "grass": BlockType("Grass", (99, 199, 77), True),
    "dirt": BlockType("Dirt", (151, 109, 77), True),
    "stone": BlockType("Stone", (130, 130, 130), True),
    "sand": BlockType("Sand", (194, 178, 128), True),
    "water": BlockType("Water", (64, 164, 223), True),
    "wood": BlockType("Wood", (141, 110, 63), True),
    "flower": BlockType("Flower", (229, 91, 176), True),
}


def validate_block_name(name: str) -> None:
    if name not in BLOCK_TYPES:
        raise ValueError(f"Unknown block type '{name}'")


# --- Chunk + World ----------------------------------------------------------


class Chunk:
    """A 2D grid of block names belonging to a chunk."""

    def __init__(self, cx: int, cy: int, world: "World") -> None:
        self.cx = cx
        self.cy = cy
        self.blocks: List[List[str]] = [
            ["air" for _ in range(CHUNK_SIZE)]
            for _ in range(CHUNK_SIZE)
        ]
        self.generate(world)

    def generate(self, world: "World") -> None:
        for y in range(CHUNK_SIZE):
            for x in range(CHUNK_SIZE):
                wx = self.cx * CHUNK_SIZE + x
                wy = self.cy * CHUNK_SIZE + y
                self.blocks[y][x] = world.base_block(wx, wy)

    def get_block_local(self, lx: int, ly: int) -> str:
        return self.blocks[ly][lx]

    def set_block_local(self, lx: int, ly: int, block_name: str) -> None:
        self.blocks[ly][lx] = block_name


class World:
    def __init__(self, seed: int) -> None:
        self.seed = seed
        self._chunks: Dict[Tuple[int, int], Chunk] = {}
        self._modified_blocks: Dict[Tuple[int, int], str] = {}

    # --- Coordinate helpers --------------------------------------------------

    @staticmethod
    def _chunk_coords(wx: int, wy: int) -> Tuple[int, int, int, int]:
        cx = math.floor(wx / CHUNK_SIZE)
        cy = math.floor(wy / CHUNK_SIZE)
        lx = wx - cx * CHUNK_SIZE
        ly = wy - cy * CHUNK_SIZE
        return cx, cy, lx, ly

    def base_block(self, wx: int, wy: int) -> str:
        elevation = fbm(wx, wy, self.seed, octaves=5)
        moisture = fbm(wx + 4096, wy + 4096, self.seed + 17, octaves=4)
        features = fbm(wx - 2048, wy + 8192, self.seed + 41, octaves=3)

        if elevation < 0.28:
            return "water"
        if elevation < 0.32:
            return "sand"

        if moisture < 0.4:
            base = "stone"
        elif moisture < 0.55:
            base = "dirt"
        else:
            base = "grass"

        if base == "grass" and features > 0.78:
            return "wood"
        if base == "grass" and 0.62 < features <= 0.78:
            return "flower"

        return base

    def get_chunk(self, cx: int, cy: int) -> Chunk:
        key = (cx, cy)
        chunk = self._chunks.get(key)
        if chunk is None:
            chunk = Chunk(cx, cy, self)
            self._chunks[key] = chunk
            self._apply_modifications(chunk)
        return chunk

    def _apply_modifications(self, chunk: Chunk) -> None:
        cx, cy = chunk.cx, chunk.cy
        for (wx, wy), block_name in self._modified_blocks.items():
            if math.floor(wx / CHUNK_SIZE) == cx and math.floor(wy / CHUNK_SIZE) == cy:
                lx = wx - cx * CHUNK_SIZE
                ly = wy - cy * CHUNK_SIZE
                chunk.set_block_local(lx, ly, block_name)

    def get_block(self, wx: int, wy: int) -> str:
        cx, cy, lx, ly = self._chunk_coords(wx, wy)
        chunk = self.get_chunk(cx, cy)
        return chunk.get_block_local(lx, ly)

    def set_block(self, wx: int, wy: int, block_name: str) -> None:
        validate_block_name(block_name)
        cx, cy, lx, ly = self._chunk_coords(wx, wy)
        chunk = self.get_chunk(cx, cy)
        chunk.set_block_local(lx, ly, block_name)

        base = self.base_block(wx, wy)
        key = (wx, wy)
        if block_name == base:
            self._modified_blocks.pop(key, None)
        else:
            self._modified_blocks[key] = block_name

    def break_block(self, wx: int, wy: int) -> str | None:
        block = self.get_block(wx, wy)
        if block == "air":
            return None
        self.set_block(wx, wy, "air")
        return block

    def prune(self, center_chunk: Tuple[int, int], distance: int) -> None:
        max_distance = distance + 1
        cx0, cy0 = center_chunk
        to_remove = [
            key
            for key in self._chunks.keys()
            if max(abs(key[0] - cx0), abs(key[1] - cy0)) > max_distance
        ]
        for key in to_remove:
            del self._chunks[key]


# --- Game implementation -----------------------------------------------------


def world_to_screen(wx: float, wy: float, player_pos: pygame.Vector2) -> Tuple[int, int]:
    screen_x = int((wx - player_pos.x) * BLOCK_SIZE + SCREEN_WIDTH // 2)
    screen_y = int((wy - player_pos.y) * BLOCK_SIZE + SCREEN_HEIGHT // 2)
    return screen_x, screen_y


def screen_to_world(px: int, py: int, player_pos: pygame.Vector2) -> Tuple[float, float]:
    wx = (px - SCREEN_WIDTH / 2) / BLOCK_SIZE + player_pos.x
    wy = (py - SCREEN_HEIGHT / 2) / BLOCK_SIZE + player_pos.y
    return wx, wy


def draw_world(
    screen: pygame.Surface,
    world: World,
    player_pos: pygame.Vector2,
    render_distance: int,
) -> None:
    player_chunk_x = math.floor(player_pos.x / CHUNK_SIZE)
    player_chunk_y = math.floor(player_pos.y / CHUNK_SIZE)

    chunk_range = range(-render_distance, render_distance + 1)
    for dy in chunk_range:
        for dx in chunk_range:
            chunk = world.get_chunk(player_chunk_x + dx, player_chunk_y + dy)
            base_screen_x, base_screen_y = world_to_screen(
                (chunk.cx * CHUNK_SIZE),
                (chunk.cy * CHUNK_SIZE),
                player_pos,
            )
            for y in range(CHUNK_SIZE):
                for x in range(CHUNK_SIZE):
                    block_name = chunk.blocks[y][x]
                    if block_name == "air":
                        continue
                    block = BLOCK_TYPES[block_name]
                    sx = base_screen_x + x * BLOCK_SIZE
                    sy = base_screen_y + y * BLOCK_SIZE
                    rect = pygame.Rect(sx, sy, BLOCK_SIZE, BLOCK_SIZE)
                    pygame.draw.rect(screen, block.color, rect)


def draw_grid(screen: pygame.Surface) -> None:
    color = (0, 0, 0)
    for x in range(0, SCREEN_WIDTH, BLOCK_SIZE):
        pygame.draw.line(screen, color, (x, 0), (x, SCREEN_HEIGHT), 1)
    for y in range(0, SCREEN_HEIGHT, BLOCK_SIZE):
        pygame.draw.line(screen, color, (0, y), (SCREEN_WIDTH, y), 1)


def draw_player(screen: pygame.Surface) -> None:
    size = BLOCK_SIZE // 2
    rect = pygame.Rect(
        SCREEN_WIDTH // 2 - size // 2,
        SCREEN_HEIGHT // 2 - size // 2,
        size,
        size,
    )
    pygame.draw.rect(screen, (255, 255, 255), rect)


def draw_hotbar(
    screen: pygame.Surface,
    font: pygame.font.Font,
    inventory: Dict[str, int],
    selected_index: int,
) -> None:
    padding = 10
    slot_size = BLOCK_SIZE + padding
    width = len(HOTBAR_BLOCKS) * slot_size + padding
    x_start = SCREEN_WIDTH // 2 - width // 2
    y = SCREEN_HEIGHT - slot_size - 12

    for idx, block_name in enumerate(HOTBAR_BLOCKS):
        rect = pygame.Rect(
            x_start + padding // 2 + idx * slot_size,
            y,
            slot_size,
            slot_size,
        )
        border_color = (255, 255, 255) if idx == selected_index else (120, 120, 120)
        pygame.draw.rect(screen, border_color, rect, width=3, border_radius=6)
        inner_rect = rect.inflate(-14, -14)
        block = BLOCK_TYPES[block_name]
        pygame.draw.rect(screen, block.color, inner_rect, border_radius=4)
        count = inventory.get(block_name, 0)
        label = font.render(str(count), True, (15, 15, 15))
        label_pos = (rect.centerx - label.get_width() // 2, rect.bottom - label.get_height() - 6)
        screen.blit(label, label_pos)
        number_label = font.render(str(idx + 1), True, (230, 230, 230))
        screen.blit(number_label, (rect.centerx - number_label.get_width() // 2, rect.top + 4))


def draw_info_panel(
    screen: pygame.Surface,
    font: pygame.font.Font,
    player_pos: pygame.Vector2,
    render_distance: int,
    target_block: str | None,
    fps: float,
) -> None:
    lines = [
        f"Pos: ({player_pos.x:.1f}, {player_pos.y:.1f})",
        f"Render distance: {render_distance}",
        f"Target: {target_block or 'None'}",
        "Controls: WASD move | Mouse break/place | 1-7 select | -/+ render",
        f"FPS: {fps:.0f}",
    ]
    for idx, line in enumerate(lines):
        label = font.render(line, True, (240, 240, 240))
        screen.blit(label, (10, 10 + idx * 20))


def calculate_target_block(
    mouse_pos: Tuple[int, int],
    player_pos: pygame.Vector2,
) -> Tuple[int, int]:
    wx, wy = screen_to_world(mouse_pos[0], mouse_pos[1], player_pos)
    return math.floor(wx), math.floor(wy)


def main() -> None:
    pygame.init()
    pygame.display.set_caption("Block Sandbox")
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas", 18)

    world = World(WORLD_SEED)
    player_pos = pygame.Vector2(0.0, 0.0)
    inventory: Dict[str, int] = defaultdict(int)
    for block in HOTBAR_BLOCKS:
        inventory[block] = 12
    selected_index = 0
    render_distance = INITIAL_RENDER_DISTANCE
    running = True

    while running:
        dt = clock.tick(60) / 1000.0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif pygame.K_1 <= event.key <= pygame.K_9:
                    idx = event.key - pygame.K_1
                    if idx < len(HOTBAR_BLOCKS):
                        selected_index = idx
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    render_distance = max(MIN_RENDER_DISTANCE, render_distance - 1)
                elif event.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                    render_distance = min(MAX_RENDER_DISTANCE, render_distance + 1)
            elif event.type == pygame.MOUSEBUTTONDOWN:
                mouse_world = calculate_target_block(event.pos, player_pos)
                target_vec = pygame.Vector2(mouse_world[0] + 0.5, mouse_world[1] + 0.5)
                if target_vec.distance_to(player_pos) <= INTERACT_DISTANCE:
                    if event.button == 1:  # Break
                        broken = world.break_block(*mouse_world)
                        if broken and broken != "air":
                            inventory[broken] += 1
                    elif event.button == 3:  # Place
                        block_name = HOTBAR_BLOCKS[selected_index]
                        if inventory.get(block_name, 0) > 0:
                            current_block = world.get_block(*mouse_world)
                            if current_block == "air":
                                world.set_block(*mouse_world, block_name)
                                inventory[block_name] -= 1

        keys = pygame.key.get_pressed()
        direction = pygame.Vector2(0.0, 0.0)
        if keys[pygame.K_w]:
            direction.y -= 1
        if keys[pygame.K_s]:
            direction.y += 1
        if keys[pygame.K_a]:
            direction.x -= 1
        if keys[pygame.K_d]:
            direction.x += 1
        if direction.length_squared() > 0:
            direction = direction.normalize()
        player_pos += direction * PLAYER_SPEED * dt

        player_chunk = (math.floor(player_pos.x / CHUNK_SIZE), math.floor(player_pos.y / CHUNK_SIZE))
        world.prune(player_chunk, render_distance)

        screen.fill((32, 29, 43))
        draw_world(screen, world, player_pos, render_distance)
        draw_player(screen)

        mouse_block_coords = calculate_target_block(pygame.mouse.get_pos(), player_pos)
        target_block_name = world.get_block(*mouse_block_coords)
        highlight_pos = pygame.Vector2(mouse_block_coords[0], mouse_block_coords[1])
        if highlight_pos.distance_to(player_pos) <= INTERACT_DISTANCE:
            hx, hy = world_to_screen(highlight_pos.x, highlight_pos.y, player_pos)
            rect = pygame.Rect(hx, hy, BLOCK_SIZE, BLOCK_SIZE)
            pygame.draw.rect(screen, (255, 255, 255), rect, width=2)

        draw_hotbar(screen, font, inventory, selected_index)
        draw_info_panel(
            screen,
            font,
            player_pos,
            render_distance,
            target_block_name if target_block_name != "air" else None,
            clock.get_fps(),
        )

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pygame.quit()
        sys.exit(0)
