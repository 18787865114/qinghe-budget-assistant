PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, description TEXT NOT NULL CHECK(length(description) BETWEEN 1 AND 120), amount REAL NOT NULL CHECK(amount > 0 AND amount <= 1000000), category TEXT NOT NULL, ai_category TEXT NOT NULL, confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1), needs_review INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS budgets (category TEXT PRIMARY KEY, monthly_limit REAL NOT NULL CHECK(monthly_limit >= 0));
CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY, name TEXT NOT NULL, target REAL NOT NULL CHECK(target > 0), saved REAL NOT NULL CHECK(saved >= 0 AND saved <= target), due_month TEXT NOT NULL);
