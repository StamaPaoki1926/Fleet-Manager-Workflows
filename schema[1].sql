PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS vehicle_types (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS vehicles (
    code TEXT PRIMARY KEY CHECK (length(code) BETWEEN 1 AND 24),
    brand TEXT NOT NULL CHECK (length(brand) BETWEEN 1 AND 60),
    model TEXT NOT NULL CHECK (length(model) BETWEEN 1 AND 60),
    year INTEGER NOT NULL CHECK (year BETWEEN 1950 AND 2100),
    daily_cents INTEGER NOT NULL CHECK (daily_cents BETWEEN 0 AND 10000000),
    type_id TEXT NOT NULL REFERENCES vehicle_types(id)
);
