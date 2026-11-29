"""Для gunicorn: gunicorn -w 1 --threads 4 wsgi:app  (строго 1 процесс — планировщик один)"""
from app import create_app

app = create_app()
