from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from urllib import error, request

from ..config import AppConfig


class SummaryGenerationError(Exception):
    pass


@dataclass(frozen=True)
class UrlSummaryInput:
    url_id: int
    url: str
    text: str


@dataclass(frozen=True)
class SummaryDraft:
    title: str
    markdown: str
    source_url_ids: list[int]
    used_fallback: bool


def build_summary(project_name: str, contents: list[UrlSummaryInput], config: AppConfig) -> SummaryDraft:
    if not contents:
        raise SummaryGenerationError("要約対象の本文がありません。")

    if config.openai_api_key:
        try:
            return build_summary_with_openai(project_name, contents, config)
        except Exception:
            fallback = build_fallback_summary(project_name, contents)
            return SummaryDraft(
                title=fallback.title,
                markdown=fallback.markdown,
                source_url_ids=fallback.source_url_ids,
                used_fallback=True,
            )

    fallback = build_fallback_summary(project_name, contents)
    return SummaryDraft(
        title=fallback.title,
        markdown=fallback.markdown,
        source_url_ids=fallback.source_url_ids,
        used_fallback=True,
    )


def build_summary_with_openai(
    project_name: str,
    contents: list[UrlSummaryInput],
    config: AppConfig,
) -> SummaryDraft:
    compiled_input = "\n\n".join(
        f"[URL ID: {item.url_id}]\nURL: {item.url}\n本文:\n{item.text[:3000]}"
        for item in contents
    )
    prompt = f"""
あなたは共有されたChatGPT会話を、プロジェクト管理用に短く整理するアシスタントです。
次のJSONだけを返してください。

{{
  "title": "20文字前後の短い要約タイトル",
  "what_we_did": "何をしたか",
  "blockers": "どこで詰まったか",
  "status": "未解決 または 解決済み",
  "next_steps": "次にやること",
  "search_terms": ["語1", "語2", "語3"]
}}

プロジェクト名: {project_name}
対象会話:
{compiled_input}
""".strip()
    payload = {
        "model": config.openai_model,
        "input": [
            {
                "role": "user",
                "content": [{"type": "input_text", "text": prompt}],
            }
        ],
        "text": {"format": {"type": "json_object"}},
        "max_output_tokens": 500,
    }
    req = request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config.openai_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise SummaryGenerationError(f"OpenAI APIエラー: {exc.code} {detail[:200]}") from exc
    except error.URLError as exc:
        raise SummaryGenerationError(f"OpenAI APIへ接続できませんでした: {exc.reason}") from exc

    output_text = extract_output_text(body)
    if not output_text:
        raise SummaryGenerationError("OpenAIの応答から要約テキストを取得できませんでした。")

    try:
        parsed = json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise SummaryGenerationError("OpenAIの応答JSONを解釈できませんでした。") from exc

    title = safe_title(parsed.get("title"))
    return SummaryDraft(
        title=title,
        markdown=render_markdown(
            title=title,
            project_name=project_name,
            count=len(contents),
            what_we_did=normalize_text(parsed.get("what_we_did"), "会話内容を整理しました。"),
            blockers=normalize_text(parsed.get("blockers"), "大きな詰まりは特定できませんでした。"),
            status=normalize_status(parsed.get("status")),
            next_steps=normalize_text(parsed.get("next_steps"), "次の実装タスクを細分化してください。"),
            search_terms=normalize_terms(parsed.get("search_terms")),
            urls=[item.url for item in contents],
        ),
        source_url_ids=[item.url_id for item in contents],
        used_fallback=False,
    )


def build_fallback_summary(project_name: str, contents: list[UrlSummaryInput]) -> SummaryDraft:
    title = safe_title(f"{project_name} 進捗要約")
    what_we_did = build_fallback_what_we_did(contents)
    blockers = build_fallback_blockers(contents)
    status = infer_fallback_status(contents)
    next_steps = build_fallback_next_steps(contents)
    search_terms = build_fallback_terms(project_name, contents)
    markdown = render_markdown(
        title=title,
        project_name=project_name,
        count=len(contents),
        what_we_did=what_we_did,
        blockers=blockers,
        status=status,
        next_steps=next_steps,
        search_terms=search_terms,
        urls=[item.url for item in contents],
    )
    return SummaryDraft(
        title=title,
        markdown=markdown,
        source_url_ids=[item.url_id for item in contents],
        used_fallback=True,
    )


def render_markdown(
    *,
    title: str,
    project_name: str,
    count: int,
    what_we_did: str,
    blockers: str,
    status: str,
    next_steps: str,
    search_terms: list[str],
    urls: list[str],
) -> str:
    today = datetime.now().strftime("%m/%d")
    terms_text = "\n".join(f"* {term}" for term in search_terms)
    urls_text = "\n".join(f"* {url}" for url in urls)
    return f"""# {title}

* 作成日: {today}
* プロジェクト: {project_name}
* 対象URL数: {count}

## 何をしたか

{what_we_did}

## どこで詰まったか

{blockers}

## 状態

{status}

## 次にやること

{next_steps}

## ChatGPT検索で打つ語

{terms_text}

## 参照URL

{urls_text}
"""


def extract_output_text(body: dict) -> str:
    if isinstance(body.get("output_text"), str):
        return body["output_text"]

    output = body.get("output", [])
    for item in output:
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str):
                return text
    return ""


def safe_title(value: object) -> str:
    title = normalize_text(value, "").strip()
    return title[:40] if title else "要約"


def normalize_text(value: object, default: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def normalize_status(value: object) -> str:
    text = normalize_text(value, "未解決")
    return "解決済み" if "解決" in text and "未" not in text else "未解決"


def normalize_terms(value: object) -> list[str]:
    if isinstance(value, list):
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        if cleaned:
            return cleaned[:5]
    return ["仕様整理", "失敗URLの原因", "次の実装タスク"]


def build_fallback_what_we_did(contents: list[UrlSummaryInput]) -> str:
    bullets = []
    for item in contents[:3]:
        summary = summarize_source_text(item.text)
        bullets.append(f"- {summary} ({item.url})")
    joined = "\n".join(bullets)
    return f"今回処理した共有URLから拾えた内容を整理しました。\n{joined}"


def build_fallback_blockers(contents: list[UrlSummaryInput]) -> str:
    text = " ".join(item.text for item in contents).lower()
    hints = []
    if "error" in text or "例外" in text:
        hints.append("例外やエラー対応が論点になっています。")
    if "仕様" in text:
        hints.append("仕様の曖昧さが詰まりどころです。")
    if "調査" in text or "research" in text:
        hints.append("調査結果の整理と次の判断が必要です。")
    if not hints:
        hints.append("共有本文からは大きな詰まりを断定できないため、論点の棚卸しが必要です。")
    return " ".join(hints)


def infer_fallback_status(contents: list[UrlSummaryInput]) -> str:
    text = " ".join(item.text for item in contents)
    if "解決済み" in text:
        return "解決済み"
    return "未解決"


def build_fallback_next_steps(contents: list[UrlSummaryInput]) -> str:
    actions = []
    for item in contents[:3]:
        action = infer_next_action(item.text, item.url)
        if action not in actions:
            actions.append(action)
    return "\n".join(f"- {action}" for action in actions)


def build_fallback_terms(project_name: str, contents: list[UrlSummaryInput]) -> list[str]:
    terms = [project_name]
    vocabulary = {
        "仕様": "仕様整理",
        "error": "エラー対処",
        "例外": "例外処理",
        "調査": "調査メモ整理",
        "sqlite": "sqlite 運用",
        "flask": "flask 実装",
        "api": "api 設計",
    }
    text = " ".join(item.text.lower() for item in contents)
    for key, label in vocabulary.items():
        if key in text and label not in terms:
            terms.append(label)
    terms.extend(extract_url_terms(contents))
    deduped = []
    for term in terms:
        clean = term.strip()
        if clean and clean not in deduped:
            deduped.append(clean)
    return deduped[:5]


def summarize_source_text(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) >= 3 and ":" in lines[2]:
        return lines[2].split(":", 1)[1].strip()[:90]
    if len(lines) >= 4 and ":" in lines[3]:
        return lines[3].split(":", 1)[1].strip()[:90]
    for line in lines:
        if line.startswith("共有URL:"):
            continue
        if ":" in line:
            _, value = line.split(":", 1)
            value = value.strip()
            if value:
                return value[:90]
    return lines[0][:90] if lines else "会話内容を取得しました"


def infer_next_action(text: str, url: str) -> str:
    lower = text.lower()
    if "仕様" in text:
        return "仕様の未確定部分を箇条書きで洗い出す"
    if "error" in lower or "例外" in text:
        return "エラー条件と再現手順を整理する"
    if "調査" in text or "research" in lower:
        return "調査結果から採用案と保留案を分ける"
    return f"URL {url} の論点を次タスクへ分解する"


def extract_url_terms(contents: list[UrlSummaryInput]) -> list[str]:
    terms = []
    for item in contents:
        pieces = item.url.rstrip("/").split("/")
        if pieces:
            tail = pieces[-1].replace("-", " ").replace("_", " ").strip()
            if tail:
                terms.append(tail[:30])
    return terms
