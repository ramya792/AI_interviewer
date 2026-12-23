from pydantic import BaseModel, Field


class CandidateCreate(BaseModel):
    candidate_name: str = Field(min_length=2, max_length=80)
    consent: bool


class RoleUpdate(BaseModel):
    target_role: str = Field(min_length=2, max_length=100)


class ProfileUpdate(BaseModel):
    skills: list[str] = []
    education: list[str] = []
    experience: list[str] = []
    projects: list[dict] = []
    interview_topics: list[str] = []
    uncertain_fields: list[str] = []


class ModeUpdate(BaseModel):
    mode: str = Field(pattern="^(text|video)$")
    avatar_id: str | None = Field(default=None, min_length=1, max_length=100)


class AnswerSubmit(BaseModel):
    answer: str = Field(min_length=1)
    source: str = Field(pattern="^(text|spoken)$", default="text")
    idempotency_key: str = Field(min_length=1)


