import os
import re
import sys

from dotenv import load_dotenv
from yandex_music import Client
from yandex_music.exceptions import YandexMusicError
from disk_bridge import sync_disk_folder

load_dotenv()


def get_client(token: str, name: str) -> Client:
    if not token:
        print(f"Не задан токен для {name}.")
        sys.exit(1)

    try:
        return Client(token).init()
    except YandexMusicError as error:
        print(f"Не удалось авторизоваться ({name}): {error}")
        sys.exit(1)


def get_playlist(
    client: Client,
    kind: int,
    user_id: int | None = None,
) -> object:
    try:
        if user_id is None:
            return client.users_playlists(kind)

        return client.users_playlists(kind, user_id)
    except YandexMusicError as error:
        print(f"Не удалось получить плейлист kind={kind}: {error}")
        sys.exit(1)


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


def print_track_list(title: str, tracks: list) -> None:
    print(f"\n{title}: {len(tracks)}")

    if not tracks:
        print("  Нет треков для добавления.")
        return

    for index, track in enumerate(tracks, start=1):
        artists = ", ".join(
            artist.name for artist in (track.artists or [])
        )

        print(f"  {index}. {artists} — {track.title}")


def add_tracks(
    client: Client,
    playlist_kind: int,
    user_id: int,
    tracks: list,
    label: str,
) -> None:
    if not tracks:
        print(f"\nВ {label} нечего добавлять.")
        return

    playlist = get_playlist(client, playlist_kind, user_id)
    revision = playlist.revision or 1

    added_count = 0
    skipped_count = 0
    failed_count = 0

    print(f"\nДобавляю треки в {label}...")

    for track in tracks:
        artists = ", ".join(
            artist.name for artist in (track.artists or [])
        )
        title = f"{artists} — {track.title}"

        album_id = track.albums[0].id if track.albums else None

        if album_id is None:
            print(f"Пропущен без album_id: {title}")
            skipped_count += 1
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

            added_count += 1
            revision += 1

            print(f"Добавлен: {title}")

        except YandexMusicError as error:
            failed_count += 1
            print(f"Ошибка при добавлении «{title}»: {error}")

            match = re.search(
                r"actual revision:\s*(\d+)",
                str(error),
            )

            if match:
                actual_revision = int(match.group(1))

                if actual_revision > revision:
                    revision = actual_revision

    print(
        f"\n{label}: добавлено {added_count}, "
        f"пропущено {skipped_count}, ошибок {failed_count}."
    )


def main():
    my_token = os.getenv("YANDEX_MUSIC_TOKEN")
    friend_token = os.getenv("YANDEX_MUSIC_SECOND_TOKEN")

    my_playlist_kind_raw = os.getenv("MY_PLAYLIST_KIND", "")
    friend_playlist_kind_raw = os.getenv("SECOND_PLAYLIST_KIND", "")

    if not my_playlist_kind_raw.isdigit():
        print("Не указан или некорректен MY_PLAYLIST_KIND в .env.")
        sys.exit(1)

    if not friend_playlist_kind_raw.isdigit():
        print("Не указан или некорректен SECOND_PLAYLIST_KIND в .env.")
        sys.exit(1)

    my_playlist_kind = int(my_playlist_kind_raw)
    friend_playlist_kind = int(friend_playlist_kind_raw)

    print("Авторизуюсь в твоём аккаунте...")
    my_client = get_client(my_token, "твой аккаунт")

    print("Авторизуюсь в аккаунте друга...")
    friend_client = get_client(friend_token, "аккаунт друга")

    print("\nЗагружаю твой плейлист...")
    my_playlist = get_playlist(my_client, my_playlist_kind)
    my_tracks = get_tracks(my_playlist)

    print("Загружаю плейлист друга...")
    friend_playlist = get_playlist(
        friend_client,
        friend_playlist_kind,
    )
    friend_tracks = get_tracks(friend_playlist)

    my_keys = {track_key(track) for track in my_tracks}
    friend_keys = {track_key(track) for track in friend_tracks}

    tracks_for_me = [
        track
        for track in friend_tracks
        if track_key(track) not in my_keys
    ]

    tracks_for_friend = [
        track
        for track in my_tracks
        if track_key(track) not in friend_keys
    ]

    my_user_id = my_playlist.owner.uid
    friend_user_id = friend_playlist.owner.uid

    print("\n==================== ПЛАН СИНХРОНИЗАЦИИ ====================")

    print_track_list(
        "Добавить в твой плейлист из плейлиста друга",
        tracks_for_me,
    )

    print_track_list(
        "Добавить в плейлист друга из твоего плейлиста",
        tracks_for_friend,
    )

    print("\n============================================================")

    if not tracks_for_me and not tracks_for_friend:
        print("\nПлейлисты уже синхронизированы.")
        return

    answer = input(
        "\nВыполнить двустороннюю синхронизацию? [y/N]: "
    ).strip().lower()

    if answer != "y":
        print("Отменено. Изменения не внесены.")
        return

    add_tracks(
        my_client,
        my_playlist_kind,
        my_user_id,
        tracks_for_me,
        "твой плейлист",
    )

    add_tracks(
        friend_client,
        friend_playlist_kind,
        friend_user_id,
        tracks_for_friend,
        "плейлист друга",
    )

    try:
        sync_disk_folder(log=print)
    except Exception as e:
        print(f"[bridge] сбой: {e}")

    print("\nДвусторонняя синхронизация завершена.")


if __name__ == "__main__":
    main()