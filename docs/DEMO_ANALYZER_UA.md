# Demo Analyzer Prototype

Це окремий прототип для CS2 demo ingestion. Він не підключений до основного `app.main`
і не впливає на поточний FACEIT/team analyzer.

## Запуск

```powershell
uvicorn app.demo_main:app --reload --port 8010
```

Swagger:

```text
http://127.0.0.1:8010/docs
```

## Потік даних

1. `POST /demos/upload` приймає `.dem` або вже витягнутий `.json`.
2. Файл зберігається в `data/demos/`.
3. Метадані, extracted payload і analysis зберігаються в `data/demo_analysis.db`.
4. `GET /demos/{demo_id}/analysis` повертає агрегати для майбутньої інтеграції в team analysis.

## Parser strategy

Зараз модуль має стабільний контракт зберігання й аналізу, але не хардкодить конкретний
CS2 `.dem` parser. Якщо завантажити `.dem` без parser-команди, запис буде створений зі
статусом `needs_parser`.

Для реального parsing треба підключити зовнішню команду, яка приймає `{input}` і пише
extracted JSON у `{output}`. Формат команди буде читатися з налаштування
`DEMO_PARSER_COMMAND` після додавання його в конфіг.

Приклад майбутнього значення:

```env
DEMO_PARSER_COMMAND=cs2-demo-parser {input} {output}
```

## Extracted JSON schema

Мінімальний приклад, який уже можна upload-нути як `.json`:

```json
{
  "match_id": "local-demo-1",
  "map": "de_mirage",
  "teams": ["Team A", "Team B"],
  "score": {"Team A": 13, "Team B": 10},
  "players": [
    {
      "nickname": "Player1",
      "team": "Team A",
      "kills": 24,
      "deaths": 14,
      "assists": 5,
      "adr": 96.4,
      "opening_kills": 4,
      "opening_deaths": 2,
      "clutch_wins": 1,
      "utility_damage": 180,
      "enemies_flashed": 7
    }
  ],
  "rounds": [],
  "events": [],
  "parser_metadata": {
    "parser": "manual-json-v1"
  }
}
```

