-- Схема DuckDB. Связи описаны в комментариях: внешние ключи не объявлены,
-- потому что DuckDB плохо переносит удаление и обновление таких таблиц.
-- Деньги: DECIMAL(12,2).

CREATE TABLE IF NOT EXISTS import_files (
    file_hash   VARCHAR PRIMARY KEY,
    file_name   VARCHAR,
    status      VARCHAR,          -- loaded | error
    error       VARCHAR,
    loaded_at   TIMESTAMP
);

-- raw: значения ячеек как в файле, всё текстом. Текст комментария не хранится
-- (в нём бывают телефоны), только признак «упомянут план».
CREATE TABLE IF NOT EXISTS raw_visits (
    file_hash        VARCHAR PRIMARY KEY,   -- → import_files
    file_name        VARCHAR,
    number           VARCHAR,
    date_raw         VARCHAR,
    last_name        VARCHAR,
    first_name       VARCHAR,
    gender_raw       VARCHAR,
    plan_mentioned   BOOLEAN,
    loaded_at        TIMESTAMP
);

CREATE TABLE IF NOT EXISTS raw_lines (
    file_hash   VARCHAR,                    -- → raw_visits
    row_no      INTEGER,
    name        VARCHAR,
    doctor      VARCHAR,
    qty         VARCHAR,
    price       VARCHAR,
    amount      VARCHAR
);

-- Карантин: что и почему не попало в core. Значения имён и ФИО сюда не пишутся.
CREATE TABLE IF NOT EXISTS quarantine (
    file_hash   VARCHAR,
    file_name   VARCHAR,
    row_no      INTEGER,
    field       VARCHAR,
    value       VARCHAR,
    reason      VARCHAR
);

CREATE TABLE IF NOT EXISTS patients (
    patient_id        INTEGER PRIMARY KEY,
    name_key          VARCHAR UNIQUE,
    last_name         VARCHAR,
    first_name        VARCHAR,
    gender            VARCHAR,              -- Жен | Муж | NULL
    birth_date        DATE,                 -- в выгрузке нет, заполняется вручную
    is_young_mother   BOOLEAN DEFAULT FALSE,-- только ручная отметка
    consent_marketing BOOLEAN DEFAULT FALSE,
    do_not_contact    BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id         INTEGER PRIMARY KEY,   -- номер карточки из файла
    patient_id       INTEGER,               -- → patients
    visit_date       DATE,
    plan_mentioned   BOOLEAN,
    has_services     BOOLEAN,
    source_file      VARCHAR,
    file_hash        VARCHAR
);

CREATE TABLE IF NOT EXISTS services (
    service_id   INTEGER PRIMARY KEY,
    name_norm    VARCHAR UNIQUE,
    category     VARCHAR,
    cost_price   DECIMAL(12,2)              -- себестоимости в выгрузке нет, вносится вручную
);

CREATE TABLE IF NOT EXISTS service_tags (
    service_id   INTEGER,                   -- → services
    tag          VARCHAR
);

CREATE TABLE IF NOT EXISTS doctors (
    doctor_id     INTEGER PRIMARY KEY,
    full_name     VARCHAR UNIQUE,           -- только локально
    public_code   VARCHAR                   -- то, что видно в API и демо
);

CREATE TABLE IF NOT EXISTS visit_services (
    visit_id     INTEGER,                   -- → visits
    line_no      INTEGER,
    service_id   INTEGER,                   -- → services
    doctor_id    INTEGER,                   -- → doctors
    qty          DECIMAL(12,3),
    price        DECIMAL(12,2),
    amount       DECIMAL(12,2),
    PRIMARY KEY (visit_id, line_no)
);

CREATE TABLE IF NOT EXISTS features (
    patient_id INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS segments (
    patient_id     INTEGER,                 -- → patients
    segment_code   VARCHAR,
    calculated_at  DATE,
    reason         VARCHAR
);

CREATE TABLE IF NOT EXISTS ltv (
    patient_id        INTEGER,              -- → patients
    as_of_date        DATE,
    revenue_observed  DECIMAL(14,2),
    visit_days        INTEGER,
    avg_check         DECIMAL(12,2),
    ltv_forecast      DECIMAL(14,2),        -- допущение, параметры в rules.yaml
    PRIMARY KEY (patient_id, as_of_date)
);

CREATE TABLE IF NOT EXISTS recommendations (
    rec_id        INTEGER PRIMARY KEY,
    patient_id    INTEGER,                  -- → patients
    rule_code     VARCHAR,
    priority      INTEGER,
    due_date      DATE,
    message       VARCHAR,
    explanation   VARCHAR,
    status        VARCHAR,                  -- new | hold_no_consent | contacted | booked | declined | ...
    pilot_group   VARCHAR,                  -- test | control
    approved_by   VARCHAR,
    created_at    TIMESTAMP
);

CREATE TABLE IF NOT EXISTS campaign_events (
    event_id    INTEGER PRIMARY KEY,
    rec_id      INTEGER,                    -- → recommendations; у контроля может быть NULL
    patient_id  INTEGER,                    -- → patients
    campaign    VARCHAR,
    pilot_group VARCHAR,
    event_type  VARCHAR,
    event_at    TIMESTAMP,
    cost        DECIMAL(12,2)
);
