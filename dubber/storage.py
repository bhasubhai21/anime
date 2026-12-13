"""Private storage for progress files and work-in-progress audio.

Nothing private is ever kept in the (public) repository. By default everything goes
to a private Google Drive folder. `DUB_STORAGE=local:/some/folder` is used for tests.
Paths look like "jobs/<job>/state.json".
"""
import io
import json
import os
from pathlib import Path


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, path):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def read_json(self, path):
        p = self._p(path)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def write_json(self, path, obj):
        self._p(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")

    def put_file(self, path, local):
        self._p(path).write_bytes(Path(local).read_bytes())

    def get_file(self, path, local):
        p = self._p(path)
        if not p.exists():
            return False
        Path(local).write_bytes(p.read_bytes())
        return True

    def delete(self, path):
        p = self._p(path)
        if p.exists():
            p.unlink()


class DriveStorage:
    """Google Drive, using the narrow `drive.file` permission: the app only sees files it created."""

    FOLDER = "application/vnd.google-apps.folder"

    def __init__(self, root_name="auto-dub"):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials(
            None,
            refresh_token=os.environ["DRIVE_REFRESH_TOKEN"],
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["YT_CLIENT_ID"],
            client_secret=os.environ["YT_CLIENT_SECRET"],
        )
        self.svc = build("drive", "v3", credentials=creds, cache_discovery=False)
        self._folders = {}
        self.root_id = self._ensure_folder(root_name, None)

    def _find(self, name, parent):
        q = f"name = '{name}' and '{parent}' in parents and trashed = false"
        res = self.svc.files().list(q=q, fields="files(id,name,mimeType)", pageSize=5).execute(num_retries=5)
        files = res.get("files", [])
        return files[0] if files else None

    def _ensure_folder(self, name, parent):
        key = (parent, name)
        if key in self._folders:
            return self._folders[key]
        if parent is None:
            q = f"name = '{name}' and mimeType = '{self.FOLDER}' and trashed = false and 'root' in parents"
            files = self.svc.files().list(q=q, fields="files(id)", pageSize=5).execute(num_retries=5).get("files", [])
            fid = files[0]["id"] if files else None
        else:
            f = self._find(name, parent)
            fid = f["id"] if f else None
        if not fid:
            meta = {"name": name, "mimeType": self.FOLDER}
            if parent:
                meta["parents"] = [parent]
            fid = self.svc.files().create(body=meta, fields="id").execute(num_retries=5)["id"]
        self._folders[key] = fid
        return fid

    def _split(self, path, create):
        parts = path.strip("/").split("/")
        parent = self.root_id
        for name in parts[:-1]:
            if create:
                parent = self._ensure_folder(name, parent)
            else:
                f = self._find(name, parent)
                if not f:
                    return None, parts[-1]
                parent = f["id"]
        return parent, parts[-1]

    def _upload(self, path, media):
        parent, name = self._split(path, create=True)
        existing = self._find(name, parent)
        if existing:
            self.svc.files().update(fileId=existing["id"], media_body=media).execute(num_retries=5)
        else:
            self.svc.files().create(body={"name": name, "parents": [parent]}, media_body=media,
                                    fields="id").execute(num_retries=5)

    def read_json(self, path):
        parent, name = self._split(path, create=False)
        f = self._find(name, parent) if parent else None
        if not f:
            return None
        from googleapiclient.http import MediaIoBaseDownload
        buf = io.BytesIO()
        dl = MediaIoBaseDownload(buf, self.svc.files().get_media(fileId=f["id"]))
        done = False
        while not done:
            _, done = dl.next_chunk(num_retries=5)
        return json.loads(buf.getvalue().decode("utf-8"))

    def write_json(self, path, obj):
        from googleapiclient.http import MediaIoBaseUpload
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._upload(path, MediaIoBaseUpload(io.BytesIO(data), mimetype="application/json"))

    def put_file(self, path, local):
        from googleapiclient.http import MediaFileUpload
        self._upload(path, MediaFileUpload(str(local), resumable=True, chunksize=16 * 1024 * 1024))

    def get_file(self, path, local):
        from googleapiclient.http import MediaIoBaseDownload
        parent, name = self._split(path, create=False)
        f = self._find(name, parent) if parent else None
        if not f:
            return False
        with open(local, "wb") as fh:
            dl = MediaIoBaseDownload(fh, self.svc.files().get_media(fileId=f["id"]), chunksize=16 * 1024 * 1024)
            done = False
            while not done:
                _, done = dl.next_chunk(num_retries=5)
        return True

    def delete(self, path):
        parent, name = self._split(path, create=False)
        f = self._find(name, parent) if parent else None
        if f:
            self.svc.files().delete(fileId=f["id"]).execute(num_retries=5)  # permanent, skips trash


def get_storage():
    spec = os.getenv("DUB_STORAGE", "drive")
    if spec.startswith("local:"):
        return LocalStorage(spec[6:])
    return DriveStorage()
