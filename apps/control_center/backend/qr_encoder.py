"""Dependency-free QR Code (ISO/IEC 18004) encoder for short pairing payloads.

Byte mode only, versions 1-40, error-correction levels L/M/Q/H, automatic
mask selection. The algorithm follows the public-domain reference design by
Project Nayuki. It renders SVG text or a 1-bit-style PNG with only the
standard library (zlib/struct), so the Control Center needs no extra wheel.

This module never logs or stores the encoded text.
"""
from __future__ import annotations

import struct
import zlib

_ECL_ORDINAL = {"L": 0, "M": 1, "Q": 2, "H": 3}
_ECL_FORMAT_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}

_ECC_CODEWORDS_PER_BLOCK = (
    (-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28),
    (-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
)
_NUM_ERROR_CORRECTION_BLOCKS = (
    (-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25),
    (-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49),
    (-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68),
    (-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81),
)


class QrEncodeError(ValueError):
    pass


def _num_raw_data_modules(ver: int) -> int:
    result = (16 * ver + 128) * ver + 64
    if ver >= 2:
        numalign = ver // 7 + 2
        result -= (25 * numalign - 10) * numalign - 55
        if ver >= 7:
            result -= 36
    return result


def _num_data_codewords(ver: int, ecl: str) -> int:
    o = _ECL_ORDINAL[ecl]
    return (_num_raw_data_modules(ver) // 8
            - _ECC_CODEWORDS_PER_BLOCK[o][ver] * _NUM_ERROR_CORRECTION_BLOCKS[o][ver])


def _rs_multiply(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree: int) -> list[int]:
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _rs_multiply(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _rs_multiply(root, 0x02)
    return result


def _rs_remainder(data: bytes | list[int], divisor: list[int]) -> list[int]:
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _rs_multiply(coef, factor)
    return result


def _alignment_positions(ver: int) -> list[int]:
    if ver == 1:
        return []
    numalign = ver // 7 + 2
    step = (ver * 8 + numalign * 3 + 5) // (numalign * 4 - 4) * 2
    result = [ver * 4 + 10 - i * step for i in range(numalign - 1)] + [6]
    return list(reversed(result))


class _Matrix:
    def __init__(self, ver: int, ecl: str, codewords: list[int]):
        self.ver = ver
        self.ecl = ecl
        self.size = ver * 4 + 17
        n = self.size
        self.modules = [[False] * n for _ in range(n)]
        self.is_function = [[False] * n for _ in range(n)]
        self._draw_function_patterns()
        self._draw_codewords(codewords)
        best_mask, best_penalty = 0, None
        for mask in range(8):
            self._apply_mask(mask)
            self._draw_format_bits(mask)
            penalty = self._penalty()
            if best_penalty is None or penalty < best_penalty:
                best_mask, best_penalty = mask, penalty
            self._apply_mask(mask)  # XOR undo
        self.mask = best_mask
        self._apply_mask(best_mask)
        self._draw_format_bits(best_mask)

    def _set_function(self, x: int, y: int, dark: bool) -> None:
        self.modules[y][x] = dark
        self.is_function[y][x] = True

    def _draw_function_patterns(self) -> None:
        n = self.size
        for i in range(n):
            self._set_function(6, i, i % 2 == 0)
            self._set_function(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        dist = max(abs(dx), abs(dy))
                        self._set_function(x, y, dist not in (2, 4))
        pos = _alignment_positions(self.ver)
        last = len(pos) - 1
        for i, px in enumerate(pos):
            for j, py in enumerate(pos):
                if (i == 0 and j == 0) or (i == 0 and j == last) or (i == last and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self._set_function(px + dx, py + dy, max(abs(dx), abs(dy)) != 1)
        self._draw_format_bits(0)
        self._draw_version()

    def _draw_format_bits(self, mask: int) -> None:
        data = _ECL_FORMAT_BITS[self.ecl] << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412
        n = self.size
        bit = lambda i: ((bits >> i) & 1) != 0
        for i in range(0, 6):
            self._set_function(8, i, bit(i))
        self._set_function(8, 7, bit(6))
        self._set_function(8, 8, bit(7))
        self._set_function(7, 8, bit(8))
        for i in range(9, 15):
            self._set_function(14 - i, 8, bit(i))
        for i in range(0, 8):
            self._set_function(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self._set_function(8, n - 15 + i, bit(i))
        self._set_function(8, n - 8, True)

    def _draw_version(self) -> None:
        if self.ver < 7:
            return
        rem = self.ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = self.ver << 12 | rem
        n = self.size
        for i in range(18):
            dark = ((bits >> i) & 1) != 0
            a, b = n - 11 + i % 3, i // 3
            self._set_function(a, b, dark)
            self._set_function(b, a, dark)

    def _draw_codewords(self, data: list[int]) -> None:
        n = self.size
        i = 0
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = (n - 1 - vert) if upward else vert
                    if not self.is_function[y][x] and i < len(data) * 8:
                        self.modules[y][x] = ((data[i >> 3] >> (7 - (i & 7))) & 1) != 0
                        i += 1
            right -= 2

    def _apply_mask(self, mask: int) -> None:
        fns = (
            lambda x, y: (x + y) % 2 == 0,
            lambda x, y: y % 2 == 0,
            lambda x, y: x % 3 == 0,
            lambda x, y: (x + y) % 3 == 0,
            lambda x, y: (x // 3 + y // 2) % 2 == 0,
            lambda x, y: x * y % 2 + x * y % 3 == 0,
            lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
            lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
        )
        fn = fns[mask]
        for y in range(self.size):
            row, frow = self.modules[y], self.is_function[y]
            for x in range(self.size):
                if not frow[x] and fn(x, y):
                    row[x] = not row[x]

    def _finder_count(self, hist: list[int]) -> int:
        n = hist[1]
        core = n > 0 and hist[2] == n and hist[3] == n * 3 and hist[4] == n and hist[5] == n
        return ((1 if core and hist[0] >= n * 4 and hist[6] >= n else 0)
                + (1 if core and hist[6] >= n * 4 and hist[0] >= n else 0))

    def _finder_add(self, length: int, hist: list[int]) -> None:
        if hist[0] == 0:
            length += self.size
        hist.pop()
        hist.insert(0, length)

    def _finder_terminate(self, color: bool, length: int, hist: list[int]) -> int:
        if color:
            self._finder_add(length, hist)
            length = 0
        length += self.size
        self._finder_add(length, hist)
        return self._finder_count(hist)

    def _penalty(self) -> int:
        n = self.size
        m = self.modules
        result = 0
        for axis in range(2):
            for a in range(n):
                color = False
                run = 0
                hist = [0] * 7
                for b in range(n):
                    cell = m[a][b] if axis == 0 else m[b][a]
                    if cell == color:
                        run += 1
                        if run == 5:
                            result += 3
                        elif run > 5:
                            result += 1
                    else:
                        self._finder_add(run, hist)
                        if not color:
                            result += self._finder_count(hist) * 40
                        color = cell
                        run = 1
                result += self._finder_terminate(color, run, hist) * 40
        for y in range(n - 1):
            for x in range(n - 1):
                c = m[y][x]
                if c == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    result += 3
        dark = sum(1 for row in m for c in row if c)
        total = n * n
        k = (abs(dark * 20 - total * 10) + total - 1) // total - 1
        result += k * 10
        return result


def encode_matrix(text: str, *, ecl: str = "M", max_version: int = 40) -> list[list[bool]]:
    """Return the QR module matrix (True = dark) for UTF-8 byte-mode text."""
    if ecl not in _ECL_ORDINAL:
        raise QrEncodeError("qr_ecl_must_be_L_M_Q_or_H")
    if not isinstance(text, str) or not text:
        raise QrEncodeError("qr_text_must_be_nonempty")
    data = text.encode("utf-8")
    version = None
    for ver in range(1, max(1, min(40, max_version)) + 1):
        count_bits = 8 if ver <= 9 else 16
        if 4 + count_bits + len(data) * 8 <= _num_data_codewords(ver, ecl) * 8:
            version = ver
            break
    if version is None:
        raise QrEncodeError("qr_payload_too_long")
    count_bits = 8 if version <= 9 else 16
    bits: list[int] = []

    def append(value: int, length: int) -> None:
        bits.extend((value >> i) & 1 for i in reversed(range(length)))

    append(0b0100, 4)
    append(len(data), count_bits)
    for b in data:
        append(b, 8)
    capacity = _num_data_codewords(version, ecl) * 8
    append(0, min(4, capacity - len(bits)))
    append(0, (-len(bits)) % 8)
    pad = 0xEC
    while len(bits) < capacity:
        append(pad, 8)
        pad ^= 0xEC ^ 0x11
    codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]

    o = _ECL_ORDINAL[ecl]
    numblocks = _NUM_ERROR_CORRECTION_BLOCKS[o][version]
    blockecclen = _ECC_CODEWORDS_PER_BLOCK[o][version]
    rawcodewords = _num_raw_data_modules(version) // 8
    numshortblocks = numblocks - rawcodewords % numblocks
    shortblocklen = rawcodewords // numblocks
    divisor = _rs_divisor(blockecclen)
    blocks = []
    k = 0
    for i in range(numblocks):
        datlen = shortblocklen - blockecclen + (0 if i < numshortblocks else 1)
        dat = codewords[k:k + datlen]
        k += datlen
        ecc = _rs_remainder(dat, divisor)
        if i < numshortblocks:
            dat = dat + [0]
        blocks.append(dat + ecc)
    interleaved = []
    for i in range(len(blocks[0])):
        for j, blk in enumerate(blocks):
            if i != shortblocklen - blockecclen or j >= numshortblocks:
                interleaved.append(blk[i])
    return _Matrix(version, ecl, interleaved).modules


def matrix_to_svg(matrix: list[list[bool]], *, border: int = 4, module_px: int = 8) -> str:
    n = len(matrix)
    dim = (n + border * 2) * module_px
    parts = []
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                parts.append(f"M{(x + border) * module_px},{(y + border) * module_px}h{module_px}v{module_px}h-{module_px}z")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<path d="{"".join(parts)}" fill="#000000"/></svg>'
    )


def matrix_to_png(matrix: list[list[bool]], *, border: int = 4, module_px: int = 8) -> bytes:
    n = len(matrix)
    dim = (n + border * 2) * module_px
    raw = bytearray()
    for py in range(dim):
        my = py // module_px - border
        raw.append(0)  # filter: none
        for px in range(dim):
            mx = px // module_px - border
            dark = 0 <= my < n and 0 <= mx < n and matrix[my][mx]
            raw.append(0 if dark else 255)

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", dim, dim, 8, 0, 0, 0, 0)  # 8-bit grayscale
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
