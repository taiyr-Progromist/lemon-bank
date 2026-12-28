# Limon Bank — стартовый комплект

Файлы: `app.py`, `requirements.txt`, `render.yaml`.

Render Build Command: `pip install -r requirements.txt`
Render Start Command: `gunicorn app:app`

Environment Variables:
- `SECRET_KEY` — длинная случайная строка.
- `DATABASE_URL` — отдельная PostgreSQL-база Limon Bank (не база eTaiyr).
- `LIMON_BANK_API_KEY` — тот же секретный API-ключ, что на eTaiyr.
- `ETAiYR_VERIFY_URL` — `https://ВАШ-ДОМЕН-ETAIYR/api/limon-bank/verify`.
- `BOOTSTRAP_TOKEN` — временный случайный секрет для первичного создания администратора.

После первого запуска откройте `/setup`, создайте администратора и удалите `BOOTSTRAP_TOKEN` из Render.

ВАЖНО: это только стартовый прототип. Пока не реализованы реальные счета и переводы, автоматическое зачисление кредита, расчёт/выплата депозитов, полный конструктор вопросов, версии соглашений, импорт/синхронизация аккаунтов из eTaiyr и аудит операций. Статус «Одобрена» пока не перемещает деньги. Не используйте реальные деньги и реальные персональные данные.
