import hashlib
import time


class Budget:
    """How long this run may work. The run stops cleanly before the time is used up."""

    def __init__(self, minutes):
        self.end = time.time() + minutes * 60

    def left(self):
        return self.end - time.time()


def job_id_for(url):
    return hashlib.sha256(url.encode()).hexdigest()[:10]


def new_state(job, url, settings):
    return {
        "job": job, "url": url, "settings": settings, "stage": "plan", "runs": 0,
        "meta": {}, "parts": [], "part_times": [], "tail": [], "duration": 0.0,
        "final": {"stored": False, "video_id": None},
    }


def state_path(job):
    return f"jobs/{job}/state.json"


def load_state(storage, job):
    return storage.read_json(state_path(job))


def save_state(storage, st):
    storage.write_json(state_path(st["job"]), st)


class Usage:
    """Counts characters sent to the paid-tier voice service so the free monthly limit is never passed."""

    def __init__(self, storage, cap):
        self.storage, self.cap = storage, cap
        self.key = f"usage/tts-{time.strftime('%Y-%m')}.json"
        self.chars = (storage.read_json(self.key) or {}).get("chars", 0)

    def would_exceed(self, n):
        return self.chars + n > self.cap

    def add(self, n):
        self.chars += n

    def save(self):
        self.storage.write_json(self.key, {"chars": self.chars})
