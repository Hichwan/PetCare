"""Tkinter integration tests; skipped if a graphical display is unavailable."""
import tempfile
import time
import tkinter as tk
from datetime import date, timedelta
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
        form.task.insert(0, "Example medication")
        with patch.object(app.messagebox, "showerror") as error:
            form.save()
            error.assert_called_once()
        self.assertEqual(app.list_medications(self.ui.uid), [])
        form.med_entries["dose"].insert(0, "1 tablet")
        form.med_mode.set("One dose")
        form.med_schedule_changed()
        form.med_time.insert(0, "8 AM")
        form.save()
        self.ui.root.update()
        record = app.list_medications(self.ui.uid)[0]
        rid = str(record["record_id"])
        self.assertIn(rid, self.ui.med_tree.get_children())
        edit = app.TaskDialog(self.ui, record_id=record["record_id"])
        self.assertEqual(edit.med_entries["dose"].get(), "1 tablet")
        edit.med_entries["dose"].delete(0, "end")
        edit.med_entries["dose"].insert(0, "2 tablets")
        edit.save()
        self.ui.med_tree.selection_set(rid)
        self.ui.manage_medication("toggle")
        self.assertEqual(app.get_record(self.ui.uid, int(rid))["status"], "Completed")
        self.assertEqual(app.get_record(self.ui.uid, int(rid))["dose"], "2 tablets")
        self.assertNotIn(rid, self.ui.med_tree.get_children())
        self.ui.med_status_filter.set("Completed")
        self.ui.refresh_views()
        self.assertIn(rid, self.ui.med_tree.get_children())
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

    def test_add_buttons_follow_selected_cat_tab(self):
        self.sign_in()
        pet = app.add_cat(self.ui.uid, "Fluffy")
        self.ui.open_cat(pet)
        window = self.ui.cat_windows[pet]
        self.ui.root.update()
        original = app.TaskDialog

        def click_canvas(parent, caption):
            control = next(w for w in descendants(parent) if isinstance(w, tk.Canvas)
                           and any(w.type(item) == "text" and
                                   w.itemcget(item, "text") == caption for item in w.find_all()))
            control.event_generate("<Button-1>", x=10, y=10)
            self.ui.root.update()

        expected = {
            "To do": ("Quick add a task", app.db.CATEGORIES, "+ New task"),
            "Feeding": ("Add Feeding", ("Feeding",), "+ Add Feeding"),
            "Medication": ("Add Medication", ("Medication",), "+ Add Medication"),
            "Vaccinations": ("Add Vaccination", ("Vaccination",), "+ Add Vaccination"),
            "Health": ("Add Health Task", ("Vet Visit", "Weight"), "+ New task"),
            "Grooming / Other": ("Add Grooming / Other Task", ("Grooming", "Other"), "+ New task"),
            "All records": ("Quick add a task", app.db.CATEGORIES, "+ New task"),
        }
        for page, (title, _) in window.page_groups.items():
            heading, options, caption = expected[title]
            window.notebook.select(page)
            self.ui.root.update()
            for parent, text in ((window.top, "+ Add task"), (page, caption)):
                with self.subTest(tab=title, button=text):
                    forms = []
                    def capture(*args, **kwargs):
                        form = original(*args, **kwargs)
                        forms.append(form)
                        return form
                    with patch.object(app, "TaskDialog", side_effect=capture):
                        click_canvas(parent, text)
                    self.assertEqual(len(forms), 1)
                    form = forms[0]
                    self.assertEqual(form.top.title(), heading)
                    self.assertEqual(tuple(form.category.cget("values")), options)
                    self.assertEqual(form.category.get(), options[0])
                    self.assertEqual(str(form.category.cget("state")),
                                     "disabled" if len(options) == 1 else "readonly")
                    self.assertEqual(form.cat_ids[form.cat_choice.get()], pet)
                    self.assertEqual(bool(form.med_fields.winfo_ismapped()), title == "Medication")
                    form.top.destroy()

    def test_custom_task_names_are_reminders_and_repeat(self):
        self.sign_in()
        pet = app.add_cat(self.ui.uid, "Fluffy")
        self.ui.open_cat(pet)
        today = date.today()
        self.ui.open_daily_tasks()
        self.ui.open_day(today)
        for category, name in (("Feeding", "Morning wet food"),
                               ("Medication", "Give Pimobendan")):
            with self.subTest(category=category):
                form = app.TaskDialog(self.ui, cat_id=pet, category=category)
                self.assertIsInstance(form.task, ttk.Entry)
                self.assertNotIsInstance(form.task, ttk.Combobox)
                self.assertEqual(form.task.get(), "")
                self.assertIn("name", form.task_label.cget("text"))
                form.task.insert(0, name)
                form.repeat.set("Daily")
                if category == "Medication":
                    form.med_entries["dose"].insert(0, "Example")
                    form.med_time.insert(0, "08:00")
                    form.course_days.insert(0, "7")
                form.save()
                self.ui.root.update()
                record = next(r for r in app.due_records(self.ui.uid) if r["task"] == name)
                self.assertIsNone(record["notes"])
                rid = str(record["record_id"])
                for tree in (self.ui.due_tree, self.ui.daily_window.tree,
                             self.ui.day_windows[today.isoformat()].tree):
                    self.assertEqual(tree.item(rid, "values")[:2], ("Fluffy", name))
                self.assertEqual(self.ui.cat_windows[pet].trees["To do"].item(rid, "values")[0], name)
                if category == "Medication":
                    self.assertEqual(self.ui.med_tree.item(rid, "values")[:2], ("Fluffy", name))
                edit = app.TaskDialog(self.ui, record_id=int(rid))
                self.assertEqual(edit.task.get(), name)
                edit.task.delete(0, "end")
                renamed = name + " (updated)"
                edit.task.insert(0, renamed)
                edit.save()
                self.assertEqual(self.ui.due_tree.item(rid, "values")[1], renamed)
                app.toggle_record_status(self.ui.uid, int(rid))
                next_day = today + timedelta(days=1)
                self.assertTrue(any(r["task"] == renamed and r["category"] == category
                                    for r in app.records_on_date(self.ui.uid, next_day)))

        # Switching category in Quick add does not discard the typed name.
        form = app.TaskDialog(self.ui, cat_id=pet)
        form.task.insert(0, "Custom care")
        form.category.set("Other")
        form.category.event_generate("<<ComboboxSelected>>")
        self.ui.root.update()
        self.assertEqual(form.task.get(), "Custom care")
        self.assertEqual(form.task_label.cget("text"), "Task name *")
        form.top.destroy()

    def test_completion_moves_to_history_in_every_active_view(self):
        self.sign_in()
        uid = self.ui.uid
        pet = app.add_cat(uid, "Fluffy")
        other = app.add_cat(uid, "Scout")
        today = date.today()
        day = today.isoformat()
        rid = str(app.add_record(uid, pet, "Feeding", "Breakfast", day, day))
        future = str(app.add_record(uid, other, "Grooming", "Brush coat", day,
                                   (today + timedelta(days=2)).isoformat()))
        undated = str(app.add_record(uid, other, "Other", "Playtime", day))
        repeat = str(app.add_record(uid, pet, "Feeding", "Dinner", day, day,
                                    repeat_interval="Daily"))
        self.ui.open_cat(pet)
        self.ui.open_daily_tasks()
        self.ui.open_day(today)
        self.ui.show_all_tasks()
        self.ui.root.update()
        window = self.ui.cat_windows[pet]
        day_window = self.ui.day_windows[day]
        active_trees = (self.ui.all_tree, self.ui.due_tree, self.ui.daily_window.tree,
                        day_window.tree, window.trees["To do"], window.trees["Feeding"],
                        window.trees["All records"])
        self.assertEqual(set(self.ui.all_tree.get_children()), {rid, future, undated, repeat})
        for tree in active_trees:
            self.assertIn(rid, tree.get_children())
        window.trees["Feeding"].selection_set(rid)
        window.toggle_selected(window.trees["Feeding"])
        for tree in active_trees:
            self.assertNotIn(rid, tree.get_children())
        self.assertEqual(len(app.list_records(uid)), 4)
        self.assertEqual(app.get_record(uid, int(rid))["status"], "Completed")
        self.ui.all_tree.selection_set(repeat)
        self.ui.manage_all_task("toggle")
        successor = next(r for r in app.list_records(uid)
                         if r["task"] == "Dinner" and r["status"] == "Open")
        successor_id = str(successor["record_id"])
        self.assertEqual(successor["next_due"], (today + timedelta(days=1)).isoformat())
        self.assertEqual(len(app.list_records(uid)), 5)
        self.assertIn(successor_id, self.ui.all_tree.get_children())
        self.assertNotIn(successor_id, self.ui.due_tree.get_children())
        for tree in active_trees:
            self.assertNotIn(repeat, tree.get_children())
        self.ui.show_all_tasks("Completed")
        self.assertEqual(set(self.ui.all_tree.get_children()), {rid, repeat})
        window.status_filters["Feeding"].set("Completed")
        day_window.status_filter.set("Completed")
        self.ui.refresh_views()
        self.assertEqual(set(window.trees["Feeding"].get_children()), {rid, repeat})
        self.assertEqual(set(day_window.tree.get_children()), {rid, repeat})
        self.ui.all_tree.selection_set(rid)
        self.ui.manage_all_task("toggle")
        self.assertNotIn(rid, self.ui.all_tree.get_children())
        self.ui.show_all_tasks()
        self.assertIn(rid, self.ui.all_tree.get_children())
        self.assertEqual(len(app.list_records(uid)), 5)

    def test_colored_completion_buttons_history_and_feedback(self):
        self.sign_in()
        uid = self.ui.uid
        pet = app.add_cat(uid, "Fluffy")
        today = date.today().isoformat()
        rid = str(app.add_record(uid, pet, "Vaccination", "First", today, today))
        other = str(app.add_record(uid, pet, "Vaccination", "Second", today,
                                   (date.today()+timedelta(days=1)).isoformat()))
        self.ui.open_cat(pet)
        self.ui.show_all_tasks()
        window = self.ui.cat_windows[pet]
        page = next(p for p, (name, _) in window.page_groups.items() if name == "Vaccinations")
        window.notebook.select(page)
        self.ui.root.update()
        def native(parent, caption):
            return next(w for w in descendants(parent) if isinstance(w, tk.Canvas)
                        and getattr(w, "_caption", None) == caption)
        tree = window.trees["Vaccinations"]
        tree.selection_set(rid)
        native(page, "Mark complete").event_generate("<Button-1>", x=10, y=10)
        self.ui.root.update()
        self.assertNotIn(rid, tree.get_children())
        self.assertNotIn(rid, self.ui.all_tree.get_children())
        self.assertIn("Moved to completed history", self.ui.task_feedback.get())
        window.status_filters["Vaccinations"].set("All")
        window.refresh()
        self.assertEqual(tree.get_children(), (other, rid))
        tree.selection_set(rid)
        native(page, "Mark complete").invoke()
        self.assertEqual(app.get_record(uid, int(rid))["status"], "Completed")
        native(self.ui.all_tasks_tab, "Completed tasks").invoke()
        self.ui.all_tree.selection_set(rid)
        native(self.ui.all_tasks_tab, "Reopen").invoke()
        self.assertIn("Reopened", self.ui.task_feedback.get())
        native(self.ui.all_tasks_tab, "Open tasks").invoke()
        self.assertIn(rid, self.ui.all_tree.get_children())
        self.assertEqual(len(app.list_records(uid)), 2)

    def test_fixed_times_form_and_general_day_limit(self):
        self.sign_in()
        uid = self.ui.uid
        cat = app.add_cat(uid, "Fluffy")
        form = app.TaskDialog(self.ui, cat_id=cat, category="Medication")
        form.task.insert(0, "Fixed times")
        form.med_entries["dose"].insert(0, "Example")
        form.med_mode.set("At specific times")
        form.med_schedule_changed()
        form.med_times.insert(0, "8 AM, 2 PM, 8 PM")
        form.course_days.insert(0, "2")
        self.ui.root.update()
        self.assertTrue(form.med_times.winfo_ismapped())
        self.assertFalse(form.repeat.winfo_ismapped())
        form.save()
        record = app.list_medications(uid)[0]
        self.assertEqual(record["due_time"], "08:00")
        self.assertEqual(record["dose_times"], "08:00,14:00,20:00")
        edit = app.TaskDialog(self.ui, record_id=record["record_id"])
        self.assertEqual(edit.med_mode.get(), "At specific times")
        self.assertEqual(edit.course_mode.get(), "Keep existing end")
        edit.save()
        self.assertEqual(app.get_record(uid, record["record_id"])["course_end"], record["course_end"])
        form = app.TaskDialog(self.ui, cat_id=cat, category="Feeding")
        form.task.insert(0, "Feeding")
        form.repeat.set("Daily")
        form.end_mode.set("For days")
        form.repeat_changed()
        form.remaining.insert(0, "3")
        form.save()
        row = next(r for r in app.list_records(uid) if r["category"] == "Feeding")
        self.assertEqual(row["repeat_until"], (date.today() + timedelta(days=2)).isoformat())

    def test_recurring_end_form_and_final_completion(self):
        self.sign_in()
        uid = self.ui.uid
        pet = app.add_cat(uid, "Fluffy")
        today = date.today()
        form = app.TaskDialog(self.ui, cat_id=pet, category="Medication")
        form.task.insert(0, "One week course")
        form.med_entries["dose"].insert(0, "Example")
        form.med_mode.set("Every 12 hours")
        form.med_schedule_changed()
        form.med_time.insert(0, "8 PM")
        form.course_days.insert(0, "7")
        form.save()
        rid = app.list_medications(uid)[0]["record_id"]
        edit = app.TaskDialog(self.ui, record_id=rid)
        self.assertEqual(edit.course_mode.get(), "Keep existing end")
        self.assertEqual(edit.med_mode.get(), "Every 12 hours")
        self.assertEqual(edit.med_time.get(), "20:00")
        edit.save()
        self.ui.notebook.select(self.ui.medications_tab)
        self.ui.root.update()
        control = next(w for w in descendants(self.ui.medications_tab)
                       if isinstance(w, tk.Canvas) and getattr(w, "_caption", None) == "Mark complete")
        from datetime import datetime
        start = datetime.fromisoformat(f"{today} 20:00")
        for i in range(14):
            rows = self.ui.med_tree.get_children()
            self.assertEqual(len(rows), 1)
            record = app.get_record(uid, int(rows[0]))
            self.assertEqual(app.display_due(record), (start + timedelta(hours=12*i)).strftime("%Y-%m-%d %H:%M"))
            self.ui.med_tree.selection_set(rows[0])
            control.event_generate("<Button-1>", x=10, y=10)
            self.ui.root.update()
        self.assertFalse(self.ui.med_tree.get_children())
        self.assertIn("Recurring schedule finished", self.ui.task_feedback.get())
        self.assertEqual(len(app.list_medications(uid)), 14)
        self.ui.med_status_filter.set("Completed")
        self.ui.refresh_views()
        self.assertEqual(len(self.ui.med_tree.get_children()), 14)

    def test_all_tasks_category_filter_controls_add_form(self):
        self.sign_in()
        pet = app.add_cat(self.ui.uid, "Fluffy")
        self.ui.show_all_tasks()
        self.ui.all_category_filter.set("Vaccination")
        with patch.object(app, "TaskDialog", wraps=app.TaskDialog) as create:
            self.ui.add_all_task()
            create.assert_called_once_with(self.ui, cat_id=None, category="Vaccination")
        form_window = next(iter(self.ui.dialogs))
        self.assertEqual(form_window.title(), "Add Vaccination")
        form_window.destroy()

    def test_upcoming_vaccinations_and_responsive_task_tables(self):
        self.sign_in()
        uid = self.ui.uid
        first_pet = app.add_cat(uid, "Fluffy")
        second_pet = app.add_cat(uid, "Milo")
        today = date.today()
        def vaccine(pet, name, offset, repeat="Never"):
            due = (today + timedelta(days=offset)).isoformat() if offset is not None else None
            return str(app.add_record(uid, pet, "Vaccination", name,
                                      today.isoformat(), due, repeat_interval=repeat))
        later = vaccine(first_pet, "Rabies", 30)
        long_name = "Feline vaccination booster appointment with veterinarian"
        soon = vaccine(second_pet, long_name, 2, "Yearly")
        due_today = vaccine(first_pet, "Today", 0)
        undated = vaccine(first_pet, "Undated", None)
        other_uid = app.register("other", "password123")["user_id"]
        other_pet = app.add_cat(other_uid, "Other cat")
        app.add_record(other_uid, other_pet, "Vaccination", "Private", today.isoformat(),
                       (today + timedelta(days=1)).isoformat())
        app.add_record(uid, first_pet, "Medication", "Future dose", today.isoformat(),
                       (today + timedelta(days=1)).isoformat(), dose="1 tablet",
                       frequency="Daily", duration="7 days")
        self.ui.show_vaccinations()
        self.ui.root.update()
        tree = self.ui.vaccine_tree
        self.assertEqual(tree.get_children(), (soon, later))
        self.ui.toggle_vaccine_sort()
        self.assertEqual(tree.get_children(), (later, soon))
        self.ui.vaccine_status_filter.set("Open")
        self.ui.refresh_views()
        self.assertEqual(tree.get_children(), (later, soon, due_today, undated))
        self.ui.vaccine_status_filter.set("Upcoming")
        self.ui.refresh_views()
        tree.selection_set(soon)
        self.ui.root.update()
        detail = next(w for w in tree.master.winfo_children() if isinstance(w, tk.Text))
        self.assertIn(long_name, detail.get("1.0", "end"))
        self.ui.manage_all_task("complete", tree)
        self.assertNotIn(soon, tree.get_children())
        successor = next(r for r in app.list_records(uid)
                         if r["task"] == long_name and r["status"] == "Open")
        self.assertIn(str(successor["record_id"]), tree.get_children())
        self.ui.vaccine_status_filter.set("Completed")
        self.ui.refresh_views()
        self.assertEqual(tree.get_children(), (soon,))
        saved = app.get_record(uid, int(soon))
        self.assertEqual(tree.set(soon, "completed"), app.display_completed(saved))
        for size in ("1100x760", "820x580"):
            self.ui.root.geometry(size)
            for page, table in ((self.ui.all_tasks_tab, self.ui.all_tree),
                                (self.ui.medications_tab, self.ui.med_tree),
                                (self.ui.vaccinations_tab, tree)):
                self.ui.notebook.select(page)
                self.ui.root.update()
                self.assertEqual(table.xview(), (0.0, 1.0))
                self.assertFalse(any(isinstance(w, ttk.Scrollbar) and str(w.cget("orient")) == "horizontal"
                                     for w in table.master.winfo_children()))
        self.ui.open_cat(first_pet)
        pet_window = self.ui.cat_windows[first_pet]
        pet_window.status_filters["Vaccinations"].set("Open")
        pet_window.refresh()
        pet_tree = pet_window.trees["Vaccinations"]
        self.assertEqual(pet_tree.get_children(), (due_today, later, undated))
        pet_window.toggle_vaccine_sort()
        self.assertEqual(pet_tree.get_children(), (later, due_today, undated))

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
