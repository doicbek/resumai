"""Pydantic models for job requirements, resume diff, and validation."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class JobRequirements(BaseModel):
    """Structured requirements extracted from a job posting."""

    model_config = ConfigDict(extra="forbid")

    role: str
    company: str
    seniority: str
    must_have_skills: list[str]
    nice_to_have_skills: list[str]
    responsibilities: list[str]
    keywords: list[str]
    domain: str


class ModifyBullet(BaseModel):
    """A single bullet modification: original text, rewrite, and optional reason."""

    model_config = ConfigDict(extra="forbid")

    original: str
    rewrite: str  # May contain **text** for bold
    reason: str = ""  # Optional: LLM may omit it


class ReorderBullet(BaseModel):
    """Instruction to move a bullet up or down."""

    model_config = ConfigDict(extra="forbid")

    bullet: str
    direction: Literal["up", "down"]


class ResumeDiff(BaseModel):
    """Structured diff: what to add, modify, delete, reorder. No fabricated content."""

    model_config = ConfigDict(extra="ignore")  # ignore extra keys from LLM (e.g. add_content)

    add_keywords: list[str] = []
    modify_bullets: list[ModifyBullet] = []
    delete_bullets: list[str] = []
    reorder_bullets: list[ReorderBullet] = []


class ValidationResult(BaseModel):
    """Result of safety audit: whether the diff is safe and any issues."""

    model_config = ConfigDict(extra="forbid")

    safe: bool
    issues: list[str] = []


class IntroBoldPhrases(BaseModel):
    """Phrases to bold in the intro section only (from keyword highlight LLM)."""

    model_config = ConfigDict(extra="forbid")

    phrases: list[str] = []


class DiffSummaryResult(BaseModel):
    """Human-readable 1-2 sentence summary of resume changes."""

    model_config = ConfigDict(extra="forbid")

    summary: str


class CritiqueResult(BaseModel):
    """Hiring-manager-style critique of the resume given the job description."""

    model_config = ConfigDict(extra="forbid")

    critique: str
