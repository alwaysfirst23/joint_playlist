import os
import re
import sys

from dotenv import load_dotenv
from yandex_music import Client
from yandex_music.exceptions import YandexMusicError
from disk_bridge import sync_disk_folder

load_dotenv()

DURATION_TOLERANCE_MS = 2000


def get_client(token: str, name: str) -> Client:
    if not token:
        print(f"Не задан токен для {name}.")
        sys.exit(1)

    try:
        return Client(token).init()
    except YandexMusicError as error:
        print(f"Не удалось авторизоваться ({name}): {error}")
        sys.exit(1)


def get_playlist(client: Client, kind: int, user_id: int | None = None):
    if user_id is None:
        return client.users_playlists(kind)

    return client.users_playlists(kind, user_id)


def get_tracks(playlist) -> list:
    tracks = playlist.fetch_tracks()

    if not tracks:
        return []

    result = []

    for short_track in tracks:
        try:
            track = short_track.fetch_track()
        except YandexMusicError as error:
            print(f"Не удалось загрузить трек: {error}")
            continue

        if track:
            result.append(track)

    return result


def track_key(track) -> tuple:
    album_id = track.albums[0].id if track.albums else None
    return track.id, album_id


def signature_key(track) -> str:
    artists = ", ".join(artist.name for artist in (track.artists or []))
    name = f"{artists} — {track.title}" if artists else track.title
    return " ".join(name.lower().split())


def build_signatures(tracks: list) -> dict:
    signatures = {}

    for track in tracks:
        signatures.setdefault(signature_key(track), []).append(track.duration_ms)

    return signatures


def is_duplicate(signatures: dict, track) -> bool:
    durations = signatures.get(signature_key(track))

    if not durations:
        return False

    return any(
        abs(duration - track.duration_ms) <= DURATION_TOLERANCE_MS
        for duration in durations
    )


def add_tracks(
    client: Client,
    playlist_kind: int,
    user_id: int,
    tracks: list,
    label: str,
    existing_signatures: dict,
) -> None:
    if not tracks:
        print(f"{label}: нечего добавлять.")
        return

    playlist = get_playlist(client, playlist_kind, user_id)
    revision = playlist.revision or 1

    added = 0
    skipped = 0
    failed = 0

    for track in tracks:
        artists = ", ".join(
            artist.name for artist in (track.artists or [])
        )
        title = f"{artists} — {track.title}"

        if is_duplicate(existing_signatures, track):
            print(f"{label}: дубликат по названию и длительности — {title}")
            skipped += 1
            continue

        album_id = track.albums[0].id if track.albums else None

        if album_id is None:
            print(f"{label}: пропущен без album_id — {title}")
            skipped += 1
            continue

        try:
            client.users_playlists_insert_track(
                kind=playlist_kind,
                track_id=track.id,
                album_id=album_id,
                at=0,
                revision=revision,
                user_id=user_id,
            )

            added += 1
            revision += 1
            existing_signatures.setdefault(signature_key(track), []).append(
                track.duration_ms
            )
            print(f"{label}: добавлен — {title}")

        except YandexMusicError as error:
            failed += 1
            print(f"{label}: ошибка при добавлении «{title}» — {error}")

            match = re.search(r"actual revision:\s*(\d+)", str(error))

            if match:
                actual_revision = int(match.group(1))

                if actual_revision > revision:
                    revision = actual_revision

    print(
        f"{label}: добавлено {added}, "
        f"пропущено {skipped}, ошибок {failed}."
    )


def main():
    my_token = os.getenv("YANDEX_MUSIC_TOKEN")
    friend_token = os.getenv("YANDEX_MUSIC_SECOND_TOKEN")

    my_kind_raw = os.getenv("MY_PLAYLIST_KIND", "")
    friend_kind_raw = os.getenv("SECOND_PLAYLIST_KIND", "")

    if not my_kind_raw.isdigit() or not friend_kind_raw.isdigit():
        print("Проверь MY_PLAYLIST_KIND и SECOND_PLAYLIST_KIND в .env.")
        sys.exit(1)

    my_kind = int(my_kind_raw)
    friend_kind = int(friend_kind_raw)

    my_client = get_client(my_token, "твой аккаунт")
    friend_client = get_client(friend_token, "аккаунт друга")

    my_playlist = get_playlist(my_client, my_kind)
    friend_playlist = get_playlist(friend_client, friend_kind)

    my_tracks = get_tracks(my_playlist)
    friend_tracks = get_tracks(friend_playlist)

    my_keys = {track_key(track) for track in my_tracks}
    friend_keys = {track_key(track) for track in friend_tracks}

    my_signatures = build_signatures(my_tracks)
    friend_signatures = build_signatures(friend_tracks)

    candidates_for_me = [
        track for track in friend_tracks
        if track_key(track) not in my_keys
    ]
    candidates_for_friend = [
        track for track in my_tracks
        if track_key(track) not in friend_keys
    ]

    tracks_for_me = [
        track for track in candidates_for_me
        if not is_duplicate(my_signatures, track)
    ]
    tracks_for_friend = [
        track for track in candidates_for_friend
        if not is_duplicate(friend_signatures, track)
    ]

    print(
        f"Найдено для добавления тебе: {len(tracks_for_me)} "
        f"(дубликатов отсеяно: {len(candidates_for_me) - len(tracks_for_me)})\n"
        f"Найдено для добавления другу: {len(tracks_for_friend)} "
        f"(дубликатов отсеяно: {len(candidates_for_friend) - len(tracks_for_friend)})"
    )

    add_tracks(
        my_client,
        my_kind,
        my_playlist.owner.uid,
        tracks_for_me,
        "Твой плейлист",
        my_signatures,
    )

    add_tracks(
        friend_client,
        friend_kind,
        friend_playlist.owner.uid,
        tracks_for_friend,
        "Плейлист друга",
        friend_signatures,
    )

    try:
        sync_disk_folder(log=print)
    except Exception as e:
        print(f"[bridge] сбой: {e}")

    print("Двусторонняя синхронизация завершена.")


if __name__ == "__main__":
    main()