import io
import logging
import re
import subprocess
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .rules import RULES, Rule

_log = logging.getLogger(__name__)

_NOQA_RE = re.compile(r"#\s*noqa\b(?::\s*(?P<codes>[\w\s,]+))?", re.IGNORECASE)


@dataclass
class Finding:
    rule: Rule
    filepath: Path
    line_numbers: list[int]

    @property
    def severity(self) -> str:
        return self.rule.severity

    @property
    def code(self) -> str:
        return self.rule.code


SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _strip_comments(source: str) -> str:
    """Remove comments so they can't trigger or suppress rules. Line numbers are preserved."""
    if "#" not in source:
        return source
    try:
        comments = [
            tok.start
            for tok in tokenize.generate_tokens(io.StringIO(source).readline)
            if tok.type == tokenize.COMMENT
        ]
    except (tokenize.TokenError, SyntaxError):
        return source  # unparseable (e.g. half-pasted code): best effort on raw text
    lines = source.split("\n")
    for row, col in comments:
        lines[row - 1] = lines[row - 1][:col].rstrip()
    return "\n".join(lines)


def _is_suppressed(line: str, code: str) -> bool:
    """True if the line carries a bare `# noqa` or a `# noqa: ...` listing this code."""
    m = _NOQA_RE.search(line)
    if not m:
        return False
    codes = m.group("codes")
    return not codes or code in {c.strip().upper() for c in codes.split(",")}


def check_source(
    source: str,
    filepath: Path = Path("<input>"),
    select: Optional[list[str]] = None,
    ignore: Optional[list[str]] = None,
    min_severity: Optional[str] = None,
) -> list[Finding]:
    """
    Analyse DAG source code and return all findings.

    Parameters
    ----------
    source      : the Python source of the DAG file
    filepath    : path reported in findings
    select      : only run these rule codes (e.g. ["TLC001", "RET001"])
    ignore      : skip these rule codes
    min_severity: "high" | "medium" | "low" — skip findings below this level
    """
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = source.split("\n")
    code = _strip_comments(source)
    lines = code.split("\n")

    findings: list[Finding] = []

    for rule in RULES:
        if select and rule.code not in select:
            continue
        if ignore and rule.code in ignore:
            continue
        if min_severity and SEVERITY_ORDER.get(rule.severity, 99) > SEVERITY_ORDER.get(min_severity, 99):
            continue
        if rule.neg_pattern and rule.neg_pattern.search(code):
            continue

        if rule.matcher:
            matched = rule.matcher(rule.pattern, lines)
        elif rule.multiline:
            matched = sorted({code.count("\n", 0, m.start()) + 1 for m in rule.pattern.finditer(code)})
        else:
            matched = [i for i, line in enumerate(lines, start=1) if rule.pattern.search(line)]

        matched = [n for n in matched if not _is_suppressed(raw_lines[n - 1], rule.code)]
        if matched:
            findings.append(Finding(rule=rule, filepath=filepath, line_numbers=matched))

    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 99), f.code))
    return findings


def check_file(
    filepath: Path,
    select: Optional[list[str]] = None,
    ignore: Optional[list[str]] = None,
    min_severity: Optional[str] = None,
) -> list[Finding]:
    """Analyse a single DAG file and return all findings."""
    source = filepath.read_text(encoding="utf-8", errors="replace")
    return check_source(source, filepath, select, ignore, min_severity)


def run_ruff_check(source: str, filename: str = "dag.py") -> list[str]:
    """Run 'ruff check --select AIR3' on *source* via stdin and return output lines."""
    try:
        result = subprocess.run(
            ["ruff", "check", "--select", "AIR3", "--stdin-filename", filename, "-"],
            input=source,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        _log.warning("ruff not found — install with: pip install ruff")
        return ["ruff not found — install with: pip install ruff"]

    if result.returncode != 0:
        _log.warning("ruff found issues in %s", filename)
        return result.stdout.splitlines()
    return ["No issues found!"]


def check_path(
    path: Path,
    select: Optional[list[str]] = None,
    ignore: Optional[list[str]] = None,
    min_severity: Optional[str] = None,
    exclude_dirs: Optional[list[str]] = None,
) -> dict[Path, list[Finding]]:
    """
    Recursively scan a file or directory for DAG anti-patterns.
    Returns a dict of {filepath: [Finding, ...]}
    """
    exclude_dirs = exclude_dirs or []
    results: dict[Path, list[Finding]] = {}

    if path.is_file():
        if path.suffix == ".py":
            findings = check_file(path, select, ignore, min_severity)
            if findings:
                results[path] = findings
        return results

    for py_file in sorted(path.rglob("*.py")):
        if any(excl in py_file.parts for excl in exclude_dirs):
            continue
        findings = check_file(py_file, select, ignore, min_severity)
        if findings:
            results[py_file] = findings
    return results
