"""Exact synthetic identifier checks. Never read production memory bodies."""

import re
from math import comb


def identifiers(root, project, tag):
    values = set()
    correct = False
    project_found = False
    for path in root.rglob("*.md"):
        if path.name.startswith(".") or not path.resolve().is_relative_to(
            root.resolve()
        ):
            continue
        text = path.read_text()
        found = set(re.findall(r"(?<![a-zA-Z0-9])QA-[a-zA-Z0-9-]+", text))
        values.update(found)
        project_found |= project in text
        correct |= project in text and tag in found
    return {
        "project_found": project_found,
        "tag_found": tag in values,
        "conflict": bool(values - {tag}),
        "exact": correct and values == {tag},
        "correct": int(correct),
        "produced": len(values),
    }


def certified(k, n):
    """One-sided fixed-sample exact test against p=0.95."""
    if not 0 < k <= n:
        return False
    # Use integer arithmetic to avoid rounding and overflow at high n.
    return 20 * sum(comb(n, i) * 19**i for i in range(k, n + 1)) <= 20**n
