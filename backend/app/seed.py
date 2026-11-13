from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CareerRole, LearningResource, RoleSkill, Skill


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
    resources = [
        ("Python Tutorial", "Official introduction to Python syntax and core concepts.", "Python", "https://docs.python.org/3/tutorial/", "Tutorial", "Beginner"),
        ("JavaScript Guide", "A practical guide to the JavaScript language.", "JavaScript", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide", "Tutorial", "Beginner"),
        ("HTML and CSS Fundamentals", "Learn the foundations of web markup and styling.", "HTML & CSS", "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Styling_basics", "Tutorial", "Beginner"),
        ("SQLBolt Lessons", "Interactive lessons for learning SQL queries.", "SQL", "https://sqlbolt.com/", "Course", "Beginner"),
        ("Python for Beginners", "A beginner-friendly video introduction to Python programming.", "Python", "https://www.youtube.com/watch?v=rfscVS0vtbw", "Video", "Beginner"),
        ("React Learn", "Official React learning materials and interactive examples.", "React", "https://react.dev/learn", "Course", "Beginner"),
        ("Git Tutorial", "Learn the core Git workflow from the official documentation.", "Git", "https://git-scm.com/docs/gittutorial", "Tutorial", "Beginner"),
        ("FastAPI Tutorial", "Build APIs with request validation and database integration.", "APIs", "https://fastapi.tiangolo.com/tutorial/", "Tutorial", "Intermediate"),
        ("Statistics and Probability", "Review statistics concepts with guided lessons.", "Statistics", "https://www.khanacademy.org/math/statistics-probability", "Course", "Beginner"),
        ("Matplotlib Tutorials", "Create charts and visualizations with Matplotlib.", "Data Visualisation", "https://matplotlib.org/stable/tutorials/", "Tutorial", "Beginner"),
        ("Machine Learning with Python", "Scikit-learn documentation tutorials for machine learning.", "Machine Learning", "https://scikit-learn.org/stable/tutorial/", "Tutorial", "Intermediate"),
        ("PCEP Certification", "Entry-level Python certification information and preparation.", "Python", "https://pythoninstitute.org/pcep", "Certification", "Beginner"),
    ]
    for title, description, skill_name, url, resource_type, difficulty in resources:
        skill = db.scalar(select(Skill).where(Skill.name == skill_name))
        if skill and not db.scalar(select(LearningResource).where(LearningResource.title == title)):
            db.add(LearningResource(title=title, description=description, skill_id=skill.id, url=url, resource_type=resource_type, difficulty=difficulty))
    db.commit()
