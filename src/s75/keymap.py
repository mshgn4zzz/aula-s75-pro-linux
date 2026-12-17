from s75.i18n import tr
from s75.layout import FN, KEYS, indexed

TARGETS = [(code, name) for name, code in KEYS.values() if code != KEYS[FN][1]]
TARGET_NAMES = dict(TARGETS)
LAYERS = [tr("Base layer"), tr("Fn layer")]


def mapping_data(p, check):
    if (
        not isinstance(p, dict)
        or type(p.get("schema")) is not int
        or p["schema"] != 1
        or not isinstance(p.get("maps"), list)
        or len(p["maps"]) != 2
    ):
        raise ValueError(tr("Expected an S75 Pro file with two layers"))
    layers = [indexed(layer, KEYS) for layer in p["maps"]]
    for layer in layers:
        check(layer)
    return layers
