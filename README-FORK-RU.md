# Telegram MCP: доработанный форк

Форк [chigwell/telegram-mcp](https://github.com/chigwell/telegram-mcp)
на базе Telethon. Лицензия исходного проекта (Apache 2.0) сохранена.

Сервер работает **напрямую через вашу личную пользовательскую сессию Telegram, без создания бота и BotFather**.
MCP-клиент получает доступ к вашим личным диалогам, группам, каналам, поиску и контактам от вашего имени — с возможностью ограничить права (например, оставить только чтение через `TELEGRAM_EXPOSED_TOOLS=read-only`).

## Возможности форка

- **Компактный вывод по умолчанию:** `search_messages`, `search_global`, `search_messages_batch`, `get_history`, `get_messages`, `list_messages`, `get_message_context` и `get_pinned_messages` возвращают компактный JSON с общими справочниками `authors` (`u1`) и `chats` (`c1`), превью текста, базой ссылок `url_base` и безопасным продолжением. `details=true` возвращает полный формат.
- **Пакетный поиск (`search_messages_batch`):** 1–8 запросов за вызов с общим бюджетом вывода, удалением дубликатов по ID сообщения, полем `matched_queries` и независимым продолжением для каждого запроса.
- **Фильтрация по отправителю (`author_id`):** в `search_messages`, `search_messages_batch` и `list_messages` можно передавать числовой ID пользователя, `@username` или ID канала (для постов от имени канала).
- **Точный подсчёт бюджета и мягкое ожидание FloodGate:** страницы истории и окна контекста измеряются по реальному JSON без потери сообщений; короткие локальные задержки FloodGate (до 20 секунд) ставятся в очередь вместо немедленной ошибки.
- **Поиск чатов без выгрузки всех диалогов:** `search_chats(query)` и компактный `list_chats` находят нужные чаты по названию, имени или username.
- **Актуальная схема и явные ошибки:** обновлена зависимость `telethon>=1.46.0`, ошибки поиска возвращаются явно.

Подробные параметры и примеры JSON — в [COMPACT-OUTPUT.md](COMPACT-OUTPUT.md).

## Установка

> **Важно:** не устанавливайте этот сервер командами `pip install telegram-mcp` или `uvx telegram-mcp` — имя `telegram-mcp` на PyPI принадлежит другому стороннему пакету. Ставьте только из исходников репозитория.

Нужен Python 3.10 или новее (рекомендуется [uv](https://docs.astral.sh/uv/)).

**Через `uv` (Windows / Linux / macOS):**

```bash
git clone --branch codex/compact-message-output https://github.com/Yozh2709/telegram-mcp.git
cd telegram-mcp
uv sync
```

**Или через стандартный `venv` в PowerShell (Windows):**

```powershell
git clone --branch codex/compact-message-output https://github.com/Yozh2709/telegram-mcp.git
cd telegram-mcp
python -m venv .venv
.venv\Scripts\python.exe -m pip install .
```

## Авторизация через личную сессию (без бота)

Создавать бота в `@BotFather` **не нужно** — сервер подключается к Telegram через пользовательский протокол MTProto (Telethon).

### 1. Получите `API ID` и `API Hash`

1. Откройте [my.telegram.org/apps](https://my.telegram.org/apps) и войдите под своим номером Telegram.
2. Создайте приложение (название и платформа произвольные) и скопируйте `api_id` и `api_hash`.

### 2. Создайте личную сессию

Скопируйте пример настроек:

```bash
cp .env.example .env
```

Заполните в `.env` значения `TELEGRAM_API_ID` и `TELEGRAM_API_HASH`, затем запустите генератор сессии:

```bash
# Вход по QR-коду (удобнее всего, если Telegram уже открыт на телефоне)
uv run session_string_generator.py --qr

# Или вход по номеру телефона и коду подтверждения
uv run session_string_generator.py --phone
```

Добавьте полученную строку в `.env`:

```env
TELEGRAM_API_ID=your_api_id_here
TELEGRAM_API_HASH=your_api_hash_here
TELEGRAM_SESSION_STRING=your_session_string_here
```

### 3. Рекомендуется: переведите строку в файловую `.session`-сессию

Строка `TELEGRAM_SESSION_STRING` удобна для быстрого старта, но для постоянной работы лучше перенести её в локальный SQLite-файл — он сохраняет кэш чатов и курсор обновлений:

```bash
uv run telegram-mcp-migrate-session
```

После миграции закомментируйте `TELEGRAM_SESSION_STRING` в `.env` и оставьте `TELEGRAM_SESSION_NAME`:

```env
TELEGRAM_API_ID=your_api_id_here
TELEGRAM_API_HASH=your_api_hash_here
# TELEGRAM_SESSION_STRING=...
TELEGRAM_SESSION_NAME=/absolute/path/to/telegram_mcp_session
```

Если у вас уже есть готовый Telethon `.session`-файл (например, перенесённый или сконвертированный из локальной сессии Telegram Desktop), его также можно указать напрямую в `TELEGRAM_SESSION_NAME` вместе с соответствующими `TELEGRAM_API_ID` и `TELEGRAM_API_HASH`.

> **Безопасность:** файлы `.env` и `*.session` содержат ключи доступа к вашему личному аккаунту. Они добавлены в `.gitignore` — храните их только локально и никогда не публикуйте.

## Подключение к MCP-клиенту

Пример конфигурации для клиентов с форматом `mcpServers` (Claude Desktop, Cursor, Codex и др.):

```json
{
  "mcpServers": {
    "telegram": {
      "command": "uv",
      "args": [
        "--directory",
        "C:\\path\\telegram-mcp",
        "run",
        "main.py"
      ],
      "env": {
        "TELEGRAM_EXPOSED_TOOLS": "read-only"
      }
    }
  }
}
```

Если `.env` лежит в корне `telegram-mcp`, сервер подхватит учётные данные из него автоматически (либо их можно передать прямо в блок `env`). При установке через `.venv` без `uv` укажите `"command": "C:\\path\\telegram-mcp\\.venv\\Scripts\\python.exe"` и `"args": ["C:\\path\\telegram-mcp\\main.py"]`.

### Полезные ограничения доступа

- `TELEGRAM_EXPOSED_TOOLS=read-only` — только чтение и поиск (отправка и редактирование скрыты).
- `TELEGRAM_EXPOSED_TOOLS=read-only+send_message,reply_to_message` — чтение плюс разрешение только на отправку и ответы.
- `TELEGRAM_ALLOWED_CHAT_IDS=-1001234567890,12345678` — ограничить доступ только перечисленными чатами.
- Несколько личных аккаунтов подключаются через суффиксы `TELEGRAM_SESSION_NAME_WORK`, `TELEGRAM_SESSION_STRING_PERSONAL` и т.д. (подробнее в [README.md](README.md#multi-account-setup)).

## Проверка

Тесты работают на моках и не отправляют реальных запросов в Telegram:

```bash
uv run pytest -q
```

После обновления кода перезапустите MCP-сервер и переподключите клиент, чтобы обновились схемы инструментов.
