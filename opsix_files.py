"""Native scene recovery and two distinct MIDI SysEx file formats."""

import base64
import json
import math
import struct
from opsix_native import MODELS, OSC, at, export_program, split, validate, resonance

DX = bytes.fromhex("f0 43 00 09 20 00")
ATLAS = b"\xf0\x7dATLAS1"


def packet(header, data):
    return header + data + bytes([(-sum(data)) & 127, 247])


def archive(model, material, scene, name):
    program = export_program(model, scene, name)
    payload = json.dumps(
        [model, material, scene, base64.b64encode(program).decode()],
        separators=(",", ":"),
    ).encode()
    return packet(ATLAS, payload)


def recover(raw, materials):
    from opsix_live import bindings, wire_value

    if len(raw) > 524288:
        raise ValueError("Oversized file")
    if raw.startswith(DX):
        raise ValueError(
            "DX7 banks are FM exports. Open an Atlas archive or native patch."
        )
    if raw.startswith(ATLAS):
        payload = raw[len(ATLAS) : -2]
        if packet(ATLAS, payload) != raw or max(payload) > 127:
            raise ValueError("Bad archive checksum")
        model, material, cc, encoded = json.loads(payload)
        program = base64.b64decode(encoded, validate=True)
        scene = {int(k): v for k, v in cc.items()}
        if (
            material not in materials
            or set(scene) != set(bindings(model))
            or any(type(v) != int or not 0 <= v <= 127 for v in scene.values())
        ):
            raise ValueError("Invalid scene")
        name = validate(program)
        body = split(program)[1]
    else:
        name = validate(raw)
        body = split(raw)[1]
        hz = struct.unpack("<f", at(body, OSC + ".1:6.21.5.1"))[0]
        model = next((m for m, v in MODELS.items() if v[3] == hz), None)
        if not model:
            raise ValueError("Not a Comb Atlas program")
        material = next(
            (x for x in materials if name.endswith(x)), next(iter(materials))
        )
        paths = bindings(model)

        def values(buf):
            return {
                k: struct.unpack("<f", wire_value(buf, p)[1:])[0]
                for k, (_, p) in paths.items()
            }

        # Each control is monotone. Search all controls simultaneously,
        # choosing the lowest matching position for quantized parameters.
        wanted = values(body)
        scene = dict.fromkeys(paths, 0)
        high = dict.fromkeys(paths, 127)
        for _ in range(7):
            mid = {k: (scene[k] + high[k]) // 2 for k in paths}
            got = values(split(export_program(model, mid, name))[1])
            for k in paths:
                if got[k] < wanted[k]:
                    scene[k] = mid[k] + 1
                else:
                    high[k] = mid[k]
    if split(export_program(model, scene, name))[1] != body:
        raise ValueError("Program differs from this version's models")
    return model, material, scene, name


def dx_voice(model, c, index):
    # DX7 algorithm 5, three modulator/carrier pairs. The final pair
    # uses a fixed-frequency body and a short, feedback-rich transient.
    tip, coarse, fine, hz, *_ = MODELS[model]
    out = bytearray()
    for op in range(6, 0, -1):
        pair = (op - 1) // 2
        pitch = 14 + pair * 2
        fb = resonance(c[pitch + 1])
        fixed = op == 5
        ratio = [1, coarse * fine, hz][pair] * 2 ** (
            (c[pitch] - 64) * [6, 12, 16][pair] / 768
        )
        if fb < 0:
            ratio *= 0.5
        mod = op % 2 == 0
        if mod:
            ratio = [tip, tip + 0.5, 2][pair]
        if fixed:
            log = math.log10(ratio)
            a = int(log)
            b = round((log - a) * 100)
            if b == 100:
                a, b = a + 1, 0
        else:
            ratio = max(0.5, ratio)
            a = int(ratio)
            b = min(99, round((ratio / (a or 0.5) - 1) * 100))
        attack = 99 - round(c.get(27, 0) * 0.38)
        decay = (
            95 - round(c[[20, 21, 22][pair]] * 0.48)
            if mod
            else 88 - round(abs(fb) * 0.64)
        )
        sustain = round(c.get(28, 0) * 0.46)
        level = c[([102, 103, 106] if mod else [104, 105, 107])[pair]]
        out.extend(
            [
                attack,
                decay,
                decay,
                55,
                99,
                sustain,
                sustain,
                0,
                39,
                0,
                0,
                0,
                56,
                12,
                round(level * (0.69 if mod else 0.73)),
                a * 2 + fixed,
                b,
            ]
        )
    out.extend(
        [99] * 4 + [50] * 4 + [4, round(c[22] * 7 / 127), 24, 12, c[24] // 6, 0, 32, 24]
    )
    out.extend(f"{index:02d}{model.replace(' ', '').upper():8}"[:10].encode("ascii"))
    return out


def dx_bank(scenes):
    if len(scenes) != 32:
        raise ValueError("Expected 32 scenes")
    return packet(
        DX, b"".join(dx_voice(model, c, i) for i, (model, c) in enumerate(scenes, 1))
    )
