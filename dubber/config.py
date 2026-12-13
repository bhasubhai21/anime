from pathlib import Path

import yaml

LANG_NAMES = {"hi": "Hindi", "en": "English", "es": "Spanish", "pt": "Portuguese", "id": "Indonesian",
              "ar": "Arabic", "bn": "Bengali", "ur": "Urdu", "ta": "Tamil", "te": "Telugu", "fr": "French",
              "de": "German", "ja": "Japanese", "ko": "Korean", "ru": "Russian", "tr": "Turkish"}


def load_config(root="."):
    root = Path(root)
    channels = yaml.safe_load((root / "config" / "channels.yaml").read_text(encoding="utf-8"))["channels"]
    gpath = root / "config" / "glossary.yaml"
    glossary = yaml.safe_load(gpath.read_text(encoding="utf-8")) if gpath.exists() else {}
    return {"channels": channels, "glossary": glossary or {}, "root": root}
