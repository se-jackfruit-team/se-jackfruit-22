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

### 1. Start the API

```powershell


python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SECRET_KEY = "local-demo-key-replace-with-a-long-random-value"
# Optional: enables LLM-generated project ideas (OpenAI API usage may incur charges)
$env:OPENAI_API_KEY = "<your OpenAI API key>"
$env:OPENAI_MODEL = "gpt-6-luna"
python -m uvicorn app.main:app --reload
```

If PowerShell blocks virtual-environment activation, run the commands without activation using `\.venv\Scripts\python.exe -m pip install -r requirements.txt` and `\.venv\Scripts\python.exe -m uvicorn app.main:app --reload`.

The API listens at `http://localhost:8000`. Visit `http://localhost:8000/docs` to inspect its interactive API documentation. SQLite creates `backend/upskill.db` on first start; `.gitignore` keeps local databases out of Git.

To make a mentor and admin login for a local demo, stop the server and set these before starting it again. Use passwords of at least 12 characters. These accounts are created only when their email does not already exist.

```powershell
$env:MENTOR_EMAIL = "mentor@example.com"
$env:MENTOR_PASSWORD = "local-mentor-password"
$env:ADMIN_EMAIL = "admin@example.com"
$env:ADMIN_PASSWORD = "local-admin-password"
python -m uvicorn app.main:app --reload
```

Student accounts are created from the sign-up screen. For a quick mentor/admin demo, open a private browser window for each account, or sign out before logging in as another role.

### 2. Start the web app

Open a second PowerShell terminal from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`). The Vite development server connects to the API at `http://localhost:8000/api`.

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

Mentors see pending submissions and can approve or request changes. Approval completes the linked roadmap step. Admins can view the starter role catalog and add roles with a name, description, and JSON skill-score map (for example `{"Python": 70, "SQL": 45}`).

## MVP scope and current limitations

- Role requirements, learning resources, project ideas, and certification suggestions are curated examples for Full-Stack Developer, Data Analyst, and AI/ML Engineer. Admins can add roles; editing and deleting roles are not implemented.
- The weekly-hours preference is saved, but the roadmap does not yet estimate course duration or reschedule tasks against that budget.
- Evidence submission accepts a URL and note; it does not upload files or automatically verify certificates.
- Mentor accounts can review the shared pending queue. Per-student mentor assignment is not implemented.
- Recommendations are generated by deterministic profile and progress scoring, not a language model. Resume parsing, private GitHub repository access, external course catalogs, email reminders, production HTTPS, and deployment pipelines are not in this local MVP.
- The demo secret key default is for local development only. Use a strong secret and HTTPS before deploying outside localhost. Do not expose mentor/admin credentials in a public deployment.

## Requirements sources

The submitted SRS documents are preserved. `SRS_Project22.docx` is the main workflow reference for student, mentor, and admin features. `SRS.docx` provides additional detail on authentication, skill scores, explainable recommendations, and verification expectations. The MVP implements the local core workflow with a rule-based substitute for semantic/LLM ranking; see limitations above for items deferred from those documents.
