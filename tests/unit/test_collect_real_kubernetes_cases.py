from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SCRIPT = Path(__file__).parents[2] / "scripts" / "collect_real_kubernetes_cases.py"
_SPEC = importlib.util.spec_from_file_location("collect_real_kubernetes_cases", _SCRIPT)
assert _SPEC and _SPEC.loader
collector = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = collector
_SPEC.loader.exec_module(collector)


def test_html_to_text_preserves_code_and_removes_markup() -> None:
    source = (
        "<p>Pod fails:</p><pre><code>kubectl get pod\nBackOff</code></pre>"
        "<p>Check <code>logs</code>.</p>"
    )

    result = collector.html_to_text(source)

    assert "Pod fails:" in result
    assert "```\nkubectl get pod\nBackOff\n```" in result
    assert "Check `logs`." in result
    assert "<code>" not in result


def test_select_cases_deduplicates_and_requires_accepted_answer_content() -> None:
    questions = [
        {
            "question_id": 1,
            "accepted_answer_id": 10,
            "title": "Pod enters CrashLoopBackOff after deployment",
            "score": 5,
            "view_count": 20,
            "matched_queries": ["CrashLoopBackOff"],
            "body": "<p>" + "real incident details " * 10 + "</p>",
        },
        {
            "question_id": 2,
            "accepted_answer_id": 20,
            "score": 100,
            "view_count": 200,
            "matched_queries": ["OOMKilled"],
            "body": "<p>too short</p>",
        },
    ]
    answers = {
        10: {"answer_id": 10, "score": 3, "body": "<p>" + "accepted fix " * 8 + "</p>"},
        20: {"answer_id": 20, "score": 50, "body": "<p>" + "accepted fix " * 8 + "</p>"},
    }

    selected = collector.select_cases(
        questions, answers, limit=10, query_order=["CrashLoopBackOff", "OOMKilled"]
    )

    assert [(question["question_id"], answer["answer_id"]) for question, answer in selected] == [
        (1, 10)
    ]


def test_select_cases_prefers_title_relevance_over_unrelated_high_score() -> None:
    questions = [
        {
            "question_id": 1,
            "accepted_answer_id": 10,
            "title": "How to delete completed kubernetes pod?",
            "score": 100,
            "view_count": 1000,
            "matched_queries": ["ImagePullBackOff"],
            "body": "<p>ImagePullBackOff mentioned in a comment. " + "details " * 20 + "</p>",
        },
        {
            "question_id": 2,
            "accepted_answer_id": 20,
            "title": "Pull a local image to run a pod in Kubernetes",
            "score": 5,
            "view_count": 20,
            "matched_queries": ["ImagePullBackOff"],
            "body": "<p>" + "real image pull incident " * 10 + "</p>",
        },
    ]
    answers = {
        10: {"answer_id": 10, "score": 50, "body": "<p>" + "accepted fix " * 8 + "</p>"},
        20: {"answer_id": 20, "score": 3, "body": "<p>" + "accepted fix " * 8 + "</p>"},
    }

    selected = collector.select_cases(
        questions, answers, limit=1, query_order=["ImagePullBackOff"]
    )

    assert selected[0][0]["question_id"] == 2
