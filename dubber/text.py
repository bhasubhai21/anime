import json
import re

END = (".", "?", "!", "\u0964", "\u2026")


def merge_segments(segs, max_gap=0.8, max_len=15.0, min_len=1.5):
    """Join short transcript pieces into sentence-sized lines, so the voice sounds natural."""
    out = []
    for s in segs:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        if out:
            prev = out[-1]
            gap = s["start"] - prev["end"]
            joined = s["end"] - prev["start"]
            short = (prev["end"] - prev["start"]) < min_len
            if gap <= max_gap and joined <= max_len and (short or not prev["text"].rstrip().endswith(END)):
                prev["text"] += " " + text
                prev["end"] = s["end"]
                continue
        out.append({"start": float(s["start"]), "end": float(s["end"]), "text": text})
    return out


def parse_items(raw):
    """Read the model's JSON answer: {"items": [...]} (code fences tolerated)."""
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    data = json.loads(raw)
    return data["items"] if isinstance(data, dict) and "items" in data else data


def translate_prompt(items, src, tgt, glossary, context):
    terms = "\n".join(f"{a} => {b}" for a, b in (glossary or {}).items()) or "(none)"
    ctx = "\n".join(context) or "(start of video)"
    return (
        f"You translate the spoken narration of an anime explanation video from {src} to {tgt} for a voice-over.\n"
        f"Rules: keep the meaning and tone; use natural spoken {tgt}; each line must be speakable in about the "
        f"given number of seconds; keep names exactly as in the glossary; do not add or drop information; no notes.\n"
        f"Glossary (source => target):\n{terms}\n"
        f"Previous translated lines (context only, do not repeat):\n{ctx}\n"
        f'Return JSON only: {{"items":[{{"id":0,"text":"..."}}]}} with exactly {len(items)} items and the same ids.\n'
        f"Lines:\n{json.dumps(items, ensure_ascii=False)}"
    )


def metadata_prompt(meta, tgt, glossary):
    terms = "\n".join(f"{a} => {b}" for a, b in (glossary or {}).items()) or "(none)"
    src = {"title": meta.get("title", ""), "description": meta.get("description", ""), "tags": meta.get("tags", [])}
    return (
        f"Adapt this YouTube video's title, description and tags into {tgt}. Keep the same tone and meaning, "
        f"keep links and hashtags unchanged, keep names as in the glossary. Title must be at most 95 characters.\n"
        f"Glossary:\n{terms}\n"
        f'Return JSON only: {{"items":{{"title":"...","description":"...","tags":["..."]}}}}\n'
        f"Source:\n{json.dumps(src, ensure_ascii=False)}"
    )


def clean_title(s):
    return re.sub(r"[<>]", "", s).strip()[:100] or "Untitled"


def clean_description(s):
    return re.sub(r"[<>]", "", s).strip()[:4800]


def clean_tags(tags, limit=450):
    out, total = [], 0
    for t in tags or []:
        t = re.sub(r"[<>,]", "", str(t)).strip()
        if t and total + len(t) + 1 <= limit:
            out.append(t)
            total += len(t) + 1
    return out
