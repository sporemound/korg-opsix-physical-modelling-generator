"""Six additional instruments. Keep topology, ranges and USB paths together."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Design:
    short: str
    idea: str
    gesture: str
    waves: tuple  # oscillator identities and display names
    tip: int
    upper: tuple
    body: int
    processor: str
    carrier: int
    outputs: tuple
    sends: tuple
    character: tuple  # main, secondary, attack, pressure, op2 tune, op2 feedback
    decay: tuple
    rates: tuple


# A transient comb is gated by the second operator's decay envelope.
# Each algorithm is a directed acyclic graph. Recirculation is local to a comb.
DESIGNS = {
    "Cathedral Seed": Design(
        "Seed",
        "One pulse passes through a short comb before splitting.\nTwo cavities meet in a fourth comb, then a fixed fifth.",
        "Raise Seed feedback, then sweep Vault pitch.\nMute 4 -> 5 to hear the upper cavity disappear.",
        ((97, "Blue impulse"), (None, "Gated comb")),
        3,
        (2, 1.07),
        187,
        "Vault",
        4,
        (3, 5, 6),
        (
            (1, 2, 94),
            (2, 3, 83),
            (2, 4, 67),
            (1, 4, 21),
            (3, 5, 63),
            (4, 5, 52),
            (5, 6, 81),
            (3, 6, 24),
        ),
        (71, 114, 9, 0, 54, 107),
        (0.064, 0.31),
        (0.17, 0.063, 0.23),
    ),
    "Tidal Lung": Design(
        "Lung",
        "Pink air and a reed pulse sweep through a phaser.\nIts notches feed two pipes and a shared air chamber.",
        "Hold a key. Raise Breath pressure, then move Notch pitch\nagainst Pipe 2 pitch. Lower 5 -> 4 to thin the upper pipe.",
        ((96, "Pink air"), (8, "Saw reed")),
        2,
        (1, 1.49),
        428,
        "Notch",
        1,
        (3, 4, 6),
        (
            (1, 5, 84),
            (2, 5, 46),
            (5, 3, 84),
            (5, 4, 72),
            (2, 4, 25),
            (3, 6, 58),
            (4, 6, 46),
        ),
        (43, 94, 59, 48, 65, 28),
        (0.95, 0.29),
        (0.093, 0.19, 0.047),
    ),
    "Ion Choir": Design(
        "Ion",
        "Two isolated strings drive a ring modulator. The metallic\nsidebands excite a single cavity above the strings.",
        "Raise Ring depth and detune the ring oscillator.\nUse 3 -> 5 and 4 -> 5 to exchange the two voices.",
        ((11, "White hiss"), (9, "Triangle")),
        1,
        (1, 1.41),
        541,
        "Ring",
        3,
        (3, 4, 6),
        ((1, 3, 89), (2, 4, 91), (3, 5, 71), (4, 5, 65), (5, 6, 88), (2, 6, 18)),
        (112, 46, 18, 16, 66, 35),
        (0.35, 0.5),
        (0.23, 0.074, 0.13),
    ),
    "Fossil Clock": Design(
        "Fossil",
        "A resonant transient and a sharp pulse share a decimator.\nOne path bypasses it and sets the lower comb ringing.",
        "Sweep Clock frequency down as Bit depth falls.\nCompare the clean 1 -> 3 path with the crushed 5 -> 3.",
        ((6, "Stepped noise"), (None, "Gated comb")),
        5,
        (3, 1.11),
        293,
        "Clock",
        8,
        (3, 4, 6),
        (
            (1, 2, 80),
            (2, 5, 86),
            (1, 5, 43),
            (1, 3, 36),
            (5, 3, 62),
            (5, 4, 77),
            (3, 4, 29),
            (4, 6, 83),
        ),
        (57, 60, 4, 0, 73, 17),
        (0.052, 0.19),
        (0.41, 0.127, 0.32),
    ),
    "Mirror Ice": Design(
        "Mirror",
        "A glass strike and its delayed reflection take different\npaths. A fixed cavity drives the upper string from below.",
        "Sweep Reflection time while the tail rings. Raise the\n6 -> 4 send to pull the upper string toward the cavity.",
        ((96, "Pink ice"), (10, "Square strike")),
        4,
        (2, 1.27),
        119,
        "Reflection",
        1,
        (3, 4, 6),
        (
            (1, 3, 85),
            (2, 3, 43),
            (3, 5, 78),
            (2, 5, 46),
            (5, 6, 75),
            (5, 4, 52),
            (6, 4, 47),
            (1, 4, 22),
        ),
        (45, 78, 12, 0, 61, 23),
        (0.075, 0.047),
        (0.081, 0.033, 0.28),
    ),
    "Thorn Cello": Design(
        "Thorn",
        "A sustained bow scrapes a gated comb. The folded signal\ndrives a low string, a bridge resonance and a soundboard.",
        "Hold the note. Bring up Bow pressure, tilt Fold bias\nand raise 3 -> 4 to make the bridge answer the string.",
        ((11, "White friction"), (None, "Gated comb")),
        2,
        (1, 1.87),
        236,
        "Fold",
        1,
        (3, 4, 6),
        (
            (1, 2, 88),
            (1, 5, 34),
            (2, 5, 84),
            (5, 3, 81),
            (3, 4, 72),
            (2, 4, 23),
            (4, 6, 64),
            (3, 6, 39),
        ),
        (54, 75, 32, 32, 60, 111),
        (0.64, 0.43),
        (0.31, 0.059, 0.167),
    ),
}

# OP5 mode, effect index and live control descriptions.
# Each control has a label, a USB object path, and a storage field.
PROCESSORS = {
    "Vault": (
        5,
        5,
        ("Vault pitch", "Effect Operator|Comb Filter|Frequency", "29.7.1"),
        ("Vault feedback", "Effect Operator|Comb Filter|Feedback", "29.7.2"),
    ),
    "Notch": (
        5,
        3,
        ("Notch pitch", "Effect Operator|Phaser|Frequency", "29.5.1"),
        ("Notch feedback", "Effect Operator|Phaser|Feedback", "29.5.2"),
    ),
    "Ring": (
        1,
        1,
        ("Ring depth", "RING MODULATOR|Ring Depth", "24.2"),
        ("Ring shape", "RING MODULATOR|Shape", "24.1"),
    ),
    "Clock": (
        5,
        8,
        ("Clock frequency", "Effect Operator|Decimator|Frequency", "29.10.1"),
        ("Bit depth", "Effect Operator|Decimator|Bit", "29.10.2"),
    ),
    "Reflection": (
        5,
        4,
        ("Reflection time", "Effect Operator|Short Delay|Time", "29.6.1"),
        ("Echo feedback", "Effect Operator|Short Delay|Feedback", "29.6.2"),
    ),
    "Fold": (
        2,
        1,
        ("Fold gain", "Wave Folder|Gain", "25.4"),
        ("Fold bias", "Wave Folder|Bias", "25.2"),
    ),
}


def extra_controls(d):
    gated = d.waves[1][0] is None
    return {
        26: PROCESSORS[d.processor][3][0],
        27: "Exciter attack",
        28: {"Notch": "Breath pressure", "Fold": "Bow pressure"}.get(
            d.processor, "Exciter sustain"
        ),
        29: "Seed pitch" if gated else "Tip fine ratio",
        30: "Seed feedback" if gated else "Tip FM feedback",
        31: "Ring fine ratio" if d.processor == "Ring" else "Upper fine ratio",
        **{
            41 + i: f"OP{src} -> OP{dst}"
            for i, (src, dst, amount) in enumerate(d.sends)
        },
    }


def evolve(d, scene, rng, w, h, r, s, b):
    main, secondary, attack, pressure, tune, feedback = d.character

    def drift(center, depth):
        return max(0, min(127, round(center + w * rng.uniform(-depth, depth))))

    scene.update(
        {
            22: drift(main + (h - 0.5) * 24, 25),
            26: drift(secondary, 18),
            27: drift(attack * (1.4 - h), 10),
            28: drift(pressure * (1.45 - h), 8 if pressure else 0),
            29: drift(tune, 11),
            30: drift(feedback, 13),
            31: drift(64, 3 + 13 * s),
        }
    )
    # Rebalance excitation against the amount of energy in the body.
    for i, (src, dst, amount) in enumerate(d.sends):
        scale = 0.8 + 0.28 * b if dst == 6 else 0.85 + 0.22 * h if src == 1 else 0.98
        scene[41 + i] = drift(amount * 1.27 * scale, 16)
    for key in (102, 103, 104, 105, 106, 107):
        scene[key] = round(scene[key] * (0.81 if key in (102, 103) else 0.9))
    return scene


def guide(name):
    d = DESIGNS[name]
    rows = [
        name,
        "",
        d.idea,
        "",
        d.gesture,
        "",
        "Signal path",
        "OP1   " + d.waves[0][1],
        "OP2   " + d.waves[1][1] + f"   x{d.tip}",
        "OP3   Fundamental comb",
        f"OP4   Upper comb   x{d.upper[0] * d.upper[1]:.3f}",
        "OP5   " + d.processor + f"   x{d.carrier}",
        f"OP6   Fixed body   {d.body} Hz",
        "Outputs   " + ", ".join("OP" + str(x) for x in d.outputs),
        "",
        "Live USB edits the current sound. Save with WRITE.",
        "The routing sliders control the level of each connection.",
        "All comb feedback controls cross zero at 64.",
        "The mod wheel brings up OP2. Velocity bends OP3.",
        "Stop Drift or move any slider to hold the current state.",
    ]
    return "\n".join(rows)
