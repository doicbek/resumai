"""Format structured skills for LLM prompts."""

from __future__ import annotations

from resume_pipeline.skills.parser import SkillSection


def format_skills_for_prompt(sections: list[SkillSection]) -> str:
    """Render structured skills into a well-formatted string for LLM consumption.

    Output uses ## headers, [proficiency] tags, and — evidence separators
    so the LLM can clearly see skill categories and expertise levels.
    """
    if not sections:
        return ""

    parts: list[str] = []
    for section in sections:
        if not section.skills:
            continue
        parts.append(f"## {section.heading}")
        for skill in section.skills:
            line = f"- {skill.name}"
            if skill.proficiency:
                line += f" [{skill.proficiency}]"
            if skill.evidence:
                line += f" — {skill.evidence}"
            parts.append(line)
        parts.append("")  # blank line between sections

    return "\n".join(parts).strip()
