#!/usr/bin/env python3
"""Comb-resonator soundscape generator for the Korg opsix, played over MIDI.

Send the physical models directly to the opsix over USB networking
on Windows. Live MIDI is separate. A saved-slot write needs explicit opt-in.

    pip install dearpygui mido pyzmq  # also python-rtmidi outside Windows
    python opsix_pm_generator.py
"""

from __future__ import annotations

import math
import sys
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from opsix_designs import DESIGNS, PROCESSORS, extra_controls, evolve, guide


sys.path.insert(0, str(Path(__file__).resolve().parent / "opsix_lib"))


@dataclass(frozen=True)
class Control:
    cc: int
    label: str
    low: int  # generator range (what is musically or unmusically useful)
    high: int
    dest: str = ""  # Virtual Patch destination; empty = built-in opsix CC
    bipolar: bool = False
    source: str = ""  # optional CTRL multiplier for the CC source


def vp(cc, label, dest, low=0, high=127, bipolar=False, source=""):
    return Control(cc, label, low, high, dest, bipolar, source)


# Controls the opsix responds to without any Virtual Patch.
COMMON = (
    [
        Control(73, "Attack", 0, 110),
        Control(79, "Decay / release", 40, 127),
        Control(74, "Filter cutoff", 45, 127),
        Control(71, "Filter resonance", 0, 85),
        Control(81, "FX1", 0, 127),
        Control(82, "FX2", 0, 127),
        Control(83, "FX3", 20, 127),
    ]
    + [Control(108 + i, f"OP{i + 1} ratio", 0, 127) for i in range(6)]
    + [Control(102 + i, f"OP{i + 1} level", 75, 127) for i in range(6)]
)


@dataclass(frozen=True)
class Engine:
    idea: str
    operators: tuple
    routing: str
    patches: tuple  # up to 12 Controls used as Virtual Patches
    usb_controls: tuple = ()


def comb(cc, op):
    return (
        vp(cc, f"OP{op} comb pitch", f"OP{op} COMB FREQ", 0, 127, True),
        vp(cc + 1, f"OP{op} comb feedback", f"OP{op} COMB FB", 0, 127, True),
    )


ENGINES = {
    "Impossible Cathedral": Engine(
        "Three combs in series: resonances of rooms that cannot coexist.",
        (
            "OP1: FM mode, Pink noise, EG sustain 100",
            "OP2: Effect > COMB, OSC MIX 0",
            "OP3: Effect > COMB, OSC MIX 0",
            "OP4: Effect > COMB, OSC MIX 0",
            "OP5: FM mode, Sine, EG sustain 100",
            "OP6: off",
        ),
        "1->2, 2->3, 3->4 = 100; 5->2 = 40; Direct Out OP4 (optional OP3)",
        comb(14, 2)
        + comb(16, 3)
        + comb(18, 4)
        + (
            vp(20, "Velocity flips OP2 polarity", "OP2 COMB FB", source="Velocity"),
            vp(21, "LFO1 bends OP3", "OP3 COMB FREQ", 0, 90, source="LFO1"),
            vp(22, "LFO2 bends OP4", "OP4 COMB FREQ", 0, 90, source="LFO2"),
            vp(23, "Key warps OP4 tuning", "OP4 COMB FREQ", source="Note Number"),
        ),
    ),
    "Folded Abyss": Engine(
        "A wave folder trapped between two resonators: metal that grows harmonics.",
        (
            "OP1: FM mode, Blue noise, EG sustain 100",
            "OP2: Effect > COMB, OSC MIX 0",
            "OP3: Wave Folder, OSC MIX 0",
            "OP4: Effect > COMB, OSC MIX 0",
            "OP5: FM mode, Triangle, EG sustain 100",
            "OP6: off",
        ),
        "1->2, 2->3, 3->4 = 100; 5->3 = 35; Direct Out OP4",
        comb(14, 2)
        + comb(16, 4)
        + (
            vp(18, "Fold gain", "OP3 wave folder gain"),
            vp(19, "Fold asymmetry", "OP3 wave folder bias", bipolar=True),
            vp(20, "EG3 drives the folder", "OP3 wave folder gain", source="EG3"),
            vp(21, "LFO1 sweeps OP2", "OP2 COMB FREQ", 0, 110, source="LFO1"),
            vp(22, "Velocity flips OP4 polarity", "OP4 COMB FB", source="Velocity"),
            vp(23, "LFO3 rocks the bias", "OP3 wave folder bias", source="LFO3"),
        ),
    ),
    "Xeno Choir": Engine(
        "Two strings ring-modulated into a third: sum and difference voices.",
        (
            "OP1: FM mode, Saw, EG sustain 60",
            "OP2: Effect > COMB, OSC MIX 0",
            "OP3: FM mode, White noise, EG sustain 40",
            "OP4: Effect > COMB, OSC MIX 0",
            "OP5: Ring Mod mode, Sine",
            "OP6: Effect > COMB, OSC MIX 0",
        ),
        "1->2, 3->4 = 100; 2->5, 4->5 = 100; 5->6 = 100; Direct Out OP6 (OP2 low)",
        comb(14, 2)
        + comb(16, 4)
        + comb(18, 6)
        + (
            vp(20, "Ring depth", "OP5 ring mod depth"),
            vp(21, "LFO1 detunes OP4", "OP4 COMB FREQ", 0, 100, source="LFO1"),
            vp(22, "S&H LFO2 jumps OP6", "OP6 COMB FREQ", 0, 127, source="LFO2"),
            vp(23, "Key inverts OP2", "OP2 COMB FB", source="Note Number"),
        ),
    ),
}


# Keep the programmed pitch ratios on these instruments. Ratio CCs step
# through coarse settings and also move pitch-tracked effects.
CUSTOM = {
    "Tidal Organ": Engine(
        "A comb excites a moving filter cutoff at audio rate.\nA second, delayed copy of the comb bypasses the filter.",
        (
            "OP1 FM pink noise, sustain 65",
            "OP2 Effect COMB, ratio 2, SELF 3% (optional)",
            "OP3 Filter FM, Saw ratio 1, MG BPF12, cutoff 0, reso 15",
            "OP4 Effect SHORT DELAY, time 32 ms, FB 5",
            "OP5 Ring Mod, Sine ratio 1.01, depth 20, shape 0",
            "OP6 Effect PHASER, freq 0, FB 0",
        ),
        "1->2 85%, 2->3 40%, 2->4 75%, 3->5 85%, 4->5 45%\n  5->6 100%. Direct Out 4 and 6.",
        comb(14, 2)
        + (
            vp(16, "Throat", "OP3 FILTER CUTOFF", bipolar=True),
            vp(17, "Whistle", "OP3 FILTER RESO", 0, 84),
            vp(18, "Distance", "OP4 S.DLY TIME", 0, 105),
            vp(19, "Echo", "OP4 S.DLY FB", 0, 95),
            vp(20, "Ring", "OP5 RING DEPTH"),
            vp(21, "Edges", "OP5 RING SHAPE"),
            vp(22, "Notches", "OP6 PHASER FREQ", bipolar=True),
            vp(23, "Swirl", "OP6 PHASER FB", bipolar=True),
            vp(24, "Fluctuation", "OP4 S.DLY TIME", 0, 80, source="LFO3"),
            vp(25, "Bloom", "OP3 FILTER CUTOFF", source="EG3"),
        ),
    ),
    "Fossil Radio": Engine(
        "Pitch-tracked aliasing feeds two resonators. One branch\nfolds back into the other through a short delay.",
        (
            "OP1 FM Triangle ratio 0.5, FB 0",
            "OP2 Effect DEC, ratio 8, BIT at maximum",
            "OP3 Effect COMB, ratio 1",
            "OP4 Wave Folder, gain 5, bias 0",
            "OP5 Effect SHORT DELAY, time 12 ms, FB 0",
            "OP6 Effect COMB, ratio 3 x fine 1.01",
        ),
        "1->2 100%, 2->3 90%, 2->4 70%, 4->5 85%, 5->6 90%\n  5->3 35%. Direct Out 3 and 6.",
        comb(14, 3)
        + comb(16, 6)
        + (
            vp(18, "Clock", "OP2 DEC FREQ", bipolar=True),
            vp(19, "Resolution", "OP2 DEC BIT", 0, 64, bipolar=True),
            vp(20, "Fold", "OP4 FOLDER GAIN"),
            vp(21, "DC offset", "OP4 FOLDER BIAS", bipolar=True),
            vp(22, "Smear", "OP5 S.DLY TIME", 0, 106),
            vp(23, "Echo", "OP5 S.DLY FB", 0, 95),
            vp(24, "Excitation", "OP1 FM FB", 0, 105),
            vp(25, "Clock slips", "OP2 DEC FREQ", source="LFO2"),
        ),
    ),
}
ENGINES.update(CUSTOM)

# Relative controller targets for each instrument, then six output levels.
PROFILES = {
    "Impossible Cathedral": (
        [52, 101, 66, 31, 78, 98, 24, 40, 26, 40],
        [65, 94, 90, 79, 51, 0],
    ),
    "Folded Abyss": (
        [57, 28, 71, 100, 73, 59, 60, 30, 28, 51],
        [50, 89, 85, 78, 60, 0],
    ),
    "Xeno Choir": ([46, 102, 74, 32, 64, 96, 88, 40, 20, 36], [71, 63, 54, 87, 89, 72]),
    "Tidal Organ": (
        [58, 102, 76, 51, 26, 45, 91, 22, 61, 32, 18, 65],
        [61, 88, 82, 57, 92, 77],
    ),
    "Fossil Radio": (
        [56, 98, 73, 26, 52, 46, 60, 66, 23, 42, 56, 39],
        [83, 95, 73, 89, 81, 68],
    ),
}


def controls(engine):
    if engine in MODELS:
        return list(MODELS[engine].usb_controls or MODELS[engine].patches) + [
            c for c in COMMON if c.cc in (71, 74) or 102 <= c.cc <= 107
        ]
    return list(ENGINES[engine].patches) + [
        c for c in COMMON if engine not in CUSTOM or c.cc < 108
    ]


def generate(engine, rng, wildness, material="Frosted wire"):
    w = max(0, min(1, wildness))
    if engine in MODELS:
        return model_scene(engine, rng, w, material)
    patches, levels = PROFILES[engine]
    center = dict(enumerate(patches, 14))
    center.update(enumerate(levels, 102))
    center.update({73: 56, 79: 87, 74: 83, 71: 26, 81: 39, 82: 44, 83: 71})
    center.update(enumerate([14, 20, 15, 31, 12, 17], 108))
    spread = rng.uniform(-1, 1) * w
    scene = {}
    for c in controls(engine):
        cc = c.cc
        x = center[cc]
        lo, hi = c.low, c.high
        if c.dest.endswith("COMB FB") and not c.source:
            sign = 1 if x > 64 else -1
            if rng.random() < 0.35 * w:
                sign *= -1
            v = 64 + sign * (29 + w * rng.uniform(7, 29))
        elif c.dest.endswith("COMB FREQ") and not c.source:
            v = x + (1 if cc == 14 else -1) * spread * 26 + rng.gauss(0, 3)
        elif 102 <= cc <= 107:
            lo, hi = 0, 110
            v = x + rng.uniform(-19, 15) * w if x else 0
        elif cc >= 108:
            v = x + rng.uniform(-12, 35) * w
        else:
            v = x + rng.uniform(-1, 1) * (5 + 43 * w)
            if cc in (71, 82):
                hi = 66
        scene[cc] = max(lo, min(hi, round(v)))
    return scene


def tide(a, b, t, w):
    """Stagger motion, with one temporary swell per control between anchors."""
    if t <= 0 or t >= 1:
        return dict(a if t <= 0 else b)
    result = {}
    for cc, x in a.items():
        start = (cc * 7 % 13) / 48
        u = max(0, min(1, (t - start) / 0.75))
        s = u * u * (3 - 2 * u)
        amp = 0 if cc >= 102 or cc in (71, 82, 15, 17, 19) else 9 * w
        wave = math.sin(math.pi * u) ** 2 * math.sin(
            math.tau * (u * (1 + cc % 3) + cc * 0.37)
        )
        result[cc] = max(0, min(127, round(x + (b[cc] - x) * s + amp * wave)))
    return result


# Independent overlapping voices. Each part rests before its next entrance.
PARTS = [
    (0, 31, 26, [0, 0, -5, 0], 63),
    (3, 19, 14, [7, 13, 14, 6, 7], 49),
    (9, 13, 8, [26, 19, 25, 30, 22, 31], 38),
    (16, 23, 4, [37, 42, 36, 43, 38], 29),
]


def voices(seconds, root):
    active = {}
    for onset, period, length, offsets, vel in PARTS:
        i, phase = divmod(seconds - onset, period)
        if i >= 0 and phase < length:
            active[root + offsets[int(i) % len(offsets)]] = vel + int(
                10 * math.sin(i + onset)
            )
    return active


def impacts(t, root, velocity, period):
    # Staggered impacts leave room for the body to ring between contacts.
    wanted = {}
    for delay, rate, intervals, strength in [
        (0, 1, [0, 0, 7, 0, 12, 0, 1], 1),
        (0.39, 2.73, [19, 13, 24, 18], 0.58),
        (1.14, 4.37, [30, 25, 31], 0.39),
    ]:
        index, phase = divmod(t / period - delay, rate)
        if index >= 0 and phase < min(rate * 0.83, 5 / period):
            wanted[root + intervals[int(index) % len(intervals)]] = max(
                1, round(velocity * strength)
            )
    return wanted


class WindowsPort:
    """Native Windows short-message output, including on Python 3.14."""

    @staticmethod
    def devices():
        import ctypes as ct

        api = ct.windll.winmm
        names = {}
        for i in range(api.midiOutGetNumDevs()):
            caps = ct.create_string_buffer(84)  # MIDIOUTCAPSW
            if not api.midiOutGetDevCapsW(i, ct.byref(caps), 84):
                names[
                    f"{i} {ct.wstring_at(ct.addressof(caps) + 8, 32).split(chr(0))[0]}"
                ] = i
        return names

    def __init__(self, name):
        import ctypes as ct

        self.api = ct.windll.winmm
        self.handle = ct.c_void_p()
        if self.api.midiOutOpen(ct.byref(self.handle), self.devices()[name], 0, 0, 0):
            raise OSError("Cannot open MIDI port. Check other MIDI apps.")

    def send(self, msg):
        if self.api.midiOutShortMsg(self.handle, int.from_bytes(msg.bin(), "little")):
            raise OSError("MIDI send failed")

    def close(self):
        self.api.midiOutClose(self.handle)


# Two independent impulses, three resonances, one coupling element.
def instrument(idea, noise, transient, ratios, bridge, route, nonlinear):
    ops = (
        f"1 FM {noise}, A0 D22ms S0 R40ms, VEL 55",
        f"2 FM {transient}, A0 D9ms S0 R25ms, VEL 80",
        f"3 Effect COMB, ratio {ratios[0]}",
        f"4 Effect COMB, ratio {ratios[1]}",
        "5 " + bridge,
        f"6 Effect COMB, FIXED near {ratios[2]} Hz",
    )
    return Engine(
        idea,
        ops,
        route,
        comb(14, 3)
        + comb(16, 4)
        + comb(18, 6)
        + (
            vp(20, "Contact length", "OP1 DECAY TIME"),
            vp(21, "Tip length", "OP2 DECAY TIME"),
            vp(22, "Bridge drive", nonlinear),
            vp(23, "Impact bend", "OP3 COMB FREQ", source="EG3"),
            vp(24, "Sympathetic drift", "OP4 COMB FREQ", source="LFO3"),
            vp(25, "Force to body", "OP6 LEVEL", source="Velocity"),
        ),
    )


MODELS = {
    "Glass Tendons": instrument(
        "A pluck splits into two nearly unison strings. Their sum\nfolds against a body that stays put as you play up the keys.",
        "Pink noise",
        "Triangle x4",
        ("1", "1 x fine 1.01", 213),
        "Wave Folder, gain 4, bias 0",
        "1->3 90, 1->4 65, 2->3 45, 2->4 85\n  3->5 60, 4->5 60, 5->6 75. Out 3,4,6.",
        "OP5 FOLDER GAIN",
    ),
    "Hollow Meteor": instrument(
        "A mallet hits two inharmonic plate modes. The delayed\nreflection excites the body alongside a direct impact.",
        "Blue noise",
        "Sine x3",
        ("1", "2 x fine 1.38", 347),
        "Effect SHORT DELAY, TIME 6ms, FB 8",
        "1->3 90, 2->4 95, 1->4 35, 3->5 75, 4->5 60\n  5->6 80, 2->6 30. Out 3,4,6.",
        "OP5 S.DLY TIME",
    ),
    "Chitin Drum": instrument(
        "A skin drives a second membrane through saturation.\nThe shell hears both the strike and the lower membrane.",
        "White noise",
        "Sine x1",
        ("1", "1 x fine 1.59", 151),
        "Effect DRIVE, DRIVE 3, LOW 0 dB",
        "1->3 95, 2->3 80, 3->5 85, 5->4 80, 1->6 20\n  4->6 85. Out 3,4,6.",
        "OP5 DRIVE AMT",
    ),
}


def experimental(d):
    extra = extra_controls(d)
    labels = {
        14: "OP3 comb pitch",
        15: "OP3 comb feedback",
        16: "OP4 comb pitch",
        17: "OP4 comb feedback",
        18: "Body pitch",
        19: "Body feedback",
        20: "Contact length",
        21: "Seed length" if d.waves[1][0] is None else "Tip length",
        22: PROCESSORS[d.processor][2][0],
        23: "Velocity bend",
        24: "Sympathetic drift",
        25: "Force to body",
        **extra,
    }
    order = [
        20,
        21,
        27,
        28,
        29,
        30,
        22,
        26,
        31,
        14,
        15,
        16,
        17,
        18,
        19,
        23,
        24,
        25,
        *range(41, 41 + len(d.sends)),
    ]
    return Engine(
        d.idea, (), d.gesture, (), tuple(Control(k, labels[k], 0, 127) for k in order)
    )


MODELS.update({name: experimental(d) for name, d in DESIGNS.items()})
ENGINES = {**MODELS, **ENGINES}
# Hardness, ring duration, mode separation, body share, polarity of each mode.
MATERIALS = {
    "Frosted wire": (0.78, 0.90, 0.13, 0.25, (1, 1, 1)),
    "Wet porcelain": (0.45, 0.67, 0.36, 0.58, (1, -1, 1)),
    "Dead wood": (0.22, 0.28, 0.28, 0.77, (1, 1, -1)),
    "Inverted bell": (0.94, 0.81, 0.79, 0.42, (-1, 1, -1)),
    "Breathing hide": (0.12, 0.56, 0.49, 0.87, (1, -1, -1)),
    "Split crystal": (0.88, 0.92, 0.97, 0.66, (-1, -1, 1)),
}


def model_scene(engine, rng, w, material):
    h, r, s, b, signs = MATERIALS[material]

    def vary(v):
        return min(1, max(0, v + rng.uniform(-0.24, 0.24) * w))

    h, r, s, b = map(vary, (h, r, s, b))
    direction = rng.choice([-1, 1])

    def feedback(i, loss):
        return 64 + signs[i] * round(24 + 36 * r - loss)

    # Anchor the fundamental. The upper mode and cavity move independently.
    bridge = {"Glass Tendons": 80, "Hollow Meteor": 40, "Chitin Drum": 64}.get(
        engine, 64
    )
    values = [
        64 + rng.uniform(-3, 3) * w,
        feedback(0, 0),
        64 + direction * s * (6 + 41 * w),
        feedback(1, 4 * (1 - h)),
        64 + rng.uniform(-24, 24) * w,
        feedback(2, 9 - 6 * b),
        112 - 104 * h,
        72 - 65 * h,
        bridge * (0.18 + 0.52 * h + 0.30 * w),
        12 + 97 * h * w,
        5 + 89 * s * w,
        12 + 74 * b,
        49 + 39 * h,
        81 - 44 * h,
        88 - 32 * b,
        50 + 25 * s - 13 * b,
        65 + 21 * b,
        29 + 49 * b,
    ]
    scene = dict(zip([*range(14, 26), *range(102, 108)], map(round, values)))
    scene.update({74: round(56 + 61 * h), 71: round(8 + 19 * s)})
    if engine in DESIGNS:
        return evolve(DESIGNS[engine], scene, rng, w, h, r, s, b)
    return scene


def model_sheet(engine):
    if engine in DESIGNS:
        return guide(engine)
    e = MODELS[engine]
    lines = [
        engine,
        e.idea,
        "",
        "Start INIT, POLY, USER ALG. Enable OP1-6.",
        "EG times below in ms. For OP3-6 set A0 S100 R3s.",
        "Set OSC MIX 0 on processors. COMB FREQ and FB 0.",
        *e.operators,
        "",
        "Routes in %. Clear other sends, SELF and outs.",
        e.routing,
        "",
        "Virtual Patch   SRC -> DEST    INT (% of + range)",
    ]
    for c, depth in zip(e.patches, [6, 96, 18, 96, 32, 96, 8, 4, 55, 7, 3, 14]):
        src = f"CC{c.cc}" + (" +/-" if c.bipolar else " +")
        ctrl = f" CTRL {c.source}" if c.source else ""
        lines.append(f"{src}{ctrl} -> {c.dest}  +{depth}")
    return "\n".join(
        lines
        + [
            "",
            "EG3 A0 D90ms S0 R50ms. LFO3 sine 0.13 Hz.",
            "Use LPF12, cutoff 75%, reso 0. Start with FX off.",
            "Enable MIDI CC receive. Save as its own program.",
            "Start quiet. Check CC15 with a single hit before layering.",
            "Raise FB intensity gradually if the tail dies too soon.",
        ]
    )


def setup_sheet(engine: str) -> str:
    if engine in MODELS:
        return model_sheet(engine)
    e = ENGINES[engine]
    lines = [
        f"ENGINE: {engine}",
        e.idea,
        "",
        "Build once on the opsix, then save it as a program.",
        "",
        "OPERATORS (set each comb FREQ 0, FB 0; folder BIAS 0)",
        *("  " + o for o in e.operators),
        "",
        "USER ALG",
        "  " + e.routing,
        "",
        "VIRTUAL PATCHES (INT: start at +35%, FB +85%, then reduce to taste)",
    ]
    for i, c in enumerate(e.patches, 1):
        kind = "bipolar +/-" if c.bipolar else "unipolar +"
        if c.source:
            lines.append(f"  {i:2d}. SRC CC{c.cc} + -> {c.dest}; CTRL {c.source}")
        else:
            lines.append(f"  {i:2d}. SRC CC{c.cc} {kind} -> {c.dest}")
    lines += [
        "",
        "LFO1 slow triangle, LFO2 sample & hold, LFO3 very slow sine.",
        "EG3: long attack and decay.",
        "Processors OSC MIX 0, comb and processor sustain 100.               Effects: FX1 modulation, FX2 delay, FX3 long reverb.",
        "GLOBAL > MIDI: turn Control Change reception on.",
    ]
    return "\n".join(lines)


class Midi:
    def __init__(self):
        self.out = None
        self.sent = {}
        self.channel = 0

    def ports(self):
        import mido

        return (
            list(WindowsPort.devices())
            if sys.platform == "win32"
            else mido.get_output_names()
        )

    def open(self, name):
        import mido

        self.close()
        self.out = (
            WindowsPort(name) if sys.platform == "win32" else mido.open_output(name)
        )
        self.sent.clear()

    def close(self):
        if self.out:
            self.out.close()
            self.out = None

    def message(self, kind, **kw):
        import mido

        if not self.out:
            raise RuntimeError("Choose a MIDI output first.")
        self.out.send(mido.Message(kind, channel=self.channel, **kw))

    def send_scene(self, scene, force=False):
        """Send only the values that changed, unless forced."""
        for cc, value in scene.items():
            if force or self.sent.get(cc) != value:
                self.message("control_change", control=cc, value=value)
                self.sent[cc] = value


def audition(path, scene, root=48, velocity=76, channel=0):
    """Patch CCs followed by three isolated test strikes, at 1000 ticks/sec."""
    import mido

    song = mido.MidiFile(type=0, ticks_per_beat=500)
    track = song.add_track()
    track.append(mido.MetaMessage("set_tempo", tempo=500000))
    for cc, value in scene.items():
        track.append(
            mido.Message(
                "control_change", channel=channel, control=cc, value=value, time=3
            )
        )
    for n, force in [
        (root, max(1, velocity // 2)),
        (root, velocity),
        (root + 12, velocity),
    ]:
        track.append(
            mido.Message("note_on", note=n, velocity=force, channel=channel, time=550)
        )
        track.append(
            mido.Message("note_off", note=n, velocity=0, channel=channel, time=4450)
        )
    track.append(mido.MetaMessage("end_of_track", time=3000))
    song.save(str(path))


def native_name(engine, material):
    if engine in DESIGNS:
        return DESIGNS[engine].short + " " + material
    return (
        {"Glass Tendons": "Glass", "Hollow Meteor": "Meteor", "Chitin Drum": "Chitin"}[
            engine
        ]
        + " "
        + material
    )


def native_bank(folder, seed=404, wildness=0.78):
    from opsix_native import export_program

    rng = random.Random(seed)
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    for i, model in enumerate(MODELS):
        for j, material in enumerate(MATERIALS):
            name = native_name(model, material)
            slot = i * len(MATERIALS) + j
            scene = generate(model, rng, wildness, material)
            result = export_program(model, scene, name, slot)
            with (folder / f"{slot + 1:02d} {name}.op6program").open("xb") as f:
                f.write(result)


def display_sheet(model):
    if model in DESIGNS:
        return guide(model)
    if model not in MODELS:
        return setup_sheet(model)
    return (
        f"{model}  /  Native export (experimental)\n"
        + MODELS[model].idea
        + "\n\nLive USB follows sliders, New scene and Drift.\n"
        "The first change loads the full model. Later changes\n"
        "edit the running sound directly, up to 30 times/sec.\n"
        "Live edits never write a stored slot. Toggle Live USB\n"
        "off for local editing or back on to reconnect.\n"
        "Direct USB replaces the unsaved edit buffer.\n"
        "Backups are stored in USB Backups before transfer.\n"
        "Use WRITE on the synth to keep a sound.\n"
        "Optional slot writes are experimental.\n"
        "A MIDI port is only needed for notes or live CCs.\n\n"
        "Native programs store the scene inside six operators.\n"
        "Velocity changes contact length, pitch and body level.\n"
        "Use the mod wheel for more of the pitched exciter.\n"
        "Three slow LFOs move the resonators and bridge.\n"
        "CC23 becomes velocity bend in the exported program.\n"
        "Play keys directly on the synth. No mapping required.\n"
    )


def start_usb_transfer(model, material, scene, slot=None, title=None):
    """Send an immutable scene snapshot in an independent USB worker."""
    import subprocess
    import secrets
    from opsix_native import export_program

    if sys.platform != "win32":
        raise RuntimeError("USB adapter detection requires Windows.")
    if slot is not None and not 1 <= slot <= 500:
        raise ValueError("Choose a spare slot from 1 to 500.")
    app = Path(__file__).resolve().parent
    folder = app / "USB Exports"
    folder.mkdir(exist_ok=True)
    title = title or native_name(model, material)
    path = folder / (
        native_name(model, material) + "-" + secrets.token_hex(4) + ".op6program"
    )
    with path.open("xb") as f:
        f.write(export_program(model, scene, title, (slot or 1) - 1))
    cmd = [sys.executable, str(app / "opsix_usb.py"), "--program", str(path)]
    if slot is not None:
        cmd += ["--replace-slot", str(slot)]
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def run_gui():
    import dearpygui.dearpygui as dpg

    rng = random.Random()
    midi = Midi()
    first = next(iter(ENGINES))
    state = {
        "scene": generate(first, rng, 0.7),
        "from": None,
        "to": None,
        "start": 0.0,
        "last": 0.0,
        "notes": [],
    }
    saved: list[dict] = []

    def status(msg):
        dpg.set_value("status", msg)

    def guard(action):
        try:
            action()
            return True
        except ImportError:
            status("MIDI needs: pip install mido python-rtmidi (then restart)")
        except Exception as e:  # MIDI backends raise various types
            status(f"MIDI: {e}")
        dpg.set_value("drift", False)
        return False

    def engine():
        return dpg.get_value("engine")

    def diagram():
        d = DESIGNS.get(engine())
        if not d:
            return
        import math

        # Horizontal signal flow. Long sends curve away from adjacent nodes.
        order = {
            "Vault": (1, 2, 3, 4, 5, 6),
            "Notch": (1, 2, 5, 3, 4, 6),
            "Ring": (1, 2, 3, 4, 5, 6),
            "Clock": (1, 2, 5, 3, 4, 6),
            "Reflection": (1, 2, 3, 5, 6, 4),
            "Fold": (1, 2, 5, 3, 4, 6),
        }[d.processor]
        x = {op: 34 + i * 95 for i, op in enumerate(order)}
        parent = "topology"
        dpg.delete_item(parent, children_only=True)
        for i, (src, dst, _) in enumerate(d.sends):
            u, v = x[src], x[dst]
            strength = state["scene"][41 + i] / 127
            span = round((v - u) / 95)
            offset = 0 if span == 1 else (-1 if src % 2 else 1) * (19 + span * 10)
            angle = math.atan2(offset, (v - u) / 3)
            dx, dy = math.cos(angle), math.sin(angle)
            a = (u + dx * 19, 68 + dy * 19)
            b = (v - dx * 21, 68 + dy * 21)
            color = (
                int(60 + 90 * strength),
                int(73 + 148 * strength),
                int(86 + 136 * strength),
            )
            dpg.draw_bezier_cubic(
                a,
                (u + (v - u) / 3, 68 + offset),
                (v - (v - u) / 3, 68 + offset),
                b,
                color=color,
                thickness=1 + strength * 2,
                parent=parent,
            )
            dpg.draw_arrow(
                b, (b[0] - dx * 8, b[1] + dy * 8), color=color, size=6, parent=parent
            )
        for n, pos in x.items():
            color = (255, 188, 110) if n in d.outputs else (113, 221, 205)
            dpg.draw_circle(
                (pos, 68),
                17,
                color=color,
                fill=(29, 40, 50),
                thickness=2,
                parent=parent,
            )
            dpg.draw_text((pos - 5, 57), str(n), color=color, size=18, parent=parent)

    def show_values():
        for cc, value in state["scene"].items():
            dpg.set_value(f"cc{cc}", value)
        diagram()

    def stop_live():
        worker = state.pop("worker", None)
        if worker:
            worker.stop()
            state["retiring"] = worker
        state.pop("queued", None)

    def poll_live():
        old = state.get("retiring")
        if old and old.busy:
            return
        state.pop("retiring", None)
        if engine() not in MODELS or not dpg.get_value("live_usb"):
            if state.get("worker"):
                stop_live()
            return
        if state.get("transfer"):
            return
        worker = state.get("worker")
        if not worker:
            try:
                from opsix_live import LiveUSB

                worker = state["worker"] = LiveUSB()
                dpg.set_value("usb_info", "Connecting to opsix...")
            except Exception as exc:
                dpg.set_value("live_usb", False)
                dpg.set_value("usb_info", "USB unavailable")
                status(str(exc))
                return
        while not worker.events.empty():
            kind, msg = worker.events.get_nowait()
            if kind == "error":
                stop_live()
                dpg.set_value("live_usb", False)
                dpg.set_value("drift", False)
                dpg.set_value("usb_info", "Paused / toggle Live USB to reconnect")
                status("Live USB: " + msg[:140])
                return
            dpg.set_value("usb_info", msg)
        queued = state.pop("queued", None)
        if queued:
            worker.submit(*queued)

    def queue_live():
        if engine() in MODELS and dpg.get_value("live_usb"):
            state["queued"] = (
                engine(),
                state.get("title") or native_name(engine(), dpg.get_value("material")),
                dict(state["scene"]),
            )

    def toggle_live(_, enabled):
        if enabled:
            dpg.set_value("live_cc", False)
            queue_live()
        else:
            stop_live()
            dpg.set_value("usb_info", "Local editing")

    def toggle_cc(_, enabled):
        if enabled and dpg.get_value("live_usb"):
            dpg.set_value("live_usb", False)
            toggle_live(None, False)

    def live_cc():
        return engine() not in MODELS or dpg.get_value("live_cc")

    def push(force=False):
        return guard(lambda: midi.send_scene(state["scene"], force))

    def slider(_, value, cc):
        state["scene"][cc] = value
        if 41 <= cc < 50:
            diagram()
        dpg.set_value("drift", False)
        queue_live()
        if midi.out and live_cc():
            push()

    def build_sliders():
        dpg.delete_item("sliders", children_only=True)
        dpg.delete_item("coupling", children_only=True)
        extended = engine() in DESIGNS
        dpg.configure_item("network", show=extended)
        dpg.configure_item("sheet", height=279 if extended else -30)
        diagram()
        for c in controls(engine()):
            dpg.add_slider_int(
                parent="coupling" if extended and 41 <= c.cc < 50 else "sliders",
                tag=f"cc{c.cc}",
                user_data=c.cc,
                label=c.label if extended else f"{c.label} (CC{c.cc})",
                min_value=0,
                max_value=127,
                width=370 if extended and 41 <= c.cc < 50 else 220,
                callback=slider,
                default_value=state["scene"][c.cc],
            )

    def choose_engine(*_):
        state.pop("title", None)
        dpg.configure_item("syx_buttons", show=engine() in MODELS)
        notes_off()
        state["to"] = None
        dpg.configure_item("material", enabled=engine() in MODELS)
        midi.sent.clear()
        dpg.set_value("drift", False)
        state["scene"] = target()
        build_sliders()
        dpg.set_value("sheet", display_sheet(engine()))
        for tag in ("native_button", "usb_send"):
            dpg.configure_item(
                tag, enabled=engine() in MODELS and not state.get("transfer")
            )
        dpg.configure_item("live_usb", enabled=engine() in MODELS)
        if engine() in MODELS:
            queue_live()
        else:
            stop_live()
            dpg.set_value("usb_info", "MIDI-only engine")
        status(
            "USB live edits target the temporary edit buffer only."
            if engine() in MODELS
            else "Live MIDI only. Select your matching hand-mapped program."
        )

    def target():
        return generate(engine(), rng, dpg.get_value("wild"), dpg.get_value("material"))

    def new_scene(*_):
        state.pop("title", None)
        dpg.set_value("drift", False)
        state["scene"] = target()
        show_values()
        queue_live()
        if midi.out and live_cc():
            push()

    def refresh(*_):
        notes_off()

        def go():
            ports = midi.ports()
            dpg.configure_item("port", items=ports)
            match = next((p for p in ports if "opsix" in p.lower()), "")
            if match:
                dpg.set_value("port", match)
                midi.open(match)
                status(f"Connected to {match}")
            else:
                status(
                    "Direct USB works without a MIDI port. Select a MIDI output only for live controls."
                )

        guard(go)

    def connect(_, name):
        notes_off()
        if guard(lambda: midi.open(name)):
            status(f"Connected to {name}")

    def send(*_):
        if engine() in MODELS and dpg.get_value("live_usb"):
            status("Turn Live USB off before sending manual MIDI CCs.")
            return
        if push(force=True):
            status(
                f"Sent {len(state['scene'])} MIDI CCs on channel {midi.channel + 1}. No program transferred."
            )

    def notes_off(*_):
        state["play"] = None
        if midi.out:
            guard(lambda: play({}))

    def play(wanted):
        for n in state["notes"][:]:
            if n not in wanted:
                midi.message("note_off", note=n)
                state["notes"].remove(n)
        for n, velocity in wanted.items():
            if n not in state["notes"]:
                midi.message("note_on", note=n, velocity=velocity)
                state["notes"].append(n)

    def start(mode):
        notes_off()
        if not live_cc() or push(True):
            state.update(play=mode, onset=time.monotonic())

    def panic(*_):
        dpg.set_value("drift", False)
        dpg.set_value("live_usb", False)
        toggle_live(None, False)
        notes_off()
        if midi.out:
            guard(lambda: midi.message("control_change", control=120, value=0))

    def perform(now):
        mode = state.get("play")
        if not mode:
            return
        t = now - state["onset"]
        root = dpg.get_value("root")
        velocity = dpg.get_value("vel")
        if mode == "strike":
            if t >= 4:
                notes_off()
                return
            wanted = {root: velocity}
        elif engine() in MODELS:
            wanted = impacts(t, root, velocity, dpg.get_value("interval"))
        else:
            wanted = voices(t, root)
        if not guard(lambda: play(wanted)):
            notes_off()

    def set_channel(_, value):
        notes_off() if state["notes"] else None
        midi.channel = value - 1
        midi.sent.clear()

    def send_usb():
        if state.get("transfer"):
            return
        slot = dpg.get_value("usb_slot") if dpg.get_value("usb_replace") else None
        if slot is not None and not 1 <= slot <= 500:
            status("Enter a spare slot (1-500) and enable replacement for that slot.")
            return
        dpg.set_value("drift", False)
        notes_off()
        stop_live()
        if state.get("retiring") and state["retiring"].busy:
            state["retiring"].thread.join(timeout=0.12)
            if state["retiring"].busy:
                status("Live USB is finishing a change. Wait before a manual transfer.")
                return
        try:
            state["transfer"] = start_usb_transfer(
                engine(),
                dpg.get_value("material"),
                dict(state["scene"]),
                slot,
                state.get("title"),
            )
            state["transfer_start"] = time.monotonic()
            for tag in (
                "usb_send",
                "usb_slot",
                "usb_replace",
                "native_button",
            ):
                dpg.disable_item(tag)
            status(
                f"Direct USB: verifying stored slot {slot} before backup."
                if slot
                else "Direct USB: backing up the edit buffer and sending the complete program..."
            )
        except Exception as exc:
            status(f"Transfer could not start. {exc}")

    def poll_usb():
        proc = state.get("transfer")
        if not proc:
            return
        if proc.poll() is None:
            if time.monotonic() - state["transfer_start"] < 75:
                return
            proc.kill()
            proc.communicate()
            message = "USB timeout. Check the synth before retrying."
        else:
            output = proc.communicate()[0].strip()
            message = (
                output.splitlines()[-1][:175]
                if output
                else "No transfer confirmation. Check the hardware slot."
            )
        state["transfer"] = None
        dpg.set_value("usb_replace", False)
        for tag in ("usb_send", "native_button"):
            dpg.configure_item(tag, enabled=engine() in MODELS)
        for tag in ("usb_slot", "usb_replace"):
            dpg.enable_item(tag)
        status(message)

    def open_patch(_, data):
        try:
            from opsix_files import recover

            path = Path(data["file_path_name"])
            with path.open("rb") as handle:
                model, mat, scene, title = recover(handle.read(524289), MATERIALS)
        except Exception as exc:
            status(f"Cannot open Atlas patch. {exc}")
            return
        dpg.set_value("engine", model)
        dpg.set_value("material", mat)
        dpg.set_value("usb_replace", False)
        choose_engine()
        state.update(scene=scene, title=title)
        show_values()
        queue_live()
        status(
            f"Opened {title}. "
            + (
                "Queued for USB."
                if dpg.get_value("live_usb")
                else "Click Send to opsix to transfer."
            )
        )

    def begin_syx(bank):
        from opsix_files import dx_bank, archive

        model, mat, scene = engine(), dpg.get_value("material"), dict(state["scene"])
        name = native_name(model, mat)
        if bank:
            scenes = [(model, scene)] + [
                (x["engine"], x["cc"]) for x in saved if x["engine"] in MODELS
            ][:31]
            variations = random.Random(rng.getrandbits(64))
            while len(scenes) < 32:
                scenes.append(
                    (model, generate(model, variations, dpg.get_value("wild"), mat))
                )
            state["syx"] = dx_bank(scenes)
        else:
            state["syx"] = archive(model, mat, scene, state.get("title") or name)
        dpg.configure_item(
            "syx_dialog", default_filename=name + (" DX7-32" if bank else " Atlas")
        )
        dpg.show_item("syx_dialog")

    def save_syx(_, data):
        try:
            path = Path(data["file_path_name"]).with_suffix(".syx")
            with path.open("xb") as handle:
                handle.write(state["syx"])
            status(f"Saved {path.name}.")
        except OSError as exc:
            status(f"Cannot save SysEx. {exc}")

    def begin_native():
        dpg.set_value("drift", False)
        name = native_name(engine(), dpg.get_value("material"))
        state["snapshot"] = (engine(), dict(state["scene"]))
        dpg.configure_item("native_dialog", default_filename=name)
        dpg.show_item("native_dialog")

    def save_native(_, data):
        try:
            from opsix_native import export_program

            path = Path(data["file_path_name"]).with_suffix(".op6program")
            model, scene = state["snapshot"]
            result = export_program(model, scene, path.stem)
            with path.open("xb") as handle:
                handle.write(result)
            status(f"Exported complete program to {path.name}.")
        except FileExistsError:
            status("File exists. Choose another program name.")
        except Exception as exc:
            status(f"Native export failed: {exc}")

    def save_midi(_, data):
        try:
            path = Path(data["file_path_name"]).with_suffix(".mid")
            audition(
                path,
                state["scene"],
                dpg.get_value("root"),
                dpg.get_value("vel"),
                midi.channel,
            )
            status(f"Saved {engine()} audition to {path}")
        except Exception as exc:
            status(str(exc))

    def keep(*_):
        saved.append(
            {
                "engine": engine(),
                "material": dpg.get_value("material"),
                "cc": dict(state["scene"]),
            }
        )
        dpg.configure_item(
            "saved",
            items=[
                f"{i + 1:02d}  {s['engine'].split()[0]} {s['material'] if s['engine'] in MODELS else ''}"
                for i, s in enumerate(saved)
            ],
        )

    def recall(_, label):
        changed = engine() != saved[int(label.split()[0]) - 1]["engine"]
        item = saved[int(label.split()[0]) - 1]
        dpg.set_value("engine", item["engine"])
        dpg.set_value("material", item["material"])
        choose_engine()
        state["scene"] = dict(item["cc"])
        show_values()
        queue_live()
        if midi.out and not changed and live_cc():
            push(force=True)

    def export(_, data):
        path = Path(data["file_path_name"]).with_suffix(".json")
        items = saved or [
            {
                "engine": engine(),
                "material": dpg.get_value("material"),
                "cc": state["scene"],
            }
        ]
        try:
            path.write_text(json.dumps(items, indent=1), encoding="utf-8")
            status(f"Saved {len(items)} scene(s) to {path}")
        except OSError as e:
            status(f"Could not save: {e}")

    def load(_, data):
        try:
            items = json.loads(Path(data["file_path_name"]).read_text(encoding="utf-8"))
            loaded = []
            for s in items:
                valid = {c.cc for c in controls(s["engine"])}
                cc = {int(k): max(0, min(127, int(v))) for k, v in s["cc"].items()}
                if set(cc) != valid:
                    raise ValueError("scene does not match this version")
                if s.get("material", "Frosted wire") not in MATERIALS:
                    raise ValueError("Unknown material")
                loaded.append(
                    {
                        "engine": s["engine"],
                        "material": s.get("material", "Frosted wire"),
                        "cc": cc,
                    }
                )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            status(f"Could not load: {e}")
            return
        saved.clear()
        saved.extend(loaded)
        dpg.configure_item(
            "saved",
            items=[
                f"{i + 1:02d}  {s['engine'].split()[0]} {s['material'] if s['engine'] in MODELS else ''}"
                for i, s in enumerate(saved)
            ],
        )
        status(f"Loaded {len(saved)} scene(s).")

    def tick():
        """Drift: glide towards a new scene, then pick the next one."""
        poll_usb()
        poll_live()
        now = time.monotonic()
        perform(now)
        if not dpg.get_value("drift"):
            state["to"] = None
            return
        if now - state["last"] < 0.05:
            return
        state["last"] = now
        if state["to"] is None:
            state.update({"from": dict(state["scene"]), "start": now, "to": target()})
        t = min(1.0, (now - state["start"]) / dpg.get_value("glide"))
        state["scene"] = tide(state["from"], state["to"], t, dpg.get_value("wild"))
        show_values()
        queue_live()
        if live_cc():
            push()
        if t >= 1:
            state["to"] = None

    dpg.create_context()
    dpg.configure_app(manual_callback_management=True)
    with dpg.file_dialog(
        directory_selector=False,
        show=False,
        callback=save_midi,
        tag="mid_dialog",
        width=600,
        height=400,
        default_filename="opsix_hit",
    ):
        dpg.add_file_extension(".mid")
    with dpg.file_dialog(
        directory_selector=False,
        show=False,
        callback=save_native,
        tag="native_dialog",
        width=700,
        height=440,
        default_filename="Comb Atlas",
    ):
        dpg.add_file_extension(".op6program")
    with dpg.file_dialog(
        show=False, callback=open_patch, tag="patch_dialog", width=760, height=470
    ):
        dpg.add_file_extension("Atlas patches{.op6program,.syx}")
        dpg.add_file_extension(".*")
    with dpg.file_dialog(
        show=False, callback=save_syx, tag="syx_dialog", width=720, height=450
    ):
        dpg.add_file_extension(".syx")
    for tag, cb in (("save_dialog", export), ("load_dialog", load)):
        with dpg.file_dialog(
            directory_selector=False,
            show=False,
            callback=cb,
            tag=tag,
            width=600,
            height=400,
            default_filename="opsix_scenes",
        ):
            dpg.add_file_extension(".json")

    with dpg.window(tag="main"):
        with dpg.group(horizontal=True):
            dpg.add_checkbox(
                label="Live USB",
                tag="live_usb",
                default_value=True,
                callback=toggle_live,
            )
            dpg.add_text("Waiting for USB", tag="usb_info", color=(103, 214, 200))
            dpg.add_text(
                "Sliders, New scene and Drift replace unsaved edits. No slot writes."
            )
        with dpg.group(horizontal=True):
            dpg.add_input_int(
                label="USB slot (1-500)",
                tag="usb_slot",
                default_value=0,
                width=110,
                callback=lambda: dpg.set_value("usb_replace", False),
            )
            dpg.add_checkbox(
                label="Replace stored slot instead (experimental)",
                tag="usb_replace",
            )
            dpg.add_button(label="Send to opsix", tag="usb_send", callback=send_usb)
            dpg.add_text("Default: edit buffer only. Replaces unsaved edits.")
        with dpg.group(horizontal=True):
            dpg.add_combo(
                list(MODELS),
                default_value=first,
                tag="engine",
                label="Engine",
                width=200,
                callback=choose_engine,
            )
            dpg.add_combo([], tag="port", label="MIDI out", width=200, callback=connect)
            dpg.add_button(label="Refresh", callback=refresh)
            dpg.add_slider_int(
                tag="channel",
                label="Channel",
                min_value=1,
                max_value=16,
                default_value=1,
                width=120,
                callback=set_channel,
            )
        with dpg.group(horizontal=True):
            dpg.add_button(label="New scene", callback=new_scene)
            dpg.add_button(
                label="Export .op6program...",
                tag="native_button",
                callback=begin_native,
            )
            dpg.add_button(label="Send MIDI CCs only", callback=send)
            dpg.add_slider_float(
                tag="wild",
                label="Wildness",
                default_value=0.7,
                min_value=0,
                max_value=1,
                width=120,
            )
            dpg.add_checkbox(tag="live_cc", label="Auto CC (PM)", callback=toggle_cc)
            dpg.add_checkbox(tag="drift", label="Drift")
            dpg.add_slider_float(
                tag="glide",
                label="Glide s",
                default_value=20,
                min_value=1,
                max_value=120,
                width=120,
            )
        with dpg.group(horizontal=True):
            dpg.add_combo(
                list(MATERIALS),
                tag="material",
                default_value=next(iter(MATERIALS)),
                label="Material",
                width=165,
                callback=new_scene,
            )
            dpg.add_slider_int(
                tag="vel",
                label="Force",
                min_value=1,
                max_value=127,
                default_value=72,
                width=125,
            )
            dpg.add_slider_float(
                tag="interval",
                label="Impact spacing (s)",
                min_value=0.35,
                max_value=12,
                default_value=2.8,
                width=150,
            )
        with dpg.group(horizontal=True):
            dpg.add_slider_int(
                tag="root",
                label="Root note",
                default_value=36,
                min_value=12,
                max_value=84,
                width=150,
            )
            dpg.add_button(label="Strike", callback=lambda: start("strike"))
            dpg.add_button(label="Evolve", callback=lambda: start("loop"))
            dpg.add_button(label="Panic", callback=panic)
            dpg.add_button(label="Stop notes", callback=notes_off)
            dpg.add_button(label="Keep scene", callback=keep)
            dpg.add_button(
                label="Export MIDI...", callback=lambda: dpg.show_item("mid_dialog")
            )
            dpg.add_button(
                label="Save...", callback=lambda: dpg.show_item("save_dialog")
            )
            dpg.add_button(
                label="Load...", callback=lambda: dpg.show_item("load_dialog")
            )
        with dpg.group(horizontal=True):
            with dpg.child_window(tag="sliders", width=460, height=-30):
                pass
            with dpg.group():
                dpg.add_input_text(
                    tag="sheet",
                    multiline=True,
                    readonly=True,
                    width=555,
                    height=-30,
                    default_value=display_sheet(first),
                )
                with dpg.group(tag="network", show=False):
                    dpg.add_text(
                        "SIGNAL FLOW    /    Gold = direct outputs",
                        color=(246, 190, 121),
                    )
                    dpg.add_drawlist(tag="topology", width=550, height=135)
                    dpg.add_group(tag="coupling")
            with dpg.child_window(width=-1, height=-30):
                dpg.add_text("Complete patches", color=(103, 214, 200))
                dpg.add_button(
                    label="Open .op6program / Atlas .syx",
                    callback=lambda: dpg.show_item("patch_dialog"),
                )
                dpg.add_text("Live USB sends on open.")
                with dpg.group(tag="syx_buttons"):
                    dpg.add_button(
                        label="Export Atlas .syx", callback=lambda: begin_syx(False)
                    )
                    dpg.add_text("Full patch. Reopen here for USB.")
                    dpg.add_button(
                        label="Export DX7 bank .syx", callback=lambda: begin_syx(True)
                    )
                    dpg.add_text("32 FM approximations only.")
                dpg.add_separator()
                dpg.add_checkbox(
                    tag="legacy",
                    label="Include MIDI-only templates",
                    callback=lambda _, v: dpg.configure_item(
                        "engine", items=list(ENGINES if v else MODELS)
                    ),
                )
                dpg.add_text("Kept scenes")
                dpg.add_listbox(
                    [], tag="saved", num_items=11, width=-1, callback=recall
                )
        dpg.add_text("Ready.", tag="status")

    build_sliders()
    dpg.create_viewport(
        title="opsix | Comb Atlas | 9 models | Live USB", width=1390, height=895
    )
    dpg.setup_dearpygui()
    dpg.set_primary_window("main", True)
    refresh()
    dpg.show_viewport()
    try:
        while dpg.is_dearpygui_running():
            dpg.run_callbacks(dpg.get_callback_queue() or [])
            tick()
            dpg.render_dearpygui_frame()
    finally:
        stop_live()
        if state.get("transfer") and state["transfer"].poll() is None:
            state["transfer"].kill()
            state["transfer"].communicate()
        if state["notes"]:
            notes_off()
        midi.close()
        dpg.destroy_context()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--bank":
        import argparse

        parser = argparse.ArgumentParser()
        parser.add_argument("--bank", required=True, type=Path)
        parser.add_argument("--seed", type=int, default=404)
        parser.add_argument("--wildness", type=float, default=0.78)
        args = parser.parse_args()
        native_bank(args.bank, args.seed, args.wildness)
    else:
        run_gui()
