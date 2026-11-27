"""CLI for SKILL.md Frontmatter Validator."""
import argparse
import json
import sys
from dataclasses import asdict
from .core import validate_skill_directory


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a SKILL.md directory")
    parser.add_argument("skill_dir", help="Path to directory containing SKILL.md")
    parser.add_argument("--max-tokens", type=int, default=1800, help="Progressive-disclosure token cap")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    report = validate_skill_directory(args.skill_dir, max_tokens=args.max_tokens)
    if args.json:
        print(json.dumps(asdict(report), indent=2))
    else:
        status = "PASS" if report.valid else "FAIL"
        print(f"[{status}] {report.skill_name or '<unnamed>'} (~{report.estimated_tokens} tokens, {report.links_checked} links)")
        for issue in report.issues:
            print(f"  - {issue.severity.upper()} {issue.code}: {issue.message}")
    if not report.valid:
        sys.exit(1)


if __name__ == "__main__":
    main()
