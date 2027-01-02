"""Direct opsix USB network transport. No Librarian or external services."""

from pathlib import Path
import sys
import struct
import time
import ipaddress
import secrets
import subprocess
import json
import os

sys.path.insert(0, str(Path(__file__).resolve().parent / "opsix_lib"))
import zmq
from opsix_native import fields, pack, split, at, validate, OSC, P, V, frame


def adapter():
    cmd = r"""
$ErrorActionPreference='Stop'
$a=@(Get-NetAdapter | Where-Object { $_.PnPDeviceID -match '^USB\\VID_0944&PID_(0F0A|0F0B|0F14|0F13)&MI_' -and $_.Status -eq 'Up' })
if ($a.Count -ne 1) { throw "Expected one active opsix USB network adapter. Found $($a.Count)." }
Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $a[0].ifIndex | Where-Object AddressState -eq Preferred | Select-Object IPAddress,PrefixLength | ConvertTo-Json -Compress
"""
    result = subprocess.run(
        [
            str(
                Path(os.environ["SystemRoot"])
                / "System32/WindowsPowerShell/v1.0/powershell.exe"
            ),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            cmd,
        ],
        capture_output=True,
        text=True,
        timeout=17,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode or not result.stdout.strip():
        raise RuntimeError(
            result.stderr.splitlines()[0]
            if result.stderr
            else "Check the opsix USB network driver."
        )
    a = json.loads(result.stdout)
    if isinstance(a, list):
        raise RuntimeError("Ambiguous opsix USB address")
    return ipaddress.ip_interface(f"{a['IPAddress']}/{a['PrefixLength']}")


def discover(nic):
    # Legacy unicast mDNS reply to a temporary port. This works even when
    # Windows already owns UDP 5353. Only query the Korg USB interface.
    import socket

    service = b"\x0b_korg-synth\x04_tcp\x05local\0"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((str(nic.ip), 0))
        sock.setsockopt(
            socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(str(nic.ip))
        )
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        for attempt in range(3):
            tx = secrets.randbelow(65535) + 1
            packet = (
                struct.pack("!6H", tx, 0, 1, 0, 0, 0)
                + service
                + struct.pack("!HH", 12, 1)
            )
            sock.sendto(packet, ("224.0.0.251", 5353))
            sock.settimeout(1.2)
            try:
                reply, (ip, port) = sock.recvfrom(8192)
            except socket.timeout:
                continue
            if (
                port != 5353
                or ipaddress.ip_address(ip) not in nic.network
                or ip == str(nic.ip)
            ):
                continue
            if (
                reply[:2] != packet[:2]
                or service not in reply.lower()
                or b"opsix" not in reply.lower()
            ):
                continue
            if b"\x00\x21\x00\x01" in reply and struct.pack("!H", 50000) in reply:
                return ip
    raise RuntimeError(
        "No opsix USB discovery reply. Check power, USB cable and network driver."
    )


def field(data, key, default=None):
    vs = [v for k, v in fields(data) if k == key]
    if len(vs) > 1:
        raise ValueError("Unexpected repeated field")
    return vs[0] if vs else default


class Link:
    def __init__(self, endpoint):
        self.s = zmq.Context.instance().socket(zmq.DEALER)
        self.s.linger = 0
        self.s.setsockopt(zmq.MAXMSGSIZE, 4 * 1024 * 1024)
        self.s.connect(endpoint)

    def close(self):
        self.s.close()

    def call(self, service, method, payload=b""):
        eid = secrets.randbelow(2**31 - 1) + 1
        key = struct.pack("<Q", eid)
        header = pack(
            [(8, eid), (16, 5000), (26, service.encode()), (34, method.encode())]
        )
        self.s.send_multipart([b"", key, header, payload])
        if not self.s.poll(6000):
            raise TimeoutError(method + " timed out")
        frames = self.s.recv_multipart()
        if len(frames) != 4 or frames[:2] != [b"", key]:
            raise ValueError("Unexpected rpcz reply " + str([len(f) for f in frames]))
        h, body = frames[2:]
        if field(h, 8, 0) != 0 or field(h, 16, 0) != 0:
            raise RuntimeError(f"{method}: rpcz error {h[:90]!r}")
        result = field(body, 8, 0)
        if result:
            raise RuntimeError(f"{method}: Korg error {result}")
        return body

    def identify(self):
        return self.call("ClientService", "IdentifyServer")


LIB = "SoundLibraryService"
OBJ = "ObjectService"
CURRENT = pack([(10, pack([(18, b"|Current Performance|Object")]))])
BASE = Path(__file__).resolve().parent


def connect():
    device = adapter()
    ip = discover(device)
    link = Link(f"tcp://{device.ip}:*;{ip}:50000")
    try:
        info = link.identify()
        if field(info, 26) != b"x18101" or b"opsix" not in field(info, 50, b"").lower():
            raise ValueError("Unexpected product. Expected an opsix.")
        version = field(info, 58, b"").decode()
        if int(version.split(".")[0]) < 2:
            raise ValueError("Effect operators require firmware 2 or later.")
        link.version = version
        return link
    except Exception:
        link.close()
        raise


def current(link):
    data = field(link.call(OBJ, "WriteToBuffer", CURRENT), 18)
    if not data or len([x for k, x in fields(at(data, OSC)) if k == 10]) != 6:
        raise ValueError("Unrecognized opsix edit buffer.")
    return data


def backup(blob, tag, extension):
    folder = BASE / "USB Backups"
    folder.mkdir(exist_ok=True)
    path = folder / (
        time.strftime("%Y%m%d-%H%M%S")
        + "-"
        + tag
        + "-"
        + secrets.token_hex(3)
        + extension
    )
    with path.open("xb") as handle:
        handle.write(blob)
    if path.read_bytes() != blob:
        raise IOError("Backup failed")
    return path


def same_values(a, b, tol):
    """Compare a known parameter submessage including each modulator.
    Firmware re-serializes numeric controls at panel resolution."""
    if a == b:
        return True
    left, right = fields(a), fields(b)
    # The synth omits zero parameter values; preserve modulation fields.
    if not left or left[0][0] != 13:
        if right and right[0][0] == 13:
            left.insert(0, (13, bytes(4)))
    elif not right or right[0][0] != 13:
        right.insert(0, (13, bytes(4)))
    if len(left) != len(right):
        return False
    for (k, x), (j, y) in zip(left, right):
        if k != j:
            return False
        if x == y:
            continue
        if k % 8 == 5:
            if not abs(struct.unpack("<f", x)[0] - struct.unpack("<f", y)[0]) <= tol:
                return False
        elif k % 8 == 2:
            if not same_values(x, y, tol):
                return False
        else:
            return False
    return True


def compare(expected, actual):
    problems = []

    def check(path, tol=0):
        a, b = at(expected, path), at(actual, path)
        if a != b and not (tol and same_values(a, b, tol)):
            problems.append(path)

    for path in ["1", OSC + ".2", OSC + ".4", OSC + ".9", "30.2", P + ".14"]:
        check(path)
    for i in range(1, 7):
        op = OSC + f".1:{i}."
        for tag in ["19", "22", "30"]:
            check(op + tag)
        for tag in ["15", "24", "25", "27"]:
            check(op + tag, 0.501)
        for tag in [1, 2, 3, 5, 6, 7, 9]:
            check(op + "21." + str(tag), 0.001)
        check(op + "21.8", 0.501)
        for tag in range(1, 8):
            check(op + "2." + str(tag), 0.003)
        check(op + "29.1")
        check(op + "29.2")
        if i in (2, 3, 4, 5, 6):
            check(op + "29.7.1", 0.051)
            check(op + "29.7.2", 0.501)
        if i == 5:
            check(op + "29.5", 0.501)
            check(op + "29.10", 0.011)
            check(op + "29.6.1", 0.001)
            check(op + "29.6.2", 0.501)
            check(op + "29.9", 0.501)
    for i in range(1, 4):
        check(V + f".1.1:{i + 3}.10.2", 0.0051)
        check(P + f".4.1:{i}.4.1.2", 0.501)
    for j in (2, 3):
        check(V + f".4.12.1.{j}", 0.51)
    return problems


def load_edit(link, program, expected_previous=None):
    validate(program)
    target = split(program)[1]
    before = current(link)
    if expected_previous is not None and at(before, "1") != expected_previous:
        raise RuntimeError("Edit buffer has changed. No write attempted.")
    if before != target:
        backup(before, "edit", ".performance")
        if current(link) != before:
            raise RuntimeError("Edit buffer changed during backup. Stopped.")
        link.call(OBJ, "ReadFromBuffer", CURRENT + pack([(18, target), (24, 1)]))
    after = current(link)
    if after != target:
        backup(after, "readback", ".performance")
    errors = compare(target, after)
    if errors:
        raise RuntimeError(
            "Edit readback differs at "
            + ", ".join(errors[:4])
            + ". Check synth before retrying."
        )
    return (
        "Verified "
        + at(after, "1").decode()
        + " in edit buffer. No saved slot changed."
    )


def slot_uid(slot):
    if not 1 <= slot <= 500:
        raise ValueError("Slot must be 1-500")
    return b"Korg" + bytes([0, 0, 0, 0, 0, 5, 0, 0]) + struct.pack("<I", slot - 1)


def lookup(link, uid):
    reply = link.call(LIB, "GetRowIdsForUuids", pack([(10, uid)]))
    ids = []
    for k, v in fields(reply):
        if k == 16:
            ids.append(v)
        if k == 18:
            from opsix_native import var

            if not 1 <= len(v) <= 9:
                raise ValueError("Wrong row count")
            row = sum((val & 127) * 128**i for i, val in enumerate(v))
            if var(row) != v:
                raise ValueError("Ambiguous slot mapping")
            ids.append(row)
    if len(ids) != 1 or not 0 < ids[0] < 2**63:
        raise ValueError("No unique existing slot")
    return ids[0]


def read_slot(link, slot, row):
    data = field(link.call(LIB, "ExportToBuffer", pack([(8, row)])), 18)
    if data[8:49].count(b"Performance") != 1:
        raise ValueError("Unexpected USB program container")
    raw = data.replace(b"Performance", b".op6program", 1)
    _, body, meta = split(raw)
    if (
        at(meta, "1") != slot_uid(slot)
        or field(meta, 136, 0) != slot - 1
        or at(meta, "25") != b"x18101"
    ):
        raise ValueError("Stored slot identity mismatch")
    if field(meta, 216, 0):
        raise ValueError("Write protected program")
    if len([x for k, x in fields(at(body, OSC)) if k == 10]) != 6:
        raise ValueError("Not a six-operator program")
    return raw


def save_slot(link, program, slot):
    validate(program)
    _, body, meta = split(program)
    uid = slot_uid(slot)
    if at(meta, "1") != uid or field(meta, 136, 0) != slot - 1:
        raise ValueError("Wrong selected slot")
    row = lookup(link, uid)
    old = read_slot(link, slot, row)
    backup(old, f"slot-{slot:03d}", ".op6program")
    if split(old)[1] == body:
        return f"Slot {slot} already contains the complete patch."
    header = split(old)[0].replace(b".op6program", b"Performance", 1)
    version = tuple(int(x) for x in link.version.split(".")[:3])
    meta = pack(
        [(k, v) for k, v in fields(meta) if k not in (224, 232, 240)]
        + list(zip((224, 232, 240), version))
    )
    wire = b"Korg" + frame(header) + frame(body) + frame(meta)

    def request(preview):
        return link.call(
            LIB,
            "ImportFromBuffer",
            pack([(10, wire), (16, 0), (24, int(preview)), (32, 0)]),
        )

    preview = request(True)
    record = field(preview, 34)
    if (
        not record
        or field(preview, 16, 0) != 0
        or field(preview, 24, 0) != 1
        or field(record, 10) != uid
        or field(record, 16) != row
        or field(record, 48, 0) != 1
    ):
        raise RuntimeError(
            "Import preview did not confirm one update to this slot. Stopped."
        )
    if read_slot(link, slot, row) != old:
        raise RuntimeError("Slot changed after backup. Stopped.")
    request(False)
    result = read_slot(link, slot, row)
    if compare(body, split(result)[1]):
        raise RuntimeError(
            "Saved slot verification failed. Check backup before retrying."
        )
    return f"Verified {at(body, '1').decode()} in stored slot {slot}."


def main():
    import argparse

    cli = argparse.ArgumentParser()
    cli.add_argument("--program", type=Path)
    cli.add_argument("--replace-slot", type=int)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    if not args.program and not args.check:
        cli.error("Choose --check or --program")
    link = connect()
    try:
        if args.check:
            data = current(link)
            print(
                "USB connected. opsix " + link.version + " / " + at(data, "1").decode()
            )
            if args.program:
                problems = compare(split(args.program.read_bytes())[1], data)
                if problems:
                    raise ValueError("Different settings: " + str(problems[:3]))
                print(
                    "Verified six operators, routing, three combs and 12 Virtual Patches."
                )
        else:
            program = args.program.read_bytes()
            print(
                save_slot(link, program, args.replace_slot)
                if args.replace_slot is not None
                else load_edit(link, program)
            )
    finally:
        link.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("USB not verified. " + str(exc))
        sys.exit(1)
