# 🎵 Joint Playlist

Двусторонняя синхронизация двух плейлистов Яндекс Музыки. Скрипт сравнивает твой плейлист и плейлист друга и добавляет каждому недостающие треки. Работает через неофициальную библиотеку [yandex-music-api](https://ym.marshal.dev/).

> ⚠️ Проект личный и использует неофициальный API. Токены дают широкий доступ к аккаунтам, поэтому храни их только локально и никогда не публикуй.

## Возможности

- Двусторонняя синхронизация: недостающие треки добавляются в оба плейлиста.
- Сравнение по паре `(track_id, album_id)`, а не по названию, поэтому дубликатов нет.
- Автоматический учёт `revision` плейлиста, чтобы не получать ошибку `wrong-revision`.
- Ничего не удаляет, только добавляет.
- Запуск по расписанию в фоне, без окна терминала.
- Возможность тянуть файлы треков из папки на яндекс-диске

## Структура проекта

| Файл | Назначение |
|---|---|
| `get_token.py` | Получение OAuth-токена через Device Flow |
| `playlists.py` | Вывод `kind` всех плейлистов обоих аккаунтов |
| `two_way_sync_manual.py` | Ручная синхронизация с подтверждением |
| `two_way_sync_auto.py` | Автоматическая синхронизация для расписания |
| `.env` | Токены и ID плейлистов (не коммитить!) |
| `disk_bridge.py` | Тянет треки из папки на яндекс диске |

## 1. Установка

Нужен Python 3.10 или новее и Git.

```powershell
git clone https://github.com/alwaysfirst23/joint_playlist.git
cd joint_playlist

python -m venv .venv
.venv\Scripts\activate

pip install -r requirements.txt
```

Для Linux и macOS активация окружения выглядит так: `source .venv/bin/activate`.

Содержимое `requirements.txt`:

```text
yandex-music
python-dotenv
```

Получить свежие изменения из репозитория можно командой:

```powershell
git pull
```

## 2. Получение токенов

Токен нужен от каждого участника. Каждый запускает у себя:

```powershell
python get_token.py
```

В консоли появятся ссылка и код. Открой ссылку, войди в свой аккаунт Яндекса и введи код. Скрипт выведет `access_token`.

Отозвать доступ можно в любой момент на странице [«Доступы к данным»](https://id.yandex.ru/personal/data-access).

## 3. Настройка `.env`

Создай файл `.env` в корне проекта:

```env
YANDEX_MUSIC_TOKEN=твой_токен
YANDEX_MUSIC_SECOND_TOKEN=токен_друга

MY_PLAYLIST_KIND=123456
SECOND_PLAYLIST_KIND=654321

DISK_PUBLIC_URL=ссылка_на_плейлист
```

Чтобы узнать `kind` плейлистов, запусти:

```powershell
python debug_playlists.py
```

Он выведет названия плейлистов, их `kind` и количество треков для обоих аккаунтов.

Убедись, что `.gitignore` содержит:

```text
.env
.venv/
__pycache__/
sync.log
```

## 4. Запуск

Ручной запуск с показом плана и подтверждением:

```powershell
python two_way_sync.py
```

Автоматический запуск без вопросов (его использует расписание):

```powershell
python two_way_sync_auto.py
```

## 5. Расписание (Windows)

Создай задачу в Планировщике заданий. Пример для запуска раз в 10 минут без окна терминала (используется `pythonw.exe`):

```powershell
$project = "C:\путь\к\joint_playlist"

$action = New-ScheduledTaskAction `
  -Execute "$project\.venv\Scripts\pythonw.exe" `
  -Argument "two_way_sync_auto.py" `
  -WorkingDirectory $project

$trigger = New-ScheduledTaskTrigger `
  -Once `
  -At (Get-Date).AddMinutes(1) `
  -RepetitionInterval (New-TimeSpan -Minutes 10) `
  -RepetitionDuration (New-TimeSpan -Days 3650)

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -MultipleInstances IgnoreNew `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 9)

Register-ScheduledTask `
  -TaskName "YandexMusicPlaylistSync" `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Force
```

Важные детали:

- Рабочая папка (`-WorkingDirectory`) обязательна, иначе скрипт не найдёт `.env`.
- Если в пути есть пробелы, не используй `schtasks /TR` без экранирования кавычек, лучше оставь командлеты PowerShell.
- Чтобы видеть результат фоновых запусков, добавь в начало `two_way_sync_auto.py` перенаправление вывода в `sync.log`.

Управление задачей:

```powershell
Start-ScheduledTask -TaskName "YandexMusicPlaylistSync"
Get-ScheduledTaskInfo -TaskName "YandexMusicPlaylistSync"
Disable-ScheduledTask -TaskName "YandexMusicPlaylistSync"
Unregister-ScheduledTask -TaskName "YandexMusicPlaylistSync" -Confirm:$false
```

В `LastTaskResult` значение `0` означает успешный запуск.


## 6. Планы по улучшению

- [ ] Пропускать запуск, если `revision` обоих плейлистов не изменилась (меньше запросов к API).
- [ ] Автоматический повтор вставки при `wrong-revision` с перечитыванием плейлиста.
- [ ] Логирование.
- [ ] Уведомления в Telegram о добавленных треках и ошибках.
- [ ] Опциональная синхронизация удалений.
- [ ] Добавление новых треков в конец плейлиста, а не в начало.
- [ ] Поддержка более двух плейлистов.
- [ ] Вынос настроек в конфиг и аргументы командной строки.
- [ ] Тесты для сравнения плейлистов и разбора ссылок.

## Лицензия и ответственность

Проект предназначен для личного использования. Используй токены только с согласия владельца аккаунта и соблюдай условия сервиса Яндекс Музыки.
