"""Parse markdown-formatted skills files into structured data."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class SkillEntry:
    name: str
    proficiency: str | None = None
    evidence: str | None = None


@dataclass
class SkillSection:
    heading: str
    skills: list[SkillEntry] = field(default_factory=list)


# Matches: - Name (proficiency): evidence
# Groups: 1=name, 2=proficiency (optional), 3=evidence (optional)
_BULLET_RE = re.compile(
    r"^-\s+"                        # bullet prefix
    r"(.+?)"                        # name (non-greedy)
    r"(?:\s*\(([^)]+)\))?"          # optional (proficiency)
    r"(?:\s*:\s*(.+))?"             # optional : evidence
    r"$"
)


def parse_skills_file(text: str) -> list[SkillSection]:
    """Parse a skills file into structured sections.

    Supports two formats:
    1. Markdown with # headers and bullet items
    2. Flat bullet list (backward compat) → single "General" section
    """
    if not text or not text.strip():
        return []

    lines = text.strip().split("\n")
    sections: list[SkillSection] = []
    current_section: SkillSection | None = None

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Header line
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            if heading:
                current_section = SkillSection(heading=heading)
                sections.append(current_section)
            continue

        # Bullet line
        if stripped.startswith("- "):
            if current_section is None:
                current_section = SkillSection(heading="General")
                sections.append(current_section)

            m = _BULLET_RE.match(stripped)
            if m:
                name = m.group(1).strip()
                proficiency = m.group(2).strip() if m.group(2) else None
                evidence = m.group(3).strip() if m.group(3) else None
                current_section.skills.append(
                    SkillEntry(name=name, proficiency=proficiency, evidence=evidence)
                )
            else:
                # Fallback: treat entire bullet text as name
                current_section.skills.append(SkillEntry(name=stripped[2:].strip()))

    return sections
