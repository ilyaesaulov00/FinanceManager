# Структура PostgreSQL

## Владельцы и доступ

```mermaid
erDiagram
    users ||--o{ sessions : "открывает"
    users ||--o{ notifications : "получает"
    users ||--o{ activity : "actor"
    users ||--o{ activity : "subject"
    users {
        int id PK
        varchar login UK
        varchar display_name
        text password_hash
        text role
        boolean blocked
        timestamptz created_at
        timestamptz last_login
    }
    sessions {
        text digest PK
        int user_id FK
        timestamptz expires_at
    }
    notifications {
        bigint id PK
        int user_id FK
        text kind
        text message
        timestamptz created_at
        timestamptz read_at
    }
    activity {
        bigint id PK
        int actor FK
        int subject FK
        text event
        timestamptz created_at
    }
```

## Финансы

```mermaid
erDiagram
    users ||--o{ transactions : "проводит"
    users ||--o{ budgets : "задаёт"
    users ||--o| goals : "резервирует"
    users ||--o{ audit_log : "история"
    users ||--o{ finance_backups : "сохраняет"
    finance_backups {
        bigint id PK
        int owner_id FK
        timestamptz created_at
        boolean automatic
        bytea payload
        text checksum
    }
    categories ||--o{ transactions : "категория"
    categories ||--o{ budgets : "лимит"
    transactions {
        int id PK
        int owner_id FK
        int category_id FK
        numeric amount
        date transaction_date
        varchar description
        text import_key
    }
    users |o--o{ categories : "владеет личными"
    users ||--o{ category_archive : "архивирует"
    categories ||--o{ category_archive : "состояние"
    category_archive {
        int owner_id PK,FK
        int category_id PK,FK
        timestamptz archived_at
    }
    categories {
        int id PK
        int owner_id FK
        varchar name
        text type
    }
    budgets {
        int id PK
        int owner_id FK
        int category_id FK
        date period
        numeric limit_amount
    }
    goals {
        int owner_id PK,FK
        int id
        varchar name
        numeric target_amount
        numeric reserved_amount
    }
    audit_log {
        bigint id PK
        int owner_id FK
        timestamptz created_at
        text action
        text entity
        int object_id
        text result
        jsonb before_data
        jsonb after_data
    }
```

Встроенные категории имеют пустое поле owner_id, у личных указан владелец. Наличие пары пользователя и категории в category_archive означает архивное состояние. При возврате удаляется только эта отметка, история остаётся в audit_log. Ограничение UNIQUE(owner_id, category_id, period) позволяет разным пользователям иметь лимиты в одной категории. Для цели ключом стал owner_id, прежнее поле id=1 сохранено для совместимости. Поле object_id в журнале не связано внешним ключом с удаляемыми записями. Старые события переносятся первому владельцу. Таблицы доступа создаёт [accounts.sql](../accounts.sql), финансовые таблицы и триггеры — [schema.sql](../schema.sql). Оба файла запускает run.py в одной транзакции вместе с созданием первого администратора.

Уникальный частичный индекс по (owner_id, import_key) действует для импортированных записей. Ключ состоит из SHA-256 исходного CSV и номера строки. Для ручных операций значение NULL. В finance_backups.payload хранится JSON в UTF-8, checksum содержит SHA-256 этих байтов. Копии сохраняются независимо от удаления финансовых записей.
