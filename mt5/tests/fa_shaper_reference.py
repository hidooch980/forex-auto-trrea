"""Independent Python reference for the EA's Persian shaping + RTL display order.

Forms come from Python's own Unicode database (unicodedata decompositions),
not from the EA's table, so the two implementations cross-check each other.
"""
import unicodedata

_FORMS = {}
for _cp in list(range(0xFB50, 0xFE00)) + list(range(0xFE70, 0xFF00)):
    _dec = unicodedata.decomposition(chr(_cp))
    if not _dec.startswith("<"):
        continue
    _tag, _rest = _dec.split(" ", 1)
    _parts = _rest.split()
    if _tag in ("<isolated>", "<final>", "<initial>", "<medial>"):
        _FORMS.setdefault(tuple(int(p, 16) for p in _parts), {}).setdefault(_tag[1:-1], _cp)

LETTERS = [0x0621] + list(range(0x0622, 0x063B)) + list(range(0x0640, 0x064B)) + [0x067E, 0x0686, 0x0698, 0x06A9, 0x06AF, 0x06CC]
LAM_ALEF = {a: _FORMS[(0x0644, a)] for a in (0x0622, 0x0623, 0x0625, 0x0627)}


def forms(cp):
    if cp == 0x0649:  # ALEF MAKSURA: right-joining in the FE70 block the EA uses
        return {"isolated": 0xFEEF, "final": 0xFEF0}
    if cp == 0x0640:
        return {"isolated": 0x0640, "final": 0x0640, "initial": 0x0640, "medial": 0x0640}
    return _FORMS.get((cp,), {})


def _joins_next(cp):
    return cp in LETTERS and "initial" in forms(cp)


def _joins_prev(cp):
    return cp in LETTERS and "final" in forms(cp)


def _transparent(cp):
    return 0x064B <= cp <= 0x065F or cp == 0x0670


def shape(text):
    src = [ord(c) for c in text]
    out = []
    i = 0
    while i < len(src):
        c = src[i]
        if c == 0x200C:
            i += 1
            continue
        if c not in LETTERS:
            out.append(c)
            i += 1
            continue
        p = i - 1
        while p >= 0 and _transparent(src[p]):
            p -= 1
        prev = p >= 0 and _joins_next(src[p])
        q = i + 1
        while q < len(src) and _transparent(src[q]):
            q += 1
        if c == 0x0644 and q < len(src) and src[q] in LAM_ALEF:
            iso = LAM_ALEF[src[q]]["isolated"]
            out.append(LAM_ALEF[src[q]]["final"] if prev else iso)
            i = q + 1
            continue
        nxt = q < len(src) and _joins_prev(src[q])
        f = forms(c)
        if "initial" in f:
            key = "medial" if prev and nxt else "final" if prev else "initial" if nxt else "isolated"
        else:
            key = "final" if prev and "final" in f else "isolated"
        out.append(f[key])
        i += 1
    return "".join(chr(c) for c in out)


def _is_digit(c):
    return "0" <= c <= "9" or "\u06f0" <= c <= "\u06f9" or "\u0660" <= c <= "\u0669"


def _cls(c):
    if _is_digit(c):
        return 2
    o = ord(c)
    if 0x0590 <= o <= 0x08FF or 0xFB1D <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
        return 1
    if c.isascii() and c.isalpha() or 0x00C0 <= o < 0x0590:
        return 2
    return 0


MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "<": ">", ">": "<", "\u00ab": "\u00bb", "\u00bb": "\u00ab"}


def visual(text, persian_digits=False, reorder=True):
    if persian_digits:
        text = "".join(chr(0x06F0 + int(c)) if "0" <= c <= "9" else c for c in text)
    s = shape(text)
    if not reorder:
        return s
    n = len(s)
    cls = [_cls(c) for c in s]
    for i, c in enumerate(s):
        if cls[i] == 0 and c in ".,:/%+-$\u066a\u066b\u066c" and (
                (i > 0 and _is_digit(s[i - 1])) or (i + 1 < n and _is_digit(s[i + 1]))):
            cls[i] = 2
    resolved = list(cls)
    for i in range(n):
        if cls[i] != 0:
            continue
        left = next((resolved[j] for j in range(i - 1, -1, -1) if resolved[j] in (1, 2)), 1)
        right = next((cls[j] for j in range(i + 1, n) if cls[j] in (1, 2)), 1)
        resolved[i] = 3 if left == 2 and right == 2 else 4
    runs = []
    for c, r in zip(s, resolved):
        ltr = r in (2, 3)
        if runs and runs[-1][0] == ltr:
            runs[-1][1].append(c)
        else:
            runs.append((ltr, [c]))
    out = []
    for ltr, chars in reversed(runs):
        out.extend(chars if ltr else [MIRROR.get(c, c) for c in reversed(chars)])
    return "".join(out)
