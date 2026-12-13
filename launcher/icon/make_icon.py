"""Build the ArcadeRacers wheel icon. Run python icon/make_icon.py with pygame-ce."""
import io
import math
import struct
from pathlib import Path

import pygame

HERE = Path(__file__).resolve().parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
NIGHT, EDGE = (14, 17, 30), (64, 74, 104)
WHITE, GOLD = (240, 243, 250), (255, 189, 54)


def draw():
    s = pygame.Surface((2048, 2048), pygame.SRCALPHA)
    pygame.draw.rect(s, EDGE, (40, 40, 1968, 1968), border_radius=420)
    pygame.draw.rect(s, NIGHT, (68, 68, 1912, 1912), border_radius=396)
    center = (1024, 1024)
    pygame.draw.circle(s, GOLD, center, 803)
    pygame.draw.circle(s, NIGHT, center, 648)

    # Three tapered spokes with paired circular cutouts.
    for angle in (90, 195, 345):
        a = math.radians(angle)
        cosine, sine = math.cos(a), math.sin(a)

        def rotate(x, y):
            return 1024 + round(x * cosine - y * sine), 1024 + round(x * sine + y * cosine)

        spoke = [(0, -148), (660, -91), (660, 91), (0, 148)]
        pygame.draw.polygon(s, WHITE, [rotate(x, y) for x, y in spoke])
        for distance, radius in ((342, 62), (516, 44)):
            pygame.draw.circle(s, NIGHT, rotate(distance, 0), radius)
    for radius, color in ((233, WHITE), (170, NIGHT), (109, GOLD)):
        pygame.draw.circle(s, color, center, radius)
    return s


def png(surface):
    stream = io.BytesIO()
    pygame.image.save(surface, stream, "icon.png")
    return stream.getvalue()


def build():
    big = draw()
    frames = {n: pygame.transform.smoothscale(big, (n, n)) for n in (*SIZES, 1024)}
    parts = [png(frames[n]) for n in SIZES]
    header = struct.pack("<HHH", 0, 1, len(parts))
    offset = 6 + 16 * len(parts)
    for n, data in zip(SIZES, parts):
        header += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    preview = pygame.Surface((sum(SIZES) + 16 * (len(SIZES) + 1), 560))
    for row, color in enumerate(((233, 236, 241), (27, 29, 38))):
        preview.fill(color, (0, 280 * row, preview.get_width(), 280))
        x = 16
        for n in reversed(SIZES):
            preview.blit(frames[n], (x, 280 * row + 140 - n // 2))
            x += n + 16
    (HERE / "ArcadeRacers.ico").write_bytes(header + b"".join(parts))
    (HERE / "ArcadeRacers-icon-1024.png").write_bytes(png(frames[1024]))
    (HERE / "preview-sizes.png").write_bytes(png(preview))


if __name__ == "__main__":
    build()
