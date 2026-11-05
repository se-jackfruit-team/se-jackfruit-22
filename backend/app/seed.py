from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CareerRole, RoleSkill, Skill


CATALOG = {
    "Full-Stack Developer": {
        "description": "Build and ship complete web applications, from interfaces to APIs and data storage.",
        "skills": {"HTML & CSS": 35, "JavaScript": 60, "React": 55, "Python": 45, "APIs": 50, "SQL": 45, "Git": 35},
    },
    "Data Analyst": {
        "description": "Turn data into clear findings with SQL, Python, and data visualisation.",
        "skills": {"SQL": 65, "Python": 50, "Statistics": 55, "Data Visualisation": 50, "Git": 25},
    },
    "AI/ML Engineer": {
        "description": "Develop machine learning applications using Python, data, and model evaluation.",
        "skills": {"Python": 70, "Statistics": 55, "Machine Learning": 65, "SQL": 35, "Git": 35},
    },
}


def seed_catalog(db: Session):
    for role_name, definition in CATALOG.items():
        role = db.scalar(select(CareerRole).where(CareerRole.name == role_name))
        if not role:
            role = CareerRole(name=role_name, description=definition["description"])
            db.add(role)
            db.flush()
        for skill_name, score in definition["skills"].items():
            skill = db.scalar(select(Skill).where(Skill.name == skill_name))
            if not skill:
                skill = Skill(name=skill_name)
                db.add(skill)
                db.flush()
            link = db.scalar(select(RoleSkill).where(RoleSkill.role_id == role.id, RoleSkill.skill_id == skill.id))
            if not link:
                db.add(RoleSkill(role_id=role.id, skill_id=skill.id, required_score=score))
    db.commit()
