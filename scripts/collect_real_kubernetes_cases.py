from __future__ import annotations

import argparse
import html
import json
import os
import re
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

API_BASE_URL = "https://api.stackexchange.com/2.3"
LICENSE_URL = "https://stackoverflow.com/help/licensing"
DEFAULT_QUERIES = (
    "CrashLoopBackOff",
    "ImagePullBackOff",
    "OOMKilled",
    "readiness probe failed",
    "liveness probe failed",
    "pod pending",
    "persistentvolumeclaim pending",
    "FailedMount",
    "kubernetes service connection refused",
    "serviceaccount forbidden",
    "CoreDNS",
    "NetworkPolicy",
)
TITLE_PATTERNS = {
    "CrashLoopBackOff": (
        r"crashloopbackoff",
        r"\bcrash(?:ed|es|ing)?\b",
        r"\brestart(?:ed|s|ing)?\b",
        r"exec format error",
    ),
    "ImagePullBackOff": (
        r"imagepullbackoff",
        r"errimage(?:pull|neverpull)",
        r"pull(?:ing)?\b.*\bimage",
        r"image\b.*\bpull",
    ),
    "OOMKilled": (r"oomkilled", r"oomkill", r"out of memory"),
    "readiness probe failed": (r"readiness", r"\bprobe(?:s|d|ing)?\b"),
    "liveness probe failed": (r"liveness", r"\bprobe(?:s|d|ing)?\b"),
    "pod pending": (
        r"\bpods?\b.*\bpending",
        r"\bpending\b.*\bpods?\b",
        r"failedschedul",
        r"pods? (?:are )?not start",
        r"pod limit",
    ),
    "persistentvolumeclaim pending": (
        r"persistentvolumeclaim",
        r"\bpvc\b",
        r"unbound.*persistentvolumeclaim",
        r"waiting for (?:a )?volume",
    ),
    "FailedMount": (
        r"failedmount",
        r"mountvolume",
        r"(?:attach|mount).*volume",
        r"volume.*(?:attach|mount)",
    ),
    "kubernetes service connection refused": (
        r"connection refused",
        r"connect: connection refused",
    ),
    "serviceaccount forbidden": (r"forbidden", r"serviceaccount", r"\brbac\b"),
    "CoreDNS": (r"coredns", r"cluster.?dns", r"\bdns\b"),
    "NetworkPolicy": (r"network.?polic",),
}
INCIDENT_TITLE_PATTERN = re.compile(
    r"backoff|cannot|can't|crash|debug|denied|doesn't|error|fail|forbidden|killed|"
    r"missing|not (?:running|start|work)|oom|pending|refused|stuck|timeout|timed out|"
    r"unable|unbound|unhealthy|unreachable|won't",
    re.IGNORECASE,
)


class _StackOverflowHTMLParser(HTMLParser):
    """Convert Stack Overflow HTML to readable text while preserving code blocks."""

    _block_tags = {
        "blockquote",
        "br",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "ol",
        "p",
        "pre",
        "table",
        "tr",
        "ul",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.in_pre = False
        self.in_inline_code = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag == "pre":
            self._newline()
            self.parts.append("```\n")
            self.in_pre = True
        elif tag == "code" and not self.in_pre:
            self.parts.append("`")
            self.in_inline_code = True
        elif tag == "li":
            self._newline()
            self.parts.append("- ")
        elif tag in self._block_tags:
            self._newline()

    def handle_endtag(self, tag: str) -> None:
        if tag == "pre":
            if self.parts and not self.parts[-1].endswith("\n"):
                self.parts.append("\n")
            self.parts.append("```\n")
            self.in_pre = False
        elif tag == "code" and self.in_inline_code:
            self.parts.append("`")
            self.in_inline_code = False
        elif tag in self._block_tags:
            self._newline()

    def handle_data(self, data: str) -> None:
        self.parts.append(data if self.in_pre else re.sub(r"\s+", " ", data))

    def text(self) -> str:
        value = "".join(self.parts).replace("\r\n", "\n")
        value = re.sub(r"[ \t]+\n", "\n", value)
        value = re.sub(r"\n[ \t]+", "\n", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip()

    def _newline(self) -> None:
        if self.parts and not self.parts[-1].endswith("\n"):
            self.parts.append("\n")


def html_to_text(value: str) -> str:
    parser = _StackOverflowHTMLParser()
    parser.feed(value)
    parser.close()
    return parser.text()


def _title_match_score(title: str, query: str) -> int:
    title_text = html.unescape(title).casefold()
    query_text = query.casefold()
    terms = [
        term
        for term in re.findall(r"[a-z0-9]+", query_text)
        if term not in {"kubernetes", "failed"}
    ]
    if query_text in title_text:
        return 4
    if any(re.search(pattern, title_text) for pattern in TITLE_PATTERNS.get(query, ())):
        return 3
    if terms and all(term in title_text for term in terms):
        return 2
    if any(term in title_text for term in terms):
        return 1
    return 0


def _timestamp(value: object) -> str:
    return datetime.fromtimestamp(int(str(value)), UTC).isoformat()


def _owner(item: dict[str, Any]) -> dict[str, str]:
    owner = item.get("owner")
    if not isinstance(owner, dict):
        return {"name": "unknown", "url": ""}
    return {
        "name": html.unescape(str(owner.get("display_name", "unknown"))),
        "url": str(owner.get("link", "")),
    }


def _request_json(
    client: httpx.Client,
    path: str,
    params: dict[str, str | int | float | bool | None],
    retries: int = 3,
) -> dict[str, Any]:
    for attempt in range(retries + 1):
        try:
            response = client.get(path, params=params)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise RuntimeError("Stack Exchange returned a non-object response")
            backoff = int(payload.get("backoff", 0) or 0)
            if backoff:
                time.sleep(min(backoff, 30))
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            if attempt >= retries:
                raise RuntimeError(f"Stack Exchange request failed: {path}") from exc
            time.sleep(2**attempt)
    raise RuntimeError("unreachable")


def collect(
    client: httpx.Client,
    queries: Iterable[str],
    *,
    per_query: int,
    api_key: str | None,
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]], int | None]:
    questions: dict[int, dict[str, Any]] = {}
    quota_remaining: int | None = None
    common: dict[str, str | int | float | bool | None] = {
        "site": "stackoverflow",
        "tagged": "kubernetes",
        "accepted": "true",
        "answers": 1,
        "sort": "votes",
        "order": "desc",
        "pagesize": per_query,
        "filter": "withbody",
    }
    if api_key:
        common["key"] = api_key

    for query in queries:
        payload = _request_json(client, "/search/advanced", {**common, "q": query})
        quota_remaining = int(payload["quota_remaining"]) if "quota_remaining" in payload else None
        for raw in payload.get("items", []):
            if not isinstance(raw, dict) or "accepted_answer_id" not in raw:
                continue
            question_id = int(raw["question_id"])
            existing = questions.setdefault(question_id, dict(raw))
            matches = existing.setdefault("matched_queries", [])
            if isinstance(matches, list) and query not in matches:
                matches.append(query)

    answer_ids = sorted({int(item["accepted_answer_id"]) for item in questions.values()})
    answers: dict[int, dict[str, Any]] = {}
    for offset in range(0, len(answer_ids), 100):
        batch = answer_ids[offset : offset + 100]
        params: dict[str, str | int | float | bool | None] = {
            "site": "stackoverflow",
            "filter": "withbody",
        }
        if api_key:
            params["key"] = api_key
        payload = _request_json(client, f"/answers/{';'.join(map(str, batch))}", params)
        quota_remaining = int(payload["quota_remaining"]) if "quota_remaining" in payload else None
        for raw in payload.get("items", []):
            if isinstance(raw, dict):
                answers[int(raw["answer_id"])] = raw
    return list(questions.values()), answers, quota_remaining


def select_cases(
    questions: list[dict[str, Any]],
    answers: dict[int, dict[str, Any]],
    *,
    limit: int,
    query_order: Iterable[str] | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    candidates = [
        (question, answers[int(question["accepted_answer_id"])])
        for question in questions
        if int(question["accepted_answer_id"]) in answers
        and len(html_to_text(str(question.get("body", "")))) >= 120
        and len(html_to_text(str(answers[int(question["accepted_answer_id"])].get("body", ""))))
        >= 60
    ]

    def base_score(pair: tuple[dict[str, Any], dict[str, Any]]) -> tuple[int, int]:
        return (
            int(pair[0].get("score", 0)) + int(pair[1].get("score", 0)),
            int(pair[0].get("view_count", 0)),
        )

    def relevance(
        pair: tuple[dict[str, Any], dict[str, Any]], query: str
    ) -> tuple[int, int, int]:
        question = pair[0]
        title = html.unescape(str(question.get("title", ""))).casefold()
        body = html_to_text(str(question.get("body", ""))).casefold()
        query_text = query.casefold()
        title_match = _title_match_score(title, query)
        incident_match = int(bool(INCIDENT_TITLE_PATTERN.search(title)))
        body_match = int(query_text in body)
        score, views = base_score(pair)
        return (
            incident_match * 10_000 + title_match * 1000 + body_match * 100 + score,
            score,
            views,
        )

    candidates.sort(key=base_score, reverse=True)
    selected: list[tuple[dict[str, Any], dict[str, Any]]] = []
    ordered_queries = list(
        query_order
        or dict.fromkeys(
            str(query)
            for pair in candidates
            for query in pair[0].get("matched_queries", [])
        )
    )
    while len(selected) < limit:
        added = False
        for query in ordered_queries:
            matching = [
                pair
                for pair in candidates
                if pair not in selected
                and query in pair[0].get("matched_queries", [])
                and _title_match_score(str(pair[0].get("title", "")), query) > 0
            ]
            if not matching:
                continue
            selected.append(max(matching, key=lambda pair: relevance(pair, query)))
            added = True
            if len(selected) >= limit:
                break
        if not added:
            break
    if len(selected) < limit:
        selected.extend(
            pair
            for pair in candidates
            if pair not in selected
            and any(
                _title_match_score(str(pair[0].get("title", "")), str(query)) > 0
                for query in pair[0].get("matched_queries", [])
            )
        )
    return selected[:limit]


def _write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    content = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records
    )
    temporary.write_text(
        content,
        encoding="utf-8",
    )
    temporary.replace(path)


def write_cases(
    output_dir: Path,
    cases: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    quota_remaining: int | None,
) -> None:
    inputs: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []
    raw: list[dict[str, Any]] = []
    input_markdown = ["# Real Kubernetes incidents: test inputs\n"]
    reference_markdown = ["# Real Kubernetes incidents: accepted answers\n"]

    for index, (question, answer) in enumerate(cases, 1):
        question_id = int(question["question_id"])
        answer_id = int(answer["answer_id"])
        case_id = f"so-{question_id}"
        title = html.unescape(str(question["title"]))
        source_url = str(question["link"])
        question_text = html_to_text(str(question["body"]))
        answer_text = html_to_text(str(answer["body"]))
        question_owner = _owner(question)
        answer_owner = _owner(answer)
        inputs.append(
            {
                "id": case_id,
                "source": "stackoverflow",
                "source_url": source_url,
                "title": title,
                "body": question_text,
                "tags": question.get("tags", []),
                "score": int(question.get("score", 0)),
                "view_count": int(question.get("view_count", 0)),
                "created_at": _timestamp(question["creation_date"]),
                "author": question_owner,
                "matched_queries": question.get("matched_queries", []),
                "license": "CC BY-SA",
                "license_url": LICENSE_URL,
            }
        )
        references.append(
            {
                "id": case_id,
                "accepted_answer_id": answer_id,
                "accepted_answer_url": f"https://stackoverflow.com/a/{answer_id}",
                "body": answer_text,
                "score": int(answer.get("score", 0)),
                "created_at": _timestamp(answer["creation_date"]),
                "author": answer_owner,
                "license": "CC BY-SA",
                "license_url": LICENSE_URL,
            }
        )
        raw.append({"id": case_id, "question": question, "accepted_answer": answer})
        input_markdown.extend(
            [
                f"\n## {index}. {title}\n",
                f"Source: {source_url}\n",
                "\nPaste only the following block into the diagnosis input:\n",
                "\n````text\n",
                f"{title}\n\n{question_text}\n",
                "````\n",
            ]
        )
        reference_markdown.extend(
            [
                f"\n## {index}. {title}\n",
                f"Accepted answer: https://stackoverflow.com/a/{answer_id}\n",
                f"\n{answer_text}\n",
            ]
        )

    _write_jsonl(output_dir / "inputs.jsonl", inputs)
    _write_jsonl(output_dir / "references.jsonl", references)
    _write_jsonl(output_dir / "raw" / "stack_overflow.jsonl", raw)
    (output_dir / "inputs.md").write_text("".join(input_markdown), encoding="utf-8")
    (output_dir / "references.md").write_text("".join(reference_markdown), encoding="utf-8")
    metadata = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source": "Stack Exchange API / Stack Overflow",
        "case_count": len(cases),
        "quota_remaining": quota_remaining,
        "license": "CC BY-SA",
        "license_url": LICENSE_URL,
        "separation": "inputs contain questions only; references contain accepted answers only",
    }
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect real Kubernetes incidents with held-out accepted answers"
    )
    parser.add_argument("--output-dir", type=Path, default=Path("eval/real_cases"))
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--per-query", type=int, default=20)
    parser.add_argument("--query", action="append", dest="queries")
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.limit < 1 or args.per_query < 1 or args.per_query > 100:
        raise SystemExit("--limit and --per-query must be positive; --per-query cannot exceed 100")
    api_key = os.getenv("STACKAPPS_KEY") or None
    with httpx.Client(
        base_url=API_BASE_URL,
        timeout=args.timeout,
        follow_redirects=True,
        headers={"User-Agent": "cloud-native-lightrag-evaluation/0.3"},
    ) as client:
        questions, answers, quota_remaining = collect(
            client,
            args.queries or DEFAULT_QUERIES,
            per_query=args.per_query,
            api_key=api_key,
        )
    cases = select_cases(
        questions,
        answers,
        limit=args.limit,
        query_order=args.queries or DEFAULT_QUERIES,
    )
    if not cases:
        raise SystemExit("No complete cases with accepted answers were returned")
    write_cases(args.output_dir, cases, quota_remaining=quota_remaining)
    print(
        f"collected={len(cases)} output={args.output_dir} "
        f"quota_remaining={quota_remaining if quota_remaining is not None else 'unknown'}"
    )


if __name__ == "__main__":
    main()
