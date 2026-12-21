#!/usr/bin/env python3
"""Map | a standalone bigint special-ASCII point-cloud sequencer.

Launch with: python3 map.py
Headless export: python3 map.py --gif count.gif --f1 42 --op + --f3 7
"""
import argparse
import bisect
from dataclasses import dataclass
from functools import lru_cache
import math
import os
from pathlib import Path
import queue
import random
import re
import struct
import sys
import tempfile
import threading
import time

# Operands are local user input. Support decimal values beyond CPython's
# default decimal-conversion threshold as well as Python's full integer range.
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)


def _gif_palette(colors):
    """Return a padded GIF global color table and its bit depth."""
    if not 1 <= len(colors) <= 256:
        raise ValueError("A GIF needs a palette with 1 to 256 colors.")
    table = bytearray()
    for color in colors:
        if isinstance(color, str):
            color = bytes.fromhex(color.removeprefix("#"))
        if len(color) != 3:
            raise ValueError("Each palette color needs three RGB components.")
        table.extend(color)
    depth = max(1, (len(colors) - 1).bit_length())
    table.extend(bytes((1 << depth) * 3 - len(table)))
    return table, depth


def _gif_change_rectangle(previous, current, width, height):
    """Return the smallest rectangle needed to update the preceding image."""
    if previous is None:
        return 0, 0, width, height, current
    left, right, top, bottom = width, -1, height, -1
    for row in range(height):
        start = row * width
        end = start + width
        old, new = previous[start:end], current[start:end]
        if old == new:
            continue
        top = min(top, row)
        bottom = row
        x = 0
        while x < left and old[x] == new[x]:
            x += 1
        left = min(left, x)
        x = width - 1
        while x > right and old[x] == new[x]:
            x -= 1
        right = max(right, x)
    if bottom < top:
        return 0, 0, 1, 1, current[:1]
    crop = b"".join(
        current[row * width + left:row * width + right + 1]
        for row in range(top, bottom + 1)
    )
    return left, top, right - left + 1, bottom - top + 1, crop


def _gif_lzw(pixels, minimum_bits):
    """Encode the palette indices as GIF's little-endian, variable-width LZW."""
    clear = 1 << minimum_bits
    stop = clear + 1
    next_code = stop + 1
    code_bits = minimum_bits + 1
    dictionary = {}
    output = bytearray()
    buffer = 0
    bits = 0

    def emit(code):
        nonlocal buffer, bits
        buffer |= code << bits
        bits += code_bits
        while bits >= 8:
            output.append(buffer & 255)
            buffer >>= 8
            bits -= 8

    emit(clear)
    prefix = pixels[0]
    for color in memoryview(pixels)[1:]:
        pair = (prefix << 8) | color
        known = dictionary.get(pair)
        if known is not None:
            prefix = known
            continue
        emit(prefix)
        if next_code == 1 << code_bits and code_bits < 12:
            code_bits += 1
        if next_code < 4096:
            dictionary[pair] = next_code
            next_code += 1
        else:
            emit(clear)
            dictionary.clear()
            code_bits = minimum_bits + 1
            next_code = stop + 1
        prefix = color
    emit(prefix)
    if next_code == 1 << code_bits and code_bits < 12:
        code_bits += 1
    emit(stop)
    if bits:
        output.append(buffer)
    return output


def _gif_write_blocks(stream, data):
    """Write one GIF data sub-block sequence, including the terminator."""
    for offset in range(0, len(data), 255):
        block = data[offset:offset + 255]
        stream.write(bytes([len(block)]))
        stream.write(block)
    stream.write(b"\x00")


def export_gif(path, start, width, height, palette, render_frame, progress=None, format_value=str):
    """Write a single-play, 180-second GIF showing start through start + 120."""
    if not 1 <= width <= 65535 or not 1 <= height <= 65535:
        raise ValueError("GIF dimensions must be between 1 and 65535 pixels.")
    table, depth = _gif_palette(palette)
    minimum_bits = max(2, depth)
    total = 121
    duration_cs = 18000
    target = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".gif", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(b"GIF89a")
            stream.write(struct.pack("<HHBBB", width, height, 0xF0 | (depth - 1), 0, 0))
            stream.write(table)
            previous = None
            for step in range(total):
                pixels = bytes(render_frame(start + step, step))
                if len(pixels) != width * height:
                    raise ValueError("Rendered frame size differs from GIF dimensions.")
                if max(pixels) >= len(palette):
                    raise ValueError("Rendered frame contains a color outside the GIF palette.")
                x, y, w, h, crop = _gif_change_rectangle(previous, pixels, width, height)
                previous = pixels
                stream.write(b"\x21\xfe")
                _gif_write_blocks(stream, format_value(start + step).encode("ascii"))
                delay = ((step + 1) * duration_cs // total) - (step * duration_cs // total)
                stream.write(b"\x21\xf9\x04\x04" + struct.pack("<H", delay) + b"\x00\x00")
                stream.write(b"\x2c" + struct.pack("<HHHHB", x, y, w, h, 0))
                stream.write(bytes([minimum_bits]))
                encoded = _gif_lzw(crop, minimum_bits)
                _gif_write_blocks(stream, encoded)
                if progress:
                    progress(step + 1, total)
            stream.write(b"\x3b")
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# Crisp 5x7 ASCII bitmap glyphs covering all 32 printable special ASCII symbols,
# plus digits and uppercase letters for gallery captions/telemetry.
_ASCII_GLYPHS = {
    "0": ".###./#...#/#..##/#.#.#/##..#/#...#/.###.",
    "1": "..#../.##../..#../..#../..#../..#../.###.",
    "2": ".###./#...#/....#/...#./..#../.#.../#####",
    "3": "####./....#/....#/.###./....#/....#/####.",
    "4": "...#./..##./.#.#./#..#./#####/...#./...#.",
    "5": "#####/#..../#..../####./....#/....#/####.",
    "6": ".###./#..../#..../####./#...#/#...#/.###.",
    "7": "#####/....#/...#./...#./..#../..#../..#..",
    "8": ".###./#...#/#...#/.###./#...#/#...#/.###.",
    "9": ".###./#...#/#...#/.####/....#/....#/.###.",
    "!": "..#../..#../..#../..#../..#../...../..#..",
    '"': ".#.#./.#.#./...../...../...../...../.....",
    "#": ".#.#./#####/.#.#./.#.#./#####/.#.#./.....",
    "$": "..#../.####/#.#../.###./..#.#/####./..#..",
    "%": "##..#/##.#./..#../..#../.#.##/#..##/.....",
    "&": ".##../#..#./#..#./.##../#.#.#/#..#./.##.#",
    "'": "..#../..#../.#.../...../...../...../.....",
    "(": "...#./..#../.#.../.#.../.#.../..#../...#.",
    ")": ".#.../..#../...#./...#./...#./..#../.#...",
    "*": "...../#.#.#/.###./#####/.###./#.#.#/.....",
    "+": "...../..#../..#../#####/..#../..#../.....",
    ",": "...../...../...../...../...../..#../.#...",
    "-": "...../...../...../#####/...../...../.....",
    ".": "...../...../...../...../...../.##../.##..",
    "/": "....#/....#/...#./..#../.#.../#..../#....",
    ":": "...../..#../..#../...../..#../..#../.....",
    ";": "...../..#../..#../...../..#../..#../.#...",
    "<": "...#./..#../.#.../#..../.#.../..#../...#.",
    "=": "...../...../#####/...../#####/...../.....",
    ">": ".#.../..#../...#./....#/...#./..#../.#...",
    "?": ".###./#...#/....#/...#./..#../...../..#..",
    "@": ".###./#...#/#.###/#.#.#/#.###/#..../.###.",
    "[": ".###./.#.../.#.../.#.../.#.../.#.../.###.",
    "\\": "#..../#..../.#.../..#../...#./....#/....#",
    "]": ".###./...#./...#./...#./...#./...#./.###.",
    "^": "..#../.#.#./#...#/...../...../...../.....",
    "_": "...../...../...../...../...../...../#####",
    "`": ".#.../..#../...../...../...../...../.....",
    "{": "..##./.#.../.#.../#..../.#.../.#.../..##.",
    "|": "..#../..#../..#../..#../..#../..#../..#..",
    "}": ".##../...#./...#./....#/...#./...#./.##..",
    "~": "...../...../.##.#/#..#./...../...../.....",
    " ": "...../...../...../...../...../...../.....",
}

for _ch, _pat in [
    ("A", ".###./#...#/#...#/#####/#...#/#...#/#...#"),
    ("B", "####./#...#/#...#/####./#...#/#...#/####."),
    ("C", ".####/#..../#..../#..../#..../#..../.####"),
    ("D", "####./#...#/#...#/#...#/#...#/#...#/####."),
    ("E", "#####/#..../#..../####./#..../#..../#####"),
    ("F", "#####/#..../#..../####./#..../#..../#...."),
    ("G", ".####/#..../#..../#.###/#...#/#...#/.###."),
    ("H", "#...#/#...#/#...#/#####/#...#/#...#/#...#"),
    ("I", ".###./..#../..#../..#../..#../..#../.###."),
    ("J", "..###/...#./...#./...#./...#./#..#./.##.."),
    ("K", "#...#/#..#./#.#../##.../#.#../#..#./#...#"),
    ("L", "#..../#..../#..../#..../#..../#..../#####"),
    ("M", "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#"),
    ("N", "#...#/##..#/##..#/#.#.#/#..##/#..##/#...#"),
    ("O", ".###./#...#/#...#/#...#/#...#/#...#/.###."),
    ("P", "####./#...#/#...#/####./#..../#..../#...."),
    ("Q", ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#"),
    ("R", "####./#...#/#...#/####./#.#../#..#./#...#"),
    ("S", ".####/#..../#..../.###./....#/....#/####."),
    ("T", "#####/..#../..#../..#../..#../..#../..#.."),
    ("U", "#...#/#...#/#...#/#...#/#...#/#...#/.###."),
    ("V", "#...#/#...#/#...#/#...#/.#.#./.#.#./..#.."),
    ("W", "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#"),
    ("X", "#...#/#...#/.#.#./..#../.#.#./#...#/#...#"),
    ("Y", "#...#/#...#/.#.#./..#../..#../..#../..#.."),
    ("Z", "#####/....#/...#./..#../.#.../#..../#####"),
]:
    _ASCII_GLYPHS[_ch] = _pat

_BAYER_4X4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)


@lru_cache(maxsize=2048)
def _ascii_bitmap(character, height, bold=False, mono=True):
    """Return glyph width and marked pixel coordinates for an ASCII character."""
    ch = character if character in _ASCII_GLYPHS else character.upper()
    rows = _ASCII_GLYPHS.get(ch, _ASCII_GLYPHS["?"]).split("/")
    ink = [i for i in range(5) if any(row[i] == "#" for row in rows)]
    if not ink:
        w = max(2, round(height * (5 if mono else 3) / 7))
        return w, ()
    left, right = (0, 4) if mono else (ink[0], ink[-1])
    cols = right - left + 1
    w = max(2, round(height * cols / 7))
    thick = max(1, round(height / 13)) if bold else max(1, round(height / 24))
    coords = []
    for y in range(height):
        src_r = rows[min(6, int((y + 0.5) * 7 / height))]
        for x in range(w):
            src_c = min(right, left + int((x + 0.5) * cols / w))
            if src_r[src_c] == "#":
                for dy in range(thick):
                    for dx in range(thick):
                        coords.append((x + dx, y + dy))
    return w + (thick - 1), tuple(coords)


class RasterSurface:
    """Indexed-color canvas rendering crisp special-ASCII art for GIF export."""

    def __init__(self, width, height, palette, bg, pixels=None):
        self.width = width
        self.height = height
        self._palette = palette
        self._colors = {color.lower(): index for index, color in enumerate(palette)}
        if pixels is not None:
            self.pixels = bytearray(pixels)
        else:
            self.pixels = bytearray([self._color(bg)]) * (width * height)

    def clone(self):
        return RasterSurface(self.width, self.height, self._palette, self._palette[0], self.pixels)

    def _color(self, color):
        return self._colors[color.lower()]

    def _put(self, x, y, index):
        if 0 <= x < self.width and 0 <= y < self.height:
            self.pixels[y * self.width + x] = index

    def fill_vignette(self, cx, cy, max_r, stops):
        """Fill the surface with a 4x4 Bayer-dithered radial gradient."""
        indices = [self._color(c) for c in stops]
        n_seg = len(indices) - 1
        inv_r = 1.0 / max(1.0, max_r)
        w = self.width
        pixels = self.pixels
        for y in range(self.height):
            dy = y - cy
            dy2 = dy * dy
            bayer_row = _BAYER_4X4[y & 3]
            row_off = y * w
            for x in range(w):
                dx = x - cx
                t = math.sqrt(dx * dx + dy2) * inv_r
                if t >= 1.0:
                    pixels[row_off + x] = indices[-1]
                    continue
                pos = t * n_seg
                seg = int(pos)
                frac = pos - seg
                threshold = (bayer_row[x & 3] + 0.5) / 16.0
                pixels[row_off + x] = indices[seg + 1] if frac > threshold else indices[seg]

    def line(self, x1, y1, x2, y2, color, width=1):
        idx = self._color(color)
        steps = max(1, int(math.hypot(x2 - x1, y2 - y1) * 1.4))
        for i in range(steps + 1):
            t = i / steps
            px = round(x1 + (x2 - x1) * t)
            py = round(y1 + (y2 - y1) * t)
            for dy in range(-width // 2, width // 2 + 1):
                for dx in range(-width // 2, width // 2 + 1):
                    self._put(px + dx, py + dy, idx)

    def dotted_line(self, x1, y1, x2, y2, color, spacing=6):
        idx = self._color(color)
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist / max(2, spacing)))
        for i in range(1, steps):
            t = i / steps
            self._put(round(x1 + (x2 - x1) * t), round(y1 + (y2 - y1) * t), idx)

    def ascii_char(self, x, y, char, size, color, bold=False, mono=True):
        height = max(4, round(size))
        idx = self._color(color)
        gw, pts = _ascii_bitmap(str(char)[0], height, bold=bold, mono=mono)
        ox = round(x - gw / 2)
        oy = round(y - height / 2)
        for dx, dy in pts:
            self._put(ox + dx, oy + dy, idx)

    def text_width(self, text, size, bold=False, mono=True):
        height = max(4, round(size))
        gap = max(1, round(height / 6))
        return sum(_ascii_bitmap(ch, height, bold=bold, mono=mono)[0] + gap for ch in str(text)) - gap

    def label(self, x, y, text, size, color, anchor="center", bold=False, mono=False):
        height = max(4, round(size))
        idx = self._color(color)
        text = str(text)
        glyphs = [_ascii_bitmap(ch, height, bold=bold, mono=mono) for ch in text]
        gap = max(1, round(height / 6))
        total_w = sum(gw + gap for gw, _ in glyphs) - gap
        if anchor == "w":
            left = round(x)
        elif anchor == "e":
            left = round(x - total_w)
        else:
            left = round(x - total_w / 2)
        if anchor == "n":
            top = round(y)
        elif anchor == "s":
            top = round(y - height)
        else:
            top = round(y - height / 2)
        cursor = left
        for gw, pts in glyphs:
            for dx, dy in pts:
                self._put(cursor + dx, top + dy, idx)
            cursor += gw + gap


# UI chrome palette (warm archival shell around the active art canvas).
CREAM = "#F9F7F0"
CREAM_ALT = "#F2EFE4"
WHITE = "#FFFFFF"
INK = "#191A1F"
MUTED = "#595B64"
RULE = "#DFDBD0"
FIELD = "#FCFBF7"
VIOLET = "#5742CF"
VIOLET_LIGHT = "#EFEDFE"

# Pure special-ASCII encoding for digits 0-9, negative sign, empty cell, and selection.
# Ordered by visual density from delicate (~) to ornate (@); zero alphanumerics.
DIGIT_ASCII = ("~", ":", ";", "+", "=", "^", "%", "&", "#", "@")
SIGN_ASCII = "-"
EMPTY_ASCII = "."
SELECTED_ASCII = "*"
HALO_ASCII = (".", ":", "-", "+", "~", "*", "+", "-", ":")
DUST_ASCII = (".", ",", "`", "'", ":")
PULSE_ASCII = ("*", "+", ":", "~")


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    bg_stops: tuple          # 4 radial vignette stops (center -> outer)
    frame: str               # primary ASCII border & rules
    frame_accent: str        # corner filigree & highlights
    dust: str                # subtle ambient ASCII starfield
    spine: str               # dotted constellation filament
    halo: str                # rotating outer astrolabe ring
    ink: str                 # high-contrast value & title text
    muted: str               # secondary telemetry text
    highlight: str           # carry-wave burst & active flash
    empty: str               # unused cell symbol color
    sign: str                # negative sign symbol color
    digits: tuple            # 10 harmonious colors for DIGIT_ASCII[0..9]

    @property
    def bg(self):
        return self.bg_stops[-1]

    @property
    def palette(self):
        return list(dict.fromkeys((
            *self.bg_stops, self.frame, self.frame_accent, self.dust,
            self.spine, self.halo, self.ink, self.muted, self.highlight,
            self.empty, self.sign, *self.digits,
        )))


THEMES = {
    "obsidian": Theme(
        key="obsidian",
        name="OBSIDIAN OBSERVATORY",
        bg_stops=("#171C2E", "#121624", "#0C0F1A", "#080A12"),
        frame="#2C3552",
        frame_accent="#E8C574",
        dust="#232A42",
        spine="#2A385C",
        halo="#6B7EA8",
        ink="#F4F1E8",
        muted="#8C96B0",
        highlight="#FFF2B2",
        empty="#3A4461",
        sign="#FF5C8A",
        digits=(
            "#5CE1E6", "#38BDF8", "#60A5FA", "#818CF8", "#A78BFA",
            "#F472B6", "#FB7185", "#FB923C", "#FBBF24", "#34D399",
        ),
    ),
    "ivory": Theme(
        key="ivory",
        name="IVORY ATELIER",
        bg_stops=("#FFFDF7", "#FAF6EB", "#F4EFE0", "#ECE5D2"),
        frame="#C9BFA8",
        frame_accent="#9B4D2B",
        dust="#D8D0BC",
        spine="#D4CBB5",
        halo="#948B76",
        ink="#1C1B18",
        muted="#6E685B",
        highlight="#C83E2B",
        empty="#B9B09C",
        sign="#B81D56",
        digits=(
            "#2B59C3", "#1971C2", "#0C8599", "#2B8A3E", "#66A80F",
            "#C97A00", "#D9480F", "#C2255C", "#6741D9", "#343A40",
        ),
    ),
    "aether": Theme(
        key="aether",
        name="AETHER BLUEPRINT",
        bg_stops=("#122B4A", "#0E223C", "#0A192E", "#071121"),
        frame="#2A5480",
        frame_accent="#7CE8FF",
        dust="#1C3A5C",
        spine="#214B75",
        halo="#63B3ED",
        ink="#EBF8FF",
        muted="#7FA6C9",
        highlight="#FFFFFF",
        empty="#345E85",
        sign="#FF6B9D",
        digits=(
            "#7CE8FF", "#4FD1C5", "#68D391", "#B7F46E", "#F6E05E",
            "#F6AD55", "#FC8181", "#F687B3", "#B794F4", "#90CDF4",
        ),
    ),
    "verdigris": Theme(
        key="verdigris",
        name="VERDIGRIS MANUSCRIPT",
        bg_stops=("#152B25", "#10221D", "#0C1A16", "#08120F"),
        frame="#2E5448",
        frame_accent="#D9B36C",
        dust="#213D34",
        spine="#264D41",
        halo="#6CA391",
        ink="#F0EFE6",
        muted="#82A397",
        highlight="#FCE7A2",
        empty="#36594D",
        sign="#F06595",
        digits=(
            "#63E6BE", "#38D9A9", "#20C997", "#74C0FC", "#A5D8FF",
            "#FFD43B", "#FFA94D", "#FF8787", "#DA77F2", "#E9ECEF",
        ),
    ),
    "lacquer": Theme(
        key="lacquer",
        name="CRIMSON LACQUER",
        bg_stops=("#2B161B", "#211015", "#180B0F", "#11070A"),
        frame="#5C2D36",
        frame_accent="#E5B869",
        dust="#3D1E25",
        spine="#522630",
        halo="#B06E78",
        ink="#FAF0E6",
        muted="#B0898E",
        highlight="#FFE6A7",
        empty="#613B42",
        sign="#FF4D6D",
        digits=(
            "#FFADAD", "#FFD6A5", "#FDFFB6", "#CAFFBF", "#9BF6FF",
            "#A0C4FF", "#BDB2FF", "#FFC6FF", "#F4A261", "#E76F51",
        ),
    ),
    "solaris": Theme(
        key="solaris",
        name="SOLARIS AMBER",
        bg_stops=("#2B1F14", "#21170E", "#18100A", "#100B06"),
        frame="#5E432A",
        frame_accent="#F5C065",
        dust="#3D2B1B",
        spine="#543A22",
        halo="#B88E5A",
        ink="#FDF5E6",
        muted="#B59978",
        highlight="#FFF3C4",
        empty="#634A32",
        sign="#FF595E",
        digits=(
            "#FFCA3A", "#FF924C", "#FF595E", "#F15BB5", "#9B5DE5",
            "#00BBF9", "#00F5D4", "#8AC926", "#F9C74F", "#F8F9FA",
        ),
    ),
}

LAYOUTS = {
    "phyllotaxis": "PHYLLOTAXIS",
    "astrolabe": "ASTROLABE",
    "mandala": "MANDALA",
    "vortex": "VORTEX",
    "constellation": "CONSTELLATION",
}


@dataclass(frozen=True)
class SessionStyle:
    theme_key: str
    layout_key: str
    seed: int

    @property
    def theme(self):
        return THEMES[self.theme_key]

    @property
    def layout_name(self):
        return LAYOUTS[self.layout_key]

    @classmethod
    def random_session(cls, theme_key=None, layout_key=None, seed=None):
        sys_rng = random.SystemRandom()
        return cls(
            theme_key=theme_key or sys_rng.choice(tuple(THEMES.keys())),
            layout_key=layout_key or sys_rng.choice(tuple(LAYOUTS.keys())),
            seed=seed if seed is not None else sys_rng.randrange(1000, 9_999_999),
        )


DEFAULT_A = "31415926"
DEFAULT_B = "27182818"
DEFAULT_OP = "*"
DEFAULT_N = "64"
LAST_STEP = 120
END_TIMES = [(i * 18000 // 121) / 100 for i in range(122)]


def read_integer(text, field):
    text = text.strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", text):
        raise ValueError(f"{field} needs a signed or unsigned whole number.")
    return int(text.replace(",", ""))


def calculate(a, op, b):
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        if not b:
            raise ValueError("Division by zero has no integer result.")
        magnitude = abs(a) // abs(b)
        return -magnitude if (a < 0) != (b < 0) else magnitude
    raise ValueError("Choose +, -, * or /.")


@dataclass(frozen=True)
class Sequence:
    start: int
    cells: int
    minimum: int

    @classmethod
    def from_inputs(cls, first, operator, second, minimum):
        a = read_integer(first, "First integer")
        b = read_integer(second, "Second integer")
        try:
            n = int(minimum.strip()) if minimum.strip() else 1
        except ValueError:
            raise ValueError("Minimum cells needs a positive whole number.") from None
        if not 1 <= n <= 1_000_000:
            raise ValueError("Choose a cell minimum between 1 and 1,000,000.")
        start = calculate(a, operator, b)
        needed = max(len(str(start)), len(str(start + LAST_STEP)))
        return cls(start, max(n, needed), n)


def cell_symbol(decimal, index):
    """Little-endian decimal; '-' occupies the cell after the highest digit."""
    return decimal[-index - 1] if index < len(decimal) else ""


def symbol_encoding(symbol, theme):
    """Return (special_ascii_char, color_hex) for a digit, sign, or empty cell."""
    if symbol == "-":
        return SIGN_ASCII, theme.sign
    if symbol:
        d = int(symbol)
        return DIGIT_ASCII[d], theme.digits[d]
    return EMPTY_ASCII, theme.empty


def compact(text, maximum):
    if len(text) <= maximum:
        return text
    left = max(2, (maximum - 3) // 2)
    return text[:left] + "..." + text[-(maximum - 3 - left):]


def generate_point_cloud(cx, cy, radius, count, layout_key, seed_key):
    """Generate a circular 2D point cloud using a session-unique topology."""
    rng = random.Random(seed_key)
    phase = rng.uniform(0.0, math.tau)
    points = []
    if count <= 0:
        return points

    if layout_key == "phyllotaxis":
        golden = math.pi * (3.0 - math.sqrt(5.0))
        for i in range(count):
            r = radius * math.sqrt((i + 0.5) / count)
            theta = phase + i * golden
            points.append((cx + r * math.cos(theta), cy + r * math.sin(theta)))
    elif layout_key == "astrolabe":
        rings = max(2, round(math.sqrt(count / 2.6)))
        placed = 0
        for ring in range(rings):
            ring_frac = (ring + 0.65) / rings
            r = radius * ring_frac
            remaining = count - placed
            slots = remaining if ring == rings - 1 else max(
                4, round(remaining * (ring + 1) / sum(range(ring + 1, rings + 1)))
            )
            ring_offset = phase + ring * 0.45
            for s in range(slots):
                if placed >= count:
                    break
                theta = ring_offset + math.tau * s / max(1, slots)
                points.append((cx + r * math.cos(theta), cy + r * math.sin(theta)))
                placed += 1
    elif layout_key == "mandala":
        petals = rng.choice((5, 6, 7, 8))
        for i in range(count):
            u = (i + 0.5) / count
            theta = phase + i * 2.399963229728653
            petal_mod = 0.72 + 0.28 * abs(math.cos(petals * theta * 0.5))
            r = radius * math.sqrt(u) * petal_mod
            points.append((cx + r * math.cos(theta), cy + r * math.sin(theta)))
    elif layout_key == "vortex":
        arms = rng.choice((3, 4, 5))
        for i in range(count):
            u = (i + 0.5) / count
            arm = i % arms
            r = radius * (0.12 + 0.88 * math.sqrt(u))
            swirl = 2.6 * math.sqrt(u)
            jitter = rng.uniform(-0.18, 0.18) * (1.0 - 0.45 * u)
            theta = phase + (math.tau * arm / arms) + swirl + jitter
            points.append((cx + r * math.cos(theta), cy + r * math.sin(theta)))
    else:  # constellation (hexagonal sacred lattice clipped to circle)
        spacing = max(10.0, radius * 1.72 / max(1.0, math.sqrt(count)))
        candidates = []
        row_h = spacing * 0.8660254
        lim = int(radius / spacing) + 3
        for gy in range(-lim, lim + 1):
            for gx in range(-lim, lim + 1):
                ox = (gx + (0.5 if gy % 2 else 0.0)) * spacing
                oy = gy * row_h
                d = math.hypot(ox, oy)
                if d <= radius * 0.98:
                    # Rotate gently by session phase.
                    rx = ox * math.cos(phase) - oy * math.sin(phase)
                    ry = ox * math.sin(phase) + oy * math.cos(phase)
                    candidates.append((d, math.atan2(ry, rx), cx + rx, cy + ry))
        candidates.sort(key=lambda item: (round(item[0], 2), item[1]))
        for _, _, px, py in candidates[:count]:
            points.append((px, py))
        while len(points) < count:
            r = radius * math.sqrt(rng.random())
            theta = rng.uniform(0.0, math.tau)
            points.append((cx + r * math.cos(theta), cy + r * math.sin(theta)))

    return points


def draw_special_ascii_halo(surface, cx, cy, radius, step, theme):
    """Draw a rotating outer astrolabe ring composed exclusively of special ASCII symbols."""
    ring_count = 36
    base_angle = step * (math.tau / 121.0)
    for i in range(ring_count):
        theta = base_angle + (math.tau * i / ring_count)
        px = cx + radius * math.cos(theta)
        py = cy + radius * math.sin(theta)
        sym = HALO_ASCII[i % len(HALO_ASCII)]
        col = theme.frame_accent if i % 9 == 0 else theme.halo
        surface.ascii_char(px, py, sym, 10, col, bold=(i % 9 == 0), mono=True)


def draw_ascii_gallery_frame(surface, w, h, cx, cy, ring_r, theme, seed_key):
    """Pre-render static special-ASCII border, corner filigree, and ambient starfield."""
    rng = random.Random(f"dust:{seed_key}")
    # Ambient special-ASCII starfield outside the central medallion.
    for _ in range(110):
        sx = rng.uniform(28, w - 28)
        sy = rng.uniform(62, h - 78)
        if math.hypot(sx - cx, sy - cy) > ring_r + 22:
            sym = DUST_ASCII[rng.randrange(len(DUST_ASCII))]
            surface.ascii_char(sx, sy, sym, 8, theme.dust, bold=False, mono=True)

    # Outer double-ruled ASCII frame built purely from special symbols.
    pad_x, pad_y = 18, 16
    top_y, bot_y = pad_y, h - pad_y
    left_x, right_x = pad_x, w - pad_x
    for x in range(left_x + 28, right_x - 24, 14):
        sym = "=" if ((x // 14) % 4 == 0) else "-"
        surface.ascii_char(x, top_y, sym, 9, theme.frame, mono=True)
        surface.ascii_char(x, bot_y, sym, 9, theme.frame, mono=True)
    for y in range(top_y + 24, bot_y - 20, 14):
        sym = ":" if ((y // 14) % 3 == 0) else "|"
        surface.ascii_char(left_x, y, sym, 9, theme.frame, mono=True)
        surface.ascii_char(right_x, y, sym, 9, theme.frame, mono=True)

    # Ornate special-ASCII corner medallions.
    for (fx, fy, diag) in (
        (left_x, top_y, "/"),
        (right_x, top_y, "\\"),
        (left_x, bot_y, "\\"),
        (right_x, bot_y, "/"),
    ):
        surface.ascii_char(fx, fy, "+", 11, theme.frame_accent, bold=True, mono=True)
        dx = 12 if fx == left_x else -12
        dy = 12 if fy == top_y else -12
        surface.ascii_char(fx + dx, fy, "=", 9, theme.frame_accent, mono=True)
        surface.ascii_char(fx, fy + dy, ":", 9, theme.frame_accent, mono=True)
        surface.ascii_char(fx + dx, fy + dy, diag, 8, theme.frame, mono=True)

    # Subtle cardinal compass markers around the medallion.
    compass_r = ring_r + 16
    for (ang, sym) in ((0.0, ">"), (math.pi * 0.5, "v"), (math.pi, "<"), (math.pi * 1.5, "^")):
        # Use pure special ASCII for all four compass points (replace 'v' with '~').
        marker = "~" if sym == "v" else sym
        surface.ascii_char(
            cx + compass_r * math.cos(ang),
            cy + compass_r * math.sin(ang),
            marker, 10, theme.frame_accent, bold=True, mono=True,
        )


def draw_register(surface, x, y, w, h, value, step, cells, style, selected=None, prev_value=None):
    """Render the encoded value as a special-ASCII-only 2D point cloud."""
    theme = style.theme
    cx, cy = x + w / 2, y + h / 2
    margin_x = max(20, w * 0.05)
    margin_y = max(18, h * 0.06)
    cloud_r = max(26.0, min(w, h) * 0.33)
    halo_r = cloud_r + max(16.0, min(w, h) * 0.045)

    # Special-ASCII corner brackets inside the canvas.
    for (bx, by, ch) in (
        (x + margin_x, y + margin_y, "+"),
        (x + w - margin_x, y + margin_y, "+"),
        (x + margin_x, y + h - margin_y, "+"),
        (x + w - margin_x, y + h - margin_y, "+"),
    ):
        surface.ascii_char(bx, by, ch, 10, theme.frame_accent, bold=True, mono=True)

    # Rotating outer special-ASCII astrolabe halo.
    draw_special_ascii_halo(surface, cx, cy, halo_r, step, theme)

    visible_cells = min(cells, max(120, int((w * h) / 150)))
    if cells <= visible_cells:
        indices = list(range(cells))
    else:
        indices = sorted({slot * cells // visible_cells for slot in range(visible_cells)} |
                         {len(str(value)) - 1} | ({selected} if selected is not None else set()))

    coords = generate_point_cloud(
        cx, cy, cloud_r, len(indices), style.layout_key,
        f"{cells}:{style.seed}:{style.layout_key}",
    )
    decimal = str(value)
    prev_decimal = str(prev_value) if prev_value is not None else None
    char_size = max(10, min(17, int(min(w, h) / 29)))

    # Subtle constellation spine linking consecutive active digit cells.
    active_pts = []
    changed_pts = []
    for idx_pos, cell_idx in enumerate(indices):
        sym = cell_symbol(decimal, cell_idx)
        if sym:
            active_pts.append((cell_idx, coords[idx_pos]))
        if prev_decimal is not None and sym != cell_symbol(prev_decimal, cell_idx):
            changed_pts.append((cell_idx, coords[idx_pos]))

    for i in range(len(active_pts) - 1):
        if active_pts[i + 1][0] == active_pts[i][0] + 1:
            (x1, y1), (x2, y2) = active_pts[i][1], active_pts[i + 1][1]
            surface.dotted_line(x1, y1, x2, y2, theme.spine, spacing=6)

    # Luminous carry-cascade arcs when multiple cells flip on the same step.
    if len(changed_pts) >= 2:
        for i in range(len(changed_pts) - 1):
            (x1, y1), (x2, y2) = changed_pts[i][1], changed_pts[i + 1][1]
            surface.dotted_line(x1, y1, x2, y2, theme.highlight, spacing=4)

    changed_set = {cell_idx for cell_idx, _ in changed_pts}
    hit_points = []
    for idx_pos, cell_idx in enumerate(indices):
        px, py = coords[idx_pos]
        symbol = cell_symbol(decimal, cell_idx)
        ch, color = symbol_encoding(symbol, theme)
        is_selected = (selected == cell_idx)
        is_changed = (cell_idx in changed_set)

        if is_changed:
            # Special-ASCII pulse burst around cells that changed on this step.
            pulse_sym = PULSE_ASCII[(step + cell_idx) % len(PULSE_ASCII)]
            offset = max(9.0, char_size * 0.72)
            surface.ascii_char(px - offset, py, "(", max(8, char_size - 3), theme.highlight, mono=True)
            surface.ascii_char(px + offset, py, ")", max(8, char_size - 3), theme.highlight, mono=True)
            surface.ascii_char(px, py - offset, pulse_sym, max(7, char_size - 4), theme.frame_accent, mono=True)

        draw_ch = SELECTED_ASCII if is_selected else ch
        draw_col = theme.highlight if is_selected else color
        surface.ascii_char(
            px, py, draw_ch, char_size + (2 if is_changed or is_selected else 0),
            draw_col, bold=bool(symbol) or is_selected or is_changed, mono=True,
        )
        hit_points.append((px, py, cell_idx))

    # Archival telemetry header & special-ASCII progress bar.
    formatted = format(value, ",")
    summary = compact(formatted, 46)
    surface.label(cx, y + margin_y + 4, f"VALUE = {summary}", 11, theme.ink, anchor="n", bold=True, mono=True)

    bar_slots = 18
    filled = round(bar_slots * step / LAST_STEP)
    bar = "[" + "=" * filled + "*" + "-" * (bar_slots - filled) + "]"
    surface.label(
        cx, y + h - margin_y - 4,
        f"{bar}  {step:03d}/120  ::  {cells:,} CELLS",
        10, theme.muted, anchor="s", mono=True,
    )
    return cx, cy, char_size, hit_points


def gif_layout(_cells):
    return 800, 700, 0


def build_gif_base(sequence, style):
    """Pre-render the session-unique dithered gallery canvas and legend once."""
    w, h, _ = gif_layout(sequence.cells)
    theme = style.theme
    base = RasterSurface(w, h, theme.palette, theme.bg)
    cx, cy = w / 2, 344.0
    base.fill_vignette(cx, cy, max(w, h) * 0.62, theme.bg_stops)
    draw_ascii_gallery_frame(base, w, h, cx, cy, min(w - 56, 530) * 0.33 + 22, theme, style.seed)

    # Top archival title banner.
    base.label(38, 38, f"MAP  //  {theme.name}", 11, theme.ink, anchor="w", bold=True, mono=True)
    base.label(
        w - 38, 38, f"{style.layout_name}  ::  #{style.seed % 10000:04d}",
        10, theme.frame_accent, anchor="e", bold=True, mono=True,
    )
    base.line(38, 56, w - 38, 56, theme.frame, 1)

    # Bottom special-ASCII key legend.
    base.line(38, 626, w - 38, 626, theme.frame, 1)
    for d in range(10):
        lx = 44 + d * 58
        base.label(lx, 650, f"{DIGIT_ASCII[d]}={d}", 11, theme.digits[d], anchor="w", bold=True, mono=True)
    base.label(630, 650, f"{SIGN_ASCII}=NEG", 11, theme.sign, anchor="w", bold=True, mono=True)
    base.label(704, 650, f"{EMPTY_ASCII}=EMP", 11, theme.empty, anchor="w", bold=True, mono=True)
    return base


def gif_frame(base, sequence, value, step, style):
    w, _, _ = gif_layout(sequence.cells)
    img = base.clone()
    prev_val = (value - 1) if step > 0 else None
    draw_register(
        img, 28, 62, w - 56, 558, value, step, sequence.cells,
        style=style, prev_value=prev_val,
    )
    return img.pixels


def save_sequence(path, sequence, progress=None, style=None):
    style = style or SessionStyle.random_session()
    width, height, _ = gif_layout(sequence.cells)
    base = build_gif_base(sequence, style)
    export_gif(
        path, sequence.start, width, height, style.theme.palette,
        lambda value, step: gif_frame(base, sequence, value, step, style),
        progress,
    )


class TkSurface:
    def __init__(self, canvas, app):
        self.canvas, self.app = canvas, app

    def line(self, x1, y1, x2, y2, color, width=1):
        self.canvas.create_line(x1, y1, x2, y2, fill=color, width=width)

    def dotted_line(self, x1, y1, x2, y2, color, spacing=6):
        self.canvas.create_line(x1, y1, x2, y2, fill=color, width=1, dash=(2, max(2, spacing - 1)))

    def ascii_char(self, x, y, char, size, color, bold=False, mono=True):
        self.canvas.create_text(
            x, y, text=char, fill=color, anchor="center",
            font=self.app.font(size, bold=bold, mono=mono),
        )

    def text_width(self, text, size, bold=False, mono=True):
        return int(self.canvas.tk.call("font", "measure", self.app.font(size, bold, mono), text))

    def label(self, x, y, text, size, color, anchor="center", bold=False, mono=False):
        self.canvas.create_text(
            x, y, text=text, fill=color, anchor=anchor,
            font=self.app.font(size, bold, mono),
        )


class OrbitApp:
    def __init__(self, root, sequence, first, op, second, n, style=None):
        import tkinter as tk
        from tkinter import font as tkfont

        self.root = root
        self.sequence = sequence
        self.style = style or SessionStyle.random_session()
        self.step = 0
        self.selected = None
        self.playing = False
        self.position = 0.0
        self.timer = None
        self.pending_draw = None
        self.export_thread = None
        self.export_queue = queue.Queue()
        self.export_poll = None
        self.export_cancel = None
        self.cloud_geometry = None
        self.guide = None
        self.op = tk.StringVar(root, op)
        self.first = tk.StringVar(root, first)
        self.second = tk.StringVar(root, second)
        self.minimum = tk.StringVar(root, n)
        self.result = tk.StringVar(root, format(sequence.start, ","))
        self.message = tk.StringVar(root)
        self.instruction = tk.StringVar(root, "")
        self.elapsed = tk.StringVar(root, "0:00 / 3:00")
        self.export_caption = tk.StringVar(root, "Export GIF")
        families = set(tkfont.families(root))
        self.sans = next((s for s in ("Inter", "Adwaita Sans", "Segoe UI", "Helvetica Neue",
                                     "Liberation Sans", "Arial") if s in families), "TkDefaultFont")
        self.mono = next((s for s in ("JetBrains Mono", "Adwaita Mono", "Cascadia Mono",
                                     "Menlo", "Liberation Mono", "Courier New") if s in families), "Courier")
        root.title("Map")
        root.configure(bg=CREAM)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1140, sw-28)}x{min(820, sh-65)}")
        root.minsize(min(820, sw-28), min(520, sh-65))
        self.add_icon()
        container = tk.Frame(root, bg=CREAM)
        container.pack(fill="both", expand=True, padx=24, pady=(19, 20))
        header = tk.Frame(container, bg=CREAM)
        header.pack(fill="x", pady=(0, 17))
        self.mark = tk.Canvas(header, width=46, height=46, bg=CREAM, highlightthickness=0)
        self.mark.pack(side="left", padx=(0, 13))
        self.draw_mark(self.mark)
        titles = tk.Frame(header, bg=CREAM)
        titles.pack(side="left")
        self.label(titles, "Map", 27, bold=True, bg=CREAM).pack(anchor="w")
        self.label(titles, "Special-ASCII point-cloud big integer sequencer", 13, color=MUTED, bg=CREAM).pack(anchor="w")
        self.button(header, "Encoding guide", self.open_guide, bg=WHITE,
                    fg=INK, outline=RULE).pack(side="right")
        self.button(header, "Restyle session", self.restyle_session, bg=VIOLET_LIGHT,
                    fg=VIOLET, outline=VIOLET).pack(side="right", padx=(0, 8))
        body = tk.Frame(container, bg=CREAM)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0)
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=CREAM)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        self.build_board(left)
        self.build_timeline(left)
        self.build_sidebar(body)
        for variable in (self.first, self.second, self.minimum, self.op):
            variable.trace_add("write", self.edited)
        root.bind("<Return>", lambda event: self.commit() if isinstance(event.widget, tk.Entry) else None)
        root.bind("<space>", self.space_key)
        root.bind("<Left>", lambda event: self.arrow_key(event, -1))
        root.bind("<Right>", lambda event: self.arrow_key(event, 1))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.apply_theme_to_board()
        self.refresh()
        self.set_notice(self.size_notice())

    def font(self, size, bold=False, mono=False):
        return (self.mono if mono else self.sans, -size, "bold" if bold else "normal")

    def add_icon(self):
        import tkinter as tk

        theme = self.style.theme
        size = 32
        icon = tk.PhotoImage(width=size, height=size)
        for y in range(size):
            row = []
            for x in range(size):
                d2 = ((x - 16) / 10.0) ** 2 + ((y - 16) / 10.0) ** 2
                if d2 <= 1.0 and (x + y) % 2 == 0:
                    row.append(theme.digits[(x + y) % 10])
                else:
                    row.append(theme.bg)
            icon.put("{" + " ".join(row) + "}", to=(0, y))
        self.icon = icon
        self.root.iconphoto(True, icon)

    def draw_mark(self, c):
        theme = self.style.theme
        c.delete("all")
        c.create_rectangle(2, 2, 44, 44, fill=theme.bg, outline=theme.frame_accent, width=1)
        for idx, angle_deg in enumerate(range(0, 360, 51)):
            rad = math.radians(angle_deg)
            dx = 11.0 * math.cos(rad)
            dy = 11.0 * math.sin(rad)
            c.create_text(
                23 + dx, 23 + dy, text=DIGIT_ASCII[idx], fill=theme.digits[idx],
                font=self.font(10, True, True),
            )

    def label(self, parent, text, size=14, color=INK, bg=WHITE, bold=False, mono=False, **kw):
        import tkinter as tk
        return tk.Label(parent, text=text, bg=bg, fg=color, font=self.font(size, bold, mono),
                        padx=0, pady=0, bd=0, **kw)

    def button(self, parent, text, command, bg=WHITE, fg=INK, outline=None, **kw):
        import tkinter as tk
        options = dict(text=text, command=command, bg=bg, fg=fg,
                       activebackground=VIOLET_LIGHT if bg != VIOLET else "#4934BA",
                       activeforeground=fg, disabledforeground=MUTED, relief="flat", bd=0,
                       highlightthickness=1, highlightbackground=outline or bg, highlightcolor=VIOLET,
                       padx=12, pady=7, font=self.font(13, True), cursor="hand2",
                       takefocus=True)
        options.update(kw)
        return tk.Button(parent, **options)

    def panel(self, parent):
        import tkinter as tk
        return tk.Frame(parent, bg=WHITE, highlightthickness=1, highlightbackground=RULE, bd=0)

    def build_board(self, left):
        import tkinter as tk
        theme = self.style.theme
        self.board_frame = tk.Frame(left, bg=theme.bg, highlightthickness=1, highlightbackground=theme.frame)
        self.board_frame.pack(side="top", fill="both", expand=True)
        self.board_head = tk.Frame(self.board_frame, bg=theme.bg)
        self.board_head.pack(fill="x", padx=22, pady=(16, 0))
        self.board_title = self.label(self.board_head, "", 18, theme.ink, theme.bg, True, True)
        self.board_title.pack(side="left")
        self.cell_count = self.button(
            self.board_head, "", self.jump_to_cell, bg=theme.bg_stops[0], fg=theme.ink,
            outline=theme.frame, activebackground=theme.frame, activeforeground=theme.ink,
            padx=9, pady=4, font=self.font(11, True, True),
        )
        self.cell_count.pack(side="right")
        self.board_sub = self.label(
            self.board_frame, "", 12, theme.muted, theme.bg, textvariable=self.instruction
        )
        self.board_sub.pack(anchor="w", padx=22, pady=(3, 0))
        self.board = tk.Canvas(self.board_frame, width=100, height=100, bg=theme.bg, highlightthickness=0)
        self.board.pack(fill="both", expand=True, padx=6, pady=2)
        self.board.bind("<Configure>", self.schedule_draw)
        self.board.bind("<Button-1>", self.inspect_point)
        self.board.bind("<Motion>", self.hover_point)
        self.legend_wrap = tk.Frame(self.board_frame, bg=theme.bg)
        self.legend_wrap.pack(fill="x", padx=22, pady=(0, 14))
        self.legend_rule = tk.Frame(self.legend_wrap, bg=theme.frame, height=1)
        self.legend_rule.pack(fill="x", pady=(2, 8))
        self.legend_row = tk.Frame(self.legend_wrap, bg=theme.bg)
        self.legend_row.pack(fill="x")
        self.legend_title = self.label(self.legend_row, "SYMBOLS", 10, theme.muted, theme.bg, True, True)
        self.legend_title.pack(side="left", padx=(0, 10))
        self.legend_digits = []
        for digit in range(10):
            lbl = self.label(
                self.legend_row, f"{DIGIT_ASCII[digit]}={digit}", 11,
                theme.digits[digit], theme.bg, True, True,
            )
            lbl.pack(side="left", padx=(0, 8))
            self.legend_digits.append(lbl)
        self.legend_sign = self.label(
            self.legend_row, f"{SIGN_ASCII}=neg", 11, theme.sign, theme.bg, True, True
        )
        self.legend_sign.pack(side="left", padx=(0, 8))
        self.legend_empty = self.label(
            self.legend_row, f"{EMPTY_ASCII}=emp", 11, theme.empty, theme.bg, True, True
        )
        self.legend_empty.pack(side="left")

    def apply_theme_to_board(self):
        theme = self.style.theme
        self.board_frame.configure(bg=theme.bg, highlightbackground=theme.frame)
        self.board_head.configure(bg=theme.bg)
        self.board_title.configure(
            text=f"{theme.name}  //  {self.style.layout_name}",
            fg=theme.ink, bg=theme.bg,
        )
        self.cell_count.configure(
            bg=theme.bg_stops[0], fg=theme.ink, highlightbackground=theme.frame,
            activebackground=theme.frame, activeforeground=theme.ink,
        )
        self.board_sub.configure(fg=theme.muted, bg=theme.bg)
        self.board.configure(bg=theme.bg)
        self.legend_wrap.configure(bg=theme.bg)
        self.legend_rule.configure(bg=theme.frame)
        self.legend_row.configure(bg=theme.bg)
        self.legend_title.configure(fg=theme.muted, bg=theme.bg)
        for digit, lbl in enumerate(self.legend_digits):
            lbl.configure(fg=theme.digits[digit], bg=theme.bg)
        self.legend_sign.configure(fg=theme.sign, bg=theme.bg)
        self.legend_empty.configure(fg=theme.empty, bg=theme.bg)
        self.draw_mark(self.mark)
        self.add_icon()

    def restyle_session(self):
        # Pick a fresh theme/layout/seed distinct from the current theme when possible.
        other_themes = [k for k in THEMES if k != self.style.theme_key]
        other_layouts = [k for k in LAYOUTS if k != self.style.layout_key]
        self.style = SessionStyle.random_session(
            theme_key=random.SystemRandom().choice(other_themes),
            layout_key=random.SystemRandom().choice(other_layouts),
        )
        self.apply_theme_to_board()
        self.refresh()

    def build_timeline(self, left):
        import tkinter as tk
        tray = self.panel(left)
        tray.pack(fill="x", pady=(12, 0))
        top = tk.Frame(tray, bg=WHITE)
        top.pack(fill="x", padx=17, pady=(11, 1))
        self.label(top, "Playback", 15, bold=True).pack(side="left")
        self.label(top, "", 11, MUTED, mono=True, textvariable=self.elapsed).pack(side="right")
        controls = tk.Frame(tray, bg=WHITE)
        controls.pack(fill="x", padx=15, pady=(5, 11))
        self.play_button = self.button(controls, "▶  Play", self.toggle_play, bg=VIOLET_LIGHT,
                                       fg=VIOLET, width=7, padx=2, pady=5)
        self.play_button.pack(side="left", padx=(0, 10))
        self.seek = tk.Canvas(controls, bg=WHITE, highlightthickness=1, highlightcolor=VIOLET,
                              highlightbackground=WHITE, height=26, width=50, takefocus=True,
                              cursor="hand2")
        self.seek.pack(side="left", fill="x", expand=True)
        self.seek.bind("<Configure>", lambda e: self.draw_seek())
        self.seek.bind("<Button-1>", self.scrub)
        self.seek.bind("<B1-Motion>", self.scrub)
        self.button(controls, "‹", lambda: self.nudge(-1), font=self.font(19, True),
                    fg=MUTED, padx=6, pady=0).pack(side="left", padx=(6, 0))
        self.button(controls, "›", lambda: self.nudge(1), font=self.font(19, True),
                    fg=MUTED, padx=6, pady=0).pack(side="left")

    def field_label(self, parent, tag, name):
        import tkinter as tk
        row = tk.Frame(parent, bg=WHITE)
        row.pack(fill="x")
        self.label(row, tag, 11, VIOLET, mono=True, bold=True).pack(side="left", padx=(0, 8))
        self.label(row, name, 13, bold=True).pack(side="left")
        return row

    def build_sidebar(self, body):
        import tkinter as tk
        from tkinter import ttk

        rail = tk.Frame(body, bg=CREAM)
        rail.grid(row=0, column=1, sticky="ns")
        rail.rowconfigure(0, weight=1)
        view = tk.Canvas(rail, width=309, height=1, bg=CREAM, bd=0, highlightthickness=0)
        view.grid(row=0, column=0, sticky="ns")
        scrollbar = ttk.Scrollbar(rail, orient="vertical", command=view.yview)
        view.configure(yscrollcommand=scrollbar.set, yscrollincrement=12)
        side = tk.Frame(view, bg=CREAM)
        side.columnconfigure(0, weight=1)
        view.create_window(0, 0, window=side, anchor="nw", width=309)
        self.build_form(side)
        self.build_output(side)

        def resize(event):
            height = side.winfo_reqheight()
            view.configure(scrollregion=(0, 0, 309, height))
            if height > view.winfo_height():
                scrollbar.grid(row=0, column=1, sticky="ns")
            else:
                scrollbar.grid_remove()
                view.yview_moveto(0)

        def in_sidebar(widget):
            return str(widget).startswith(str(rail) + ".")

        def scroll(event):
            if not in_sidebar(event.widget) or not scrollbar.winfo_ismapped():
                return
            if event.num in (4, 5):
                units = -3 if event.num == 4 else 3
            else:
                units = -max(1, abs(event.delta) // 120) * (1 if event.delta > 0 else -1)
            view.yview_scroll(units, "units")
            return "break"

        def reveal_focus(event):
            if not in_sidebar(event.widget) or not scrollbar.winfo_ismapped():
                return
            top = event.widget.winfo_rooty() - side.winfo_rooty()
            bottom = top + event.widget.winfo_height()
            visible = view.canvasy(0)
            if top < visible:
                view.yview_moveto(max(0, top - 10) / side.winfo_height())
            elif bottom > visible + view.winfo_height():
                view.yview_moveto((bottom + 10 - view.winfo_height()) / side.winfo_height())

        side.bind("<Configure>", resize)
        view.bind("<Configure>", resize)
        for binding in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind(binding, scroll, add="+")
        self.root.bind("<FocusIn>", reveal_focus, add="+")

    def field(self, parent, variable, width=16):
        import tkinter as tk
        frame = tk.Frame(parent, bg=FIELD, highlightthickness=1, highlightbackground=RULE,
                         highlightcolor=VIOLET)
        entry = tk.Entry(frame, textvariable=variable, width=width, bg=FIELD, fg=INK, relief="flat",
                         insertbackground=VIOLET, selectbackground=VIOLET_LIGHT,
                         selectforeground=VIOLET, highlightthickness=0, bd=0,
                         font=self.font(16, mono=True))
        entry.pack(fill="x", padx=9, pady=7)
        entry.bind("<FocusIn>", lambda e: frame.configure(highlightbackground=VIOLET))
        entry.bind("<FocusOut>", lambda e: frame.configure(highlightbackground=RULE))
        return frame

    def build_form(self, side):
        import tkinter as tk
        card = self.panel(side)
        card.grid(row=0, column=0, sticky="ew")
        form = tk.Frame(card, bg=WHITE)
        form.pack(fill="x", padx=18, pady=(15, 13))
        self.label(form, "Expression", 20, bold=True).pack(anchor="w", pady=(0, 13))
        self.field_label(form, "f1", "First integer")
        self.field(form, self.first).pack(fill="x", pady=(4, 10))
        self.field_label(form, "f2", "Operator")
        group = tk.Frame(form, bg=RULE)
        group.pack(fill="x", pady=(5, 10))
        self.operator_buttons = {}
        for i, (op, symbol) in enumerate(zip(("+", "-", "*", "/"), ("+", "-", "*", "/"))):
            group.columnconfigure(i, weight=1, uniform="operators")
            button = self.button(group, symbol, lambda choice=op: self.choose_op(choice),
                                 padx=0, pady=2, font=self.font(19, mono=True))
            button.grid(row=0, column=i, sticky="ew", padx=(1, 1 if i == 3 else 0), pady=1)
            self.operator_buttons[op] = button
        self.style_operators()
        self.field_label(form, "f3", "Second integer")
        self.field(form, self.second).pack(fill="x", pady=(4, 12))
        nrow = self.field_label(form, "n", "Minimum cells")
        self.field(nrow, self.minimum, 6).pack(side="right")
        self.button(form, "Map expression", self.commit, bg=VIOLET, fg=WHITE).pack(
            fill="x", pady=(14, 0))
        self.notice = self.label(form, "", 12, MUTED, textvariable=self.message,
                                 justify="left", anchor="w", wraplength=258)
        self.notice.pack(anchor="w", pady=(4, 0))

    def build_output(self, side):
        import tkinter as tk
        card = self.panel(side)
        card.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        out = tk.Frame(card, bg=WHITE)
        out.pack(fill="x", padx=18, pady=(13, 15))
        top = tk.Frame(out, bg=WHITE)
        top.pack(fill="x")
        self.label(top, "f4", 12, VIOLET, bold=True, mono=True).pack(side="left", padx=(0, 8))
        self.label(top, "Result", 17, bold=True).pack(side="left")
        self.copy_button = self.button(top, "Copy", self.copy_result, fg=VIOLET,
                                       padx=4, pady=1, font=self.font(12, True))
        self.copy_button.pack(side="right")
        self.result_view = tk.Entry(out, textvariable=self.result, width=1, readonlybackground=WHITE,
                                    fg=INK, selectbackground=VIOLET_LIGHT, selectforeground=INK,
                                    relief="flat", highlightthickness=0, bd=0,
                                    font=self.font(18, True, True), state="readonly")
        self.result_view.pack(fill="x", pady=(6, 8))
        tk.Frame(out, bg=RULE, height=1).pack(fill="x", pady=(0, 9))
        meta = tk.Frame(out, bg=WHITE)
        meta.pack(fill="x")
        self.label(meta, "GIF masterpiece", 12, bold=True).pack(side="left")
        self.label(meta, "121 frames  ·  180 s", 11, MUTED).pack(side="right")
        self.export_button = self.button(out, "", self.choose_export, fg=VIOLET,
                                         bg=VIOLET_LIGHT, textvariable=self.export_caption)
        self.export_button.pack(fill="x", pady=(8, 0))

    def size_notice(self):
        if self.sequence.cells > self.sequence.minimum:
            return f"Expanded to {self.sequence.cells:,} cells to fit the count."
        if self.op.get() == "/":
            return "Division truncates toward zero."
        return ""

    def set_notice(self, text="", error=False):
        self.notice.configure(fg="#A62D48" if error else MUTED)
        self.message.set(text)

    def edited(self, *_):
        self.set_notice("Map edits to update the sequence.")

    def choose_op(self, value):
        self.op.set(value)
        self.style_operators()
        if value == "/":
            self.set_notice("Division truncates toward zero. Map to apply.")

    def style_operators(self):
        for op, b in self.operator_buttons.items():
            chosen = op == self.op.get()
            b.configure(bg=VIOLET_LIGHT if chosen else FIELD, fg=VIOLET if chosen else MUTED,
                        highlightbackground=VIOLET if chosen else FIELD, activeforeground=VIOLET)

    def read_form(self):
        return Sequence.from_inputs(self.first.get(), self.op.get(), self.second.get(), self.minimum.get())

    def apply_sequence(self, sequence):
        self.stop()
        self.sequence = sequence
        self.step = 0
        self.position = 0.0
        self.selected = None
        self.result.set(format(sequence.start, ","))
        self.result_view.xview_moveto(0)
        self.copy_button.configure(text="Copy")
        self.refresh()

    def commit(self):
        try:
            sequence = self.read_form()
        except ValueError as error:
            self.set_notice(str(error), True)
            return False
        self.apply_sequence(sequence)
        self.set_notice(self.size_notice())
        return True

    def copy_result(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(str(self.sequence.start))
        self.copy_button.configure(text="Copied")

    def schedule_draw(self, _event=None):
        if self.pending_draw is None:
            self.pending_draw = self.root.after_idle(self.draw)

    def draw(self):
        self.pending_draw = None
        self.board.delete("all")
        current_val = self.sequence.start + self.step
        prev_val = (current_val - 1) if self.step > 0 else None
        self.cloud_geometry = draw_register(
            TkSurface(self.board, self), 0, 0,
            self.board.winfo_width(), self.board.winfo_height(),
            current_val, self.step, self.sequence.cells,
            style=self.style, selected=self.selected, prev_value=prev_val,
        )

    def refresh(self):
        self.cell_count.configure(text=f"{self.sequence.cells:,} CELLS  ▾")
        if self.selected is None:
            self.instruction.set(
                f"Special-ASCII cloud ({self.style.layout_name.lower()}) · Little-endian places 0..N-1 · Click to inspect"
            )
        else:
            symbol = cell_symbol(str(self.sequence.start + self.step), self.selected)
            ch, _ = symbol_encoding(symbol, self.style.theme)
            value = "Minus sign" if symbol == "-" else (f"Digit {symbol} ({ch})" if symbol else f"Empty ({ch})")
            place = "" if symbol == "-" else f"  ·  Place 10^{self.selected:,}"
            self.instruction.set(f"Cell {self.selected + 1:,}  ·  {value}{place}")
        seconds = int(self.position)
        self.elapsed.set(f"{seconds // 60}:{seconds % 60:02d} / 3:00")
        self.draw_seek()
        self.schedule_draw()

    def draw_seek(self):
        c = self.seek
        c.delete("all")
        x1, x2, y = 8, max(9, c.winfo_width()-8), 14
        x = x1 + (x2-x1) * self.step / LAST_STEP
        c.create_line(x1, y, x2, y, fill=RULE, width=3)
        c.create_line(x1, y, x, y, fill=VIOLET, width=3)
        for i in range(5):
            px = x1 + (x2-x1)*i/4
            c.create_oval(px-2.5, y-2.5, px+2.5, y+2.5, width=0,
                          fill=VIOLET if px <= x else RULE)
        c.create_oval(x-5, y-5, x+5, y+5, fill=VIOLET, outline=WHITE, width=1)

    def point_at(self, event):
        if not self.cloud_geometry:
            return None
        _, _, char_size, hit_points = self.cloud_geometry
        hit_r = max(8.0, char_size * 0.85)
        best_idx = None
        best_d2 = hit_r * hit_r
        for px, py, cell_idx in hit_points:
            d2 = (event.x - px) ** 2 + (event.y - py) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best_idx = cell_idx
        return best_idx

    def inspect_point(self, event):
        index = self.point_at(event)
        self.selected = None if index == self.selected else index
        self.refresh()

    def jump_to_cell(self):
        from tkinter import simpledialog
        number = simpledialog.askinteger(
            "Jump to cell", f"Cell number (1-{self.sequence.cells:,})", parent=self.root,
            initialvalue=(self.selected or 0) + 1, minvalue=1, maxvalue=self.sequence.cells)
        if number is not None:
            self.selected = number - 1
            self.refresh()

    def hover_point(self, event):
        self.board.configure(cursor="hand2" if self.point_at(event) is not None else "")

    def stop(self):
        self.playing = False
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.play_button.configure(text="▶  Play")

    def toggle_play(self):
        if self.playing:
            self.update_position(time.monotonic() - self.started)
            self.stop()
            return
        if self.position >= 180:
            self.position = 0.0
        self.started = time.monotonic() - self.position
        self.playing = True
        self.play_button.configure(text="||  Pause")
        self.tick()

    def update_position(self, elapsed):
        self.position = min(180.0, max(0.0, elapsed))
        self.step = min(LAST_STEP, bisect.bisect_right(END_TIMES, self.position)-1)
        self.refresh()

    def tick(self):
        self.timer = None
        elapsed = time.monotonic() - self.started
        self.update_position(elapsed)
        if elapsed >= 180:
            self.stop()
            return
        until_frame = END_TIMES[self.step+1] - elapsed
        until_second = math.floor(elapsed) + 1 - elapsed
        self.timer = self.root.after(max(1, math.ceil(min(until_frame, until_second)*1000)), self.tick)

    def move_to(self, step):
        self.stop()
        self.step = max(0, min(LAST_STEP, step))
        self.position = 180.0 if self.step == LAST_STEP else END_TIMES[self.step]
        self.refresh()

    def nudge(self, delta):
        self.move_to(self.step + delta)

    def scrub(self, event):
        self.seek.focus_set()
        self.move_to(round((event.x - 8) / max(1, self.seek.winfo_width()-16) * LAST_STEP))

    def space_key(self, event):
        import tkinter as tk
        if not isinstance(event.widget, (tk.Entry, tk.Button)):
            self.toggle_play()
            return "break"

    def arrow_key(self, event, delta):
        import tkinter as tk
        if not isinstance(event.widget, tk.Entry):
            self.nudge(delta)
            return "break"

    def choose_export(self):
        from tkinter import filedialog
        if self.export_thread is not None:
            return
        try:
            sequence = self.read_form()
        except ValueError as error:
            self.set_notice(str(error), True)
            return
        default_name = f"map-{self.style.theme_key}-{self.style.layout_key}.gif"
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Export the 180-second masterpiece",
            defaultextension=".gif", filetypes=[("GIF animation", "*.gif")],
            initialfile=default_name,
        )
        if not path:
            return
        if sequence != self.sequence:
            self.apply_sequence(sequence)
        self.set_notice(self.size_notice())
        self.export_button.configure(state="disabled")
        self.export_caption.set("Exporting 0%")
        self.export_cancel = threading.Event()
        cancel = self.export_cancel
        export_style = self.style

        def report(done, total):
            if cancel.is_set():
                raise InterruptedError("Export stopped.")
            self.export_queue.put(("progress", done * 100 // total))

        def write():
            try:
                save_sequence(path, sequence, report, style=export_style)
            except Exception as error:
                self.export_queue.put(("error", str(error)))
            else:
                self.export_queue.put(("saved", Path(path).name))
        self.export_thread = threading.Thread(target=write, name="map-gif")
        self.export_thread.start()
        self.export_poll = self.root.after(70, self.poll_export)

    def poll_export(self):
        self.export_poll = None
        while not self.export_queue.empty():
            kind, data = self.export_queue.get_nowait()
            if kind == "progress":
                self.export_caption.set(f"Exporting {data}%")
            else:
                self.export_button.configure(state="normal")
                self.export_caption.set("Export GIF")
                self.export_thread = None
                self.set_notice(f"Saved {data}" if kind == "saved" else data, kind == "error")
                return
        self.export_poll = self.root.after(70, self.poll_export)

    def open_guide(self):
        import tkinter as tk
        if self.guide is not None and self.guide.winfo_exists():
            self.guide.lift()
            return
        dialog = tk.Toplevel(self.root, bg=CREAM)
        self.guide = dialog
        dialog.title("Encoding guide")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = tk.Frame(dialog, bg=CREAM)
        body.pack(padx=22, pady=20)
        self.label(body, "Reading the special-ASCII cloud", 22, bg=CREAM, bold=True).pack(anchor="w")
        for title, description in (
            ("Special-ASCII symbol encoding",
             "Every point in the art uses non-alphanumeric ASCII symbols only: digits 0-9 map to ~ : ; + = ^ % & # @ in spectral colors, '-' marks a negative value, '.' marks unused cells, and '*' highlights an inspected cell."),
            ("Session masterpiece editions",
             "Each session generates a unique pairing of an archival palette (Obsidian, Ivory, Aether, Verdigris, Lacquer, Solaris) and a mathematical topology (Phyllotaxis, Astrolabe, Mandala, Vortex, Constellation). Use 'Restyle session' to roll a new edition."),
            ("Carry-wave bursts & spine",
             "Consecutive active digit places are linked by a dotted constellation spine. When digits increment or carry across places, special-ASCII burst rings and luminous arcs illuminate the cascade."),
            ("Playback and GIF export",
             "Space plays or pauses, arrow keys step by one, and Export GIF renders an 800x700, 121-frame, 180-second dithered masterpiece with a rotating ASCII astrolabe halo.")):
            self.label(body, title, 13, bg=CREAM, bold=True).pack(anchor="w", pady=(12, 3))
            self.label(body, description, 13, MUTED, CREAM, wraplength=400,
                       justify="left").pack(anchor="w")
        self.button(body, "Close", dialog.destroy, bg=VIOLET, fg=WHITE).pack(anchor="e", pady=(14, 0))
        dialog.bind("<Escape>", lambda e: dialog.destroy())

    def close(self):
        if self.export_cancel:
            self.export_cancel.set()
        if self.export_poll:
            self.root.after_cancel(self.export_poll)
        self.stop()
        if self.pending_draw:
            self.root.after_cancel(self.pending_draw)
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="Map, a bigint special-ASCII point-cloud sequencer.")
    parser.add_argument("--f1", default=DEFAULT_A, help="first bigint")
    parser.add_argument("--op", choices=("+", "-", "*", "/"), default=DEFAULT_OP)
    parser.add_argument("--f3", default=DEFAULT_B, help="second bigint")
    parser.add_argument("--cells", default=DEFAULT_N, help="minimum cloud cells")
    parser.add_argument("--theme", choices=tuple(THEMES.keys()), default=None, help="palette theme (random per session if omitted)")
    parser.add_argument("--layout", choices=tuple(LAYOUTS.keys()), default=None, help="point-cloud topology (random per session if omitted)")
    parser.add_argument("--seed", type=int, default=None, help="optional integer seed for reproducible styling")
    parser.add_argument("--gif", metavar="FILE", help="export the 180-second masterpiece without opening a window")
    args = parser.parse_args()
    try:
        sequence = Sequence.from_inputs(args.f1, args.op, args.f3, args.cells)
    except ValueError as error:
        parser.error(str(error))
    style = SessionStyle.random_session(args.theme, args.layout, args.seed)
    if args.gif:
        try:
            save_sequence(args.gif, sequence, style=style)
        except (OSError, ValueError) as error:
            parser.exit(1, f"Export failed: {error}\n")
        print(
            f"f4 = {sequence.start}\n"
            f"edition = {style.theme.name} / {style.layout_name} (#{style.seed % 10000:04d})\n"
            f"{Path(args.gif).resolve()}"
        )
        return
    try:
        import tkinter as tk
    except ImportError:
        parser.exit(1, "The game window needs the Tkinter module for your Python installation.\n")
    try:
        window = tk.Tk(className="Map")
    except tk.TclError as error:
        parser.exit(1, f"Could not open a Tk window: {error}\n")
    OrbitApp(window, sequence, args.f1, args.op, args.f3, args.cells, style=style)
    window.mainloop()


if __name__ == "__main__":
    main()