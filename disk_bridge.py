"""disk_bridge.py — новые аудиофайлы из публичной папки Яндекс Диска -> плейлисты."""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

import requests
import yadisk

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

STATE_FILE = Path(__file__).with_name("bridge_state.json")
AUDIO_EXT = {".mp3", ".flac", ".m4a", ".ogg", ".wav"}
MAX_PER_RUN = 5
MAX_ATTEMPTS = 3
RETRY_DELAY_SEC = 25
MAX_UPLOAD_ATTEMPTS = 3
PAUSE_SEC = 3

API = "https://api.music.yandex.net"
WEB = "https://music.yandex.ru"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")


class AuthError(Exception):
    pass


class UploadError(Exception):
    pass


def _targets() -> dict:
    return {
        "me": (os.environ["YANDEX_MUSIC_TOKEN"], os.environ["MY_PLAYLIST_KIND"]),
        "friend": (os.environ["YANDEX_MUSIC_SECOND_TOKEN"], os.environ["SECOND_PLAYLIST_KIND"]),
    }


def _load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"files": {}}


def _save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def _safe_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def _list_folder(disk: yadisk.YaDisk, public_url: str) -> list:
    meta = disk.get_public_meta(public_url, limit=10000)
    result = []
    for item in meta.embedded.items:
        if item.type != "file":
            continue
        if Path(item.name).suffix.lower() not in AUDIO_EXT:
            continue
        key = item.md5 or f"{item.name}|{item.size}"
        result.append((key, item.name))
    return result


def _get_uid(token: str) -> int:
    r = requests.get(f"{API}/account/status",
                     headers={"Authorization": f"OAuth {token}"}, timeout=20)
    if r.status_code in (401, 403):
        raise AuthError(f"account/status HTTP {r.status_code}: {r.text[:200]}")
    if r.status_code != 200:
        raise UploadError(f"account/status HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["result"]["account"]["uid"]


def _playlist_filenames(token: str, uid: int, kind: str) -> set:
    r = requests.get(f"{API}/users/{uid}/playlists/{kind}",
                     headers={"Authorization": f"OAuth {token}"}, timeout=20)
    if r.status_code != 200:
        raise UploadError(f"playlist HTTP {r.status_code}: {r.text[:200]}")
    tracks = (r.json().get("result") or {}).get("tracks") or []
    names = set()
    for t in tracks:
        track = t.get("track") or {}
        fn = track.get("filename")
        if fn:
            names.add(fn)
    return names


def _request_upload_url(token: str, uid: int, kind: str, filename: str) -> dict:
    params = {
        "uid": uid,
        "playlist-id": f"{uid}:{kind}",
        "visibility": "private",
        "path": filename,
    }
    r = requests.post(f"{API}/loader/upload-url", params=params,
                      headers={"Authorization": f"OAuth {token}"}, timeout=30)
    if r.status_code in (401, 403):
        raise AuthError(f"upload-url HTTP {r.status_code}: {r.text[:200]}")
    if r.status_code != 200:
        raise UploadError(f"upload-url HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    url = data.get("post-target") or data.get("post_target")
    if not url:
        raise UploadError(f"нет post-target: {data}")
    return {"url": url, "track_id": data.get("ugc-track-id") or data.get("ugc_track_id")}


def _upload_file(url: str, file_path: Path) -> str:
    with open(file_path, "rb") as f:
        r = requests.post(url, files={"file": (file_path.name, f, "application/octet-stream")},
                          timeout=300, allow_redirects=False)
    if r.status_code not in (200, 201):
        raise UploadError(f"upload HTTP {r.status_code}: {r.text[:200]}")
    try:
        status = r.json().get("result", "")
    except ValueError:
        status = r.text.strip()
    if str(status).upper() not in ("OK", "CREATED"):
        raise UploadError(f"сервер не подтвердил: {status}")
    return status


def _rename(token: str, uid: int, track_id: str, title: str) -> bool:
    headers = {
        "Authorization": f"OAuth {token}",
        "User-Agent": UA,
        "Referer": f"{WEB}/users/me/tracks",
        "Origin": WEB,
        "X-Retpath-Y": WEB,
        "X-Current-UID": str(uid),
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    try:
        r = requests.post(f"{WEB}/api/v2/handlers/edit-track-name",
                          headers=headers, json={"trackId": track_id, "value": title},
                          timeout=10)
        return r.status_code == 200
    except requests.RequestException:
        return False


def upload_track(token: str, kind: str, file_path: Path, title: str) -> dict:
    uid = _get_uid(token)
    target = _request_upload_url(token, uid, kind, file_path.name)
    _upload_file(target["url"], file_path)
    if target["track_id"]:
        _rename(token, uid, target["track_id"], title)
    return target


def _upload_with_retry(token: str, kind: str, file_path: Path, title: str, log=print) -> dict:
    last = None
    for attempt in range(1, MAX_UPLOAD_ATTEMPTS + 1):
        try:
            return upload_track(token, kind, file_path, title)
        except (UploadError, requests.RequestException, OSError) as e:
            last = e
            if attempt < MAX_UPLOAD_ATTEMPTS:
                log(f"[bridge] попытка {attempt} не удалась: {e}. Жду {RETRY_DELAY_SEC} с.")
                time.sleep(RETRY_DELAY_SEC)
    raise last


def sync_disk_folder(log=print, init: bool = False) -> dict:
    """Один проход. Возвращает {'new': n, 'uploaded': n, 'failed': n}."""
    public_url = os.environ["DISK_PUBLIC_URL"]
    targets = _targets()
    state = _load_state()
    files = state["files"]

    disk = yadisk.YaDisk()
    items = _list_folder(disk, public_url)

    if init:
        for key, name in items:
            files.setdefault(key, {"name": name, "done": {}, "attempts": 0})
            for t in targets:
                files[key]["done"].setdefault(t, "preexisting")
        _save_state(state)
        log(f"[bridge] init: помечено файлов: {len(items)}")
        return {"new": 0, "uploaded": 0, "failed": 0}

    # 1. Собираем актуальные имена файлов в обоих плейлистах.
    present = {}
    for t, (token, kind) in targets.items():
        uid = _get_uid(token)
        present[t] = _playlist_filenames(token, uid, kind)

    # 2. Определяем, каких треков не хватает.
    pending = []
    for key, name in items:
        rec = files.get(key, {"name": name, "done": {}, "attempts": 0})
        missing = [t for t in targets if name not in present[t]]
        if missing and rec["attempts"] < MAX_ATTEMPTS:
            pending.append((key, name, rec, missing))

    stats = {"new": len(pending), "uploaded": 0, "failed": 0}
    if not pending:
        return stats

    tmp_dir = Path(tempfile.mkdtemp(prefix="disk_bridge_"))
    try:
        for key, name, rec, missing in pending[:MAX_PER_RUN]:
            local = tmp_dir / _safe_name(name)
            try:
                disk.download_public(public_url, str(local), path=f"/{name}")
            except Exception as e:
                rec["attempts"] += 1
                files[key] = rec
                stats["failed"] += 1
                log(f"[bridge] не скачался {name}: {e}")
                continue

            title = Path(name).stem
            failed = False
            for t in missing:
                token, kind = targets[t]
                try:
                    res = _upload_with_retry(token, kind, local, title, log=log)
                    rec["done"][t] = str(res.get("track_id") or "unknown")
                    stats["uploaded"] += 1
                    log(f"[bridge] {name} -> {t}: ok")
                except AuthError as e:
                    log(f"[bridge] ошибка авторизации ({t}): {e}")
                    files[key] = rec
                    _save_state(state)
                    return stats
                except (UploadError, OSError) as e:
                    failed = True
                    log(f"[bridge] {name} -> {t}: {e}")
                time.sleep(PAUSE_SEC)

            if failed:
                rec["attempts"] += 1
                stats["failed"] += 1
            files[key] = rec
            _save_state(state)
            local.unlink(missing_ok=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return stats


if __name__ == "__main__":
    print(sync_disk_folder(init="--init" in sys.argv))