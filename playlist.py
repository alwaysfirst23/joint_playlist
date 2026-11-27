import os
import sys

from dotenv import load_dotenv
from yandex_music import Client
from yandex_music.exceptions import YandexMusicError

load_dotenv()


def print_playlists(title: str, playlists) -> None:
    print(f"\n{'=' * 60}")
    print(title)
    print(f"{'=' * 60}\n")

    if not playlists:
        print("Плейлисты не найдены.")
        return

    for index, playlist in enumerate(playlists, start=1):
        playlist_title = playlist.title or "Без названия"
        kind = playlist.kind
        track_count = playlist.track_count

        owner = playlist.owner
        owner_uid = owner.uid if owner else None
        owner_login = owner.login if owner else None

        print(f"{index}. {playlist_title}")
        print(f"   kind: {kind}")
        print(f"   owner uid: {owner_uid}")
        print(f"   owner login: {owner_login}")
        print(f"   треков: {track_count}")
        print()


def main():
    my_token = os.getenv("YANDEX_MUSIC_TOKEN")
    friend_token = os.getenv("YANDEX_MUSIC_SECOND_TOKEN")

    if not my_token:
        print("Добавь в .env:")
        print("YANDEX_MUSIC_TOKEN=твой_токен")
        sys.exit(1)

    if not friend_token:
        print("Добавь в .env:")
        print("YANDEX_MUSIC_SECOND_TOKEN=токен_друга")
        sys.exit(1)

    print("Загружаю твои плейлисты...")

    try:
        my_client = Client(my_token).init()
        my_playlists = my_client.users_playlists_list()
    except YandexMusicError as error:
        print(f"Не удалось получить твои плейлисты: {error}")
        sys.exit(1)

    print("Загружаю плейлисты друга...")

    try:
        friend_client = Client(friend_token).init()
        friend_playlists = friend_client.users_playlists_list()
    except YandexMusicError as error:
        print(f"Не удалось получить плейлисты друга: {error}")
        sys.exit(1)

    print_playlists("ТВОИ ПЛЕЙЛИСТЫ", my_playlists)
    print_playlists("ПЛЕЙЛИСТЫ ДРУГА", friend_playlists)

    print("=" * 60)
    print("Для .env выбери:")
    print("=" * 60)
    print()
    print("MY_PLAYLIST_KIND=kind_твоего_плейлиста")
    print("SECOND_PLAYLIST_KIND=kind_плейлиста_друга")
    print()


if __name__ == "__main__":
    main()