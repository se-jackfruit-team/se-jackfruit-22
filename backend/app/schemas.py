import re
from typing import Literal
from datetime import datetime, timezone

from pydantic import BaseModel, Field, HttpUrl, field_validator


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str):
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=72)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str):
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class SkillScoreIn(BaseModel):
    skill_id: int
    score: int = Field(ge=0, le=100)


class ExperienceIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    details: str = Field(default="", max_length=2000)
    skills: list[str] = Field(default_factory=list, max_length=20)
    performance_score: int | None = Field(default=None, ge=0, le=100)


class ProfileIn(BaseModel):
    weekly_hours: int = Field(ge=1, le=40)
    skills: list[SkillScoreIn]
    courses: list[ExperienceIn] = Field(default_factory=list, max_length=30)
    projects: list[ExperienceIn] = Field(default_factory=list, max_length=30)


class TargetIn(BaseModel):
    role_id: int


class StatusIn(BaseModel):
    status: str
    performance_score: int | None = Field(default=None, ge=0, le=100)


class DeadlineIn(BaseModel):
    due_at: datetime | None

    @field_validator("due_at")
    @classmethod
    def normalize_deadline(cls, value: datetime | None):
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Deadline must include a timezone offset")
        return value.astimezone(timezone.utc)


class EvidenceIn(BaseModel):
    item_id: int
    url: HttpUrl
    note: str = Field(default="", max_length=1000)


class ReviewIn(BaseModel):
    status: str
    reviewer_note: str = Field(default="", max_length=1000)


class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=1, max_length=1000)
    skills: dict[str, int]


class UserRoleIn(BaseModel):
    role: Literal["student", "mentor", "admin"]
RESOURCE_TYPES = {"Course", "Tutorial", "Video", "Certification"}
RESOURCE_DIFFICULTIES = {"Beginner", "Intermediate", "Advanced"}


class LearningResourceIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    skill_id: int
    url: HttpUrl
    resource_type: str
    difficulty: str

    @field_validator("resource_type")
    @classmethod
    def validate_resource_type(cls, value: str):
        if value not in RESOURCE_TYPES:
            raise ValueError("Type must be Course, Tutorial, Video, or Certification")
        return value

    @field_validator("difficulty")
    @classmethod
    def validate_difficulty(cls, value: str):
        if value not in RESOURCE_DIFFICULTIES:
            raise ValueError("Difficulty must be Beginner, Intermediate, or Advanced")
        return value
