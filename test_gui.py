"""Tkinter integration tests; skipped if a graphical display is unavailable."""
import tempfile
import time
import tkinter as tk
from datetime import date
from pathlib import Path
import unittest
from unittest.mock import patch
from tkinter import ttk

import database as db
import PetManagementApp as app


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class GuiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for patcher in (patch.object(db, "DB_PATH", Path(temp.name) / "gui.db"),
                        patch.object(app, "ITERATIONS", 1000)):
            patcher.start()
            self.addCleanup(patcher.stop)
        # Use the actual app window as the first Tk root. Creating and
        # destroying a separate probe can upset native Tk on macOS.
        try:
            self.ui = app.PetCareApp()
        except tk.TclError as exc:
            # Only skip when there is genuinely no graphical display.
            message = str(exc).lower()
            if "no display name" in message or "couldn't connect to display" in message:
                self.skipTest(f"Tk display unavailable: {exc}")
            raise
        self.addCleanup(self.ui.root.destroy)
        self.callback_errors = []
        self.ui.root.report_callback_exception = lambda *args: self.callback_errors.append(args)
        self.addCleanup(lambda: self.assertEqual(self.callback_errors, []))
        self.ui.root.update()

    def auth_button(self, text):
        return next(w for w in descendants(self.ui.shell)
                    if isinstance(w, ttk.Button) and w.cget("text") == text)

    def fill_auth(self, *values):
        boxes = [w for w in descendants(self.ui.shell) if isinstance(w, ttk.Entry)]
        for box, value in zip(boxes, values):
            box.delete(0, "end")
            box.insert(0, value)

    def sign_in(self):
        app.register("tester", "password123")
        self.fill_auth("tester", "password123")
        self.auth_button("Log in").invoke()
        self.ui.root.update()
        self.assertIsNotNone(self.ui.user)

    def test_registration_invalid_login_and_logout(self):
        self.auth_button("New here? Create an account").invoke()
        self.fill_auth("tester", "password123", "password123")
        with patch.object(app.simpledialog, "askstring", return_value=None) as dialog:
            self.auth_button("Create account").invoke()
            self.assertTrue(dialog.called)  # recovery code presented
        self.ui.root.update()
        self.assertEqual(self.ui.user["username"], "tester")
        self.ui.logout()
        self.ui.root.update()
        self.assertIsNone(self.ui.user)
        self.fill_auth("tester", "badpassword")
        with patch.object(app.messagebox, "showerror") as error:
            self.auth_button("Log in").invoke()
            error.assert_called_once()
        self.assertIsNone(self.ui.user)
        self.fill_auth("tester", "password123")
        self.auth_button("Log in").invoke()
        self.ui.root.update()
        self.assertEqual(self.ui.user["username"], "tester")

    def test_medication_form_edit_complete_delete_and_logout(self):
        self.sign_in()
        profile = app.CatDialog(self.ui)
        profile.name.insert(0, "Scout")
        self.assertFalse(hasattr(profile, "species"))
        profile.save()
        self.ui.root.update()
        pet = app.list_cats(self.ui.uid)[0]
        self.assertEqual(pet["species"], "Cat")
        self.assertFalse(hasattr(self.ui.cat_windows[pet["cat_id"]], "profile_species"))
        form = app.TaskDialog(self.ui, cat_id=pet["cat_id"], category="Medication")
        self.ui.root.update()
        self.assertTrue(form.med_fields.winfo_ismapped())
        form.task.set("Example medication")
        with patch.object(app.messagebox, "showerror") as error:
            form.save()
            error.assert_called_once()
        self.assertEqual(app.list_medications(self.ui.uid), [])
        for key, value in {"dose": "1 tablet", "frequency": "Daily", "duration": "7 days"}.items():
            form.med_entries[key].insert(0, value)
        form.save()
        self.ui.root.update()
        record = app.list_medications(self.ui.uid)[0]
        rid = str(record["record_id"])
        self.assertIn(rid, self.ui.med_tree.get_children())
        edit = app.TaskDialog(self.ui, record_id=record["record_id"])
        self.assertEqual(edit.med_entries["dose"].get(), "1 tablet")
        edit.med_entries["duration"].delete(0, "end")
        edit.med_entries["duration"].insert(0, "5 days")
        edit.save()
        self.ui.med_tree.selection_set(rid)
        self.ui.manage_medication("toggle")
        self.assertEqual(app.get_record(self.ui.uid, int(rid))["status"], "Completed")
        self.assertEqual(app.get_record(self.ui.uid, int(rid))["duration"], "5 days")
        self.ui.med_tree.selection_set(rid)
        with patch.object(app.messagebox, "askyesno", return_value=False):
            self.ui.manage_medication("delete")
        self.assertIn(rid, self.ui.med_tree.get_children())
        self.ui.med_tree.selection_set(rid)
        with patch.object(app.messagebox, "askyesno", return_value=True):
            self.ui.manage_medication("delete")
        self.assertNotIn(rid, self.ui.med_tree.get_children())
        self.ui.open_calendar()
        self.ui.open_daily_tasks()
        self.ui.open_day(date.today())
        self.ui.root.update()
        self.ui.logout()
        self.ui.root.update()
        self.assertIsNone(self.ui.user)
        self.assertFalse(self.ui.cat_windows)
        self.assertFalse(self.ui.day_windows)
        self.assertFalse(self.ui.dialogs)

    def test_display_saved_medications_within_three_seconds(self):
        self.sign_in()
        uid = self.ui.uid
        pet = app.add_cat(uid, "Sample")
        # A repeatable representative load, not a maximum capacity claim.
        for i in range(500):
            app.add_record(uid, pet, "Medication", f"Sample {i}", "2026-01-01",
                           dose="Example", frequency="Daily", duration="7 days")
        start = time.perf_counter()
        self.ui.notebook.select(self.ui.medications_tab)
        self.ui.refresh_views()
        self.ui.root.update()
        elapsed = time.perf_counter() - start
        self.assertEqual(len(self.ui.med_tree.get_children()), 500)
        print(f"500-medication dashboard refresh: {elapsed:.3f} seconds")
        self.assertLess(elapsed, 3.0)


if __name__ == "__main__":
    unittest.main()
