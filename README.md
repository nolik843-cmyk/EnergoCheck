# EnergoCheck

Учебная клиент-серверная информационная система по варианту 12 «Автоматизация учёта электроэнергии».

## Что реализовано

Система разделяет роли сотрудника и потребителя и покрывает основные процессы варианта:

- потребители, объекты потребления, договоры и приборы учёта;
- ручная передача показаний и показания по фотографии;
- импорт фотографий от программного имитатора;
- OCR показаний через EasyOCR с очередью проверки;
- выявление аномалий потребления с IsolationForest;
- тарифы, начисления, частичная и полная демо-оплата;
- PDF-счёт и акт сверки;
- объекты распределительной сети и ремонты;
- заявки на технологическое присоединение;
- отчёты по потреблению и платежам;
- энергобаланс и расчёт потерь.

## Стек

- Python 3.13
- Django 6.1
- PostgreSQL 16
- Bootstrap 5.3
- EasyOCR
- scikit-learn / IsolationForest
- ReportLab
- pytest + pytest-django
- Docker Compose

## Клиентские приложения

В EnergoCheck реализованы **два клиента одной информационной системы**:

- **web-клиент** — Django Templates + Bootstrap, работающий в браузере;
- **desktop-клиент** — отдельное приложение Python/Tkinter для Windows.

Оба клиента обращаются к одному Django backend и работают с одной PostgreSQL. Desktop-клиент использует HTTP API авторизации и серверные формы HTTP, отображая их нативными виджетами Tkinter, и не подключается к базе напрямую, поэтому показание, переданное через desktop, сразу доступно в web-клиенте.

Запуск desktop-клиента после запуска сервера (Pillow для просмотра фотографий):

    python -m pip install -r desktop_client/requirements.txt

    desktop_client\start_desktop.bat

или:

    python desktop_client\energocheck_desktop.py

По умолчанию desktop-клиент подключается к http://127.0.0.1:8000 и использует те же логины и пароли, что и web-клиент.

## Быстрый запуск через Docker

1. Скопируйте настройки:

   ```bash
   cp .env.example .env
   ```

   В Windows PowerShell:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Запустите приложение:

   ```bash
   docker compose up --build
   ```

3. Откройте http://127.0.0.1:8000/

Миграции выполняются автоматически при старте контейнера `web`.

## Локальный запуск без Docker

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py runserver
```

## Демо-данные

После миграций:

```bash
python manage.py seed_demo
```

Перед запуском задайте `DEMO_EMPLOYEE_PASSWORD` и `DEMO_CONSUMER_PASSWORD` в `.env`. Команда идемпотентна: её можно запускать повторно.

Основные логины демо-набора:

- сотрудник: `employee_demo`;
- потребитель: `consumer_demo`.

## Проверка проекта

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python -m pytest -q
```

## ML и OCR

Обучение модели аномалий:

```bash
python manage.py train_anomaly_model
```

Импорт фотографий имитатора:

```bash
python manage.py ingest_meter_photos ./meter_photos --backend easyocr
```

Имя файла: `SERIAL_YYYY-MM-DD.jpg`, например `M-0001_2026-12-01.jpg`.

## Документация

- `docs/ARCHITECTURE.md` — архитектура и модули;
- `docs/DEMO.md` — последовательность демонстрации на защите;
- `docs/PROJECT_SPEC.md` — расширенная спецификация;
- `docs/IMPLEMENTATION_AUDIT.md` — исторический аудит ранней версии.

> Важно: реальные банковские операции и реальные приборы учёта в учебной версии не используются.
