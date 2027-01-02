"""Small ordered protobuf codec. Field keys include the wire type.
Only descend into fields explicitly selected by the caller. Unknown bytes,
including strings, duplicated fields and empty messages stay intact.
"""

from pathlib import Path
import struct
from opsix_designs import DESIGNS, PROCESSORS, extra_controls


def var(n):
    if n < 0:
        raise ValueError("negative wire value")
    buf = bytearray()
    while n >= 128:
        buf.append(128 | (n & 127))
        n >>= 7
    return bytes(buf) + bytes([n])


def fields(raw):
    i = 0

    def number():
        nonlocal i
        n = 0
        for shift in range(0, 70, 7):
            if i >= len(raw):
                raise ValueError("short varint")
            b = raw[i]
            i += 1
            n |= (b & 127) << shift
            if b < 128:
                return n
        raise ValueError("large varint")

    out = []
    while i < len(raw):
        k = number()
        w = k & 7
        if k < 8 or w not in (0, 1, 2, 5):
            raise ValueError("invalid field")
        if w == 0:
            value = number()
        else:
            size = number() if w == 2 else (4 if w == 5 else 8)
            if size > len(raw) - i:
                raise ValueError("short field")
            value = raw[i : i + size]
            i += size
        out.append((k, value))
    return out


def pack(items):
    buf = bytearray()
    for k, value in items:
        buf += var(k)
        if k % 8 == 0:
            buf += var(value)
        else:
            if k % 8 == 2:
                buf += var(len(value))
            buf += value
    return bytes(buf)


def frame(raw):
    return struct.pack("<I", len(raw)) + raw


def split(raw):
    if raw[:4] != b"Korg":
        raise ValueError("bad signature")
    chunks = []
    i = 4
    while i < len(raw):
        if i + 4 > len(raw):
            raise ValueError("short header")
        n = struct.unpack_from("<I", raw, i)[0]
        i += 4
        if n > len(raw) - i:
            raise ValueError("truncated section")
        chunks.append(raw[i : i + n])
        i += n
    if len(chunks) != 3 or b".op6program" not in chunks[0]:
        raise ValueError("unknown program version")
    return chunks


def index(items, part):
    num, _, occ = part.partition(":")
    matches = [i for i, (k, _) in enumerate(items) if k >> 3 == int(num)]
    if not occ and len(matches) != 1:
        raise ValueError("missing or ambiguous field " + part)
    return matches[int(occ or 1) - 1]


def at(raw, path):
    for part in path.split("."):
        items = fields(raw)
        raw = items[index(items, part)][1]
    return raw


def put(raw, path, value):
    part, _, rest = path.partition(".")
    items = fields(raw)
    i = index(items, part)
    k, x = items[i]
    items[i] = (k, put(x, rest, value) if rest else value)
    return pack(items)


def param(x=0, integer=False, mods=b""):
    items = []
    if x:
        items.append((8, int(x)) if integer else (13, struct.pack("<f", x)))
    return pack(items + [(18, mods)])


P = "2.10.2"
V = P + ".3.3"
OSC = V + ".3"

# FM impulse ratios, second resonator coarse/fine, body Hz, bridge mode,
# effect number, directional sends (source, destination, percent).
MODELS = {
    "Glass Tendons": (
        4,
        1,
        1.01,
        213,
        2,
        1,
        [
            (1, 3, 90),
            (1, 4, 65),
            (2, 3, 45),
            (2, 4, 85),
            (3, 5, 60),
            (4, 5, 60),
            (5, 6, 75),
        ],
    ),
    "Hollow Meteor": (
        3,
        2,
        1.38,
        347,
        5,
        4,
        [
            (1, 3, 90),
            (2, 4, 95),
            (1, 4, 35),
            (3, 5, 75),
            (4, 5, 60),
            (5, 6, 80),
            (2, 6, 30),
        ],
    ),
    "Chitin Drum": (
        1,
        1,
        1.59,
        151,
        5,
        7,
        [(1, 3, 95), (2, 3, 80), (3, 5, 85), (5, 4, 80), (1, 6, 20), (4, 6, 85)],
    ),
}
for name, d in DESIGNS.items():
    MODELS[name] = (d.tip, *d.upper, d.body, *PROCESSORS[d.processor][:2], d.sends)

PREFIX = b"|Current Performance|Object|Tracks|0|Object|Program|Patches|0|Object|Voice|Oscillator|OPE"
DEST = {
    11: ("Output Level", 1, "15"),
    22: ("ADSR|Decay Time", 0, "2.2"),
    1: ("pitch|Pitch|Tune", 2, "21.8.3"),
}
# UI group, item and the corresponding modulation source wire ID
WHEEL = (1, 1, 1)
VELOCITY = (11, 2, 267)
L1, L2, L3 = [(21, i, 20006 + i) for i in (1, 2, 3)]


def mapping(n, dest, src):
    suffix, idx, _ = DEST[dest]
    path = PREFIX + f"{n}|{suffix}|{idx}".encode()
    return pack([(8, src[0]), (16, src[1]), (24, n), (32, dest), (90, path)])


def mod(source, depth):
    return pack(
        [
            (10, pack([(8, source)])),
            (18, pack([(37, struct.pack("<f", depth))])),
            (26, b""),
        ]
    )


def msg(*args):
    return pack([(8 * i + 2, x) for i, x in enumerate(args, 1) if x is not None])


def integer(i):
    return param(i, True)


def matrix(sends, outputs=(3, 4, 6)):
    # Each row is an input bus, preceded by its direct-output switch.
    lookup = {(dst, src): amt for src, dst, amt in sends}
    return pack(
        [
            (
                10,
                msg(
                    integer(dst in outputs),
                    *[param(lookup.get((dst, src), 0)) for src in range(1, 7)],
                ),
            )
            for dst in range(1, 7)
        ]
    )


def resonance(value):
    sign = value - 64
    return 98.5 * sign / (abs(sign) + 1.6 + 0.006 * (64 - abs(sign)) ** 2)


def operator(base, n, model, c, patches):
    design = DESIGNS.get(model)
    seed = design and n == 2 and design.waves[1][0] is None
    tip, coarse, fine, body, bridge, fx, _ = MODELS[model]
    mode = [0, 0, 5, 5, bridge, 5][n - 1]
    if seed:
        mode = 5
    is_comb = n in (3, 4, 6) or seed or (n == 5 and fx == 5)

    def mapped(dest, value, src, depth, existing=()):
        patches.append((18, mapping(n, dest, src)))
        mods = pack([(10, mod(i, 0)) for i in existing] + [(10, mod(src[2], depth))])
        return param(value, mods=mods)

    level = mapped(
        11,
        c[101 + n] * 100 / 127,
        [L1, WHEEL, L2, L3, L1, VELOCITY][n - 1],
        [4, 15, 4, -5, 5, 3 + 11 * c[25] / 127][n - 1],
        [20007],
    )
    if n <= 2:
        duration = (
            0.004 + 0.115 * (c[20] / 127) ** 2
            if n == 1
            else 0.002 + 0.04 * (c[21] / 127) ** 2
        )
        if design:
            duration = round(0.004 + design.decay[n - 1] * (c[19 + n] / 127) ** 2, 3)
        decay = mapped(22, duration, VELOCITY, 0.35 if n == 1 else 0.2)
    else:
        decay = param(1)
    env = msg(
        param(round(0.21 * (c[27] / 127) ** 2, 3) if design and n == 1 else 0),
        decay,
        param(round(c[28] * 0.33) if design and n == 1 else 0 if n <= 2 else 100),
        param(0.04 if n <= 2 else 3),
        param(),
        param(10 if n <= 2 else 6),
        param(6),
        msg(integer(1), b"", param(50), integer(1)),
    )
    if n in (1, 5):
        tune = param(mods=pack([(10, mod(i, 0)) for i in (20000, 20007)]))
    else:
        source, amount = {
            2: (WHEEL, 45),
            3: (VELOCITY, 22 * c[23] / 127),
            4: (L3, 16 * c[24] / 127),
            6: (L2, 4.5),
        }[n]
        tune = mapped(1, 0, source, amount, [20000, 20007])
    ratio = {2: tip, 4: coarse}.get(n, 1)
    tuning = fine if n == 4 else 1
    if design:
        if n == 5:
            ratio = design.carrier
        if n == 2 and not seed:
            tuning = round(1 + (c[29] - 64) * 0.007, 2)
        if n == (5 if bridge == 1 else 4):
            tuning = round(tuning + (c[31] - 64) * min(0.004, (2 - tuning) / 63), 2)
    pitch = msg(
        integer(n != 6),
        integer(2 * ratio),
        param(tuning),
        None,
        param(body if n == 6 else 440),
        param(),
        param(),
        msg(param(), param(), tune),
        param(),
    )
    effect = 5 if is_comb else fx if n == 5 else 1
    freq = fb = 0
    if is_comb:
        cc, span = {2: (29, 28), 3: (14, 6), 4: (16, 12), 5: (22, 32), 6: (18, 16)}[n]
        freq = span * (c[cc] - 64) / 64
        fb = resonance(c[26 if n == 5 else cc + 1])
    wave = 14
    if n <= 2:
        wave = 2 * (
            (design.waves[n - 1][0] or 7)
            if design
            else (
                {"Glass Tendons": 96, "Hollow Meteor": 97, "Chitin Drum": 11}[model]
                if n == 1
                else 9
                if tip == 4
                else 7
            )
        )
    pairs = [
        (0, 0),
        (0, 0),
        (0, 50),
        (0.006 + c[22] * 0.0005, 8) if effect == 4 else (0.15, 50),
        (freq, fb),
        (50, 0),
        (3 + c[22] * 0.55, 0) if effect == 7 else (0, 0),
        (8, 24),
        (0, 0),
        (0, 0),
    ]
    if design and n == 5:
        if fx == 3:
            pairs[2] = (round((c[22] - 64) * 0.55, 1), round((c[26] - 64) * 1.22))
        if fx == 4:
            pairs[3] = (
                round(0.002 + 0.194 * (c[22] / 127) ** 2, 3),
                round(0.59 * c[26]),
            )
        if fx == 8:
            pairs[7] = (round(2 + 14.5 * c[22] / 127, 2), round(3 + 21 * c[26] / 127))
        if bridge == 1:
            base = put(base, "24.1", param(round(c[26] * 100 / 127)))
            base = put(base, "24.2", param(round(c[22] * 100 / 127)))
        if bridge == 2:
            base = put(base, "25.2", param(round((c[26] - 64) * 1.25)))
    if design and n == 2 and not seed:
        base = put(base, "27.1", param(round(c[30] * 0.57)))
    effects = msg(
        integer(2 * effect),
        param(0 if mode == 5 else 50),
        *(msg(param(a), param(b)) for a, b in pairs),
    )
    for path, value in [
        ("2", env),
        ("15", level),
        ("19", integer(mode * 2)),
        ("21", pitch),
        ("22", msg(integer(wave))),
        ("29", effects),
        ("30", param([55, 80, 0, 0, 0, 0][n - 1])),
    ]:
        base = put(base, path, value)
    if mode == 2:
        base = put(base, "25.4", param(4 + c[22] * 0.55))
        base = put(base, "25.7", param(0))
    return base


def export_program(model, c, name, slot=0):
    import time

    if model not in MODELS:
        raise ValueError("Choose a physical model first")
    design = DESIGNS.get(model)
    extras = extra_controls(design) if design else {}
    if not all(
        isinstance(c.get(k), int) and 0 <= c[k] <= 127
        for k in [*range(14, 26), 71, 74, *range(102, 108), *extras]
    ):
        raise ValueError("Incomplete or out-of-range scene")
    if not (0 <= slot < 500):
        raise ValueError("Invalid program index")
    name = name.strip().encode("ascii", "replace")[:24]
    if not name:
        raise ValueError("Missing name")
    layout = Path(__file__).with_name("opsix_layout.bin").read_bytes()
    header, b, base = split(b"Korg" + layout)
    patches = []
    b = put(b, "1", name)
    b = put(b, OSC + ".2", integer(80))
    b = put(b, OSC + ".9", pack([(8, 1)]))
    sends = MODELS[model][-1]
    if design:
        sends = [
            (src, dst, round(c[41 + i] * 100 / 127))
            for i, (src, dst, _) in enumerate(sends)
        ]
    b = put(b, OSC + ".4", matrix(sends, design.outputs if design else (3, 4, 6)))
    for n in range(1, 7):
        b = put(b, OSC + f".1:{n}", operator(base, n, model, c, patches))
    b = put(b, "30.2", pack([(10, bytes([1, 16, 32]))] + patches + [(26, b"")] * 6))
    for i, speed in enumerate(design.rates if design else [0.37, 0.071, 0.13], 4):
        for root in [V + f".1.1:{i}", f"5:{i}"]:
            b = put(b, root + ".10.2", param(speed))
    b = put(b, V + ".4.12.1.2.1", struct.pack("<f", 72 + c[74] * 0.51))
    b = put(b, V + ".4.12.1.3", param(c[71] * 0.28))
    for i, wet in enumerate([9, 0, 13], 1):
        b = put(b, P + f".4.1:{i}.4.1.2", param(wet))
    stamp = struct.pack("<Q", int(time.time()))
    uid = b"Korg" + bytes([0, 0, 0, 0, 0, 5, 0, 0]) + struct.pack("<I", slot)
    meta = pack(
        [
            (10, uid),
            (18, name),
            (42, b"SFX/Perc"),
            (58, b"Comb Atlas"),
            (89, stamp),
            (97, stamp),
        ]
        + ([(136, slot)] if slot else [])
        + [(202, b"x18101"), (224, 3), (232, 1), (240, 2)]
    )
    result = b"Korg" + frame(header) + frame(b) + frame(meta)
    validate(result)
    return result


def validate(raw):
    header, b, m = split(raw)
    if at(m, "2") != at(b, "1") or at(m, "25") != b"x18101":
        raise ValueError("metadata mismatch")
    if at(b, OSC + ".2") != integer(80) or len(fields(at(b, OSC + ".4"))) != 6:
        raise ValueError("bad user algorithm")
    links = [v for k, v in fields(at(b, "30.2")) if k == 18]
    if len(links) != 12:
        raise ValueError("incomplete modulation")
    seen = set()
    for link in links:
        n, dest = at(link, "3"), at(link, "4")
        src = next(
            s
            for s in (WHEEL, VELOCITY, L1, L2, L3)
            if s[:2] == (at(link, "1"), at(link, "2"))
        )
        if link != mapping(n, dest, src) or (n, dest) in seen:
            raise ValueError("bad path")
        seen.add((n, dest))
        mods = fields(at(b, OSC + f".1:{n}." + DEST[dest][2] + ".2"))
        if len(mods) != DEST[dest][1] + 1 or at(mods[-1][1], "1.1") != src[2]:
            raise ValueError("source mismatch")
    return at(m, "2").decode("ascii")
