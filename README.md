# Pathfinder

**AI-Powered Upskilling Recommendation and Automation System for Students** is a local-first Software Engineering mini-project MVP. It helps a student record skills, choose a career direction, understand skill gaps, follow a transparent learning plan, track progress, and submit project or certificate links for mentor review.

The recommendation engine uses a transparent adaptive scoring system by default. It analyzes skill scores, courses, projects, available study time, and performance ratings against the curated role catalog. When OPENAI_API_KEY is configured, OpenAI GPT-6 Luna creates more tailored explanations and project ideas using structured output; without a key, the local adaptive recommender remains available.

## What is in this repository

- `frontend/` — React and Vite browser application.
- `backend/` — FastAPI API, SQLAlchemy models, and local SQLite database.
- `backend/tests/` — API workflow and access-control tests.
- `SRS.docx` and `SRS_Project22.docx` — submitted requirements documents; retained as supplied.

## Prerequisites

- Python 3.10 or newer.
- Node.js 18 or newer and npm (needed for the React/Vite frontend).
- Two terminal windows.

## Run locally on Windows PowerShell

Run the backend and frontend in two separate PowerShell windows. Keep both windows open while using the app; press **Ctrl+C** in each window to stop its server.

### 1. Start the API (PowerShell window 1)

Run these commands from the repository root. The setup installs backend dependencies into the project virtual environment. If the environment already exists and dependencies are installed, you can skip the first three commands.

```powershell
cd "C:\Users\mahat\OneDrive\Desktop\se\se-jackfruit-22"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt

# Local demo only. Use a unique, long secret outside local development.
$env:SECRET_KEY = "local-run-only-pathfinder-2026-change-before-deployment"
$env:ADMIN_EMAIL = "admin@local.test"
$env:ADMIN_PASSWORD = "AdminDemo!2026"
$env:MENTOR_EMAIL = "mentor@local.test"
$env:MENTOR_PASSWORD = "MentorDemo!2026"

Set-Location backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

If virtual-environment activation is blocked, use `\.venv\Scripts\python.exe` in place of `python`. If you use Miniconda instead, run Uvicorn with that Python executable while your working directory is `backend`.

The API listens at `http://127.0.0.1:8000`; interactive API docs are at `http://127.0.0.1:8000/docs`. SQLite uses `backend/upskill.db` when the API is started from the `backend` directory. Mentor and admin accounts are created at startup only if their email addresses do not already exist; setting these variables does not reset an existing account's password. Student accounts are created from the sign-up screen.

### 2. Start the web app (PowerShell window 2)

Open a second PowerShell terminal from the repository root:

```powershell
cd frontend
npm install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173`.

The Vite development server connects to the API at `http://127.0.0.1:8000/api`.

Sign in using the mentor or admin credentials configured in the first terminal. For a quick local demo, use the credentials specified by `MENTOR_EMAIL`, `MENTOR_PASSWORD`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD`. These accounts are created at backend startup if they do not already exist. Student accounts are created through the sign-up screen.

For mentor/admin testing, use separate private browser windows or sign out before switching accounts.

The demo secret and passwords are for localhost use only. Do not use them outside a local demo or expose them in a public deployment.
## Verify

Run backend API tests from `backend` with the virtual environment activated:

```powershell
python -m pytest -q
```

Create a production frontend bundle from `frontend`:

```powershell
npm run build
```

Check that the API responds with `{"status":"ok"}`:

```powershell
Invoke-RestMethod http://localhost:8000/api/health
```

## Student workflow

1. Create an account and sign in.
2. Open **My skills**, set weekly study time, rate your skills, and add relevant courses and projects with skill tags and optional performance ratings. You can also enter a GitHub username to import up to 30 recent public, non-fork repositories and their detected programming languages as project evidence. The import uses public, read-only GitHub API access; manual profile entry remains available.
3. Open **Skill gaps**, choose a target role, review the match and personalized priorities, then build your roadmap.
4. Open **My roadmap**. Use its learning resources, try the suggested projects, review optional certification paths, and rate performance when completing milestones. The app updates the skill estimate and adjusts the next recommendations.
5. Submit a project or certificate URL for mentor review. The evidence stays attached to the student account.

Students can set a local date and time for each roadmap milestone. Pathfinder stores deadlines in UTC, shows in-app alerts during the 24 hours before a deadline and when a milestone becomes overdue, and creates progress alerts at 25%, 50%, 75%, and 100% roadmap completion. The API checks deadlines every minute while running; alerts are persisted so repeated checks do not create duplicates. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, and optional SMTP login/TLS variables to email alerts. Without SMTP settings, alerts remain in the app.

Mentors see pending submissions and can approve or request changes. Approval completes the linked roadmap step. Admins can view the starter role catalog, add roles with a name, description, and JSON skill-score map (for example `{"Python": 70, "SQL": 45}`), and assign student/mentor/admin roles to other accounts. An admin cannot change their own role. Registration always creates a student account; role claims from registration requests are ignored.

## MVP scope and current limitations

- Role requirements, learning resources, project ideas, and certification suggestions are curated examples for Full-Stack Developer, Data Analyst, and AI/ML Engineer. Admins can add roles; editing and deleting roles are not implemented.
- The weekly-hours preference is saved, but the roadmap does not yet estimate course duration or reschedule tasks against that budget.
- Evidence can be submitted as a URL or a PDF, PNG, or JPEG file up to 10 MB, with an optional note. Files are stored under generated server-side names and can be downloaded only by the student or a mentor/admin. Pathfinder does not automatically verify certificates.
- Mentor accounts can review the shared pending queue. Per-student mentor assignment is not implemented.
- Recommendations are generated by deterministic profile and progress scoring, not a language model. Resume parsing, private GitHub repository access, external course catalogs, production HTTPS, and deployment pipelines are not in this local MVP. Email delivery for deadline and milestone alerts requires SMTP configuration; in-app alerts work without it.
- The demo secret key default is for local development only. Use a strong secret and HTTPS before deploying outside localhost. Do not expose mentor/admin credentials in a public deployment.

## Requirements sources

The submitted SRS documents are preserved. `SRS_Project22.docx` is the main workflow reference for student, mentor, and admin features. `SRS.docx` provides additional detail on authentication, skill scores, explainable recommendations, and verification expectations. The MVP implements the local core workflow with a rule-based substitute for semantic/LLM ranking; see limitations above for items deferred from those documents.
