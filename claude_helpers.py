"""Anthropic API helpers: SQL generation and rubric-style review."""

from __future__ import annotations

import json
import re
from typing import Any

from anthropic import Anthropic


def _extract_sql_block(text: str) -> str:
    """Prefer fenced ```sql ... ``` or ``` ... ```; else strip prose."""
    if not text:
        return ""
    t = text.strip()
    fence = re.search(r"```(?:sql)?\s*([\s\S]*?)```", t, re.I)
    if fence:
        return fence.group(1).strip()
    return t


def _extract_code_block(text: str) -> str:
    """First fenced block (python/java/js/… or plain ```); else strip prose."""
    if not text:
        return ""
    t = text.strip()
    fence = re.search(
        r"```(?:python|py|java|javascript|js|typescript|ts|cpp|c\+\+|c|go|rust|kotlin|sql)?\s*([\s\S]*?)```",
        t,
        re.I,
    )
    if fence:
        return fence.group(1).strip()
    fence2 = re.search(r"```\s*([\s\S]*?)```", t)
    if fence2:
        return fence2.group(1).strip()
    return t


def generate_sql(
    *,
    api_key: str,
    model: str,
    question_markdown: str,
    previous_error: str | None = None,
) -> str:
    client = Anthropic(api_key=api_key)
    system = (
        "You are helping QA engineers validate SQL coding items in an internal test environment. "
        "Respond with a single SQL statement (or multiple statements only if the platform clearly needs them) "
        "that solves the problem. No explanation unless inside a markdown code fence. "
        "Put the final SQL inside one markdown fenced code block with language tag sql."
    )
    user_parts: list[str] = [
        "Problem (markdown / plain text from the UI):\n\n",
        question_markdown[:120_000],
    ]
    if previous_error:
        user_parts.append(
            "\n\nThe runner reported this error after the last submission — fix the SQL:\n\n"
        )
        user_parts.append(previous_error[:16_000])

    msg = client.messages.create(
        model=model,
        max_tokens=4096,
        system=system,
        messages=[{"role": "user", "content": "".join(user_parts)}],
    )
    raw = ""
    for block in msg.content:
        if hasattr(block, "text"):
            raw += block.text
    return _extract_sql_block(raw)


def generate_mcq_choice(
    *,
    api_key: str,
    model: str,
    question_stem: str,
    options: list[tuple[str, str]],
    previous_error: str | None = None,
) -> str:
    """
    Pick one MCQ option. ``options`` is ``(data_testid, visible_label)`` pairs.
    Returns the **exact** ``data-testid`` string to click (must match one option).
    """
    if not options:
        return ""
    client = Anthropic(api_key=api_key)
    lines = "\n".join(f"- data_testid={tid!r}  text={txt[:500]!r}" for tid, txt in options)
    system = (
        "You are helping QA engineers verify multiple-choice items in an internal test environment. "
        "Return ONLY a single JSON object with key \"data_testid\" whose value is EXACTLY one of the "
        "provided data_testid strings (verbatim, including punctuation and spaces). No markdown fences."
    )
    user = f"Question / stem:\n---\n{question_stem[:80_000]}\n---\n\nOptions:\n{lines}\n"
    if previous_error:
        user += f"\nPrior pick was wrong or rejected: {previous_error[:4000]}\nPick a different correct option.\n"
    user += '\nReturn JSON like: {{"data_testid": "..."}}'
    msg = client.messages.create(
        model=model,
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    raw = ""
    for block in msg.content:
        if hasattr(block, "text"):
            raw += block.text
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        tid = str(data.get("data_testid", "")).strip()
        if any(tid == t for t, _ in options):
            return tid
    except json.JSONDecodeError:
        pass
    # Fallback: substring match of returned text against option ids
    for t, _ in options:
        if t in raw:
            return t
    return options[0][0]


def generate_solution(
    *,
    api_key: str,
    model: str,
    question_markdown: str,
    question_kind: str,
    previous_error: str | None = None,
) -> str:
    """
    ``question_kind``: ``\"sql\"`` | ``\"coding\"`` | ``\"coding_lab\"``.

    SQL uses the SQL-specific prompt. ``coding`` asks for a complete program in one
    fenced code block. ``coding_lab`` uses optional ``---INTERNAL_STARTER---`` /
    ``---INTERNAL_LANG---`` suffix bundle (see Selenium coding-lab flow).
    """
    kind = (question_kind or "sql").strip().lower()
    if kind == "sql":
        return generate_sql(
            api_key=api_key,
            model=model,
            question_markdown=question_markdown,
            previous_error=previous_error,
        )

    core_md = question_markdown
    starter = ""
    lab_lang = ""
    m_bundle = re.search(
        r"\n?---INTERNAL_STARTER---\s*([\s\S]*?)\n?---INTERNAL_LANG---\s*([\s\S]*)$",
        question_markdown,
    )
    if m_bundle:
        core_md = question_markdown[: m_bundle.start()].strip()
        starter = m_bundle.group(1).strip()
        lab_lang = m_bundle.group(2).strip()

    client = Anthropic(api_key=api_key)
    if kind == "coding_lab":
        system = (
            "You are helping QA engineers validate coding-lab items in an internal test environment. "
            "The UI may show a starter template or a single function stub — match that shape. "
            "If the starter is only a function signature / body stub, return ONLY the function "
            "(or the minimal code block the grader expects), not a full file with imports, unless the "
            "starter clearly expects a full program. "
            "Honor LANGUAGE when provided. Put the solution in one markdown fenced code block "
            "with the correct language tag. No prose outside the fence."
        )
        user_parts: list[str] = [
            "Problem (markdown / plain text from the UI):\n\n",
            core_md[:120_000],
        ]
        if lab_lang:
            user_parts.append("\n\nDeclared language / runtime from UI:\n\n")
            user_parts.append(lab_lang[:2000])
        if starter:
            user_parts.append("\n\nStarter / template currently in the editor (match structure):\n\n")
            user_parts.append(starter[:80_000])
    else:
        system = (
            "You are helping QA engineers validate programming items in an internal test environment. "
            "Read the problem and respond with a complete, runnable solution only. "
            "Infer the programming language from the problem (keywords, boilerplate, or explicit instruction); "
            "if unclear, use Python 3. Put the full solution in a single markdown fenced code block "
            "with the correct language tag (e.g. ```python ... ```). No explanation outside the fence."
        )
        user_parts = [
            "Problem (markdown / plain text from the UI):\n\n",
            question_markdown[:120_000],
        ]
    if previous_error:
        user_parts.append(
            "\n\nThe runner or grader reported this after the last submission — fix the code:\n\n"
        )
        user_parts.append(previous_error[:16_000])

    msg = client.messages.create(
        model=model,
        max_tokens=8192,
        system=system,
        messages=[{"role": "user", "content": "".join(user_parts)}],
    )
    raw = ""
    for block in msg.content:
        if hasattr(block, "text"):
            raw += block.text
    return _extract_code_block(raw)


def review_question_rubric(
    *,
    api_key: str,
    model: str,
    question_markdown: str,
    syllabus: str,
    expected_difficulty: str,
    audience_notes: str,
) -> dict[str, Any]:
    """LLM rubric: errors, syllabus alignment, difficulty fit. Returns dict (may include parse fallback)."""
    client = Anthropic(api_key=api_key)
    schema_hint = (
        '{"question_has_issues": bool, "issue_summary": str, '
        '"follows_syllabus": bool, "syllabus_notes": str, '
        '"difficulty_matches": bool, "difficulty_notes": str}'
    )
    user = f"""You are reviewing an internal assessment item (not student work).

Question text (from UI):
---
{question_markdown[:80_000]}
---

Syllabus / topics the item should align with:
---
{syllabus[:24_000] or "(none provided)"}
---

Stated difficulty label for this run (e.g. Easy / Medium / Hard):
---
{expected_difficulty or "(none)"}
---

Target audience / persona notes:
---
{audience_notes[:8_000] or "(none)"}
---

Return ONLY valid JSON matching this shape (no markdown fences):
{schema_hint}
"""
    msg = client.messages.create(
        model=model,
        max_tokens=1024,
        system="You output only compact JSON for tooling. No markdown.",
        messages=[{"role": "user", "content": user}],
    )
    raw = ""
    for block in msg.content:
        if hasattr(block, "text"):
            raw += block.text
    raw = raw.strip()
    try:
        # Strip accidental fences
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
            raw = re.sub(r"\s*```$", "", raw)
        return json.loads(raw)
    except json.JSONDecodeError:
        return {
            "question_has_issues": None,
            "issue_summary": raw[:2000],
            "follows_syllabus": None,
            "syllabus_notes": "",
            "difficulty_matches": None,
            "difficulty_notes": "",
            "parse_error": "non_json_response",
        }
