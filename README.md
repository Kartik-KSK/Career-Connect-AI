# CareerConnect AI — Version 2.0

A local-first, full-stack career guidance project developed from the original Promothon hackathon prototype. No external AI API key, email service, MySQL server or paid subscription is needed to run it.

## Quick start (Windows, VS Code)

1. Extract the ZIP and open the extracted `CareerConnect_AI` folder in VS Code.
2. Ensure Python 3.10+ is installed. Open a terminal in that folder.
3. Run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

4. Open **http://127.0.0.1:8000/** in your web browser.
5. Create an account or choose **Explore demo workspace**.
6. To stop the server, press Ctrl+C in the terminal.

If `py` is unavailable, replace it with your installed Python command (often `python`). Dependency installation requires internet access. Opening the HTML directly does not start the backend.

## macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/. Use the same command to restart and reopen existing accounts and saved data.

## Features

- Registration, login, logout, and account deletion. Passwords use salted PBKDF2-HMAC-SHA256; sessions use random tokens and HTTP-only, same-site cookies.
- Separate local SQLite data for each user, and independent temporary demo accounts.
- Profile editing: career stage, degree, branch, year, experience, job preferences, confirmed skills.
- PDF, DOCX and TXT resume parsing with keyword-based natural-language skill extraction. Review or edit detected skills; the original document and extracted content are not written to the database.
- Dynamic skill overlap score, matching and missing skills, role filtering and explainable results.
- Compare a real job posting by pasting its description, required skills and official URL.
- Save jobs in an application tracker, edit status and notes, and remove records. Entries persist after refresh and sign-in.
- Readiness-based career roadmap, interview prompts and print-to-PDF report.
- Responsive interface and light/dark themes.

## How it works

Browser (HTML/CSS/JavaScript) → FastAPI REST endpoints → SQLite database.
Python parses resume text and checks recognized skill keywords against job requirements. Matching:

```text
Skill overlap (%) = confirmed matched skills / job skill requirements × 100
```

No score is shown if the job has no detected or provided skill requirements. Matching is deterministic. For example, three confirmed skills out of five required skills produce a 60% skill overlap. This is not a hiring probability, ATS certification, or an assessment of skill proficiency. Confirm the relevant requirements manually.

## Files

- `app.py`: API, authentication, database, resume parser and job matching logic.
- `static/index.html`: application interface.
- `static/styles.css`: responsive styling and themes.
- `static/app.js`: interaction, data loading, navigation and client-side rendering.
- `jobs.json`: eight illustrative job listings, all labeled sample roles.
- `requirements.txt`: Python dependencies.
- `test_app.py`: six automated tests covering authentication, resume extraction, scores, tracking, input safety and account isolation.
- `original_hackathon.html`: unchanged original project for reference. It is not used by the new backend.
- `start_windows.bat`: starts the app after setup.

The SQLite database `careerconnect.db` is created automatically at runtime in this directory. Do not publish this file, credentials, or personal resumes to GitHub.

## Test

After installing dependencies, run:

```bash
python -m unittest -v test_app
```

The tests use a temporary database and do not modify the database containing your saved accounts.

## Current limitations / production checklist

- The job catalog is **sample data, not real-time job vacancies**. The Compare a job workflow accepts an independently sourced actual posting. Opening a posting directs you to the supplied link; status changes are entered manually and never submit applications.
- AI is implemented as lightweight rule-based text analysis, not a trained ML model or generative AI. It can miss synonyms and mistake mentioned skills for actual skills.
- Email verification, password reset, automatic email reminders, live job API integration, and a full ML model are not implemented. These require appropriate provider configuration, validation and additional development.
- The app uses SQLite for easy local setup instead of MySQL. SQLite is suitable for this portfolio demo; use appropriately configured database infrastructure for larger deployments.
- Scanned PDFs need OCR; legacy .doc documents are unsupported. The parser limits upload size to 5 MB, and PDFs to 30 pages.
- Intended for localhost. Before hosting publicly, configure HTTPS and secure cookies (`CAREERCONNECT_HTTPS=1`), robust proxy-level upload/body limits, a shared rate limiter, email verification and recovery, dependency scanning, logging, and a comprehensive security/accessibility review. Do not expose the development server publicly.
- Automated API tests passed in the development environment. A real browser UI test was attempted but blocked by an unavailable Chromium executable; visual testing in an actual browser remains necessary.

## Suggested resume description

**CareerConnect AI — Career Guidance and Job Matching Platform**

Developed a full-stack career guidance application using FastAPI, SQLite, HTML, CSS and JavaScript. Implemented resume keyword extraction, explainable skills-based matching, account authentication, profile persistence and job application tracking. Added comparisons against user-supplied job descriptions and automated backend tests.

Use this description only after reviewing the code and understanding the features you can personally explain. Distinguish your original hackathon contribution from subsequent improvements.
