# PetCare — Installation, Running, and Testing Guide

**CSC 470 — Software Engineering | PetCare 4.4**

PetCare is a local desktop application for managing cat profiles, medications, vaccinations, and other care tasks. It uses Python, Tkinter, and SQLite. No third-party Python packages, database server, API keys, or internet connection are needed to run the application after setup.

## 1. System requirements

- Windows, macOS, or Linux with a graphical desktop for the application and GUI tests.
- Python 3.11 or later, as recommended in the project README.
- Tkinter (Tcl/Tk), SQLite support, and Python's built-in `unittest` module.
- A writable project folder for the local database.

### Windows

1. Install Python from <https://www.python.org/downloads/>. If using the traditional installer, select **Add Python to PATH** and keep Tcl/Tk support enabled.
2. Open PowerShell or Command Prompt and verify the installation:

   ```powershell
   py -3 --version
   py -3 -m tkinter
   ```

   A small Tk demonstration window should appear. Close it before continuing. If `py` is unavailable but `python` works, use `python` instead.

### macOS

1. Install Python 3 from <https://www.python.org/downloads/> (or use an existing Python 3 installation with working Tkinter).
2. Open Terminal and run:

   ```bash
   python3 --version
   python3 -m tkinter
   ```

3. Close the demonstration window. If you use Homebrew Python and Tkinter is missing, install the `python-tk@<version>` formula matching your Python major/minor version, for example `brew install python-tk@3.13` for Python 3.13.

### Linux (Ubuntu/Debian)

Open Terminal and install Python and Tkinter if necessary:

```bash
sudo apt update
sudo apt install python3 python3-tk
python3 --version
python3 -m tkinter
```

Close the demonstration window. Make sure the installed Python version is at least 3.11. On other Linux distributions, use the equivalent Python and Tkinter packages. If the machine has no graphical display, see Section 4 for headless testing.

## 2. Prepare the project files

1. Download or clone the project repository, or extract the submitted ZIP archive into a writable folder named `PetCare`. If the files were provided individually, place them in the same folder. Do not run the application directly from a ZIP archive.
2. Ensure the main application is named **`PetManagementApp.py`**. If the downloaded copy is named `PetManagementApp(2).py`, rename it to `PetManagementApp.py` before running the tests. Both test modules import `PetManagementApp` by its exact module name.
3. Confirm the project has the following layout (the `data` directory is created at first launch):

   ```text
   PetCare/
   ├── PetManagementApp.py
   ├── database.py
   ├── test_petcare.py
   ├── test_gui.py
   ├── README.md
   ├── install.md
   └── data/                 # Created automatically
       └── petcare.db         # Created automatically
   ```

   The project report and `Test Results.pdf` may also be kept in this folder for reference; neither is required to run the code.

4. In a terminal, navigate to the project folder. Replace the example path with your actual folder location:

   **Windows (PowerShell or Command Prompt):**

   ```powershell
   cd "C:\Users\YourName\Downloads\PetCare"
   ```

   **macOS/Linux:**

   ```bash
   cd ~/Downloads/PetCare
   ```

   All remaining commands should be run from this folder. The examples use `python`; substitute `py -3` on Windows or `python3` on macOS/Linux if that is your Python 3 command.

5. Verify the required libraries:

   ```bash
   python -c "import tkinter, sqlite3, unittest; print('Required modules are available')"
   ```

No `pip install`, `requirements.txt`, virtual environment, or manual database initialization is required.

## 3. Run the application

From the project folder, run:

```bash
python PetManagementApp.py
```

Equivalent commands:

- Windows: `py -3 PetManagementApp.py`
- macOS/Linux: `python3 PetManagementApp.py`

### First-time setup

1. The PetCare login window should open.
2. Select **New here? Create an account**.
3. Enter a username (3–32 characters; letters, numbers, underscores, periods, or hyphens) and password (8–256 characters), and confirm the password.
4. Select **Create account** and save the recovery code privately. It is single-use. A replacement can be generated from the Account menu while signed in.
5. Open **Cat Profiles / Search** and select **+ Add cat** to create a cat profile.
6. Open **Medications** and select **+ Add Medication** to enter a care record, or use **Dashboard / Tasks** to add other tasks.
7. To exit, close the application window. To reopen it, run the same launch command and log in with the same account.

### Database and saved information

- PetCare automatically initializes `data/petcare.db` beside the Python files. Accounts, profiles, and care records persist between sessions.
- If upgrading from an older version, close the application and back up the old database before copying it into the new project's `data` folder. The application applies schema migrations on startup. Legacy unowned profiles may be adopted when creating the first account, if offered and they belong to you.
- Do not delete the database to troubleshoot a launch problem. To back it up, close PetCare and copy the database file to a safe location. CSV and JSON exports are readable data exports, not full database restore files.
- Data is local and the SQLite database and exports are not encrypted. Protect these files and recovery codes. Reminders are shown only while the application is running.
- Advanced configuration: the optional `PETCARE_DB_PATH` environment variable overrides the default database location. No override is required for normal use.

## 4. Run automated tests

Close the running application before testing. Use the project folder and the same Python interpreter used to run PetCare.

### All tests

```bash
python -m unittest -v
```

This discovers both test modules automatically. The current submitted source contains **41 tests**: 30 data, logic, and presentation tests and 11 GUI integration tests.

### Backend and presentation tests only

```bash
python -m unittest -v test_petcare
```

Expected: 30 tests covering account registration, authentication, ownership isolation, recovery codes, database migration and persistence, data validation, recurring and timed tasks, vaccination sorting, exports, and presentation logic. These tests do not require an active graphical display, but Tkinter must still be installed because the main module imports it.

### GUI tests only

```bash
python -m unittest -v test_gui
```

Expected: 11 tests covering GUI workflows such as registration, login/logout, medication forms, task completion, history, recurrence, vaccination views, and table responsiveness, including a 500-medication rendering performance test.

GUI tests may briefly open and close application windows. Let them run without interacting with the windows.

### Run one specific test (optional)

```bash
python -m unittest -v test_gui.GuiTests.test_registration_invalid_login_and_logout
```

### Headless Linux (no graphical desktop)

The GUI tests skip if Tkinter cannot connect to a graphical display. To run the complete suite on a headless Ubuntu/Debian machine, install a virtual display:

```bash
sudo apt install xvfb xauth
xvfb-run -a python3 -m unittest -v
```

Use the matching Python command if your installation uses a different one. Xvfb is only needed for GUI testing without a real display.

### Interpret the results

A successful complete test run should end with output similar to:

```text
----------------------------------------------------------------------
Ran 41 tests in ...s

OK
```

| Result | Meaning |
| --- | --- |
| `ok` | An individual test passed. |
| `OK` | No failures or errors occurred; check for skips and the expected test count. |
| `skipped` | A test did not execute, for example because a display was unavailable. |
| `FAIL` | A test assertion failed. |
| `ERROR` | An unexpected exception or setup/import problem occurred. |

A headless run without Xvfb may report `OK (skipped=11)`; this is not confirmation that all GUI tests passed. The supplied `Test Results.pdf` reports 30 passing backend/presentation tests and 11 passing GUI tests. Actual execution times vary by computer.

The automated tests use isolated temporary SQLite databases and do not modify the application's normal saved data.

## 5. Manual functional testing

Use a separate test account and fictional data to verify the application from a user's perspective. Do not use real medication instructions in a demonstration.

| Test | Steps | Expected result |
| --- | --- | --- |
| Registration and login | Register a test account, log out, try an incorrect password, and then log in correctly. | Invalid credentials are rejected; valid credentials open the dashboard. |
| Cat profiles and search | Add two fictional cats, search for one by name, and edit a profile. | Matching profiles appear, and changes are saved. |
| Medication management | Add a fictional medication, choose **One dose**, enter a sample dose and a valid date/time, save, then edit the record. | The medication appears in the Medications tab with the entered details. |
| Input validation | Attempt to add a cat without a name or enter an invalid date such as `2026-02-30`. | A validation message appears and invalid information is not saved. |
| Recurring tasks | Add a Feeding task with today's due date and a Daily repeat rule. Select **Mark complete**. | The completed task is kept in history and the next occurrence is scheduled. |
| Calendar and reminders | Create a task due today, open the calendar, and select today's date. | The task appears in the relevant calendar/day view and dashboard due list. |
| Vaccination tracking | Add two vaccination records with different future due dates and open Vaccinations. | Upcoming vaccinations appear in due-date order. |
| Completion history | Complete a one-time task and open **View > Completed tasks**; select it and use **Reopen**. | The task is removed from the active list when completed and restored when reopened. |
| Account isolation | Create a second account and inspect its cat profiles and tasks. | The first account's data is not visible through the second account's interface. |
| Data persistence | Close PetCare, relaunch, and log in to the first account. | Previously saved records remain available. |
| Data export | Use **Data > Export my care records (CSV)...** and **Export my account data (JSON)...**. Open the saved files. | Both files are generated and contain the signed-in account's information. |

Record each manual test as Pass or Fail and note any unexpected behavior. Remove only fictional test data when finished; account deletion permanently removes that account's records.