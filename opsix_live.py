"""Live program editing. Only the edit object is writable in this module."""

import threading
import time
from functools import lru_cache
from queue import SimpleQueue

from opsix_native import OSC, V, at, export_program, pack, split, fields
import opsix_usb as usb
from opsix_designs import DESIGNS, PROCESSORS

VOICE = "|Current Performance|Object|Tracks|0|Object|Program|Patches|0|Object|Voice"
OP = VOICE + "|Oscillator|OPE"


def bindings(model):
    # Each pair is a live object and the matching field in a native program.
    def op(n, name, path):
        return (OP + str(n) + "|" + name, OSC + f".1:{n}." + path)

    result = {102 + i: op(i + 1, "Output Level", "15") for i in range(6)}
    for cc, n in [(14, 3), (16, 4), (18, 6)]:
        result[cc] = op(n, "Effect Operator|Comb Filter|Frequency", "29.7.1")
        result[cc + 1] = op(n, "Effect Operator|Comb Filter|Feedback", "29.7.2")
    for n in (1, 2):
        result[19 + n] = op(n, "ADSR|Decay Time", "2.2")
    result[22] = (
        {}
        if model in DESIGNS
        else {
            "Glass Tendons": op(5, "Wave Folder|Gain", "25.4"),
            "Hollow Meteor": op(5, "Effect Operator|Short Delay|Time", "29.6.1"),
            "Chitin Drum": op(5, "Effect Operator|Drive|Drive", "29.9.1"),
        }[model]
    )
    for n in (3, 4):
        result[20 + n] = op(n, "pitch|Pitch|Tune|2|Intensity", "21.8.3.2.1:3.2")
    result[25] = op(6, "Output Level|1|Intensity", "15.2.1:2.2")
    result[74] = (VOICE + "|Filter|Object|Frequency", V + ".4.12.1.2")
    result[71] = (VOICE + "|Filter|Object|Resonance", V + ".4.12.1.3")
    if model in DESIGNS:
        d = DESIGNS[model]
        for cc, (_, label, field) in zip((22, 26), PROCESSORS[d.processor][2:]):
            result[cc] = op(5, label, field)
        result[27] = op(1, "ADSR|Attack Time", "2.1")
        result[28] = op(1, "ADSR|Sustain Level", "2.3")
        if d.waves[1][0] is None:
            result[29] = op(2, "Effect Operator|Comb Filter|Frequency", "29.7.1")
            result[30] = op(2, "Effect Operator|Comb Filter|Feedback", "29.7.2")
        else:
            result[29] = op(2, "pitch|Fine Ratio", "21.3")
            result[30] = op(2, "FM|Feedback", "27.1")
        result[31] = op(5 if d.processor == "Ring" else 4, "pitch|Fine Ratio", "21.3")
        for i, (src, dst, _) in enumerate(d.sends):
            result[41 + i] = (
                VOICE + f"|Oscillator|User Algorithm|Operator{dst}|Operator{src}",
                OSC + f".4.1:{dst}.{src + 1}",
            )
    return result


def wire_value(data, path):
    # Reuse the encoder, including all nonlinear curves. Intensities already
    # use Value.float_value. Ordinary FloatParameters use field one.
    for k, v in fields(at(data, path)):
        if k in (13, 37):
            return pack([(37, v)])
    return pack([(37, bytes(4))])


class Editor:
    def __init__(self, link):
        self.link = link
        self.previous = None
        self.expected = None
        self.backed_up = False
        self.last_check = 0
        self.convert = lru_cache(maxsize=4096)(self._convert)
        self.descriptors = {}

    def _convert(self, desc, storage):
        response = self.link.call(
            "ParameterDescriptorService",
            "ConvertValueFromStorage",
            pack([(8, desc), (18, storage)]),
        )
        return at(response, "2")

    def _change(self, path, value):
        address = pack([(10, pack([(18, path.encode())]))])
        if path not in self.descriptors:
            self.descriptors[path] = at(
                self.link.call(usb.OBJ, "GetParameterDescriptor", address), "2"
            )
        live = self.convert(self.descriptors[path], value)
        if not live:
            raise ValueError("Empty live value")
        return address + pack([(18, live), (24, 0)])

    def update(self, model, name, scene):
        if self.previous and time.monotonic() - self.last_check > 1:
            self.verify()
        if self.previous == (model, name, scene):
            return 0
        target = split(export_program(model, scene, name))[1]
        if not self.previous or self.previous[:2] != (model, name):
            old = usb.current(self.link)
            if not self.backed_up:
                usb.backup(old, "live-start", ".performance")
                self.backed_up = True
                if old != usb.current(self.link):
                    raise RuntimeError(
                        "Sound changed during backup. Re-enable Live USB."
                    )
            if old != target:
                self.link.call(
                    usb.OBJ,
                    "ReadFromBuffer",
                    usb.CURRENT + pack([(18, target), (24, 0)]),
                )
            self.descriptors.clear()
            self.convert.cache_clear()
            count = 1
        else:
            changed = [key for key in scene if self.previous[2][key] != scene[key]]
            changes = []
            for key in changed:
                path, storage = self.mapping[key]
                changes.append(self._change(path, wire_value(target, storage)))
            for request in changes:
                self.link.call(usb.OBJ, "SetValue", request)
            count = len(changes)
        first = not self.previous or self.previous[:2] != (model, name)
        self.mapping = bindings(model)
        self.expected = target
        self.previous = (model, name, dict(scene))
        if first or time.monotonic() - self.last_check >= 1:
            self.verify()
        return count

    def verify(self):
        actual = usb.current(self.link)
        differences = usb.compare(self.expected, actual)
        if differences:
            raise RuntimeError(
                "Sound differs at " + ", ".join(differences[:3]) + ". Live USB paused."
            )
        self.last_check = time.monotonic()


class LiveUSB:
    """Single owner for the ZeroMQ socket. Keep at most one pending snapshot."""

    def __init__(self, connector=usb.connect):
        self.connector = connector
        self.cv = threading.Condition()
        self.pending = None
        self.closed = False
        self.busy = False
        self.events = SimpleQueue()
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()

    def submit(self, model, name, scene):
        with self.cv:
            if not self.closed:
                self.pending = (model, name, dict(scene))
                self.cv.notify()

    def stop(self):
        with self.cv:
            self.closed = True
            self.pending = None
            self.cv.notify()

    def _worker(self):
        link = None
        try:
            link = self.connector()
            editor = Editor(link)
            self.events.put(("ready", "USB ready / opsix " + link.version))
            deadline = 0
            verify_at = None
            while True:
                with self.cv:
                    self.busy = False
                    while not self.closed and self.pending is None:
                        if verify_at is None:
                            self.cv.wait()
                        else:
                            delay = verify_at - time.monotonic()
                            if delay <= 0:
                                break
                            self.cv.wait(delay)
                    while not self.closed and deadline > time.monotonic():
                        self.cv.wait(max(0, deadline - time.monotonic()))
                    if self.closed:
                        return
                    item = self.pending
                    self.pending = None
                    self.busy = True
                if item is None:
                    editor.verify()
                    self.events.put(("verified", "Verified / " + editor.previous[1]))
                    verify_at = None
                    continue
                started = time.monotonic()
                changed = editor.update(*item)
                deadline = started + 1 / 30
                if changed:
                    self.events.put(("live", "Live / " + item[1]))
                    verify_at = time.monotonic() + 0.18
        except Exception as exc:
            self.stop()
            self.events.put(("error", str(exc) or type(exc).__name__))
        finally:
            if link:
                link.close()
            self.busy = False
