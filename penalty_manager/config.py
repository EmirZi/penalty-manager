"""Базовая конфигурация. Секреты хранятся в .env (он в .gitignore)."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv, set_key

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
if not ENV_PATH.exists():
    ENV_PATH.touch()
load_dotenv(ENV_PATH)

if not os.environ.get("SECRET_KEY"):
    _key = secrets.token_hex(32)
    set_key(str(ENV_PATH), "SECRET_KEY", _key)
    os.environ["SECRET_KEY"] = _key

DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
BACKUP_DIR = DATA_DIR / "backups"
HOST = os.environ.get("HOST", "0.0.0.0")  # доступен другим устройствам в сети
PORT = int(os.environ.get("PORT", "5000"))
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

PENALTY_TYPES = [
    "Замечание 1/3", "Замечание 2/3",
    "Выговор 1/3", "Выговор 2/3",
    "Строгий выговор 1/3", "Строгий выговор 2/3",
]

# код статуса -> (подпись, цвет)
STATUSES = {
    "active": ("Активный", "red"),
    "worked": ("Отработал", "green"),
    "appealed": ("Обжалован", "orange"),
    "prosecutor": ("Решение прокурора", "purple"),
    "fired": ("Уволен", "gray"),
    "annulled": ("Аннулирован", "dark"),
}
ROLES = {"admin": "Администратор", "employee": "Сотрудник"}
