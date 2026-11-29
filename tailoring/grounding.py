"""The grounding check: plain code that catches anything the LLM added.

The LLM may rephrase and reorder. It may not add skills, tools, or numbers that
aren't already in the resume. Anything it adds is rejected and reported.
"""

import re

WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
# Words like "PyTorch", "AWS", "C++", "Node.js", "K8s": capitalised mid-sentence,
# all-caps, or containing digits/symbols. These look like skills or tools.
SKILL_LIKE = re.compile(r"^(?:[A-Z][a-z0-9]*[A-Z0-9].*|[A-Z]{2,}.*|.*[+#.\d].*)$")
# Ordinary words that job postings often capitalise ("ML Engineer", "Our Team").
# A capital letter alone doesn't make these a skill.
COMMON_WORDS = {
    "engineer", "engineering", "developer", "scientist", "manager", "lead", "senior",
    "staff", "principal", "intern", "team", "role", "you", "we", "our", "your", "the",
    "and", "with", "experience", "skill", "work", "product", "data", "software",
    "machine", "learning", "platform", "systems", "system", "solution", "india",
}  # fmt: skip


def normalize(word: str) -> str:
    """Lowercase and drop a plural 's', so "Agents" and "agent" count as the same word."""
    word = word.lower().rstrip(".")
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def vocabulary(text: str) -> set[str]:
    return {normalize(w) for w in WORD.findall(text)}


def skill_terms(job_text: str) -> set[str]:
    """Skill-looking terms in a job posting, e.g. {"pytorch", "aws", "kubernetes"}."""
    terms = set()
    for line in job_text.splitlines():
        words = WORD.findall(line)
        for position, word in enumerate(words):
            key = normalize(word)
            capitalised = position > 0 and word[0].isupper() and len(word) > 1
            if SKILL_LIKE.match(word) or (capitalised and key not in COMMON_WORDS):
                terms.add(key)
    return terms


def new_numbers(original: str, rewritten: str) -> list[str]:
    known = set(NUMBER.findall(original))
    return [n for n in NUMBER.findall(rewritten) if n not in known]


def added_terms(rewritten: str, resume_text: str, job_text: str = "") -> list[str]:
    """Tool- or skill-like words the resume never mentions.

    Catches words copied from the job posting AND words the model invented, because
    either way they claim something the candidate never said.
    """
    resume_words = vocabulary(resume_text)
    suspicious = skill_terms(rewritten) | skill_terms(job_text)
    found = []
    for word in WORD.findall(rewritten):
        key = normalize(word)
        if key in suspicious and key not in resume_words and word not in found:
            found.append(word)
    return found


def problems_with(original: str, rewritten: str, resume_text: str, job_text: str) -> list[str]:
    """Why a rewritten line can't be trusted. Empty list = grounded, safe to use."""
    problems = [f"adds the number {n}" for n in new_numbers(original, rewritten)]
    problems += [
        f"adds '{term}', which your resume doesn't mention"
        for term in added_terms(rewritten, resume_text, job_text)
    ]
    return problems
