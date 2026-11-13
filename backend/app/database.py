import os

from sqlalchemy import DateTime, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./upskill.db")
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def upgrade_schema():
    """Apply small, idempotent schema additions for existing local databases."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "roadmap_items" in tables:
        columns = {column["name"] for column in inspector.get_columns("roadmap_items")}
        if "due_at" not in columns:
            column_type = DateTime(timezone=True).compile(dialect=engine.dialect)
            with engine.begin() as connection:
                connection.execute(text(f"ALTER TABLE roadmap_items ADD COLUMN due_at {column_type}"))

    if "evidence" in tables:
        columns = {column["name"] for column in inspector.get_columns("evidence")}
        additions = {
            "file_key": "VARCHAR(80)",
            "original_filename": "VARCHAR(160)",
            "media_type": "VARCHAR(100)",
            "file_size": "INTEGER",
        }
        with engine.begin() as connection:
            for name, column_type in additions.items():
                if name not in columns:
                    connection.execute(text(f"ALTER TABLE evidence ADD COLUMN {name} {column_type}"))
