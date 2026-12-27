"""
Pure-Python Code 128 (ISO/IEC 15417) SVG barcode generator.
Zero external dependencies. Produces a single compact <svg><path/></svg>
for fast rendering and sharp thermal/sheet printing.
"""

import random
from decimal import Decimal
from html import escape

# 107 Code 128 bar/space module width patterns (indices 0..106)
_PATTERNS = (
    (2,1,2,2,2,2),(2,2,2,1,2,2),(2,2,2,2,2,1),(1,2,1,2,2,3),(1,2,1,3,2,2),
    (1,3,1,2,2,2),(1,2,2,2,1,3),(1,2,2,3,1,2),(1,3,2,2,1,2),(2,2,1,2,1,3),
    (2,2,1,3,1,2),(2,3,1,2,1,2),(1,1,2,2,3,2),(1,2,2,1,3,2),(1,2,2,2,3,1),
    (1,1,3,2,2,2),(1,2,3,1,2,2),(1,2,3,2,2,1),(2,2,3,2,1,1),(2,2,1,1,3,2),
    (2,2,1,2,3,1),(2,1,3,2,1,2),(2,2,3,1,1,2),(3,1,2,1,3,1),(3,1,1,2,2,2),
    (3,2,1,1,2,2),(3,2,1,2,2,1),(3,1,2,2,1,2),(3,2,2,1,1,2),(3,2,2,2,1,1),
    (2,1,2,1,2,3),(2,1,2,3,2,1),(2,3,2,1,2,1),(1,1,1,3,2,3),(1,3,1,1,2,3),
    (1,3,1,3,2,1),(1,1,2,3,1,3),(1,3,2,1,1,3),(1,3,2,3,1,1),(2,1,1,3,1,3),
    (2,3,1,1,1,3),(2,3,1,3,1,1),(1,1,2,1,3,3),(1,1,2,3,3,1),(1,3,2,1,3,1),
    (1,1,3,1,2,3),(1,1,3,3,2,1),(1,3,3,1,2,1),(3,1,3,1,2,1),(2,1,1,3,3,1),
    (2,3,1,1,3,1),(2,1,3,1,1,3),(2,1,3,3,1,1),(2,1,3,1,3,1),(3,1,1,1,2,3),
    (3,1,1,3,2,1),(3,3,1,1,2,1),(3,1,2,1,1,3),(3,1,2,3,1,1),(3,3,2,1,1,1),
    (3,1,4,1,1,1),(2,2,1,4,1,1),(4,3,1,1,1,1),(1,1,1,2,2,4),(1,1,1,4,2,2),
    (1,2,1,1,2,4),(1,2,1,4,2,1),(1,4,1,1,2,2),(1,4,1,2,2,1),(1,1,2,2,1,4),
    (1,1,2,4,1,2),(1,2,2,1,1,4),(1,2,2,4,1,1),(1,4,2,1,1,2),(1,4,2,2,1,1),
    (2,4,1,2,1,1),(2,2,1,1,1,4),(4,1,3,1,1,1),(2,4,1,1,1,2),(1,3,4,1,1,1),
    (1,1,1,2,4,2),(1,2,1,1,4,2),(1,2,1,2,4,1),(1,1,4,2,1,2),(1,2,4,1,1,2),
    (1,2,4,2,1,1),(4,1,1,2,1,2),(4,2,1,1,1,2),(4,2,1,2,1,1),(2,1,2,1,4,1),
    (2,1,4,1,2,1),(4,1,2,1,2,1),(1,1,1,1,4,3),(1,1,1,3,4,1),(1,3,1,1,4,1),
    (1,1,4,1,1,3),(1,1,4,3,1,1),(4,1,1,1,1,3),(4,1,1,3,1,1),(1,1,3,1,4,1),
    (1,1,4,1,3,1),(3,1,1,1,4,1),(4,1,1,1,3,1),(2,1,1,4,1,2),(2,1,1,2,1,4),
    (2,1,1,2,3,2),(2,3,3,1,1,1,2),
)

_CODE_C = 99
_CODE_B = 100
_START_B = 104
_START_C = 105
_STOP = 106


def code128_encode(value: str) -> list[int]:
    """Encode printable ASCII string into Code 128 symbol codes (auto B/C)."""
    text = ''.join(ch if 32 <= ord(ch) <= 126 else ' ' for ch in str(value or '').strip())
    if not text:
        text = '0'

    codes = []
    # Use Start C when all digits (even length >= 4), otherwise Start B with Code C runs
    if text.isdigit() and len(text) >= 4 and len(text) % 2 == 0:
        codes.append(_START_C)
        for i in range(0, len(text), 2):
            codes.append(int(text[i:i + 2]))
    else:
        codes.append(_START_B)
        i = 0
        mode_c = False
        n = len(text)
        while i < n:
            if not mode_c:
                # Switch to C if >= 4 consecutive digits remain
                j = i
                while j < n and text[j].isdigit():
                    j += 1
                digit_run = j - i
                if digit_run >= 4:
                    if digit_run % 2 == 1:
                        codes.append(ord(text[i]) - 32)
                        i += 1
                    codes.append(_CODE_C)
                    mode_c = True
                    continue
                codes.append(ord(text[i]) - 32)
                i += 1
            else:
                if i + 1 < n and text[i].isdigit() and text[i + 1].isdigit():
                    codes.append(int(text[i:i + 2]))
                    i += 2
                else:
                    codes.append(_CODE_B)
                    mode_c = False

    checksum = codes[0]
    for pos, code in enumerate(codes[1:], start=1):
        checksum += pos * code
    codes.append(checksum % 103)
    codes.append(_STOP)
    return codes


def code128_svg(value: str, height: int = 40, quiet_zone: int = 6) -> str:
    """Return a compact inline SVG string for the given barcode text."""
    codes = code128_encode(value)
    x = quiet_zone
    paths = []

    for code in codes:
        pattern = _PATTERNS[code]
        for idx, width in enumerate(pattern):
            if idx % 2 == 0:
                paths.append(f'M{x} 0h{width}v{height}h-{width}z')
            x += width

    total_width = x + quiet_zone
    label = escape(str(value or ''))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_width} {height}" '
        f'preserveAspectRatio="none" class="bc-svg" role="img" aria-label="{label}">'
        f'<path d="{"".join(paths)}" fill="#000"/></svg>'
    )


def generate_structured_13(inv_id, qty=1) -> str:
    """
    Build a 13-digit numeric barcode compatible with weighted 2+3 qty parsing:
      [2 random digits][5-digit inv_id][2-digit qty int][3-digit qty decimal][1 random digit]
    """
    p1 = f'{random.randint(0, 99):02d}'
    p2 = str(abs(int(inv_id or 0)))[-5:].zfill(5)
    q = abs(Decimal(str(qty or 0)))
    int_part = int(q)
    dec_part = int(((q - int_part) * 1000).quantize(Decimal('1')))
    if dec_part >= 1000:
        int_part += 1
        dec_part = 0
    p3 = f'{str(int_part)[-2:].zfill(2)}{dec_part:03d}'
    p4 = str(random.randint(0, 9))
    return f'{p1}{p2}{p3}{p4}'
