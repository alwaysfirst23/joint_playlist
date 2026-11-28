from yandex_music import Client

client = Client()

def show_code(code):
    print("\nОткрой эту ссылку в браузере:")
    print(code.verification_url)
    print("\nИ введи код:")
    print(code.user_code)
    print("\nОжидаю подтверждение входа...")

token = client.device_auth(on_code=show_code)

print("\nТвой токен:")
print(token.access_token)
print("\nСохрани его в файл .env или в переменную окружения YANDEX_MUSIC_TOKEN.")