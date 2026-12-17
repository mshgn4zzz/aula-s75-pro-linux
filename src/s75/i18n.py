import json
from pathlib import Path

from s75.preferences import LANGUAGE


def _load(language: str) -> dict[str, str]:
    if language == "en":
        return {}
    path = Path(__file__).with_name("assets") / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))


_catalog = _load(LANGUAGE)


def tr(message: str, **values: object) -> str:
    text = _catalog.get(message, message)
    return text.format(**values) if values else text
