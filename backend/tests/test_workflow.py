import os
os.environ["DATABASE_URL"] = "sqlite:///./test_upskill.db"
os.environ["SECRET_KEY"] = "test-secret-that-is-long-and-only-used-for-tests"

from fastapi.testclient import TestClient
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import User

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
