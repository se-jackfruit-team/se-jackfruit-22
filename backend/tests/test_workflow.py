import os
import bcrypt
from datetime import datetime, timedelta, timezone
os.environ["DATABASE_URL"] = "sqlite:///./test_upskill.db"
os.environ["SECRET_KEY"] = "test-secret-that-is-long-and-only-used-for-tests"

from fastapi.testclient import TestClient
from sqlalchemy import select
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import LearningResource, Skill, User, UserSkill

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
with SessionLocal() as db:
    from app.seed import seed_catalog

    seed_catalog(db)

client = TestClient(app)


def register(email="student@example.com"):
    response = client.post("/api/auth/register", json={"name": "Sam Student", "email": email, "password": "student-password-123"})
    assert response.status_code == 201, response.text
    return response.json()["token"]


def create_account(email, role, password="test-password-123"):
    with SessionLocal() as db:
        user = User(name=role.title(), email=email, role=role, password_hash=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode())
        db.add(user)
        db.commit()
    return password


def login(email, password):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["token"]


def test_student_profile_gap_roadmap_progress_and_evidence():
    token = register()
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    role = next(r for r in catalog["roles"] if r["name"] == "Full-Stack Developer")
    skills = catalog["skills"]

    profile = client.put("/api/profile", headers=headers, json={"weekly_hours": 7, "skills": [{"skill_id": next(s["id"] for s in skills if s["name"] == "JavaScript"), "score": 30}]})
    assert profile.status_code == 200
    assert client.put("/api/target", headers=headers, json={"role_id": role["id"]}).status_code == 200

    report = client.get("/api/analysis", headers=headers).json()
    assert report["match_score"] >= 0
    assert report["gaps"][0]["gap"] > 0
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    assert roadmap
    assert roadmap[0]["reason"] and roadmap[0]["resource_url"].startswith("https://")

    item = roadmap[0]
    assert client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "in_progress"}).json()["status"] == "in_progress"
    submitted = client.post("/api/evidence", headers=headers, json={"item_id": item["id"], "url": "https://example.com/project", "note": "Project link"})
    assert submitted.status_code == 201
    assert submitted.json()["status"] == "pending"
    assert submitted.json()["file_url"] is None
    assert len(client.get("/api/evidence/mine", headers=headers).json()) == 1


def test_student_cannot_access_mentor_review_queue():
    token = register("another-student@example.com")
    response = client.get("/api/mentor/reviews", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def test_student_login_checks_password_and_returns_a_token():
    register("login-check@example.com")
    valid = client.post("/api/auth/login", json={"email": "LOGIN-CHECK@example.com", "password": "student-password-123"})
    assert valid.status_code == 200
    assert client.get("/api/me", headers={"Authorization": f"Bearer {valid.json()['token']}"}).json()["email"] == "login-check@example.com"
    invalid = client.post("/api/auth/login", json={"email": "login-check@example.com", "password": "wrong-password"})
    assert invalid.status_code == 401


def test_mentor_can_review_and_approval_completes_milestone():
    token = register("review-student@example.com")
    student_headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=student_headers).json()
    client.put("/api/target", headers=student_headers, json={"role_id": catalog["roles"][0]["id"]})
    roadmap = client.post("/api/roadmap/generate", headers=student_headers).json()
    evidence = client.post("/api/evidence", headers=student_headers, json={"item_id": roadmap[0]["id"], "url": "https://example.com/proof"}).json()
    with SessionLocal() as db:
        mentor = User(name="Mentor", email="mentor@example.com", role="mentor", password_hash="unused")
        db.add(mentor)
        db.commit()
        db.refresh(mentor)
        from app.auth import issue_token

        mentor_token = issue_token(mentor)
    mentor_headers = {"Authorization": f"Bearer {mentor_token}"}
    queue = client.get("/api/mentor/reviews", headers=mentor_headers).json()
    assert any(item["id"] == evidence["id"] for item in queue)
    result = client.patch(f"/api/mentor/reviews/{evidence['id']}", headers=mentor_headers, json={"status": "approved"})
    assert result.status_code == 200 and result.json()["status"] == "approved"
    assert client.get("/api/roadmap", headers=student_headers).json()[0]["status"] == "completed"


def test_student_can_upload_and_mentor_can_review_and_download_evidence_file(tmp_path, monkeypatch):
    monkeypatch.setenv("EVIDENCE_STORAGE_DIR", str(tmp_path))
    student_token = register("file-evidence-student@example.com")
    student_headers = {"Authorization": f"Bearer {student_token}"}
    catalog = client.get("/api/catalog", headers=student_headers).json()
    client.put("/api/target", headers=student_headers, json={"role_id": catalog["roles"][0]["id"]})
    item = client.post("/api/roadmap/generate", headers=student_headers).json()[0]

    uploaded = client.post(
        "/api/evidence/upload",
        headers=student_headers,
        data={"item_id": str(item["id"]), "note": "My PDF project proof"},
        files={"file": ("../../project-proof.pdf", b"%PDF-1.7\nvalid test PDF content", "application/pdf")},
    )
    assert uploaded.status_code == 201, uploaded.text
    evidence = uploaded.json()
    assert evidence["url"] is None
    assert evidence["status"] == "pending"
    assert evidence["original_filename"] == "project-proof.pdf"
    assert evidence["media_type"] == "application/pdf"
    assert evidence["file_size"] == len(b"%PDF-1.7\nvalid test PDF content")
    assert evidence["file_url"] == f"/evidence/{evidence['id']}/file"
    assert "file_key" not in evidence and "stored_path" not in evidence

    stored_files = [path for path in tmp_path.iterdir() if path.is_file()]
    assert len(stored_files) == 1
    assert stored_files[0].name != "project-proof.pdf"
    assert stored_files[0].read_bytes() == b"%PDF-1.7\nvalid test PDF content"
    assert client.get("/api/evidence/mine", headers=student_headers).json()[0]["file_url"] == evidence["file_url"]

    downloaded = client.get(f"/api{evidence['file_url']}", headers=student_headers)
    assert downloaded.status_code == 200
    assert downloaded.content == b"%PDF-1.7\nvalid test PDF content"
    assert downloaded.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in downloaded.headers["content-disposition"]

    other_student = register("other-file-evidence-student@example.com")
    other_headers = {"Authorization": f"Bearer {other_student}"}
    assert client.get(f"/api{evidence['file_url']}", headers=other_headers).status_code == 404
    cannot_submit_for_other_student = client.post(
        "/api/evidence/upload", headers=other_headers, data={"item_id": str(item["id"])},
        files={"file": ("proof.pdf", b"%PDF-1.4\nproof", "application/pdf")},
    )
    assert cannot_submit_for_other_student.status_code == 404

    with SessionLocal() as db:
        mentor = User(name="File Reviewer", email="file-reviewer@example.com", role="mentor", password_hash="unused")
        db.add(mentor)
        db.commit()
        db.refresh(mentor)
        from app.auth import issue_token
        mentor_headers = {"Authorization": f"Bearer {issue_token(mentor)}"}

    queue_item = next(item for item in client.get("/api/mentor/reviews", headers=mentor_headers).json() if item["id"] == evidence["id"])
    assert queue_item["file_url"] == evidence["file_url"]
    assert client.get(f"/api{evidence['file_url']}", headers=mentor_headers).status_code == 200
    mentor_upload = client.post(
        "/api/evidence/upload", headers=mentor_headers, data={"item_id": str(item["id"])},
        files={"file": ("proof.pdf", b"%PDF-1.4\nproof", "application/pdf")},
    )
    assert mentor_upload.status_code == 403
    reviewed = client.patch(f"/api/mentor/reviews/{evidence['id']}", headers=mentor_headers, json={"status": "approved"})
    assert reviewed.status_code == 200 and reviewed.json()["status"] == "approved"


def test_evidence_file_upload_rejects_unsafe_type_spoofed_content_and_oversize(tmp_path, monkeypatch):
    monkeypatch.setenv("EVIDENCE_STORAGE_DIR", str(tmp_path))
    token = register("unsafe-file-evidence@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    client.put("/api/target", headers=headers, json={"role_id": catalog["roles"][0]["id"]})
    item = client.post("/api/roadmap/generate", headers=headers).json()[0]

    unsupported = client.post(
        "/api/evidence/upload", headers=headers, data={"item_id": str(item["id"])},
        files={"file": ("script.exe", b"MZ executable", "application/octet-stream")},
    )
    assert unsupported.status_code == 415

    spoofed = client.post(
        "/api/evidence/upload", headers=headers, data={"item_id": str(item["id"])},
        files={"file": ("proof.pdf", b"<script>alert(1)</script>", "application/pdf")},
    )
    assert spoofed.status_code == 415

    oversized_content = b"\x89PNG\r\n\x1a\n" + b"x" * (10 * 1024 * 1024)
    oversized = client.post(
        "/api/evidence/upload", headers=headers, data={"item_id": str(item["id"])},
        files={"file": ("large.png", oversized_content, "image/png")},
    )
    assert oversized.status_code == 413
    assert list(tmp_path.iterdir()) == []


def test_duplicate_registration_and_invalid_progress_are_rejected():
    token = register("duplicate@example.com")
    assert client.post("/api/auth/register", json={"name": "Sam", "email": "duplicate@example.com", "password": "student-password-123"}).status_code == 409
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    client.put("/api/target", headers=headers, json={"role_id": catalog["roles"][0]["id"]})
    item = client.post("/api/roadmap/generate", headers=headers).json()[0]
    assert client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "surprise"}).status_code == 422


def test_profile_can_be_updated_without_losing_existing_skills():
    token = register("profile-update@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    skills = client.get("/api/catalog", headers=headers).json()["skills"]
    first, second = skills[0]["id"], skills[1]["id"]
    assert client.put("/api/profile", headers=headers, json={"weekly_hours": 3, "skills": [{"skill_id": first, "score": 20}]}).status_code == 200
    assert client.put("/api/profile", headers=headers, json={"weekly_hours": 8, "skills": [{"skill_id": first, "score": 75}, {"skill_id": second, "score": 40}]}).status_code == 200
    profile = client.get("/api/profile", headers=headers).json()
    assert profile["weekly_hours"] == 8
    assert {skill["skill_id"]: skill["score"] for skill in profile["skills"]} == {first: 75, second: 40}


def test_only_admin_can_add_career_roles():
    student_token = register("role-check@example.com")
    payload = {"name": "Product Designer", "description": "Design accessible products.", "skills": {"HTML & CSS": 25}}
    denied = client.post("/api/admin/roles", headers={"Authorization": f"Bearer {student_token}"}, json=payload)
    assert denied.status_code == 403
    with SessionLocal() as db:
        admin = User(name="Admin", email="admin@example.com", role="admin", password_hash="unused")
        db.add(admin)
        db.commit()
        db.refresh(admin)
        from app.auth import issue_token

        admin_token = issue_token(admin)
    created = client.post("/api/admin/roles", headers={"Authorization": f"Bearer {admin_token}"}, json=payload)
    assert created.status_code == 201
    assert created.json()["name"] == "Product Designer"


def test_mentor_can_view_student_progress_and_review_pending_evidence():
    student_token = register("progress-student@example.com")
    student_headers = {
        "Authorization": f"Bearer {student_token}"
    }

    catalog = client.get(
        "/api/catalog",
        headers=student_headers
    ).json()

    client.put(
        "/api/target",
        headers=student_headers,
        json={"role_id": catalog["roles"][0]["id"]}
    )

    roadmap = client.post(
        "/api/roadmap/generate",
        headers=student_headers
    ).json()

    submitted = client.post(
        "/api/evidence",
        headers=student_headers,
        json={"item_id": roadmap[0]["id"], "url": "https://example.com/progress-proof", "note": "First milestone proof"}
    )
    assert submitted.status_code == 201

    # Create a mentor account
    with SessionLocal() as db:
        mentor = User(
            name="Progress Mentor",
            email="progress-mentor@example.com",
            role="mentor",
            password_hash="unused"
        )
        db.add(mentor)
        db.commit()
        db.refresh(mentor)

        from app.auth import issue_token
        mentor_token = issue_token(mentor)

    mentor_headers = {
        "Authorization": f"Bearer {mentor_token}"
    }

    response = client.get(
        "/api/mentor/progress",
        headers=mentor_headers
    )

    assert response.status_code == 200

    student = next(
        item for item in response.json()
        if item["email"] == "progress-student@example.com"
    )

    assert student["total_milestones"] == len(roadmap)
    assert student["completed_milestones"] == 0
    assert student["in_progress_milestones"] == 1
    assert student["completion_percentage"] == 0
    assert student["milestones"][0]["id"] == roadmap[0]["id"]
    assert student["milestones"][0]["title"] == roadmap[0]["title"]
    assert student["milestones"][0]["status"] == "in_progress"
    assert student["pending_evidence"] == 1
    assert student["pending_reviews"][0]["id"] == submitted.json()["id"]
    assert student["pending_reviews"][0]["url"] == "https://example.com/progress-proof"

    # Approving from the same review endpoint completes the linked milestone.
    reviewed = client.patch(
        f"/api/mentor/reviews/{submitted.json()['id']}",
        headers=mentor_headers,
        json={"status": "approved", "reviewer_note": "Evidence reviewed."}
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["reviewer_note"] == "Evidence reviewed."
    refreshed = client.get("/api/mentor/progress", headers=mentor_headers).json()
    student = next(item for item in refreshed if item["email"] == "progress-student@example.com")
    assert student["completed_milestones"] == 1
    assert student["pending_evidence"] == 0
    assert student["pending_reviews"] == []
    assert next(item for item in student["milestones"] if item["id"] == roadmap[0]["id"])["status"] == "completed"

    # Students must not access mentor progress
    denied = client.get(
        "/api/mentor/progress",
        headers=student_headers
    )
    assert denied.status_code == 403


def test_admin_can_view_student_without_a_roadmap_in_progress_overview():
    register("no-roadmap-yet@example.com")

    with SessionLocal() as db:
        admin = User(name="Progress Admin", email="progress-admin@example.com", role="admin", password_hash="unused")
        db.add(admin)
        db.commit()
        db.refresh(admin)

        from app.auth import issue_token
        admin_token = issue_token(admin)

    response = client.get(
        "/api/mentor/progress",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert response.status_code == 200

    student = next(item for item in response.json() if item["email"] == "no-roadmap-yet@example.com")
    assert student["total_milestones"] == 0
    assert student["completion_percentage"] == 0
    assert student["milestones"] == []
    assert student["pending_evidence"] == 0
def test_student_cannot_select_or_escalate_own_role():
    response = client.post("/api/auth/register", json={"name": "Role Student", "email": "role-payload@example.com", "password": "student-password-123", "role": "admin"})
    assert response.status_code == 201
    token = response.json()["token"]
    assert response.json()["user"]["role"] == "student"
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/me", headers=headers).json()["role"] == "student"
    assert client.patch("/api/admin/users/1/role", headers=headers, json={"role": "admin"}).status_code == 403


def test_admin_user_management_and_self_role_protection():
    create_account("manage-admin@example.com", "admin")
    create_account("manage-student@example.com", "student")
    admin_token = login("manage-admin@example.com", "test-password-123")
    headers = {"Authorization": f"Bearer {admin_token}"}
    users = client.get("/api/admin/users", headers=headers)
    assert users.status_code == 200
    assert all("password_hash" not in item for item in users.json())
    student = next(item for item in users.json() if item["email"] == "manage-student@example.com")
    changed = client.patch(f"/api/admin/users/{student['id']}/role", headers=headers, json={"role": "mentor"})
    assert changed.status_code == 200 and changed.json()["role"] == "mentor"
    assert client.patch(f"/api/admin/users/{student['id']}/role", headers=headers, json={"role": "root"}).status_code == 422
    own = next(item for item in users.json() if item["email"] == "manage-admin@example.com")
    assert client.patch(f"/api/admin/users/{own['id']}/role", headers=headers, json={"role": "student"}).status_code == 403


def test_each_role_authenticates_and_only_receives_permitted_access():
    for role in ("student", "mentor", "admin"):
        email = f"{role}-auth@example.com"
        create_account(email, role)
        token = login(email, "test-password-123")
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/me", headers=headers).json()["role"] == role
        if role == "student":
            assert client.get("/api/profile", headers=headers).status_code == 200
            assert client.get("/api/admin/users", headers=headers).status_code == 403
        elif role == "mentor":
            assert client.get("/api/mentor/reviews", headers=headers).status_code == 200
            assert client.get("/api/admin/users", headers=headers).status_code == 403
        else:
            assert client.get("/api/admin/roles", headers=headers).status_code == 200
            assert client.get("/api/admin/users", headers=headers).status_code == 200


def test_missing_and_invalid_tokens_return_401():
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/profile", headers={"Authorization": "Bearer not-a-valid-token"}).status_code == 401


def test_students_cannot_read_another_students_private_profile_or_roadmap():
    first = register("private-one@example.com")
    second = register("private-two@example.com")
    first_headers = {"Authorization": f"Bearer {first}"}
    second_headers = {"Authorization": f"Bearer {second}"}
    catalog = client.get("/api/catalog", headers=first_headers).json()
    role = catalog["roles"][0]
    client.put("/api/target", headers=first_headers, json={"role_id": role["id"]})
    roadmap = client.post("/api/roadmap/generate", headers=first_headers).json()
    assert roadmap
    assert client.get("/api/profile", headers=second_headers).json()["email"] == "private-two@example.com"
    assert client.get("/api/roadmap", headers=second_headers).json() == []
    assert client.patch(f"/api/roadmap/{roadmap[0]['id']}", headers=second_headers, json={"status": "completed"}).status_code == 404
def learning_resource_payload():
    skills = client.get("/api/catalog").json()["skills"]
    python = next(skill for skill in skills if skill["name"] == "Python")
    return {"title": "Test Python course", "description": "Learn Python basics", "skill_id": python["id"], "url": "https://example.com/python", "resource_type": "Course", "difficulty": "Beginner"}


def token_for_role(role, email):
    with SessionLocal() as db:
        user = User(name=role.title(), email=email, role=role, password_hash="unused")
        db.add(user)
        db.commit()
        db.refresh(user)
        from app.auth import issue_token

        return issue_token(user)


def test_learning_resource_list_get_and_filters():
    resources = client.get("/api/learning-resources")
    assert resources.status_code == 200
    assert resources.json()
    resource = resources.json()[0]
    assert {"title", "description", "skill_id", "skill", "url", "resource_type", "difficulty"} <= resource.keys()
    assert client.get(f"/api/learning-resources/{resource['id']}").json() == resource
    by_skill = client.get("/api/learning-resources", params={"skill_id": resource["skill_id"]}).json()
    assert by_skill and all(item["skill_id"] == resource["skill_id"] for item in by_skill)
    by_type = client.get("/api/learning-resources", params={"resource_type": resource["resource_type"]}).json()
    assert by_type and all(item["resource_type"] == resource["resource_type"] for item in by_type)
    assert client.get("/api/learning-resources", params={"resource_type": "book"}).status_code == 422
    assert client.get("/api/learning-resources/999999").status_code == 404


def test_admin_can_create_update_and_delete_learning_resource():
    headers = {"Authorization": f"Bearer {token_for_role('admin', 'resource-admin@example.com')}"}
    payload = learning_resource_payload()
    created = client.post("/api/learning-resources", headers=headers, json=payload)
    assert created.status_code == 201
    item = created.json()
    assert item["title"] == payload["title"] and item["skill"] == "Python"
    payload.update({"title": "Updated Python tutorial", "resource_type": "Tutorial", "difficulty": "Intermediate"})
    updated = client.put(f"/api/learning-resources/{item['id']}", headers=headers, json=payload)
    assert updated.status_code == 200
    assert updated.json()["title"] == payload["title"]
    assert updated.json()["resource_type"] == "Tutorial"
    assert client.delete(f"/api/learning-resources/{item['id']}", headers=headers).json() == {"deleted": True}
    assert client.get(f"/api/learning-resources/{item['id']}").status_code == 404
    assert client.put(f"/api/learning-resources/{item['id']}", headers=headers, json=payload).status_code == 404
    assert client.delete(f"/api/learning-resources/{item['id']}", headers=headers).status_code == 404


def test_learning_resource_writes_require_admin():
    payload = learning_resource_payload()
    student = {"Authorization": f"Bearer {register('resource-student@example.com')}"}
    resource_id = client.get("/api/learning-resources").json()[0]["id"]
    assert client.post("/api/learning-resources", headers=student, json=payload).status_code == 403
    assert client.put(f"/api/learning-resources/{resource_id}", headers=student, json=payload).status_code == 403
    assert client.delete(f"/api/learning-resources/{resource_id}", headers=student).status_code == 403
    assert client.post("/api/learning-resources", json=payload).status_code == 401


def test_learning_resource_validation_rejects_invalid_type_and_skill():
    headers = {"Authorization": f"Bearer {token_for_role('admin', 'resource-validation-admin@example.com')}"}
    payload = learning_resource_payload()
    invalid_type = {**payload, "resource_type": "Book"}
    assert client.post("/api/learning-resources", headers=headers, json=invalid_type).status_code == 422
    invalid_skill = {**payload, "skill_id": 999999}
    assert client.post("/api/learning-resources", headers=headers, json=invalid_skill).status_code == 422
def analysis_for_profile(email, profile):
    token = register(email)
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    python = next(skill for skill in catalog["skills"] if skill["name"] == "Python")
    role = next(role for role in catalog["roles"] if role["name"] == "AI/ML Engineer")
    response = client.put("/api/profile", headers=headers, json={"weekly_hours": 5, **profile(python["id"])})
    assert response.status_code == 200, response.text
    assert client.put("/api/target", headers=headers, json={"role_id": role["id"]}).status_code == 200
    report = client.get("/api/analysis", headers=headers)
    assert report.status_code == 200, report.text
    return next(gap for gap in report.json()["gaps"] if gap["skill"] == "Python")


def data_analyst_report(email, scores_by_name=None, courses=None, projects=None):
    token = register(email)
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    role = next(role for role in catalog["roles"] if role["name"] == "Data Analyst")
    skill_ids = {skill["name"]: skill["id"] for skill in catalog["skills"]}
    profile = {
        "weekly_hours": 5,
        "skills": [{"skill_id": skill_ids[name], "score": score} for name, score in (scores_by_name or {}).items()],
        "courses": courses or [],
        "projects": projects or [],
    }
    saved = client.put("/api/profile", headers=headers, json=profile)
    assert saved.status_code == 200, saved.text
    selected = client.put("/api/target", headers=headers, json={"role_id": role["id"]})
    assert selected.status_code == 200, selected.text
    response = client.get("/api/analysis", headers=headers)
    assert response.status_code == 200, response.text
    return role, response.json()


def test_data_analyst_selection_is_reflected_in_analysis_report():
    role, report = data_analyst_report("data-analyst-target@example.com")

    assert report["role"]["id"] == role["id"]
    assert report["role"]["name"] == "Data Analyst"


def test_data_analyst_sql_comparison_uses_declared_score_without_matching_evidence():
    _, report = data_analyst_report(
        "sql-gap-comparison@example.com",
        scores_by_name={"SQL": 30},
    )

    sql = next(item for item in report["gaps"] if item["skill"] == "SQL")
    assert sql["current"] == 30
    assert sql["required"] == 65
    assert sql["gap"] == 35


def test_data_analyst_gaps_are_ranked_by_priority_gap_then_skill_name():
    _, report = data_analyst_report("data-analyst-gap-order@example.com")

    # With no evidence, SQL has the largest gap; Data Visualisation and Python
    # tie on priority and gap, so the skill-name tie-break puts it first.
    assert [item["skill"] for item in report["gaps"]] == [
        "SQL",
        "Statistics",
        "Data Visualisation",
        "Python",
        "Git",
    ]
    ranking_keys = [(-item["priority"], -item["gap"], item["skill"]) for item in report["gaps"]]
    assert ranking_keys == sorted(ranking_keys)


def test_data_analyst_report_entries_include_valid_comparison_fields():
    _, report = data_analyst_report(
        "data-analyst-report-fields@example.com",
        scores_by_name={"SQL": 30, "Python": 75},
    )

    assert report["gaps"]
    for item in report["gaps"]:
        assert {"current", "required", "gap"} <= item.keys()
        assert 0 <= item["current"] <= 100
        assert 0 <= item["required"] <= 100
        assert 0 <= item["gap"] <= 100
        assert item["gap"] == max(0, item["required"] - item["current"])


def test_completely_empty_profile_still_generates_zero_proficiency_report():
    _, report = data_analyst_report("empty-data-analyst-profile@example.com")

    assert report["gaps"]
    for item in report["gaps"]:
        assert item["current"] == 0
        assert item["gap"] == item["required"]


def test_proficiency_score_uses_weighted_declared_course_and_project_evidence():
    gap = analysis_for_profile(
        "weighted-score@example.com",
        lambda skill_id: {
            "skills": [{"skill_id": skill_id, "score": 40}],
            "courses": [
                {"title": "Python course", "skills": [" python "], "performance_score": 80},
                {"title": "Python class", "skills": ["Python"]},
            ],
            "projects": [{"title": "Python app", "skills": ["PYTHON"], "performance_score": 90}],
        },
    )
    # Course mean is (80 + default 50) / 2 = 65; total = 40*.40 + 65*.25 + 90*.35.
    assert gap["current"] == 64
    assert gap["course_count"] == 2
    assert gap["project_count"] == 1


def test_proficiency_score_redistributes_weights_when_evidence_categories_are_missing():
    declared_and_course = analysis_for_profile(
        "course-only-score@example.com",
        lambda skill_id: {
            "skills": [{"skill_id": skill_id, "score": 20}],
            "courses": [{"title": "Python course", "skills": ["Python"], "performance_score": 60}],
        },
    )
    assert declared_and_course["current"] == 35  # (20*.40 + 60*.25) / (.40 + .25)

    declared_and_project = analysis_for_profile(
        "project-only-score@example.com",
        lambda skill_id: {
            "skills": [{"skill_id": skill_id, "score": 20}],
            "projects": [{"title": "Python project", "skills": ["Python"], "performance_score": 100}],
        },
    )
    assert declared_and_project["current"] == 57  # (20*.40 + 100*.35) / (.40 + .35)


def test_proficiency_score_handles_unknown_tags_and_no_evidence():
    declared = analysis_for_profile(
        "unknown-tag-score@example.com",
        lambda skill_id: {
            "skills": [{"skill_id": skill_id, "score": 100}],
            "courses": [{"title": "Unmapped course", "skills": ["not in taxonomy"], "performance_score": 100}],
        },
    )
    assert declared["current"] == 100

    empty = analysis_for_profile(
        "empty-score@example.com",
        lambda skill_id: {
            "skills": [],
            "courses": [{"title": "Unmapped course", "skills": ["not in taxonomy"]}],
            "projects": [],
        },
    )
    assert empty["current"] == 0
    assert 0 <= empty["current"] <= 100


def setup_issue9_student(email):
    token = register(email)
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    role = next(role for role in catalog["roles"] if role["name"] == "Data Analyst")
    skill_ids = {skill["name"]: skill["id"] for skill in catalog["skills"]}
    client.put("/api/target", headers=headers, json={"role_id": role["id"]})
    return headers, skill_ids


def test_profile_update_recalculates_existing_roadmap():
    headers, skill_ids = setup_issue9_student("issue9-profile-recalc@example.com")
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    sql = next(item for item in roadmap if item["skill"] == "SQL")
    updated = client.put("/api/profile", headers=headers, json={
        "weekly_hours": 5,
        "skills": [{"skill_id": skill_ids["SQL"], "score": 60}],
    })
    assert updated.status_code == 200
    report = client.get("/api/analysis", headers=headers).json()
    assert next(gap for gap in report["gaps"] if gap["skill"] == "SQL")["current"] == 60
    refreshed = client.get("/api/roadmap", headers=headers).json()
    refreshed_sql = next(item for item in refreshed if item["skill"] == "SQL")
    assert refreshed_sql["reason"].startswith("Your SQL proficiency is 60/100")
    assert "Data Analyst" in refreshed_sql["reason"]
    assert refreshed_sql["resource_title"] in refreshed_sql["reason"]
    assert refreshed_sql["id"] == sql["id"]


def test_roadmap_uses_skill_catalog_resources_and_gap_priority():
    headers, _ = setup_issue9_student("issue6-catalog-roadmap@example.com")
    report = client.get("/api/analysis", headers=headers).json()
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    expected_skills = [gap["skill_id"] for gap in report["gaps"] if gap["gap"] > 0]
    assert [item["skill_id"] for item in roadmap] == expected_skills
    with SessionLocal() as db:
        for item in roadmap:
            resource = db.scalar(select(LearningResource).where(LearningResource.skill_id == item["skill_id"], LearningResource.url == item["resource_url"]))
            assert resource is not None
            assert item["resource_title"] == resource.title
            assert item["resource_difficulty"] == resource.difficulty
    assert all(item["project"] and item["reason"] for item in roadmap)


def test_roadmap_matches_catalog_difficulty_and_preserves_completed_milestone():
    headers = {"Authorization": f"Bearer {register('issue6-difficulty@example.com')}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    role = next(role for role in catalog["roles"] if role["name"] == "Full-Stack Developer")
    javascript = next(skill for skill in catalog["skills"] if skill["name"] == "JavaScript")
    profile = client.put("/api/profile", headers=headers, json={
        "weekly_hours": 4,
        "skills": [{"skill_id": javascript["id"], "score": 20}],
        "courses": [{"title": "JavaScript Foundations", "skills": ["JavaScript"], "performance_score": 80}],
        "projects": [{"title": "Interactive Quiz", "skills": ["JavaScript"], "performance_score": 40}],
    })
    assert profile.status_code == 200
    with SessionLocal() as db:
        skill = db.get(Skill, javascript["id"])
        db.add_all([
            LearningResource(title="Intermediate JavaScript Practice", description="Build with language fundamentals.", skill_id=skill.id, url="https://example.com/javascript-intermediate", resource_type="Course", difficulty="Intermediate"),
            LearningResource(title="Advanced JavaScript Reference", description="Explore advanced language features.", skill_id=skill.id, url="https://example.com/javascript-advanced", resource_type="Tutorial", difficulty="Advanced"),
        ])
        db.commit()
    assert client.put("/api/target", headers=headers, json={"role_id": role["id"]}).status_code == 200
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    item = next(step for step in roadmap if step["skill_id"] == javascript["id"])
    assert item["resource_title"] == "Intermediate JavaScript Practice"
    assert item["resource_difficulty"] == "Intermediate"
    assert "42/100" in item["reason"]
    assert "gap of 18 points" in item["reason"]
    assert "Full-Stack Developer" in item["reason"]
    assert "Intermediate JavaScript Practice (intermediate course) was selected" in item["reason"]
    assert "1 related course(s)" in item["reason"]
    assert "1 related project(s)" in item["reason"]
    assert "60/100" in item["reason"]
    assert "interactive quiz" in item["reason"]

    completed = client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "completed"}).json()
    assert completed["status"] == "completed"
    original_url = completed["resource_url"]
    with SessionLocal() as db:
        selected_resource = db.scalar(select(LearningResource).where(LearningResource.url == original_url))
        selected_resource.url = "https://example.com/replaced-catalog-entry"
        db.commit()
    regenerated = client.post("/api/roadmap/generate", headers=headers).json()
    preserved = next(step for step in regenerated if step["id"] == item["id"])
    assert preserved["status"] == "completed"
    assert preserved["resource_url"] == original_url


def test_completion_updates_score_once_and_resequences_incomplete_items():
    headers, _ = setup_issue9_student("issue9-completion-score@example.com")
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    completed = roadmap[0]
    before = client.get("/api/analysis", headers=headers).json()
    result = client.patch(f"/api/roadmap/{completed['id']}", headers=headers, json={"status": "completed", "performance_score": 90})
    assert result.status_code == 200
    score = result.json()["updated_skill_score"]
    assert score == 9
    after = client.get("/api/analysis", headers=headers).json()
    assert next(gap for gap in after["gaps"] if gap["skill_id"] == completed["skill_id"])["current"] > next(gap for gap in before["gaps"] if gap["skill_id"] == completed["skill_id"])["current"]
    repeated = client.patch(f"/api/roadmap/{completed['id']}", headers=headers, json={"status": "completed", "performance_score": 90})
    assert repeated.json()["updated_skill_score"] == score
    refreshed = client.get("/api/roadmap", headers=headers).json()
    assert next(item for item in refreshed if item["id"] == completed["id"])["status"] == "completed"
    pending_items = [item for item in refreshed if item["status"] != "completed"]
    ranked_ids = [gap["skill_id"] for gap in after["gaps"] if gap["gap"] > 0 and any(item["skill_id"] == gap["skill_id"] for item in pending_items)]
    assert [item["skill_id"] for item in pending_items] == ranked_ids


def test_only_approved_evidence_updates_score_and_approval_is_idempotent():
    headers, _ = setup_issue9_student("issue9-evidence-score@example.com")
    item = client.post("/api/roadmap/generate", headers=headers).json()[0]
    evidence = client.post("/api/evidence", headers=headers, json={"item_id": item["id"], "url": "https://example.com/proof"}).json()
    with SessionLocal() as db:
        student = db.scalar(select(User).where(User.email == "issue9-evidence-score@example.com"))
        assert db.scalar(select(UserSkill.score).where(UserSkill.user_id == student.id, UserSkill.skill_id == item["skill_id"])) is None
        mentor = User(name="Issue9 Mentor", email="issue9-mentor@example.com", role="mentor", password_hash="unused")
        db.add(mentor)
        db.commit()
        db.refresh(mentor)
        from app.auth import issue_token
        mentor_headers = {"Authorization": f"Bearer {issue_token(mentor)}"}
    assert client.patch(f"/api/mentor/reviews/{evidence['id']}", headers=mentor_headers, json={"status": "rejected"}).status_code == 200
    with SessionLocal() as db:
        student = db.scalar(select(User).where(User.email == "issue9-evidence-score@example.com"))
        assert db.scalar(select(UserSkill.score).where(UserSkill.user_id == student.id, UserSkill.skill_id == item["skill_id"])) is None
    approved = client.patch(f"/api/mentor/reviews/{evidence['id']}", headers=mentor_headers, json={"status": "approved"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    with SessionLocal() as db:
        student = db.scalar(select(User).where(User.email == "issue9-evidence-score@example.com"))
        stored_score = db.scalar(select(UserSkill.score).where(UserSkill.user_id == student.id, UserSkill.skill_id == item["skill_id"]))
        assert stored_score == 8
    client.patch(f"/api/mentor/reviews/{evidence['id']}", headers=mentor_headers, json={"status": "approved"})
    with SessionLocal() as db:
        student = db.scalar(select(User).where(User.email == "issue9-evidence-score@example.com"))
        assert db.scalar(select(UserSkill.score).where(UserSkill.user_id == student.id, UserSkill.skill_id == item["skill_id"])) == stored_score
    refreshed = client.get("/api/roadmap", headers=headers).json()
    completed_item = next(roadmap_item for roadmap_item in refreshed if roadmap_item["id"] == item["id"])
    assert completed_item["status"] == "completed"


def test_deadline_alerts_are_timezone_aware_and_not_duplicated():
    token = register("deadline-alerts@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    client.put("/api/target", headers=headers, json={"role_id": catalog["roles"][0]["id"]})
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    item = roadmap[0]

    deadline_utc = datetime.now(timezone.utc) + timedelta(hours=12)
    local_offset = timezone(timedelta(hours=5, minutes=30))
    local_deadline = deadline_utc.astimezone(local_offset)
    saved = client.patch(
        f"/api/roadmap/{item['id']}/deadline",
        headers=headers,
        json={"due_at": local_deadline.isoformat()},
    )
    assert saved.status_code == 200
    returned_deadline = datetime.fromisoformat(saved.json()["due_at"].replace("Z", "+00:00"))
    assert returned_deadline == deadline_utc

    naive = client.patch(
        f"/api/roadmap/{item['id']}/deadline",
        headers=headers,
        json={"due_at": "2030-01-01T10:00:00"},
    )
    assert naive.status_code == 422

    from app.reminders import sweep_due_alerts
    sweep_due_alerts()
    first = client.get("/api/alerts", headers=headers).json()
    repeated = client.get("/api/alerts", headers=headers).json()
    due_soon = [alert for alert in first if alert["kind"] == "deadline_soon"]
    assert len(due_soon) == 1
    assert [alert["id"] for alert in repeated if alert["kind"] == "deadline_soon"] == [due_soon[0]["id"]]

    marked_read = client.patch(f"/api/alerts/{due_soon[0]['id']}/read", headers=headers)
    assert marked_read.status_code == 200
    assert marked_read.json()["read_at"] is not None

    overdue_deadline = datetime.now(timezone.utc) - timedelta(hours=1)
    client.patch(
        f"/api/roadmap/{item['id']}/deadline",
        headers=headers,
        json={"due_at": overdue_deadline.isoformat()},
    )
    overdue = client.get("/api/alerts", headers=headers).json()
    overdue_alerts = [alert for alert in overdue if alert["kind"] == "deadline_overdue"]
    assert len(overdue_alerts) == 1
    again = client.get("/api/alerts", headers=headers).json()
    assert [alert["id"] for alert in again if alert["kind"] == "deadline_overdue"] == [overdue_alerts[0]["id"]]

    cleared = client.patch(
        f"/api/roadmap/{item['id']}/deadline",
        headers=headers,
        json={"due_at": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["due_at"] is None
    assert client.get("/api/alerts", headers=headers).json() == []


def test_milestone_progress_alerts_fire_at_thresholds_once():
    token = register("milestone-alerts@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    role = next(role for role in catalog["roles"] if role["name"] == "Full-Stack Developer")
    client.put("/api/target", headers=headers, json={"role_id": role["id"]})
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()
    assert len(roadmap) >= 4

    for item in roadmap[:2]:
        response = client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "completed"})
        assert response.status_code == 200

    alerts = client.get("/api/alerts", headers=headers).json()
    progress = [alert for alert in alerts if alert["kind"] == "milestone_progress"]
    assert [alert["threshold"] for alert in progress] == [25]
    first_ids = [alert["id"] for alert in progress]

    # Repeating a completed update and polling alerts must not duplicate the alert.
    client.patch(f"/api/roadmap/{roadmap[0]['id']}", headers=headers, json={"status": "completed"})
    again = client.get("/api/alerts", headers=headers).json()
    assert [alert["id"] for alert in again if alert["kind"] == "milestone_progress"] == first_ids

    for item in roadmap[2:4]:
        response = client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "completed"})
        assert response.status_code == 200
    crossed_half = client.get("/api/alerts", headers=headers).json()
    thresholds = {alert["threshold"] for alert in crossed_half if alert["kind"] == "milestone_progress"}
    assert thresholds == {25, 50}

    for item in roadmap[4:6]:
        response = client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "completed"})
        assert response.status_code == 200
    crossed_three_quarters = client.get("/api/alerts", headers=headers).json()
    thresholds = {alert["threshold"] for alert in crossed_three_quarters if alert["kind"] == "milestone_progress"}
    assert thresholds == {25, 50, 75}

    final = client.patch(f"/api/roadmap/{roadmap[6]['id']}", headers=headers, json={"status": "completed"})
    assert final.status_code == 200
    completed = client.get("/api/alerts", headers=headers).json()
    thresholds = {alert["threshold"] for alert in completed if alert["kind"] == "milestone_progress"}
    assert thresholds == {25, 50, 75, 100}


def test_configured_email_delivery_sends_a_milestone_alert_once(monkeypatch):
    from app import reminders

    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            self.host = host

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def starttls(self):
            pass

        def send_message(self, message):
            sent_messages.append(message)

    monkeypatch.setenv("SMTP_HOST", "mail.example.test")
    monkeypatch.setenv("SMTP_FROM", "pathfinder@example.test")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    monkeypatch.setattr(reminders.smtplib, "SMTP", FakeSMTP)

    token = register("milestone-email@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    catalog = client.get("/api/catalog", headers=headers).json()
    role = next(role for role in catalog["roles"] if role["name"] == "Full-Stack Developer")
    client.put("/api/target", headers=headers, json={"role_id": role["id"]})
    roadmap = client.post("/api/roadmap/generate", headers=headers).json()

    for item in roadmap[:2]:
        response = client.patch(f"/api/roadmap/{item['id']}", headers=headers, json={"status": "completed"})
        assert response.status_code == 200

    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "milestone-email@example.com"
    assert "25% roadmap milestone" in sent_messages[0]["Subject"]

    client.patch(f"/api/roadmap/{roadmap[0]['id']}", headers=headers, json={"status": "completed"})
    client.get("/api/alerts", headers=headers)
    assert len(sent_messages) == 1
