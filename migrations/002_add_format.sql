-- Миграция 002: формат мероприятия. Старые строки получают 'online',
-- поэтому приложение продолжает их читать без переделки данных.
ALTER TABLE activities ADD COLUMN format TEXT NOT NULL DEFAULT 'online'
    CHECK (format IN ('online', 'offline'));