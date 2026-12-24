"""UPI payment URI builder and zero-dependency QR Code Model 2 SVG encoder.

Implements Byte-mode QR Code Model 2 (ECC Level M, versions 1-10) using only
the Python standard library so societies can generate scannable UPI QR codes
completely offline with no external packages or payment gateway fees.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

UPI_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,255}@[a-zA-Z0-9]{2,64}$")

# ---------------------------------------------------------------------------
# UPI URI helpers
# ---------------------------------------------------------------------------


def validate_upi_id(upi_id: str) -> str:
    """Validate and normalize a UPI VPA string (empty string is allowed)."""
    cleaned = str(upi_id or "").strip()
    if not cleaned:
        return ""
    if not UPI_ID_RE.match(cleaned):
        raise ValueError("Invalid UPI ID format. Use a valid ID like name@bank.")
    return cleaned


def is_upi_configured(settings: dict[str, Any]) -> bool:
    """Return True when UPI collection is enabled and has a valid UPI ID."""
    if str(settings.get("upi_enabled", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    upi_id = str(settings.get("upi_id") or "").strip()
    return bool(upi_id and UPI_ID_RE.match(upi_id))


def _clean_note(value: str, max_len: int = 50) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9 ._/#-]+", " ", str(value or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len]


def build_upi_uri(
    settings: dict[str, Any],
    amount: float | int | None = None,
    note: str = "",
    ref: str = "",
) -> str:
    """Build an NPCI-compliant upi://pay deep link from society settings."""
    if not is_upi_configured(settings):
        return ""

    upi_id = str(settings.get("upi_id") or "").strip()
    payee_name = (
        str(settings.get("upi_payee_name") or "").strip()
        or str(settings.get("society_name") or "Community Savings Society").strip()
    )[:80]

    params: list[tuple[str, str]] = [
        ("pa", upi_id),
        ("pn", payee_name),
        ("cu", "INR"),
    ]

    include_amount = str(settings.get("upi_include_amount", "1")).strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    if include_amount and amount is not None:
        try:
            amt_val = float(amount)
        except (TypeError, ValueError):
            amt_val = 0.0
        if amt_val > 0:
            params.append(("am", f"{amt_val:.2f}"))

    prefix = str(settings.get("upi_note_prefix") or "").strip()
    full_note = _clean_note(f"{prefix} {note}".strip() if prefix and note else (note or prefix))
    if full_note:
        params.append(("tn", full_note))

    clean_ref = re.sub(r"[^a-zA-Z0-9_-]+", "", str(ref or ""))[:35]
    if clean_ref:
        params.append(("tr", clean_ref))

    query = "&".join(f"{k}={quote(v, safe='@._-')}" for k, v in params)
    return f"upi://pay?{query}"


# ---------------------------------------------------------------------------
# Pure-Python QR Code Model 2 Encoder (Byte Mode, ECC Level M, Versions 1-10)
# ---------------------------------------------------------------------------

# Version table for ECC Level M:
# version: (total_codewords, ec_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw, align_centers)
_QR_M_SPECS: dict[int, tuple[int, int, int, int, int, int, tuple[int, ...]]] = {
    1: (26, 10, 1, 16, 0, 0, ()),
    2: (44, 16, 1, 28, 0, 0, (6, 18)),
    3: (70, 26, 1, 44, 0, 0, (6, 22)),
    4: (100, 18, 2, 32, 0, 0, (6, 26)),
    5: (134, 24, 2, 43, 0, 0, (6, 30)),
    6: (172, 16, 4, 27, 0, 0, (6, 34)),
    7: (196, 18, 4, 31, 0, 0, (6, 22, 38)),
    8: (242, 22, 2, 38, 2, 39, (6, 24, 42)),
    9: (292, 22, 3, 36, 2, 37, (6, 26, 46)),
    10: (346, 26, 4, 43, 1, 44, (6, 28, 50)),
}

# GF(256) log / exp tables with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        next_poly = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            next_poly[j] ^= coef
            next_poly[j + 1] ^= _gf_mul(coef, root)
        poly = next_poly
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator_poly(ec_len)
    buf = data + [0] * ec_len
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data):]


def _choose_version(byte_len: int) -> int:
    for version in sorted(_QR_M_SPECS):
        _, _, g1_b, g1_d, g2_b, g2_d, _ = _QR_M_SPECS[version]
        total_data_cw = g1_b * g1_d + g2_b * g2_d
        header_bits = 4 + (8 if version <= 9 else 16)
        needed_bytes = (header_bits + byte_len * 8 + 7) // 8
        if needed_bytes <= total_data_cw:
            return version
    raise ValueError("Data is too long for QR Code version 10 (ECC M).")


def _build_codewords(payload: bytes, version: int) -> list[int]:
    _, ec_len, g1_b, g1_d, g2_b, g2_d, _ = _QR_M_SPECS[version]
    total_data_cw = g1_b * g1_d + g2_b * g2_d

    bits: list[int] = []

    def append_bits(value: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((value >> shift) & 1)

    # Byte mode indicator (0100) + character count
    append_bits(0b0100, 4)
    append_bits(len(payload), 8 if version <= 9 else 16)
    for byte in payload:
        append_bits(byte, 8)

    capacity_bits = total_data_cw * 8
    terminator = min(4, capacity_bits - len(bits))
    bits.extend([0] * terminator)

    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw: list[int] = []
    for i in range(0, len(bits), 8):
        b = 0
        for bit in bits[i:i + 8]:
            b = (b << 1) | bit
        data_cw.append(b)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(data_cw) < total_data_cw:
        data_cw.append(pad_bytes[pad_idx % 2])
        pad_idx += 1

    # Split into blocks and compute Reed-Solomon EC codewords
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for _ in range(g1_b):
        blk = data_cw[offset:offset + g1_d]
        offset += g1_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))
    for _ in range(g2_b):
        blk = data_cw[offset:offset + g2_d]
        offset += g2_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))

    # Interleave data codewords, then EC codewords
    out: list[int] = []
    max_data_len = max(len(b) for b in data_blocks)
    for i in range(max_data_len):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for blk in ec_blocks:
            out.append(blk[i])
    return out


def _bch_format_info(ec_level_bits: int, mask: int) -> int:
    data = (ec_level_bits << 3) | mask
    rem = data << 10
    poly = 0b10100110111
    for shift in range(14, 9, -1):
        if rem & (1 << shift):
            rem ^= poly << (shift - 10)
    return ((data << 10) | rem) ^ 0b101010000010010


def _bch_version_info(version: int) -> int:
    rem = version << 12
    poly = 0b1111100100101
    for shift in range(17, 11, -1):
        if rem & (1 << shift):
            rem ^= poly << (shift - 12)
    return (version << 12) | rem


def _mask_condition(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    if mask == 7:
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0
    raise ValueError(f"Invalid mask pattern: {mask}")


def _place_function_patterns(version: int) -> tuple[list[list[int]], list[list[bool]]]:
    size = 17 + 4 * version
    modules = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_fn(r: int, c: int, val: int) -> None:
        modules[r][c] = val
        reserved[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    in_outer = dr in (0, 6) or dc in (0, 6)
                    in_inner = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_fn(r, c, 1 if (in_outer or in_inner) else 0)
                else:
                    set_fn(r, c, 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Alignment patterns
    centers = _QR_M_SPECS[version][6]
    for cy in centers:
        for cx in centers:
            # Skip positions overlapping the 3 finder patterns
            if (cy <= 8 and cx <= 8) or (cy <= 8 and cx >= size - 9) or (cy >= size - 9 and cx <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (max(abs(dr), abs(dc)) in (0, 2)) else 0
                    set_fn(cy + dr, cx + dc, val)

    # Timing patterns
    for i in range(8, size - 8):
        bit = 1 if i % 2 == 0 else 0
        if not reserved[6][i]:
            set_fn(6, i, bit)
        if not reserved[i][6]:
            set_fn(i, 6, bit)

    # Dark module
    set_fn(4 * version + 9, 8, 1)

    # Reserve format info strips
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        if i < 7:
            reserved[size - 1 - i][8] = True

    # Version info for versions >= 7
    if version >= 7:
        vinfo = _bch_version_info(version)
        for i in range(18):
            bit = (vinfo >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_fn(r, c, bit)
            set_fn(c, r, bit)

    return modules, reserved


def _apply_format_info(modules: list[list[int]], mask: int) -> None:
    size = len(modules)
    # ECC Level M indicator bits = 00
    bits = _bch_format_info(0b00, mask)
    for i in range(15):
        bit = (bits >> i) & 1
        # Vertical copy (top-left down, then bottom-left)
        if i < 6:
            modules[i][8] = bit
        elif i < 8:
            modules[i + 1][8] = bit
        else:
            modules[size - 15 + i][8] = bit
        # Horizontal copy (top-right left, then top-left)
        if i < 8:
            modules[8][size - 1 - i] = bit
        elif i < 9:
            modules[8][15 - i] = bit
        else:
            modules[8][14 - i] = bit


def _penalty_score(modules: list[list[int]]) -> int:
    size = len(modules)
    score = 0

    # Rule 1: 5+ consecutive same-color modules in row or column
    for r in range(size):
        run = 1
        for c in range(1, size):
            if modules[r][c] == modules[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for c in range(size):
        run = 1
        for r in range(1, size):
            if modules[r][c] == modules[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)

    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = modules[r][c]
            if modules[r][c + 1] == v and modules[r + 1][c] == v and modules[r + 1][c + 1] == v:
                score += 3

    # Rule 3: finder-like patterns
    pat_a = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    pat_b = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(size):
        row = modules[r]
        for c in range(size - 10):
            seg = tuple(row[c:c + 11])
            if seg == pat_a or seg == pat_b:
                score += 40
    for c in range(size):
        col = [modules[r][c] for r in range(size)]
        for r in range(size - 10):
            seg = tuple(col[r:r + 11])
            if seg == pat_a or seg == pat_b:
                score += 40

    # Rule 4: dark module balance
    dark = sum(sum(row) for row in modules)
    pct = (dark * 100) / (size * size)
    score += int(abs(pct - 50) // 5) * 10
    return score


def encode_qr_matrix(data: str) -> list[list[bool]]:
    """Encode a UTF-8 string into a QR Code Model 2 boolean matrix (ECC M)."""
    payload = data.encode("utf-8")
    version = _choose_version(len(payload))
    codewords = _build_codewords(payload, version)
    bits = [(cw >> shift) & 1 for cw in codewords for shift in range(7, -1, -1)]

    base, reserved = _place_function_patterns(version)
    size = len(base)

    # Zigzag placement of data + EC bits (unmasked)
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not reserved[r][c]:
                    base[r][c] = bits[bit_idx] if bit_idx < len(bits) else 0
                    bit_idx += 1
        col -= 2
        upward = not upward

    # Evaluate all 8 mask patterns and choose lowest penalty
    best_matrix: list[list[int]] | None = None
    best_score = float("inf")
    for mask in range(8):
        cand = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_condition(mask, r, c):
                    cand[r][c] ^= 1
        _apply_format_info(cand, mask)
        score = _penalty_score(cand)
        if score < best_score:
            best_score = score
            best_matrix = cand

    assert best_matrix is not None
    return [[bool(cell) for cell in row] for row in best_matrix]


def render_qr_svg(data: str, size: int = 180, quiet: int = 4) -> str:
    """Render a compact, crisp, self-contained SVG QR code."""
    if not data:
        return ""
    matrix = encode_qr_matrix(data)
    n = len(matrix)
    vb = n + quiet * 2
    path_parts: list[str] = []
    for r, row in enumerate(matrix):
        y = r + quiet
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                path_parts.append(f"M{start + quiet},{y}h{c - start}v1h-{c - start}z")
            else:
                c += 1
    d = "".join(path_parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb} {vb}" '
        f'width="{size}" height="{size}" role="img" aria-label="UPI QR Code" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{vb}" height="{vb}" fill="#ffffff"/>'
        f'<path d="{d}" fill="#0f172a"/>'
        f'</svg>'
    )
