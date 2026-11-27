"""Core validator for SKILL.md frontmatter, token budgets, and relative links."""
import math
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL)


@dataclass
class ValidationIssue:
    severity: str
    code: str
    message: str
    line: Optional[int] = None


@dataclass
class ValidationReport:
    valid: bool
    skill_name: Optional[str]
    frontmatter: Dict[str, str]
    estimated_tokens: int
    body_lines: int
    links_checked: int
    issues: List[ValidationIssue] = field(default_factory=list)


def estimate_tokens(text: str) -> int:
    """Estimates LLM token count using word/punctuation and char heuristics."""
    if not text:
        return 0
    chunks = re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", text)
    char_est = math.ceil(len(text) / 4.0)
    return max(len(chunks), char_est)


def parse_frontmatter(content: str) -> Tuple[Dict[str, str], str, List[ValidationIssue]]:
    """Extracts flat or multi-line YAML frontmatter key-value pairs and body text."""
    issues: List[ValidationIssue] = []
    match = FRONTMATTER_RE.match(content)
    if not match:
        issues.append(ValidationIssue("error", "MISSING_FRONTMATTER", "SKILL.md must begin with a YAML --- frontmatter block", 1))
        return {}, content, issues

    raw_yaml = match.group(1)
    body = content[match.end():]
    data: Dict[str, str] = {}
    current_key: Optional[str] = None
    block_lines: List[str] = []

    for idx, raw_line in enumerate(raw_yaml.splitlines(), start=2):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if raw_line.startswith((" ", "\t")) and current_key is not None:
            block_lines.append(stripped)
            data[current_key] = " ".join(block_lines).strip()
            continue
        if ":" not in raw_line:
            issues.append(ValidationIssue("error", "INVALID_YAML_LINE", f"Malformed frontmatter line: {raw_line}", idx))
            continue
        key, val = raw_line.split(":", 1)
        key = key.strip()
        val = val.strip()
        current_key = key
        block_lines = []
        if val in ("|", ">", "|-", ">-"):
            data[key] = ""
        else:
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            data[key] = val
    return data, body, issues


def extract_relative_links(body: str) -> List[Tuple[int, str]]:
    """Finds relative markdown links while skipping external URLs and anchors."""
    links: List[Tuple[int, str]] = []
    for lineno, line in enumerate(body.splitlines(), start=1):
        for target in MD_LINK_RE.findall(line):
            cleaned = target.strip().split()[0].strip("<>")
            if not cleaned or cleaned.startswith(("#", "http://", "https://", "mailto:")):
                continue
            path_only = cleaned.split("#", 1)[0]
            if path_only:
                links.append((lineno, path_only))
    return links


def validate_skill_content(
    content: str,
    existing_paths: Optional[Set[str]] = None,
    max_tokens: int = 1800,
    max_body_lines: int = 250,
    expected_dir_name: Optional[str] = None,
) -> ValidationReport:
    """Validates SKILL.md content against naming, disclosure budget, and link rules."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("SKILL.md content must be a non-empty string")

    frontmatter, body, issues = parse_frontmatter(content)
    skill_name = frontmatter.get("name")
    description = frontmatter.get("description", "")

    if not skill_name:
        issues.append(ValidationIssue("error", "MISSING_NAME", "Frontmatter requires a 'name' field"))
    else:
        if not KEBAB_RE.match(skill_name) or len(skill_name) > 64:
            issues.append(ValidationIssue("error", "INVALID_NAME_FORMAT", f"Skill name '{skill_name}' must be kebab-case <= 64 chars"))
        if expected_dir_name and skill_name != expected_dir_name:
            issues.append(ValidationIssue("warning", "DIR_NAME_MISMATCH", f"Skill name '{skill_name}' differs from folder '{expected_dir_name}'"))

    if not description:
        issues.append(ValidationIssue("error", "MISSING_DESCRIPTION", "Frontmatter requires a 'description' field"))
    elif len(description) < 20:
        issues.append(ValidationIssue("warning", "SHORT_DESCRIPTION", "Description should explain when and why to trigger the skill (>= 20 chars)"))
    elif len(description) > 1024:
        issues.append(ValidationIssue("error", "DESCRIPTION_TOO_LONG", "Description exceeds 1024 character progressive-disclosure cap"))

    tokens = estimate_tokens(body)
    body_lines = len(body.splitlines())
    if tokens > max_tokens:
        issues.append(ValidationIssue("warning", "TOKEN_BUDGET_EXCEEDED", f"Body uses ~{tokens} tokens (budget {max_tokens}); move details to references/"))
    if body_lines > max_body_lines:
        issues.append(ValidationIssue("warning", "BODY_TOO_LONG", f"Body has {body_lines} lines (recommended <= {max_body_lines})"))

    links = extract_relative_links(body)
    norm_existing = {p.replace("\\", "/").lstrip("./") for p in existing_paths} if existing_paths is not None else None
    for lineno, rel_path in links:
        normalized = os.path.normpath(rel_path).replace("\\", "/")
        if normalized.startswith("..") or os.path.isabs(rel_path):
            issues.append(ValidationIssue("error", "UNSAFE_LINK_PATH", f"Relative link escapes skill root: {rel_path}", lineno))
        elif norm_existing is not None and normalized.lstrip("./") not in norm_existing:
            issues.append(ValidationIssue("error", "BROKEN_RELATIVE_LINK", f"Referenced file not found: {rel_path}", lineno))

    has_error = any(i.severity == "error" for i in issues)
    return ValidationReport(
        valid=not has_error,
        skill_name=skill_name,
        frontmatter=frontmatter,
        estimated_tokens=tokens,
        body_lines=body_lines,
        links_checked=len(links),
        issues=issues,
    )


def validate_skill_directory(skill_dir: str, max_tokens: int = 1800, max_body_lines: int = 250) -> ValidationReport:
    """Loads SKILL.md and indexes sibling files in a skill directory for validation."""
    skill_md = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        raise FileNotFoundError(f"SKILL.md not found in {skill_dir}")

    existing: Set[str] = set()
    for root, _, files in os.walk(skill_dir):
        for fname in files:
            rel = os.path.relpath(os.path.join(root, fname), skill_dir).replace("\\", "/")
            existing.add(rel)

    with open(skill_md, "r", encoding="utf-8") as handle:
        content = handle.read()
    dir_name = os.path.basename(os.path.abspath(skill_dir))
    return validate_skill_content(
        content,
        existing_paths=existing,
        max_tokens=max_tokens,
        max_body_lines=max_body_lines,
        expected_dir_name=dir_name,
    )
