"""Headless automated regression tests. Uses isolated temporary SQLite databases."""

import csv
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import database as db
import PetManagementApp as app


MEDICATION = {"dose": "1 tablet", "frequency": "Daily", "duration": "7 days"}


class PetCareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db_patch = patch.object(db, "DB_PATH", Path(self.tmp.name) / "petcare_test.db")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        fast_passwords = patch.object(app, "ITERATIONS", 1000)
        fast_passwords.start()
        self.addCleanup(fast_passwords.stop)
        app.init()
        self.alice = app.register("alice", "password123")["user_id"]
        self.bob = app.register("bob", "password234")["user_id"]
        self.cat = app.add_cat(self.alice, "Luna", "Tabby")
        self.bobcat = app.add_cat(self.bob, "Milo")

    def add_task(self, due="2026-11-20", repeat="Never", cat=None, uid=None,
                 task="Medication"):
        record_date = min("2026-11-19", due) if due else "2026-11-19"
        return app.add_record(uid or self.alice, cat or self.cat, "Medication", task,
                              record_date, due, "once with food", repeat, **MEDICATION)

    def test_registration_login_hash_and_user_isolation(self):
        self.assertEqual(app.login("ALICE", "password123")["user_id"], self.alice)
        with self.assertRaises(app.AccountError):
            app.login("alice", "incorrect")
        with self.assertRaises(app.AccountError):
            app.register("alice", "password123")
        self.assertEqual(len(app.list_cats(self.bob)), 1)
        with self.assertRaises(app.OwnershipError):
            app.get_cat(self.bob, self.cat)
        with self.assertRaises(app.OwnershipError):
            app.add_record(self.bob, self.cat, "Feeding", "Feed", "2026-11-20")
        self.assertEqual(app.list_records(self.bob), [])

    def test_repeat_date_calculation_all_intervals(self):
        cases = [
            ("2026-11-20", "Daily", "2026-11-21"),
            ("2026-11-20", "Weekly", "2026-11-27"),
            ("2026-01-31", "Monthly", "2026-02-28"),
            ("2024-01-31", "Monthly", "2024-02-29"),
            ("2026-11-30", "Every 3 months", "2027-02-28"),
            ("2024-02-29", "Yearly", "2025-02-28"),
            ("2026-12-31", "Daily", "2027-01-01"),
        ]
        for starting, interval, result in cases:
            with self.subTest(starting=starting, interval=interval):
                self.assertEqual(app.next_recurrence(starting, interval), result)
        with self.assertRaises(app.AccountError):
            app.next_recurrence("2026-11-20", "Never")

    def test_repeat_requires_due_date_and_valid_rule(self):
        with self.assertRaises(app.AccountError):
            self.add_task(None, "Daily")
        with self.assertRaises(app.AccountError):
            self.add_task("2026-11-20", "Every 15 minutes")
        self.assertEqual(app.get_record(self.alice, self.add_task(None))["next_due"], None)

    def test_completing_repeat_generates_child_and_keeps_history(self):
        initial = self.add_task(repeat="Weekly")
        app.toggle_record_status(self.alice, initial)
        tasks = app.list_records(self.alice)
        self.assertEqual(len(tasks), 2)
        old = app.get_record(self.alice, initial)
        self.assertEqual(old["status"], "Completed")
        next_task = next(r for r in tasks if r["record_id"] != initial)
        self.assertEqual(next_task["next_due"], "2026-11-27")
        self.assertEqual(next_task["record_date"], "2026-11-27")
        self.assertEqual(next_task["repeat_interval"], "Weekly")
        self.assertEqual(next_task["status"], "Open")
        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute(
                "SELECT recurrence_parent_id FROM care_record WHERE record_id = ?",
                (next_task["record_id"],)).fetchone()[0], initial)
        app.toggle_record_status(self.alice, next_task["record_id"])
        self.assertEqual(len(app.list_records(self.alice)), 3)

    def test_reopen_repeat_removes_untouched_child_then_can_repeat(self):
        initial = self.add_task(repeat="Daily")
        app.toggle_record_status(self.alice, initial)
        self.assertEqual(len(app.list_records(self.alice)), 2)
        app.toggle_record_status(self.alice, initial)
        self.assertEqual(len(app.list_records(self.alice)), 1)
        self.assertEqual(app.get_record(self.alice, initial)["status"], "Open")
        app.toggle_record_status(self.alice, initial)
        self.assertEqual(len(app.list_records(self.alice)), 2)

    def test_cannot_reopen_completed_chain_and_edited_child(self):
        initial = self.add_task(repeat="Monthly")
        app.toggle_record_status(self.alice, initial)
        child = next(r for r in app.list_records(self.alice)
                     if r["record_id"] != initial)
        app.update_record(self.alice, child["record_id"], self.cat,
                          child["category"], "Changed", child["record_date"],
                          child["next_due"], child["notes"], "Monthly", **MEDICATION)
        with self.assertRaises(app.AccountError):
            app.toggle_record_status(self.alice, initial)
        self.assertEqual(app.get_record(self.alice, initial)["status"], "Completed")

    def test_recurring_completion_atomic_when_scheduling_fails(self):
        initial = self.add_task(repeat="Daily")
        with patch.object(app, "next_recurrence", side_effect=ValueError("bad")):
            with self.assertRaises(ValueError):
                app.toggle_record_status(self.alice, initial)
        self.assertEqual(app.get_record(self.alice, initial)["status"], "Open")
        self.assertEqual(len(app.list_records(self.alice)), 1)

    def test_nonrepeat_toggle_does_not_spawn_tasks(self):
        rec = self.add_task()
        app.toggle_record_status(self.alice, rec)
        app.toggle_record_status(self.alice, rec)
        self.assertEqual(len(app.list_records(self.alice)), 1)
        self.assertEqual(app.get_record(self.alice, rec)["status"], "Open")

    def test_recurring_record_owner_isolation(self):
        rec = self.add_task(repeat="Yearly")
        with self.assertRaises(app.OwnershipError):
            app.toggle_record_status(self.bob, rec)
        with self.assertRaises(app.OwnershipError):
            app.update_record(self.bob, rec, self.bobcat, "Feeding", "Feed",
                              "2026-11-20", "2026-11-20", "", "Daily")
        self.assertEqual(len(app.list_records(self.alice)), 1)

    def test_edit_repeat_and_exports(self):
        rec = self.add_task()
        app.update_record(self.alice, rec, self.cat, "Medication", "Medication",
                          "2026-11-19", "2026-11-20", "once with food", "Daily", **MEDICATION)
        self.assertEqual(app.get_record(self.alice, rec)["repeat_interval"], "Daily")
        path = Path(self.tmp.name) / "care.csv"
        app.export_records_csv(self.alice, path)
        with path.open(newline="", encoding="utf-8") as fh:
            exported = list(csv.DictReader(fh))
        self.assertEqual(exported[0]["repeat_interval"], "Daily")
        path = Path(self.tmp.name) / "care.json"
        app.export_account_json(self.alice, path)
        data = json.loads(path.read_text())
        self.assertEqual(data["cats"][0]["records"][0]["repeat_interval"], "Daily")
        self.assertEqual(len(data["cats"]), 1)






    def test_month_end_anchor_survives_multiple_completions(self):
        rec = self.add_task("2026-01-31", "Monthly")
        app.toggle_record_status(self.alice, rec)
        feb = max(app.list_records(self.alice), key=lambda r: r["record_id"])
        self.assertEqual(feb["next_due"], "2026-02-28")
        app.toggle_record_status(self.alice, feb["record_id"])
        march = max(app.list_records(self.alice), key=lambda r: r["record_id"])
        self.assertEqual(march["next_due"], "2026-03-31")
        self.assertEqual(march["repeat_interval"], "Monthly")



    def test_migration_preserves_existing_records(self):
        with closing(db.get_connection()) as conn:
            with conn:
                conn.execute("INSERT INTO cat (name) VALUES ('Old cat')")
                old_cat = conn.execute("SELECT MAX(cat_id) FROM cat").fetchone()[0]
                conn.execute("INSERT INTO care_record (cat_id, category, task, "
                             "record_date, next_due) VALUES (?, 'Feeding', 'Dinner', "
                             "'2026-11-19', '2026-11-20')", (old_cat,))
        app.init()
        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute(
                "SELECT repeat_interval FROM care_record WHERE cat_id = ?",
                (old_cat,)).fetchone()[0], "Never")
            self.assertIsNotNone(conn.execute(
                "SELECT name FROM cat WHERE cat_id = ?", (old_cat,)).fetchone())


    def test_medication_crud_persistence_and_completion(self):
        rec = self.add_task(task="Example medication")
        self.assertEqual(app.get_record(self.alice, rec)["dose"], "1 tablet")
        app.update_record(self.alice, rec, self.cat, "Medication", "Updated example",
                          "2026-11-19", "2026-11-20", "Example notes", "Never",
                          dose="2 mL", frequency="Twice daily", duration="5 days")
        app.toggle_record_status(self.alice, rec)
        app.init()  # new connections, same persistent database
        app.login("alice", "password123")
        saved = app.get_record(self.alice, rec)
        self.assertEqual((saved["task"], saved["dose"], saved["frequency"], saved["duration"]),
                         ("Updated example", "2 mL", "Twice daily", "5 days"))
        self.assertEqual(saved["status"], "Completed")
        self.assertTrue(saved["completed_at"])
        app.delete_record(self.alice, rec)
        self.assertEqual(app.list_medications(self.alice), [])

    def test_required_medication_fields_and_invalid_dates(self):
        for field in MEDICATION:
            with self.subTest(field=field), self.assertRaises(db.ValidationError):
                app.add_record(self.alice, self.cat, "Medication", "Example",
                               "2026-11-19", **{**MEDICATION, field: " "})
        with self.assertRaises(db.ValidationError):
            app.add_record(self.alice, self.cat, "Medication", "Example",
                           "2026-02-30", **MEDICATION)
        with self.assertRaises(db.ValidationError):
            app.add_record(self.alice, self.cat, "Medication", "Example",
                           "2026-11-20", "2026-11-19", **MEDICATION)
        self.assertEqual(app.list_records(self.alice), [])
        rec = self.add_task()
        with self.assertRaises(db.ValidationError):
            app.update_record(self.alice, rec, self.cat, "Medication", "Changed",
                              "2026-11-19", dose="", frequency="Daily", duration="1 day")
        self.assertEqual(app.get_record(self.alice, rec)["task"], "Medication")

    def test_multiple_cats_and_delete_cascade(self):
        second_cat = app.add_cat(self.alice, "Scout")
        app.update_cat(self.alice, second_cat, "Scout Jr")
        self.assertEqual(app.get_cat(self.alice, second_cat)["species"], "Cat")
        self.add_task(cat=second_cat)
        cat_rec = self.add_task()
        self.assertEqual(len(app.list_medications(self.alice)), 2)
        self.assertEqual(len(app.list_records(self.alice, second_cat)), 1)
        with self.assertRaises(app.OwnershipError):
            app.delete_cat(self.bob, second_cat)
        app.delete_cat(self.alice, second_cat)
        self.assertEqual([r["record_id"] for r in app.list_records(self.alice)], [cat_rec])
        with closing(db.get_connection()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM care_record WHERE cat_id = ?", (second_cat,)).fetchone()[0], 0)

    def test_cat_only_scope_and_legacy_preservation(self):
        for species in ("Dog", "Rabbit", "", None):
            with self.subTest(species=species):
                with self.assertRaises(app.AccountError):
                    app.add_cat(self.alice, "Invalid profile", species=species)
                with self.assertRaises(app.AccountError):
                    app.update_cat(self.alice, self.cat, "Changed", species=species)
        self.assertEqual(len(app.list_cats(self.alice)), 1)
        self.assertEqual(app.get_cat(self.alice, self.cat)["name"], "Luna")
        # Simulate a non-cat record created by the previous multi-species version.
        with closing(db.get_connection()) as conn, conn:
            legacy = conn.execute("INSERT INTO cat (name, species, owner_id) VALUES (?, ?, ?)",
                                  ("Legacy profile", "Dog", self.alice)).lastrowid
        app.init()
        app.update_cat(self.alice, legacy, "Legacy profile renamed")
        self.assertEqual(app.get_cat(self.alice, legacy)["species"], "Dog")

    def test_vaccinations_sort_and_due_alerts(self):
        from datetime import timedelta
        today = date.today()
        for offset in (3, 0, -2):
            day = (today + timedelta(days=offset)).isoformat()
            app.add_record(self.alice, self.cat, "Vaccination", str(offset), day, day)
        app.add_record(self.alice, self.cat, "Vaccination", "Undated", today.isoformat())
        ordered = sorted(app.list_records(self.alice), key=app.vaccination_due_key)
        self.assertEqual([r["task"] for r in ordered], ["-2", "0", "3", "Undated"])
        self.assertEqual([r["task"] for r in app.due_records(self.alice)], ["-2", "0"])
        self.assertEqual(app.dashboard_stats(self.alice)["due"], 2)

    def test_recurrence_copies_medication_details(self):
        rec = self.add_task(repeat="Daily")
        app.toggle_record_status(self.alice, rec)
        next_record = next(r for r in app.list_medications(self.alice) if r["record_id"] != rec)
        self.assertEqual({k: next_record[k] for k in MEDICATION}, MEDICATION)
        self.assertIsNone(next_record["completed_at"])

    def test_recovery_code_single_use_and_wrong_password(self):
        with self.assertRaises(app.AccountError):
            app.create_recovery_code(self.alice, "incorrect")
        code = app.create_recovery_code(self.alice, "password123")
        with closing(db.get_connection()) as conn:
            row = conn.execute("SELECT * FROM app_user WHERE user_id = ?", (self.alice,)).fetchone()
            self.assertNotEqual(row["recovery_hash"], code)
            self.assertNotEqual(row["password_hash"], "password123")
        with self.assertRaises(app.AccountError):
            app.reset_password("bob", code, "newpassword")
        app.reset_password("alice", code, "newpassword")
        with self.assertRaises(app.AccountError):
            app.login("alice", "password123")
        with self.assertRaises(app.AccountError):
            app.reset_password("alice", code, "otherpassword")
        self.assertEqual(app.login("alice", "newpassword")["user_id"], self.alice)
        self.assertEqual(len(app.list_cats(self.alice)), 1)

    def test_delete_account_preserves_other_account(self):
        self.add_task()
        with self.assertRaises(app.AccountError):
            app.delete_account(self.alice, "badpassword")
        app.delete_account(self.alice, "password123")
        self.assertEqual(app.list_records(self.alice), [])
        self.assertEqual(len(app.list_cats(self.bob)), 1)
        with self.assertRaises(app.AccountError):
            app.login("alice", "password123")


class LegacyMigrationTests(unittest.TestCase):
    def test_existing_database_is_migrated_without_losing_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "existing_database.db"
            # Simulate the original app database, predating accounts/recurrence.
            with closing(sqlite3.connect(path)) as conn:
                with conn:
                    conn.execute("""CREATE TABLE cat (
                        cat_id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                        breed TEXT, birthday TEXT, notes TEXT)""")
                    conn.execute("""CREATE TABLE care_record (
                        record_id INTEGER PRIMARY KEY, cat_id INTEGER NOT NULL,
                        category TEXT NOT NULL, task TEXT NOT NULL,
                        record_date TEXT NOT NULL, next_due TEXT, notes TEXT,
                        status TEXT DEFAULT 'Open')""")
                    conn.execute("INSERT INTO cat (cat_id, name) VALUES (99, 'Legacy Luna')")
                    conn.execute("""INSERT INTO care_record
                        (record_id, cat_id, category, task, record_date, next_due)
                        VALUES (123, 99, 'Feeding', 'Dinner', '2026-11-01', '2026-11-20')""")
            with patch.object(db, "DB_PATH", path), patch.object(app, "ITERATIONS", 1000):
                app.init()
                self.assertEqual(app.legacy_import_available(), 1)
                user = app.register("legacy", "password123", import_legacy=True)
                cats = app.list_cats(user["user_id"])
                self.assertEqual(cats[0]["cat_id"], 99)
                tasks = app.list_records(user["user_id"])
                self.assertEqual(tasks[0]["record_id"], 123)
                self.assertEqual(tasks[0]["repeat_interval"], "Never")
                app.init()  # Multiple launches must be idempotent.
                self.assertEqual(len(app.list_records(user["user_id"])), 1)
                app.delete_cat(user["user_id"], 99)
                with closing(db.get_connection()) as conn:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM care_record").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
