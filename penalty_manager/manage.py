"""Консольные команды: python manage.py create-admin | backup | list-backups | restore [файл|latest]"""
import getpass
import sys

from services import auth_service, backup_service
from services.storage import store


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "restore":
        name = backup_service.restore_to_disk(sys.argv[2] if len(sys.argv) > 2 else "latest")
        print(f"Данные восстановлены из {name}. Запустите сайт заново.")
        return
    store.load()
    if cmd == "create-admin":
        login = input("Логин администратора: ").strip()
        pw = getpass.getpass("Пароль (мин. 8 символов): ")
        if pw != getpass.getpass("Повторите пароль: "):
            sys.exit("Пароли не совпадают")
        user = auth_service.get_by_username(login)
        if user:  # сброс пароля / возврат прав
            auth_service.set_password(user, pw)
            user.update(role="admin", active=True)
            store.save("users")
            print("Пользователь обновлён: пароль сброшен, роль — администратор.")
        else:
            auth_service.create_user(login, pw, "admin", True)
            print("Администратор создан.")
    elif cmd == "backup":
        print("Создана копия:", backup_service.create_backup("manual"))
    elif cmd == "list-backups":
        for b in backup_service.list_backups():
            print(b["name"], f'{b["size_kb"]} КБ')
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as e:
        sys.exit(f"Ошибка: {e}")
