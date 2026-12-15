"""Custom matchers for rules a single per-line regex can't express.

Each matcher takes the rule's pattern and the comment-stripped source lines,
and returns the 1-indexed line numbers to report.
"""

import re
from itertools import islice

_DEF_RE = re.compile(r"^\s*def \w+\s*\(")
_TASK_DECORATOR_RE = re.compile(r"^\s*@task\b")
_RETRIES_KWARG_RE = re.compile(r"\bretries\s*=")


def _is_task_function(pattern: re.Pattern, lines: list[str], i: int) -> bool:
    if pattern.match(lines[i]):
        return True
    if not _DEF_RE.match(lines[i]):
        return False
    j = i - 1
    while j >= 0 and lines[j].strip().startswith("@"):
        if _TASK_DECORATOR_RE.match(lines[j]):
            return True
        j -= 1
    return False


def large_task_functions(pattern: re.Pattern, lines: list[str], threshold: int = 30) -> list[int]:
    """Task callables (`pattern` or `@task`) whose body has >= threshold non-blank lines."""
    hits: list[int] = []
    for i, line in enumerate(lines):
        if not _is_task_function(pattern, lines, i):
            continue
        indent = len(line) - len(line.lstrip())
        body_lines = 0
        for body in islice(lines, i + 1, None):
            if not body.strip():
                continue
            if len(body) - len(body.lstrip()) <= indent:
                break
            body_lines += 1
        if body_lines >= threshold:
            hits.append(i + 1)
    return hits


def calls_without_retries(pattern: re.Pattern, lines: list[str]) -> list[int]:
    """Calls matched by `pattern` (ending at the opening paren) with no `retries=` kwarg.

    Stopgap: tracks parenthesis depth on raw text, so parens inside string
    literals can confuse it. An `ast`-based check would be exact.
    """
    hits: list[int] = []
    for i, line in enumerate(lines):
        m = pattern.search(line)
        if not m:
            continue
        depth = 0
        call_text = []
        for row in [line[m.end() - 1:], *islice(lines, i + 1, None)]:
            depth += row.count("(") - row.count(")")
            call_text.append(row)
            if depth <= 0:
                break
        if not _RETRIES_KWARG_RE.search("\n".join(call_text)):
            hits.append(i + 1)
    return hits
