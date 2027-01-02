"""Local tests only. No discovery or actual USB operation."""

import tempfile
from pathlib import Path
from unittest.mock import patch
import opsix_usb as u
from opsix_native import put, param, pack, split, at, OSC, var


class Simulator:
    version = "2.0.1"

    def __init__(self, old):
        self.blob = old.replace(b".op6program", b"Performance", 1)
        self.edit = split(old)[1]
        self.commits = 0
        self.allow = True

    def call(self, service, name, data):
        if name == "WriteToBuffer":
            assert data == u.CURRENT
            return pack([(18, self.edit)])
        if name == "ReadFromBuffer":
            assert data.startswith(u.CURRENT) and at(data, "3") == 1
            self.edit = at(data, "2")
            return b""
        if name == "GetRowIdsForUuids":
            assert at(data, "1") == u.slot_uid(1)
            return pack([(18, var(199))])
        if name == "ExportToBuffer":
            assert at(data, "1") == 199
            return pack([(18, self.blob)])
        assert service == u.LIB and name == "ImportFromBuffer"
        assert at(data, "2") == 0 and b"Performance" in at(data, "1")[:49]
        if at(data, "3") == 1:
            rec = pack([(10, u.slot_uid(1)), (16, 199 if self.allow else 201), (48, 1)])
            return pack([(24, 1), (34, rec)])
        self.commits += 1
        self.blob = at(data, "1")
        return b""


with tempfile.TemporaryDirectory() as folder, patch.object(u, "BASE", Path(folder)):
    bank = sorted(Path("Comb Atlas Native").glob("*.op6program"))
    assert len(bank) == 54
    for f in bank:
        sim = Simulator(bank[-1].read_bytes())
        assert "Verified" in u.load_edit(sim, f.read_bytes())
        assert sim.commits == 0
        assert u.compare(sim.edit, put(sim.edit, OSC + ".1:3.29.7.2", param(0)))
        assert u.compare(sim.edit, put(sim.edit, OSC + ".4", b""))
    old = bank[0].read_bytes()
    sim = Simulator(old)
    changed = put(split(old)[1], OSC + ".1:3.29.7.2", param(65))
    new = old.replace(split(old)[1], changed)
    sim.allow = False
    try:
        u.save_slot(sim, new, 1)
    except RuntimeError as e:
        assert "preview" in str(e)
    else:
        raise AssertionError("Incorrect row allowed")
    assert sim.commits == 0
    sim.allow = True
    assert "Verified" in u.save_slot(sim, new, 1)
    assert sim.commits == 1
    assert next((Path(folder) / "USB Backups").glob("*.op6program")).read_bytes() == old
    print(
        "54 edit loads, mismatch detection, failed preview, backup and single-slot simulation passed"
    )
