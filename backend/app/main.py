import os
import json
import asyncio
import re
import urllib.error
import urllib.request
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import bcrypt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from starlette.datastructures import UploadFile
from pydantic import ValidationError

from .auth import current_user, issue_token, require_role
from .database import Base, SessionLocal, engine, get_db, upgrade_schema
from .models import CareerRole, Evidence, GitHubConnection, LearningResource, MilestoneAlert, RoleSkill, RoadmapItem, Skill, StudentExperience, User, UserSkill
from .reminders import alert_json, create_due_alerts, create_milestone_alerts, deliver_pending_emails, list_alerts, notification_loop, utc_now, utc_iso
from .schemas import DeadlineIn, EvidenceIn, LearningResourceIn, LoginIn, ProfileIn, RegisterIn, ReviewIn, RoleIn, StatusIn, TargetIn, UserRoleIn
from .seed import CATALOG, seed_catalog

Base.metadata.create_all(bind=engine)
upgrade_schema()

MAX_EVIDENCE_FILE_BYTES = 10 * 1024 * 1024
EVIDENCE_FILE_TYPES = {
    ".pdf": ("application/pdf", lambda header: header.startswith(b"%PDF-")),
    ".png": ("image/png", lambda header: header.startswith(b"\x89PNG\r\n\x1a\n")),
    ".jpg": ("image/jpeg", lambda header: header.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda header: header.startswith(b"\xff\xd8\xff")),
}


class UploadBodyTooLarge(Exception):
    pass


class EvidenceUploadSizeLimitMiddleware:
    """Limit the full multipart request before Starlette parses/spools files."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") != "/api/evidence/upload" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                if int(content_length) > self.max_bytes:
                    response = JSONResponse(status_code=413, content={"detail": "Evidence upload request is too large"})
                    await response(scope, receive, send)
                    return
            except ValueError:
                pass

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise UploadBodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except UploadBodyTooLarge:
            response = JSONResponse(status_code=413, content={"detail": "Evidence upload request is too large"})
            await response(scope, receive, send)
with SessionLocal() as startup_db:
    seed_catalog(startup_db)
    for role in ("mentor", "admin"):
        email, password = os.getenv(f"{role.upper()}_EMAIL"), os.getenv(f"{role.upper()}_PASSWORD")
        if email and password and not startup_db.scalar(select(User).where(User.email == email.lower())):
            if len(password) < 12 or len(password.encode()) > 72:
                raise RuntimeError(f"{role.upper()}_PASSWORD must be 12 to 72 bytes")
            startup_db.add(User(name=role.title(), email=email.lower(), role=role, password_hash=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()))
    startup_db.commit()

@asynccontextmanager
async def lifespan(app: FastAPI):
    reminder_task = asyncio.create_task(notification_loop())
    try:
        yield
    finally:
        reminder_task.cancel()
        try:
            await reminder_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Upskill Path API", version="1.0.0", lifespan=lifespan)
app.add_middleware(EvidenceUploadSizeLimitMiddleware, max_bytes=MAX_EVIDENCE_FILE_BYTES + 128 * 1024)
origins = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    # Vite may choose a different port when its default port is already in use.
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def user_json(user: User):
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "weekly_hours": user.weekly_hours, "target_role_id": user.target_role_id}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/register", status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = str(data.email).lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(name=data.name.strip(), email=email, password_hash=bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()).decode())
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": issue_token(user), "user": user_json(user)}


@app.post("/api/auth/login")
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == str(data.email).lower()))
    if not user or not bcrypt.checkpw(data.password.encode(), user.password_hash.encode()):
        raise HTTPException(401, "Email or password is incorrect")
    return {"token": issue_token(user), "user": user_json(user)}


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return user_json(user)


@app.get("/api/catalog")
def catalog(db: Session = Depends(get_db)):
    skills = db.scalars(select(Skill).order_by(Skill.name)).all()
    roles = db.scalars(select(CareerRole).order_by(CareerRole.name)).all()
    return {"skills": [{"id": s.id, "name": s.name} for s in skills], "roles": [{"id": r.id, "name": r.name, "description": r.description, "skills": [{"name": link.skill.name, "required_score": link.required_score} for link in db.scalars(select(RoleSkill).where(RoleSkill.role_id == r.id)).all()]} for r in roles]}


def learning_resource_json(resource: LearningResource):
    return {"id": resource.id, "title": resource.title, "description": resource.description, "skill_id": resource.skill_id, "skill": resource.skill.name, "url": resource.url, "resource_type": resource.resource_type, "difficulty": resource.difficulty}


@app.get("/api/learning-resources")
def list_learning_resources(skill_id: int | None = None, resource_type: str | None = None, db: Session = Depends(get_db)):
    query = select(LearningResource).order_by(LearningResource.title)
    if skill_id is not None:
        query = query.where(LearningResource.skill_id == skill_id)
    if resource_type is not None:
        if resource_type not in {"Course", "Tutorial", "Video", "Certification"}:
            raise HTTPException(422, "Unsupported resource type")
        query = query.where(LearningResource.resource_type == resource_type)
    return [learning_resource_json(item) for item in db.scalars(query).all()]


@app.get("/api/learning-resources/{resource_id}")
def get_learning_resource(resource_id: int, db: Session = Depends(get_db)):
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(404, "Learning resource not found")
    return learning_resource_json(resource)


def save_learning_resource(resource: LearningResource, data: LearningResourceIn, db: Session):
    if not db.get(Skill, data.skill_id):
        raise HTTPException(422, "Related skill not found")
    resource.title = data.title.strip()
    resource.description = data.description.strip()
    resource.skill_id = data.skill_id
    resource.url = str(data.url)
    resource.resource_type = data.resource_type
    resource.difficulty = data.difficulty


@app.post("/api/learning-resources", status_code=201)
def create_learning_resource(data: LearningResourceIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    resource = LearningResource()
    save_learning_resource(resource, data, db)
    db.add(resource)
    db.commit()
    db.refresh(resource)
    return learning_resource_json(resource)


@app.put("/api/learning-resources/{resource_id}")
def update_learning_resource(resource_id: int, data: LearningResourceIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(404, "Learning resource not found")
    save_learning_resource(resource, data, db)
    db.commit()
    db.refresh(resource)
    return learning_resource_json(resource)


@app.delete("/api/learning-resources/{resource_id}")
def delete_learning_resource(resource_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(404, "Learning resource not found")
    db.delete(resource)
    db.commit()
    return {"deleted": True}


@app.get("/api/profile")
def get_profile(db: Session = Depends(get_db), user: User = Depends(require_role("student", "mentor", "admin"))):
    values = db.scalars(select(UserSkill).where(UserSkill.user_id == user.id)).all()
    experiences = db.scalars(select(StudentExperience).where(StudentExperience.user_id == user.id).order_by(StudentExperience.id)).all()
    connection = db.get(GitHubConnection, user.id)
    imported = [x for x in experiences if x.kind == "project" and x.details.startswith("[GitHub import]")]
    return {**user_json(user), "github_username": connection.username if connection else None, "skills": [{"skill_id": x.skill_id, "name": x.skill.name, "score": x.score} for x in values], "courses": [experience_json(x) for x in experiences if x.kind == "course"], "projects": [experience_json(x) for x in experiences if x.kind == "project" and not x.details.startswith("[GitHub import]")], "github_projects": [github_experience_json(x) for x in imported]}


def experience_json(item: StudentExperience):
    return {"id": item.id, "title": item.title, "details": item.details, "skills": [x for x in item.skills.split("|") if x], "performance_score": item.performance_score}


def github_experience_json(item: StudentExperience):
    description, _, url = item.details.removeprefix("[GitHub import] ").rpartition(" | ")
    return {"id": item.id, "title": item.title, "details": description, "url": url, "skills": [x for x in item.skills.split("|") if x]}


@app.put("/api/profile")
def save_profile(data: ProfileIn, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    if len({s.skill_id for s in data.skills}) != len(data.skills):
        raise HTTPException(422, "Each skill can only be listed once")
    for item in data.skills:
        if not db.get(Skill, item.skill_id):
            raise HTTPException(422, f"Unknown skill: {item.skill_id}")
    user.weekly_hours = data.weekly_hours
    existing = {row.skill_id: row for row in db.scalars(select(UserSkill).where(UserSkill.user_id == user.id)).all()}
    for item in data.skills:
        if item.skill_id in existing:
            existing[item.skill_id].score = item.score
            del existing[item.skill_id]
        else:
            db.add(UserSkill(user_id=user.id, skill_id=item.skill_id, score=item.score))
    for stale in existing.values():
        db.delete(stale)
    db.query(StudentExperience).filter(StudentExperience.user_id == user.id, ~StudentExperience.details.startswith("[GitHub import]")).delete()
    for kind, rows in (("course", data.courses), ("project", data.projects)):
        for row in rows:
            db.add(StudentExperience(user_id=user.id, kind=kind, title=row.title.strip(), details=row.details.strip(), skills="|".join(dict.fromkeys(s.strip() for s in row.skills if s.strip())), performance_score=row.performance_score))
    db.commit()
    if user.target_role_id:
        resequence_roadmap(db, user)
    return {"saved": True}


@app.put("/api/profile/github")
def import_github(data: dict, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    """Import public GitHub repositories and language evidence with read-only API calls."""
    username = str(data.get("username", "")).strip()
    if not username or len(username) > 39 or not all(c.isalnum() or c == "-" for c in username) or username.startswith("-") or username.endswith("-"):
        raise HTTPException(422, "Enter a valid GitHub username")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Pathfinder-Student-Skills"}
    try:
        profile_request = urllib.request.Request(f"https://api.github.com/users/{username}", headers=headers)
        with urllib.request.urlopen(profile_request, timeout=8) as response:
            account = json.loads(response.read())
        if account.get("type") != "User":
            raise HTTPException(422, "That GitHub account is not a user account")
        repos_request = urllib.request.Request(f"https://api.github.com/users/{account['login']}/repos?per_page=100&sort=updated", headers=headers)
        with urllib.request.urlopen(repos_request, timeout=12) as response:
            repos = json.loads(response.read())
        if not isinstance(repos, list):
            raise HTTPException(503, "GitHub returned an unexpected repository response")
    except HTTPException:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HTTPException(404, "GitHub account was not found")
        raise HTTPException(503, "GitHub is unavailable or has limited API requests. You can still edit your profile manually.")
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "GitHub is unavailable. You can still edit your profile manually.")

    connection = db.get(GitHubConnection, user.id)
    if connection:
        connection.username = account["login"]
    else:
        db.add(GitHubConnection(user_id=user.id, username=account["login"]))
    db.query(StudentExperience).filter(StudentExperience.user_id == user.id, StudentExperience.details.startswith("[GitHub import]")).delete()

    imported = []
    languages = set()
    for repo in repos[:30]:
        if repo.get("fork") or repo.get("private") or not repo.get("html_url"):
            continue
        repo_languages = {repo["language"]} if repo.get("language") else set()
        language_url = repo.get("languages_url")
        if language_url:
            try:
                language_request = urllib.request.Request(language_url, headers=headers)
                with urllib.request.urlopen(language_request, timeout=5) as response:
                    repo_languages.update(json.loads(response.read()).keys())
            except (urllib.error.URLError, TimeoutError, ValueError):
                pass
        languages.update(repo_languages)
        tags = [name for name in repo_languages]
        description = repo.get("description") or "Public GitHub repository"
        details = f"[GitHub import] {description} | {repo.get('html_url')}"
        db.add(StudentExperience(user_id=user.id, kind="project", title=repo.get("name", "GitHub repository")[:160], details=details[:2000], skills="|".join(tags)))
        imported.append(repo)
    db.commit()
    return {"username": account["login"], "repositories_imported": len(imported), "languages": sorted(languages)}


@app.delete("/api/profile/github", status_code=204)
def disconnect_github(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    connection = db.get(GitHubConnection, user.id)
    if connection:
        db.delete(connection)
    db.query(StudentExperience).filter(StudentExperience.user_id == user.id, StudentExperience.details.startswith("[GitHub import]")).delete()
    db.commit()


@app.put("/api/target")
def save_target(data: TargetIn, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    if not db.get(CareerRole, data.role_id):
        raise HTTPException(404, "Career role not found")
    user.target_role_id = data.role_id
    db.commit()
    return {"saved": True}


def proficiency_score(skill: Skill, declared_scores: dict[int, int], experiences: list[StudentExperience]) -> int:
    """Score a taxonomy skill from declared proficiency and tagged course/project evidence."""
    normalized_name = skill.name.strip().casefold()
    relevant = [
        experience
        for experience in experiences
        if normalized_name in {tag.strip().casefold() for tag in (experience.skills or "").split("|") if tag.strip()}
    ]

    weighted_total = 0.0
    available_weight = 0.0

    declared = declared_scores.get(skill.id)
    if declared is not None:
        weighted_total += min(100, max(0, declared)) * 0.40
        available_weight += 0.40

    for kind, weight in (("course", 0.25), ("project", 0.35)):
        category = [experience for experience in relevant if experience.kind == kind]
        if not category:
            continue
        evidence_scores = [
            min(100, max(0, experience.performance_score)) if experience.performance_score is not None else 50
            for experience in category
        ]
        weighted_total += (sum(evidence_scores) / len(evidence_scores)) * weight
        available_weight += weight

    if available_weight == 0:
        return 0
    return min(100, max(0, round(weighted_total / available_weight)))


@app.get("/api/analysis")
def analysis(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    if not user.target_role_id:
        raise HTTPException(400, "Choose a target role first")
    role = db.get(CareerRole, user.target_role_id)
    own = {x.skill_id: x.score for x in db.scalars(select(UserSkill).where(UserSkill.user_id == user.id)).all()}
    experiences = db.scalars(select(StudentExperience).where(StudentExperience.user_id == user.id)).all()
    items = db.scalars(select(RoleSkill).where(RoleSkill.role_id == role.id)).all()
    report = []
    for link in items:
        current = proficiency_score(link.skill, own, experiences)
        relevant = [e for e in experiences if link.skill.name.strip().casefold() in {tag.strip().casefold() for tag in (e.skills or "").split("|") if tag.strip()}]
        course_count = sum(e.kind == "course" for e in relevant)
        project_count = sum(e.kind == "project" for e in relevant)
        ratings = [e.performance_score for e in relevant if e.performance_score is not None]
        performance = round(sum(ratings) / len(ratings)) if ratings else None
        gap = max(0, link.required_score-current)
        priority = (gap + (12 if not relevant else 0) + (8 if project_count == 0 else 0) + (max(0, 70-performance) * 0.15 if performance is not None else 0)) if gap > 0 else 0
        report.append({"skill_id": link.skill_id, "skill": link.skill.name, "current": current, "required": link.required_score, "gap": gap, "priority": round(priority), "course_count": course_count, "project_count": project_count, "performance": performance})
    report.sort(key=lambda x: (-x["priority"], -x["gap"], x["skill"]))
    match = round(sum(min(x["current"], x["required"]) for x in report) / sum(x["required"] for x in report) * 100) if report else 0
    return {"role": {"id": role.id, "name": role.name, "description": role.description}, "match_score": match, "profile_summary": {"courses": sum(e.kind == "course" for e in experiences), "projects": sum(e.kind == "project" for e in experiences)}, "gaps": report}


def roadmap_json(item: RoadmapItem, db: Session | None = None):
    certification, certification_url = certification_for(item.skill.name)
    engine = item.reason.split(":", 1)[0] if ":" in item.reason else "Adaptive recommender"
    resource = db.scalar(select(LearningResource).where(LearningResource.skill_id == item.skill_id, LearningResource.url == item.resource_url).order_by(LearningResource.id)) if db else None
    return {"id": item.id, "skill": item.skill.name, "skill_id": item.skill_id, "title": item.title, "resource_url": item.resource_url, "resource_title": resource.title if resource else None, "resource_description": resource.description if resource else None, "resource_type": resource.resource_type if resource else None, "resource_difficulty": resource.difficulty if resource else None, "project": item.project, "reason": item.reason.split(": ", 1)[-1], "status": item.status, "order": item.order, "due_at": utc_iso(item.due_at), "certification": certification, "certification_url": certification_url, "recommendation_engine": engine}


@app.get("/api/roadmap")
def get_roadmap(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    return [roadmap_json(x, db) for x in db.scalars(select(RoadmapItem).where(RoadmapItem.user_id == user.id).order_by(RoadmapItem.order)).all()]


@app.patch("/api/roadmap/{item_id}/deadline")
def set_deadline(item_id: int, data: DeadlineIn, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    item = db.scalar(select(RoadmapItem).where(RoadmapItem.id == item_id, RoadmapItem.user_id == user.id))
    if not item:
        raise HTTPException(404, "Roadmap item not found")
    item.due_at = data.due_at
    db.commit()
    return roadmap_json(item, db)


@app.get("/api/alerts")
def get_alerts(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    create_due_alerts(db, user.id)
    db.commit()
    deliver_pending_emails(db, user.id)
    return [alert_json(alert) for alert in list_alerts(db, user.id)]


@app.patch("/api/alerts/{alert_id}/read")
def mark_alert_read(alert_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    alert = db.scalar(select(MilestoneAlert).where(MilestoneAlert.id == alert_id, MilestoneAlert.user_id == user.id))
    if not alert:
        raise HTTPException(404, "Alert not found")
    if alert.read_at is None:
        alert.read_at = utc_now()
        db.commit()
    return alert_json(alert)


@app.post("/api/roadmap/generate")
def generate_roadmap(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    if not user.target_role_id:
        raise HTTPException(400, "Choose a target role first")
    resequence_roadmap(db, user)
    return get_roadmap(db, user)


def resequence_roadmap(db: Session, user: User):
    if not user.target_role_id:
        return
    analysis_result = analysis(db, user)
    existing = {x.skill_id: x for x in db.scalars(select(RoadmapItem).where(RoadmapItem.user_id == user.id)).all()}
    ai_steps, engine = ai_personalize(db, user, analysis_result)
    for index, gap in enumerate(analysis_result["gaps"]):
        skill = db.get(Skill, gap["skill_id"])
        if gap["gap"] == 0:
            if gap["skill_id"] in existing and existing[gap["skill_id"]].status == "not_started":
                db.delete(existing[gap["skill_id"]])
            continue
        entry = existing.get(skill.id)
        custom = ai_steps.get(skill.id, {})
        resource = learning_resource_for(db, skill, gap)
        resource_url = resource.url if resource else resource_for(skill.name)
        project = custom.get("project") or project_for(skill.name)
        reason = personalized_reason(gap, analysis_result["role"]["name"], resource, project)
        if custom.get("reason"):
            reason = f"{reason} Additional coaching: {custom['reason']}"
        reason = f"{engine}: {reason}"
        if not entry:
            entry = RoadmapItem(user_id=user.id, role_id=user.target_role_id, skill_id=skill.id, title=custom.get("title") or f"Build your {skill.name} foundation", resource_url=resource_url, project=project, reason=reason, order=index+1)
            db.add(entry)
        else:
            if entry.status != "completed":
                entry.order = index+1
                entry.role_id = user.target_role_id
                entry.title = custom.get("title") or entry.title
                entry.resource_url = resource_url
                entry.project = project
                entry.reason = reason
    db.commit()


def update_skill_score(db: Session, user_id: int, skill_id: int, increase: int):
    skill_score = db.scalar(select(UserSkill).where(UserSkill.user_id == user_id, UserSkill.skill_id == skill_id))
    if skill_score:
        skill_score.score = min(100, skill_score.score + increase)
    else:
        db.add(UserSkill(user_id=user_id, skill_id=skill_id, score=increase))


def learning_resource_for(db: Session, skill: Skill, gap: dict):
    """Choose the closest catalog level for this student's demonstrated proficiency."""
    candidates = db.scalars(select(LearningResource).where(LearningResource.skill_id == skill.id)).all()
    if not candidates:
        return None
    current, remaining_gap = gap["current"], gap["gap"]
    if current < 35 or remaining_gap >= 40:
        target = "Beginner"
    elif current < 70 or remaining_gap >= 20:
        target = "Intermediate"
    else:
        target = "Advanced"
    levels = {"Beginner": 0, "Intermediate": 1, "Advanced": 2}
    type_priority = {"Tutorial": 0, "Course": 1, "Video": 2, "Certification": 3}
    return min(candidates, key=lambda item: (abs(levels.get(item.difficulty, 1) - levels[target]), type_priority.get(item.resource_type, 4), item.title.casefold()))


def resource_for(skill: str):
    links = {"Python": "https://docs.python.org/3/tutorial/", "JavaScript": "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide", "React": "https://react.dev/learn", "SQL": "https://www.sqlbolt.com/", "Git": "https://git-scm.com/docs/gittutorial", "HTML & CSS": "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Styling_basics", "APIs": "https://fastapi.tiangolo.com/tutorial/", "Statistics": "https://www.khanacademy.org/math/statistics-probability", "Data Visualisation": "https://matplotlib.org/stable/tutorials/", "Machine Learning": "https://scikit-learn.org/stable/tutorial/index.html"}
    return links.get(skill, "https://developer.mozilla.org/")


def project_for(skill: str):
    projects = {"Python": "Write a command-line study planner that reads tasks from a file.", "JavaScript": "Build an interactive quiz with score tracking.", "React": "Create a reusable, filterable learning resource list.", "SQL": "Design a course catalogue and write queries for learner progress.", "Git": "Publish one of your learning projects with a clear commit history.", "HTML & CSS": "Build a responsive student portfolio page.", "APIs": "Create an endpoint that returns validated learning resources.", "Statistics": "Explore a small dataset and explain its summary statistics.", "Data Visualisation": "Turn a public dataset into three labelled charts.", "Machine Learning": "Train and evaluate a simple classifier on a public dataset."}
    return projects.get(skill, f"Build a small project that demonstrates {skill}.")


def certification_for(skill: str):
    certifications = {
        "Python": ("PCEP Certified Entry-Level Python Programmer", "https://pythoninstitute.org/pcep"),
        "Git": ("GitHub Foundations Certification", "https://learn.github.com/certifications"),
        "SQL": ("Microsoft Power BI Data Analyst Associate", "https://learn.microsoft.com/en-us/certifications/exams/pl-300/"),
        "Data Visualisation": ("Microsoft Power BI Data Analyst Associate", "https://learn.microsoft.com/en-us/certifications/exams/pl-300/"),
        "Machine Learning": ("AWS Certified Machine Learning Engineer – Associate", "https://aws.amazon.com/certification/certified-machine-learning-engineer-associate/"),
    }
    return certifications.get(skill, ("Build a portfolio certificate project", "https://github.com/"))


def personalized_reason(gap, role_name, resource, project):
    skill = gap["skill"]
    resource_name = resource.title if resource else f"the recommended {skill} resource"
    resource_level = f" ({resource.difficulty.lower()} {resource.resource_type.lower()})" if resource else ""
    resource_description = resource.description.strip() if resource and resource.description.strip() else f"It gives you focused practice in {skill}."
    explanation = (
        f"Your {skill} proficiency is {gap['current']}/100, compared with {gap['required']}/100 required for {role_name}, "
        f"leaving a gap of {gap['gap']} points. {resource_name}{resource_level} was selected to address that {skill} gap. "
        f"{resource_description} Applying it builds the {skill} knowledge needed for your {role_name} goal. "
        f"Your profile lists {gap['course_count']} related course(s) and {gap['project_count']} related project(s)."
    )
    performance = gap["performance"]
    if performance is None:
        explanation += " There is no rated related work yet, so this recommendation starts from your available proficiency and experience data."
    elif performance < 60:
        explanation += f" Your related work is rated {performance}/100, so this resource starts with foundations before you advance."
    elif performance < 80:
        explanation += f" Your related work is rated {performance}/100; guided practice can help close the remaining gap."
    else:
        explanation += f" Your related work is rated {performance}/100, so this step builds on that progress toward the role requirement."
    return f"{explanation} Pair the resource with this project: {project}"


def ai_personalize(db, user, analysis_result):
    """Use OpenAI for tailored project ideas when configured; otherwise use the local adaptive ranker."""
    api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("OPENAI_MODEL", "gpt-6-luna")
    if not api_key:
        return {}, "Adaptive profile recommender"
    candidates = [g for g in analysis_result["gaps"] if g["gap"] > 0]
    if not candidates:
        return {}, f"OpenAI {model}"
    experiences = db.scalars(select(StudentExperience).where(StudentExperience.user_id == user.id)).all()
    context = {
        "role": analysis_result["role"],
        "weekly_hours": user.weekly_hours,
        "skills": [{"name": g["skill"], "current": g["current"], "required": g["required"], "gap": g["gap"], "courses": g["course_count"], "projects": g["project_count"], "performance": g["performance"]} for g in candidates],
        "courses_and_projects": [{"kind": e.kind, "title": e.title, "details": e.details[:500], "skills": e.skills.split("|"), "performance": e.performance_score} for e in experiences[:30]],
    }
    schema = {
        "type": "object", "additionalProperties": False, "required": ["steps"],
        "properties": {"steps": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["skill_id", "title", "reason", "project"], "properties": {"skill_id": {"type": "integer"}, "title": {"type": "string"}, "reason": {"type": "string"}, "project": {"type": "string"}}}}},
    }
    payload = {
        "model": model,
        "instructions": "You are Pathfinder, a careful student upskilling coach. Create a realistic, encouraging learning sequence for the supplied skill gaps. Use the student's actual courses, projects, time budget, and performance. Do not invent credentials, links, experience, or guarantees. Return exactly one step per supplied skill_id. Keep each title concise, each explanation specific, and each project achievable in the weekly time budget.",
        "input": json.dumps(context, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": "upskilling_plan", "strict": True, "schema": schema}},
        "max_output_tokens": 1400,
    }
    request = urllib.request.Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(), headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            result = json.loads(response.read())
        text = next(block["text"] for item in result.get("output", []) if item.get("type") == "message" for block in item.get("content", []) if block.get("type") == "output_text")
        steps = json.loads(text).get("steps", [])
        valid_ids = {g["skill_id"] for g in candidates}
        return {step["skill_id"]: step for step in steps if step.get("skill_id") in valid_ids}, f"OpenAI {model}"
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, StopIteration, TypeError):
        return {}, f"Adaptive profile recommender (OpenAI {model} unavailable)"


@app.patch("/api/roadmap/{item_id}")
def update_progress(item_id: int, data: StatusIn, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    if data.status not in {"not_started", "in_progress", "completed"}:
        raise HTTPException(422, "Status must be not_started, in_progress, or completed")
    item = db.scalar(select(RoadmapItem).where(RoadmapItem.id == item_id, RoadmapItem.user_id == user.id))
    if not item:
        raise HTTPException(404, "Roadmap item not found")
    was_completed = item.status == "completed"
    item.status = data.status
    if data.status == "completed" and not was_completed:
        score = data.performance_score if data.performance_score is not None else 70
        update_skill_score(db, user.id, item.skill_id, max(1, round(10 * score / 100)))
        db.flush()
        create_milestone_alerts(db, user.id, item.role_id)
    db.commit()
    if data.status == "completed" and not was_completed:
        deliver_pending_emails(db, user.id)
    resequence_roadmap(db, user)
    db.refresh(item)
    result = roadmap_json(item, db)
    result["updated_skill_score"] = db.scalar(select(UserSkill.score).where(UserSkill.user_id == user.id, UserSkill.skill_id == item.skill_id))
    return result


@app.post("/api/evidence", status_code=201)
def submit_evidence(data: EvidenceIn, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    item = db.scalar(select(RoadmapItem).where(RoadmapItem.id == data.item_id, RoadmapItem.user_id == user.id))
    if not item:
        raise HTTPException(404, "Roadmap item not found")
    return save_evidence(db, user, item, url=str(data.url), note=data.note)


def evidence_storage_dir() -> Path:
    configured = os.getenv("EVIDENCE_STORAGE_DIR")
    directory = Path(configured).expanduser() if configured else Path(__file__).resolve().parent.parent / "uploads" / "evidence"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    return directory.resolve()


def safe_display_filename(filename: str | None, extension: str) -> str:
    basename = Path((filename or "").replace("\\", "/")).name
    cleaned = "".join(char for char in basename if char.isascii() and (char.isalnum() or char in " ._-"))
    cleaned = cleaned.strip(" .")[:150]
    return cleaned or f"completion-evidence{extension}"


async def store_evidence_file(upload: UploadFile) -> dict:
    display_name = safe_display_filename(upload.filename, Path(upload.filename or "").suffix.lower())
    extension = Path(display_name).suffix.lower()
    expected = EVIDENCE_FILE_TYPES.get(extension)
    if not expected:
        raise HTTPException(415, "Upload a PDF, PNG, or JPEG file")

    media_type, signature_check = expected
    claimed_type = (upload.content_type or "").split(";", 1)[0].strip().lower()
    if claimed_type and claimed_type not in {media_type, "application/octet-stream"}:
        raise HTTPException(415, "File type does not match its extension")

    directory = evidence_storage_dir()
    key = f"{uuid.uuid4().hex}{extension}"
    temporary_path = directory / f".{uuid.uuid4().hex}.upload"
    stored_path = directory / key
    size = 0
    header = bytearray()
    try:
        with temporary_path.open("xb") as destination:
            while chunk := await upload.read(64 * 1024):
                size += len(chunk)
                if size > MAX_EVIDENCE_FILE_BYTES:
                    raise HTTPException(413, "Evidence files must be 10 MB or smaller")
                if len(header) < 1024:
                    header.extend(chunk[:1024 - len(header)])
                destination.write(chunk)

        if not size:
            raise HTTPException(400, "The uploaded file is empty")
        if not signature_check(bytes(header)):
            raise HTTPException(415, "File contents do not match an allowed file type")

        os.replace(temporary_path, stored_path)
        try:
            stored_path.chmod(0o600)
        except OSError:
            pass
        return {
            "file_key": key,
            "original_filename": display_name,
            "media_type": media_type,
            "file_size": size,
            "stored_path": stored_path,
        }
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()


def save_evidence(db: Session, user: User, item: RoadmapItem, *, url: str | None, note: str, file_data: dict | None = None):
    evidence = Evidence(
        user_id=user.id,
        item_id=item.id,
        url=url or "",
        note=note,
        file_key=file_data["file_key"] if file_data else None,
        original_filename=file_data["original_filename"] if file_data else None,
        media_type=file_data["media_type"] if file_data else None,
        file_size=file_data["file_size"] if file_data else None,
    )
    item.status = "in_progress"
    db.add(evidence)
    try:
        db.commit()
        db.refresh(evidence)
    except Exception:
        db.rollback()
        if file_data:
            file_data["stored_path"].unlink(missing_ok=True)
        raise
    return evidence_json(evidence)


@app.post("/api/evidence/upload", status_code=201)
async def upload_evidence(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("student")),
):
    async with request.form(max_files=1, max_fields=3, max_part_size=2048) as form:
        try:
            item_id = int(form.get("item_id", ""))
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "A valid roadmap item_id is required") from exc
        note = form.get("note", "")
        url = form.get("url")
        file = form.get("file")
        if not isinstance(note, str) or len(note) > 1000:
            raise HTTPException(422, "Evidence notes must be 1000 characters or fewer")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "Choose one evidence file to upload")

        return await _save_uploaded_evidence(db, user, item_id, note, url, file)


async def _save_uploaded_evidence(db: Session, user: User, item_id: int, note: str, url: str | None, file: UploadFile):
    item = db.scalar(select(RoadmapItem).where(RoadmapItem.id == item_id, RoadmapItem.user_id == user.id))
    if not item:
        raise HTTPException(404, "Roadmap item not found")
    evidence_url = None
    if url and url.strip():
        try:
            evidence_url = str(EvidenceIn(item_id=item_id, url=url.strip(), note=note).url)
        except ValidationError as exc:
            raise HTTPException(422, "Enter a valid HTTP or HTTPS evidence URL") from exc

    file_data = await store_evidence_file(file)
    return save_evidence(db, user, item, url=evidence_url, note=note, file_data=file_data)


def evidence_json(evidence: Evidence):
    return {
        "id": evidence.id,
        "student": evidence.user.name,
        "item_id": evidence.item_id,
        "title": evidence.item.title,
        "url": evidence.url or None,
        "file_url": f"/evidence/{evidence.id}/file" if evidence.file_key else None,
        "original_filename": evidence.original_filename,
        "media_type": evidence.media_type,
        "file_size": evidence.file_size,
        "note": evidence.note,
        "status": evidence.status,
        "reviewer_note": evidence.reviewer_note,
    }


@app.get("/api/evidence/{evidence_id}/file")
def download_evidence_file(
    evidence_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    evidence = db.get(Evidence, evidence_id)
    if not evidence or not evidence.file_key:
        raise HTTPException(404, "Evidence file not found")
    if evidence.user_id != user.id and user.role not in {"mentor", "admin"}:
        raise HTTPException(404, "Evidence file not found")
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:pdf|png|jpg|jpeg)", evidence.file_key):
        raise HTTPException(404, "Evidence file not found")

    path = evidence_storage_dir() / evidence.file_key
    if not path.is_file():
        raise HTTPException(404, "Evidence file not found")
    return FileResponse(
        path,
        media_type=evidence.media_type or "application/octet-stream",
        filename=evidence.original_filename or "completion-evidence",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@app.get("/api/evidence/mine")
def my_evidence(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    return [evidence_json(x) for x in db.scalars(select(Evidence).where(Evidence.user_id == user.id).order_by(Evidence.id.desc())).all()]


@app.get("/api/mentor/reviews")
def reviews(db: Session = Depends(get_db), user: User = Depends(require_role("mentor", "admin"))):
    return [evidence_json(x) for x in db.scalars(select(Evidence).where(Evidence.status == "pending").order_by(Evidence.id)).all()]


@app.get("/api/mentor/progress")
def mentor_progress(
    db: Session = Depends(get_db),
    user: User = Depends(require_role("mentor", "admin"))
):
    students = db.scalars(
        select(User)
        .where(User.role == "student")
        .order_by(User.name)
    ).all()
    if not students:
        return []

    student_ids = [student.id for student in students]
    roadmaps = db.scalars(
        select(RoadmapItem)
        .where(RoadmapItem.user_id.in_(student_ids))
        .order_by(RoadmapItem.user_id, RoadmapItem.order)
        .options(joinedload(RoadmapItem.skill))
    ).all()
    roadmap_by_student: dict[int, list[RoadmapItem]] = {student_id: [] for student_id in student_ids}
    for item in roadmaps:
        roadmap_by_student[item.user_id].append(item)

    pending = db.scalars(
        select(Evidence)
        .where(Evidence.user_id.in_(student_ids), Evidence.status == "pending")
        .order_by(Evidence.created_at, Evidence.id)
        .options(joinedload(Evidence.user), joinedload(Evidence.item))
    ).all()
    pending_by_student: dict[int, list[Evidence]] = {student_id: [] for student_id in student_ids}
    for evidence in pending:
        pending_by_student[evidence.user_id].append(evidence)

    role_ids = {student.target_role_id for student in students if student.target_role_id}
    roles = db.scalars(select(CareerRole).where(CareerRole.id.in_(role_ids))).all() if role_ids else []
    role_names = {role.id: role.name for role in roles}

    progress_report = []
    for student in students:
        roadmap = roadmap_by_student[student.id]
        total = len(roadmap)
        completed = sum(item.status == "completed" for item in roadmap)
        in_progress = sum(item.status == "in_progress" for item in roadmap)
        not_started = sum(item.status == "not_started" for item in roadmap)

        progress_report.append({
            "student_id": student.id,
            "student_name": student.name,
            "email": student.email,
            "target_role": role_names.get(student.target_role_id),
            "total_milestones": total,
            "completed_milestones": completed,
            "in_progress_milestones": in_progress,
            "not_started_milestones": not_started,
            "completion_percentage": round((completed / total) * 100) if total else 0,
            "milestones": [
                {
                    "id": item.id,
                    "title": item.title,
                    "skill": item.skill.name,
                    "status": item.status,
                    "order": item.order,
                }
                for item in roadmap
            ],
            "pending_evidence": len(pending_by_student[student.id]),
            "pending_reviews": [evidence_json(evidence) for evidence in pending_by_student[student.id]],
        })

    return progress_report



@app.patch("/api/mentor/reviews/{evidence_id}")
def review(evidence_id: int, data: ReviewIn, db: Session = Depends(get_db), user: User = Depends(require_role("mentor", "admin"))):
    if data.status not in {"approved", "rejected"}:
        raise HTTPException(422, "Review must be approved or rejected")
    evidence = db.get(Evidence, evidence_id)
    if not evidence:
        raise HTTPException(404, "Evidence not found")
    previous_status = evidence.status
    evidence.status, evidence.reviewer_note = data.status, data.reviewer_note
    if data.status == "approved":
        was_completed = evidence.item.status == "completed"
        evidence.item.status = "completed"
        if not was_completed and previous_status != "approved":
            update_skill_score(db, evidence.user_id, evidence.item.skill_id, 8)
            db.flush()
            create_milestone_alerts(db, evidence.user_id, evidence.item.role_id)
    elif evidence.item.status == "in_progress":
        evidence.item.status = "not_started"
    db.commit()
    if data.status == "approved":
        resequence_roadmap(db, evidence.user)
        deliver_pending_emails(db, evidence.user_id)
    return evidence_json(evidence)


@app.get("/api/admin/roles")
def admin_roles(db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    return catalog(db)["roles"]


@app.get("/api/admin/users")
def admin_users(db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    users = db.scalars(select(User).order_by(User.id)).all()
    return [{"id": item.id, "name": item.name, "email": item.email, "role": item.role} for item in users]


@app.patch("/api/admin/users/{user_id}/role")
def update_user_role(user_id: int, data: UserRoleIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    if user_id == user.id:
        raise HTTPException(403, "You cannot change your own role")
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    target.role = data.role
    db.commit()
    return {"id": target.id, "name": target.name, "email": target.email, "role": target.role}


@app.post("/api/admin/roles", status_code=201)
def create_role(data: RoleIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    if db.scalar(select(CareerRole).where(CareerRole.name == data.name)):
        raise HTTPException(409, "Role already exists")
    role = CareerRole(name=data.name, description=data.description)
    db.add(role)
    db.flush()
    for name, score in data.skills.items():
        if not 0 <= score <= 100:
            raise HTTPException(422, "Skill scores must be from 0 to 100")
        skill = db.scalar(select(Skill).where(Skill.name == name))
        if not skill:
            skill = Skill(name=name)
            db.add(skill)
            db.flush()
        db.add(RoleSkill(role_id=role.id, skill_id=skill.id, required_score=score))
    db.commit()
    return {"id": role.id, "name": role.name, "description": role.description}
