"""SQLite connection, base schema, shared input validation, and database backup.

Account-scoped care operations and schema migrations are in PetManagementApp.py.
The original table/column names are retained to preserve existing data.
"""

import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("PETCARE_DB_PATH", BASE_DIR / "data" / "petcare.db"))

CATEGORIES = (
    "Feeding",
    "Medication",
    "Vaccination",
    "Vet Visit",
    "Grooming",
    "Weight",
    "Other",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS cat (
    cat_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    breed TEXT,
    birthday DATE,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS care_record (
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    cat_id INTEGER NOT NULL REFERENCES cat(cat_id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    task TEXT NOT NULL,
    record_date DATE NOT NULL,
    next_due DATE,
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'Open'
        CHECK (status IN ('Open', 'Completed'))
);

CREATE INDEX IF NOT EXISTS idx_cat_name ON cat(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_care_record_cat_date
    ON care_record(cat_id, record_date DESC);
CREATE INDEX IF NOT EXISTS idx_care_record_due
    ON care_record(status, next_due);
"""

class ValidationError(ValueError):
    pass


def get_connection():
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with closing(get_connection()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def _required_text(value, field, maximum):
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    value = value.strip()
    if not value:
        raise ValidationError(f"{field} is required.")
    if len(value) > maximum:
        raise ValidationError(f"{field} must be {maximum} characters or fewer.")
    return value


def _optional_text(value, field, maximum):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    value = value.strip()
    if len(value) > maximum:
        raise ValidationError(f"{field} must be {maximum} characters or fewer.")
    return value or None


def _date(value, field, required=False):
    if value is None or value == "":
        if required:
            raise ValidationError(f"{field} is required.")
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValidationError(f"{field} must use YYYY-MM-DD.")
    value = value.strip()
    if not value:
        if required:
            raise ValidationError(f"{field} is required.")
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(f"{field} must be a valid date in YYYY-MM-DD format.") from exc
    if parsed.isoformat() != value:
        raise ValidationError(f"{field} must use YYYY-MM-DD.")
    return value


def _id(value, field):
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a positive integer.")
    try:
        converted = int(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValidationError(f"{field} must be a positive integer.") from exc
    if converted <= 0 or str(value).strip() not in (str(converted),):
        raise ValidationError(f"{field} must be a positive integer.")
    return converted


def _cat_fields(name, breed, birthday, notes):
    cleaned_birthday = _date(birthday, "Birthday")
    if cleaned_birthday and cleaned_birthday > date.today().isoformat():
        raise ValidationError("Birthday cannot be in the future.")
    return (
        _required_text(name, "Name", 120),
        _optional_text(breed, "Breed", 120),
        cleaned_birthday,
        _optional_text(notes, "Notes", 5000),
    )


def _record_fields(cat_id, category, task, record_date, next_due, notes):
    cat_id = _id(cat_id, "Cat ID")
    category = _required_text(category, "Category", 40)
    if category not in CATEGORIES:
        raise ValidationError("Category must be one of the supported care categories.")
    task = _required_text(task, "Task", 250)
    record_date = _date(record_date, "Record date", required=True)
    next_due = _date(next_due, "Next due")
    if next_due is not None and next_due < record_date:
        raise ValidationError("Next due cannot be before the record date.")
    return cat_id, category, task, record_date, next_due, _optional_text(notes, "Notes", 5000)


def backup_database(destination):
    source = Path(DB_PATH).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    if source == destination:
        raise ValidationError("Backup destination must differ from the database path.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(get_connection()) as original:
        with closing(sqlite3.connect(str(destination))) as backup:
            original.backup(backup)
    return destination
