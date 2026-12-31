"""Zero-dependency repository verification suite for mattpocock/skills."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from pathlib import Path

sys.dont_write_bytecode = True

EM_DASH = "\u2014"
PROMOTED_BUCKETS = frozenset({"engineering", "productivity"})
AUTHORED_ROOTS = ("skills/", "docs/", "scripts/", ".agents/")
AUTHORED_TOP_FILES = frozenset({"README.md", "CLAUDE.md"})
TEXT_SUFFIXES = frozenset({".md", ".py", ".mjs", ".js", ".ts", ".json", ".yaml", ".yml", ".sh", ".txt"})
YAML_INDICATOR_PREFIXES = tuple("[{*&!%@`")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)
TOP_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):(.*)$")


def _git_lines(repo_root: Path, *args: str, stdin_text: str | None = None) -> list[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str | None]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return None, "missing YAML frontmatter block"
    lines = match.group(1).splitlines()
    parsed: dict[str, str] = {}
    index = 0
    while index < len(lines):
        raw = lines[index]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            index += 1
            continue
        if raw[0].isspace():
            return None, f"unexpected indentation on line {index + 2}: {raw!r}"
        key_match = TOP_KEY_RE.match(raw)
        if not key_match:
            return None, f"invalid frontmatter line {index + 2}: {raw!r}"
        key = key_match.group(1)
        rest = key_match.group(2).strip()
        if key in parsed:
            return None, f"duplicate frontmatter key: {key}"
        if rest in (">", ">-", "|", "|-"):
            collected: list[str] = []
            index += 1
            while index < len(lines):
                sub = lines[index]
                if sub.strip() == "":
                    collected.append("")
                    index += 1
                    continue
                if sub[0].isspace():
                    collected.append(sub.strip())
                    index += 1
                    continue
                break
            joiner = "\n" if rest.startswith("|") else " "
            parsed[key] = joiner.join(part for part in collected if part != "").strip()
            continue
        if rest == "":
            collected_nested: list[str] = []
            index += 1
            while index < len(lines) and (lines[index].strip() == "" or lines[index][0].isspace()):
                if lines[index].strip():
                    collected_nested.append(lines[index].strip())
                index += 1
            parsed[key] = "\n".join(collected_nested)
            continue
        if (rest.startswith('"') and rest.endswith('"') and len(rest) >= 2) or (
            rest.startswith("'") and rest.endswith("'") and len(rest) >= 2
        ):
            parsed[key] = rest[1:-1]
        else:
            if rest[0] in YAML_INDICATOR_PREFIXES:
                return None, f"unquoted value for `{key}` starts with YAML indicator `{rest[0]}`"
            if ": " in rest:
                return None, f"unquoted value for `{key}` contains ': '; wrap it in quotes"
            parsed[key] = rest
        index += 1
    return parsed, None


def iter_skill_dirs(repo_root: Path, include_deprecated: bool = False) -> list[tuple[str, str, Path]]:
    skills_root = repo_root / "skills"
    found: list[tuple[str, str, Path]] = []
    if not skills_root.is_dir():
        return found
    for bucket_dir in sorted(skills_root.iterdir()):
        if not bucket_dir.is_dir():
            continue
        bucket = bucket_dir.name
        if not include_deprecated and bucket == "deprecated":
            continue
        for skill_dir in sorted(bucket_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            if (skill_dir / "SKILL.md").is_file():
                found.append((bucket, skill_dir.name, skill_dir))
    return found


def check_no_ignored_tracked_or_bytecode(
    repo_root: Path,
    staged_files: list[str] | None = None,
) -> tuple[bool, str]:
    errors: list[str] = []
    if staged_files is not None:
        if staged_files:
            ignored = _git_lines(
                repo_root,
                "check-ignore",
                "--stdin",
                stdin_text="\n".join(staged_files) + "\n",
            )
            for rel in ignored:
                errors.append(f"staged gitignored file: {rel}")
    else:
        for rel in _git_lines(repo_root, "ls-files", "--cached", "--ignored", "--exclude-standard"):
            errors.append(f"tracked gitignored file: {rel}")

    for scan_dir in ("skills", "scripts"):
        root = repo_root / scan_dir
        if root.is_dir():
            for pyc in sorted(root.rglob("*.pyc")):
                errors.append(f"bytecode file on disk: {pyc.relative_to(repo_root)}")
    if errors:
        return False, "; ".join(errors)
    return True, "Zero tracked gitignored files and zero bytecode caches on disk."


def check_skill_frontmatter(repo_root: Path) -> tuple[bool, str]:
    skills = iter_skill_dirs(repo_root, include_deprecated=True)
    errors: list[str] = []
    for _, _, skill_dir in skills:
        skill_md = skill_dir / "SKILL.md"
        rel = skill_md.relative_to(repo_root)
        parsed, err = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        if err is not None or parsed is None:
            errors.append(f"{rel}: {err}")
            continue
        for key in ("name", "description"):
            if not parsed.get(key, "").strip():
                errors.append(f"{rel}: missing `{key}`")
    if errors:
        return False, "; ".join(errors)
    return True, f"Parsed frontmatter for {len(skills)} SKILL.md file(s)."


def _openai_yaml_disables_implicit(yaml_path: Path) -> bool:
    text = yaml_path.read_text(encoding="utf-8")
    return bool(
        re.search(r"(?m)^policy:\s*$", text)
        and re.search(r"(?m)^\s+allow_implicit_invocation:\s*false\s*$", text)
    )


def check_invocation_parity(repo_root: Path) -> tuple[bool, str]:
    skills = iter_skill_dirs(repo_root, include_deprecated=False)
    errors: list[str] = []
    for _, _, skill_dir in skills:
        rel_dir = skill_dir.relative_to(repo_root)
        parsed, err = parse_frontmatter((skill_dir / "SKILL.md").read_text(encoding="utf-8"))
        if err is not None or parsed is None:
            continue
        skill_user_invoked = parsed.get("disable-model-invocation", "").strip().lower() == "true"
        openai_yaml = skill_dir / "agents/openai.yaml"
        if not openai_yaml.is_file():
            errors.append(f"{rel_dir}: missing agents/openai.yaml")
            continue
        yaml_user_invoked = _openai_yaml_disables_implicit(openai_yaml)
        if skill_user_invoked != yaml_user_invoked:
            errors.append(
                f"{rel_dir}: SKILL.md disable-model-invocation={skill_user_invoked} "
                f"but agents/openai.yaml allow_implicit_invocation=false is {yaml_user_invoked}"
            )
    if errors:
        return False, "; ".join(errors)
    return True, f"Invocation parity verified across {len(skills)} active skill(s)."


def _is_authored_path(rel: str) -> bool:
    return rel in AUTHORED_TOP_FILES or rel.startswith(AUTHORED_ROOTS)


def check_em_dash_and_ascii_comments(
    repo_root: Path,
    staged_files: list[str] | None = None,
) -> tuple[bool, str]:
    if staged_files is not None:
        rel_paths = [p for p in staged_files if _is_authored_path(p) and (repo_root / p).is_file()]
    else:
        rel_paths = [
            p
            for p in _git_lines(repo_root, "ls-files", "--cached", "--others", "--exclude-standard")
            if _is_authored_path(p)
        ]

    errors: list[str] = []
    checked = 0
    for rel in sorted(set(rel_paths)):
        path = repo_root / rel
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        checked += 1
        text = path.read_text(encoding="utf-8", errors="replace")
        if EM_DASH in text:
            errors.append(f"em-dash found in {rel}")
        if path.suffix.lower() == ".py":
            try:
                for token in tokenize.generate_tokens(io.StringIO(text).readline):
                    if token.type == tokenize.COMMENT and any(ord(ch) >= 128 for ch in token.string):
                        errors.append(f"non-ASCII comment in {rel} line {token.start[0]}")
            except tokenize.TokenError as exc:
                errors.append(f"tokenize error in {rel}: {exc}")
    if errors:
        return False, "; ".join(errors)
    return True, f"Checked {checked} authored text file(s): zero em-dashes and strictly ASCII Python comments."


def check_bucket_readmes(repo_root: Path) -> tuple[bool, str]:
    skills_root = repo_root / "skills"
    if not skills_root.is_dir():
        return False, "Missing skills/ directory"
    buckets = sorted(
        child.name
        for child in skills_root.iterdir()
        if child.is_dir() and child.name != "deprecated"
    )
    errors: list[str] = []
    for bucket in buckets:
        bucket_dir = skills_root / bucket
        readme = bucket_dir / "README.md"
        if not readme.is_file():
            errors.append(f"Missing skills/{bucket}/README.md")
            continue
        text = readme.read_text(encoding="utf-8")
        actual = sorted(
            child.name
            for child in bucket_dir.iterdir()
            if child.is_dir() and (child / "SKILL.md").is_file()
        )
        linked = sorted(set(re.findall(r"\(\./([A-Za-z0-9._-]+)/SKILL\.md\)", text)))
        for name in actual:
            if name not in linked:
                errors.append(f"skills/{bucket}/README.md missing link to ./{name}/SKILL.md")
        for name in linked:
            if name not in actual:
                errors.append(f"skills/{bucket}/README.md links missing skill ./{name}/SKILL.md")
    if errors:
        return False, "; ".join(errors)
    return True, f"Bucket README coverage verified for {', '.join(buckets)}."


def check_promoted_sync(repo_root: Path) -> tuple[bool, str]:
    errors: list[str] = []
    plugin_path = repo_root / ".claude-plugin/plugin.json"
    readme_path = repo_root / "README.md"
    if not plugin_path.is_file() or not readme_path.is_file():
        return False, "Missing .claude-plugin/plugin.json or top-level README.md"

    plugin_data = json.loads(plugin_path.read_text(encoding="utf-8"))
    plugin_skills = {item.removeprefix("./") for item in plugin_data.get("skills", [])}
    readme_text = readme_path.read_text(encoding="utf-8")
    readme_skills = set(re.findall(r"\(\./(skills/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)/SKILL\.md\)", readme_text))

    expected_promoted: set[str] = set()
    non_promoted: set[str] = set()
    for bucket, skill_name, _ in iter_skill_dirs(repo_root, include_deprecated=True):
        rel = f"skills/{bucket}/{skill_name}"
        if bucket in PROMOTED_BUCKETS:
            expected_promoted.add(rel)
        else:
            non_promoted.add(rel)

    for rel in sorted(expected_promoted):
        _, bucket, skill_name = rel.split("/")
        if rel not in plugin_skills:
            errors.append(f".claude-plugin/plugin.json missing promoted skill ./{rel}")
        if rel not in readme_skills:
            errors.append(f"README.md missing promoted skill ./{rel}/SKILL.md")
        docs_page = repo_root / "docs" / bucket / f"{skill_name}.md"
        if not docs_page.is_file():
            errors.append(f"Missing docs page docs/{bucket}/{skill_name}.md")

    for rel in sorted(plugin_skills):
        if rel not in expected_promoted:
            errors.append(f".claude-plugin/plugin.json includes non-promoted or missing skill ./{rel}")

    for rel in sorted(readme_skills):
        if rel in non_promoted:
            errors.append(f"README.md links non-promoted skill ./{rel}/SKILL.md")

    if errors:
        return False, "; ".join(errors)
    return True, f"Promoted sync verified across {len(expected_promoted)} promoted skill(s)."


def check_plugin_version_sync(repo_root: Path) -> tuple[bool, str]:
    pkg_path = repo_root / "package.json"
    plugin_path = repo_root / ".claude-plugin/plugin.json"
    if not pkg_path.is_file() or not plugin_path.is_file():
        return False, "Missing package.json or .claude-plugin/plugin.json"
    pkg_version = json.loads(pkg_path.read_text(encoding="utf-8")).get("version")
    plugin_version = json.loads(plugin_path.read_text(encoding="utf-8")).get("version")
    if pkg_version != plugin_version:
        return False, f".claude-plugin/plugin.json version is {plugin_version!r}, package.json is {pkg_version!r}"
    return True, f"package.json and .claude-plugin/plugin.json versions match ({pkg_version})."


def check_skill_validators(
    repo_root: Path,
    staged_files: list[str] | None = None,
) -> tuple[bool, str]:
    validators = sorted(repo_root.glob("skills/*/*/scripts/validate_skill.py"))
    if not validators:
        return True, "No skill-specific validate_skill.py scripts discovered."
    ran: list[str] = []
    errors: list[str] = []
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for validator in validators:
        skill_dir = validator.parents[1]
        rel_skill = str(skill_dir.relative_to(repo_root))
        if staged_files is not None and not any(path.startswith(rel_skill + "/") for path in staged_files):
            continue
        argv = [sys.executable, "-B", str(validator), "--skill-dir", str(skill_dir)]
        sync_cfg_path = skill_dir / "resources/plugin_sync.json"
        if sync_cfg_path.is_file():
            sync_cfg = json.loads(sync_cfg_path.read_text(encoding="utf-8"))
            raw_plugin_dir = sync_cfg.get("plugin_dir")
            if isinstance(raw_plugin_dir, str) and raw_plugin_dir.strip():
                plugin_dir = Path(raw_plugin_dir).expanduser()
                if plugin_dir.is_dir():
                    argv.extend(["--plugin-dir", str(plugin_dir)])
        proc = subprocess.run(argv, cwd=repo_root, env=env, capture_output=True, text=True, check=False)
        ran.append(skill_dir.name)
        if proc.returncode != 0:
            detail = (proc.stdout + "\n" + proc.stderr).strip()[-1000:]
            errors.append(f"{skill_dir.name}: {detail}")
    if errors:
        return False, "; ".join(errors)
    if not ran:
        return True, "Skipped skill validators (no staged changes inside validated skills)."
    return True, f"Skill validator(s) passed: {', '.join(ran)}."


def run_checks(
    repo_root: Path,
    staged_only: bool = False,
    skip_validators: bool = False,
) -> list[tuple[str, bool, str]]:
    staged_files = (
        _git_lines(repo_root, "diff", "--cached", "--name-only", "--diff-filter=ACMR")
        if staged_only
        else None
    )
    results: list[tuple[str, bool, str]] = [
        ("no_ignored_tracked_or_bytecode", *check_no_ignored_tracked_or_bytecode(repo_root, staged_files)),
        ("skill_frontmatter", *check_skill_frontmatter(repo_root)),
        ("invocation_parity", *check_invocation_parity(repo_root)),
        ("em_dash_and_ascii_comments", *check_em_dash_and_ascii_comments(repo_root, staged_files)),
        ("bucket_readmes", *check_bucket_readmes(repo_root)),
        ("promoted_sync", *check_promoted_sync(repo_root)),
        ("plugin_version_sync", *check_plugin_version_sync(repo_root)),
    ]
    if not skip_validators:
        results.append(("skill_validators", *check_skill_validators(repo_root, staged_files)))
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify repository invariants for mattpocock/skills.")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--skip-validators", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parsed = build_parser().parse_args(argv)
    repo_root = Path(parsed.repo_root).resolve()
    results = run_checks(repo_root, staged_only=parsed.staged, skip_validators=parsed.skip_validators)
    all_passed = True
    for name, passed, detail in results:
        label = "PASS" if passed else "FAIL"
        print(f"[{label}] {name}: {detail}")
        if not passed:
            all_passed = False
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
