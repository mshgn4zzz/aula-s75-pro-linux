from s75.device.bindings import rgb_block
from s75.layout import KEYS


class FakeDevice:
    def __init__(self):
        self.packets = []
        self.remaining = 0
        self.pending = []
        self.fail = False

    def send_feature_report(self, b):
        assert len(b) == 65 and b[0] == 0
        self.packets.append(b[1:])
        if self.remaining:
            self.remaining -= 1
            if self.fail:
                return 0
            return 65
        self.assertop = b[2]
        assert b[1] == 4
        if b[2] == 0xF5:
            block = rgb_block({i: (i, 5, 120) for i in KEYS})
            self.pending = [b"\0" + block[i : i + 64] for i in range(0, 576, 64)]
        else:
            self.remaining = int.from_bytes(b[9:11], "little")
        self.pending.insert(0, b[:4] + bytes([1]) + b[5:])
        return 65

    def get_feature_report(self, rid, n):
        return self.pending.pop(0)

    def close(self):
        pass


def sample():
    return {
        "schema": 2,
        "kind": "rgb",
        "brightness": 5,
        "colors": {
            "56": [255, 0, 0],
            "57": [0, 255, 0],
            "58": [60, 120, 250],
            "39": [16, 105, 255],
            "59": [255, 55, 10],
        },
        "effects": {
            "56": {"mode": 6, "speed": 3, "rainbow": True, "direction": 0},
            "57": {"mode": 16, "speed": 4, "rainbow": False, "direction": 1},
            "58": {"mode": 2, "speed": 3, "rainbow": False, "direction": 0},
            "59": {"mode": 3, "speed": 3, "rainbow": False, "direction": 0},
        },
    }
