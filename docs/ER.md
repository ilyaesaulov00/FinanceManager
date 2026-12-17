# Данные приложения

```mermaid
erDiagram
    categories ||--o{ transactions : "категория операции"
    categories ||--o{ budgets : "лимит расходов"
    categories {
        int id PK
        varchar name UK
        text type
    }
    transactions {
        int id PK
        int category_id FK
        numeric amount
        date transaction_date
        varchar description
    }
    budgets {
        int id PK
        int category_id FK
        date period
        numeric limit_amount
    }
    goals {
        int id PK
        varchar name
        numeric target_amount
        numeric reserved_amount
    }
```

Уникальная пара бюджета — категория и первое число месяца. Записи о расходах сохраняются при удалении лимита. Внешние ключи запрещают удалять связанную категорию. Для цели разрешён только id 1. Резерв уменьшает доступные деньги, общий баланс меняется при покупке. Отдельная связь цели с операцией не хранится, при покупке название записывается в комментарий. Точные ограничения приведены в [schema.sql](../schema.sql).

## Журнал изменений

```mermaid
erDiagram
    audit_log {
        bigint id PK
        timestamptz created_at
        text action
        text entity
        int object_id
        text result
        jsonb before_data
        jsonb after_data
    }
```

Триггеры на transactions, budgets и goals сохраняют снимки строк в audit_log. Пара entity и object_id указывает на таблицу и номер записи. Внешний ключ здесь помешал бы сохранить историю после удаления объекта. Для отказа при создании номер может отсутствовать. При покупке фиксируются расход и закрытие цели. В локальной версии нет учётных записей. Уже существовавшие до обновления операции не получают вымышленных событий.
