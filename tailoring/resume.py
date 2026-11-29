"""Read a resume written in simple markdown into skills and numbered bullets.

Format (see data/private/resume.md):
    ## Skills
    - Category: item, item, item
    ## Project: Name | Tech
    - bullet text
"""

from dataclasses import dataclass, field


@dataclass
class Bullet:
    bullet_id: str  # "B1", "B2", ...
    section: str
    text: str


@dataclass
class Resume:
    skills: dict[str, list[str]] = field(default_factory=dict)  # category -> items
    bullets: list[Bullet] = field(default_factory=list)
    raw: str = ""

    @property
    def all_skills(self) -> list[str]:
        return [item for items in self.skills.values() for item in items]


def parse_resume(markdown: str) -> Resume:
    resume = Resume(raw=markdown)
    section = ""
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            section = stripped[3:].strip()
        elif stripped.startswith("- ") and section:
            text = stripped[2:].strip()
            if section.lower() == "skills" and ":" in text:
                category, items = text.split(":", 1)
                resume.skills[category.strip()] = [
                    item.strip() for item in items.split(",") if item.strip()
                ]
            elif section.lower() != "skills":
                resume.bullets.append(Bullet(f"B{len(resume.bullets) + 1}", section, text))
    return resume
