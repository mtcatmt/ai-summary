from __future__ import annotations

import json
import re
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


@dataclass(frozen=True)
class ConversationTurn:
    role: str
    text: str


def build_summary(project_name: str, contents: list[UrlSummaryInput], config: AppConfig) -> SummaryDraft:
    if not contents:
        raise SummaryGenerationError("要約対象の本文がありません。")

    if config.openai_api_key:
        try:
            return build_summary_with_openai(project_name, contents, config)
        except Exception:
            pass

    return build_fallback_summary(project_name, contents)


def build_summary_with_openai(
    project_name: str,
    contents: list[UrlSummaryInput],
    config: AppConfig,
) -> SummaryDraft:
    compiled_input = "\n\n".join(
        f"[URL ID: {item.url_id}]\nURL: {item.url}\n本文:\n{item.text[:5000]}"
        for item in contents
    )
    prompt = f"""
あなたは、複数の ChatGPT 共有会話をプロジェクト単位で整理する要約アシスタントです。
次の JSON だけを返してください。

{{
  "title": "20文字前後の短いタイトル",
  "what_we_did": "この会話群で何をしたか",
  "blockers": "どこで詰まったか。なければ『大きな詰まりは見当たらない』",
  "status": "未解決 または 解決済み",
  "next_steps": "次にやること",
  "search_terms": ["検索語1", "検索語2", "検索語3"]
}}

条件:
- 元の会話内容に沿って具体的に書く
- URLごとの差分をならして、プロジェクト全体の動きとしてまとめる
- 誇張しない
- title が空なら推測可能な短いタイトルを返す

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
        "max_output_tokens": 700,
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
        raise SummaryGenerationError("OpenAIの応答から要約を取得できませんでした。")

    try:
        parsed = json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise SummaryGenerationError("OpenAIの応答JSONを解釈できませんでした。") from exc

    title = safe_title(parsed.get("title"), project_name, contents)
    return SummaryDraft(
        title=title,
        markdown=render_markdown(
            title=title,
            project_name=project_name,
            count=len(contents),
            what_we_did=normalize_text(parsed.get("what_we_did"), "会話内容を整理しました。"),
            blockers=normalize_text(parsed.get("blockers"), "大きな詰まりは見当たりませんでした。"),
            status=normalize_status(parsed.get("status")),
            next_steps=normalize_text(parsed.get("next_steps"), "次の作業候補を整理してください。"),
            search_terms=normalize_terms(parsed.get("search_terms"), project_name, contents),
            urls=[item.url for item in contents],
        ),
        source_url_ids=[item.url_id for item in contents],
        used_fallback=False,
    )


def build_fallback_summary(project_name: str, contents: list[UrlSummaryInput]) -> SummaryDraft:
    turns = collect_turns(contents)
    title = safe_title("", project_name, contents)
    what_we_did = build_fallback_what_we_did(turns, contents)
    blockers = build_fallback_blockers(turns)
    status = infer_fallback_status(turns)
    next_steps = build_fallback_next_steps(turns, contents)
    search_terms = build_fallback_terms(project_name, turns, contents)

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


def collect_turns(contents: list[UrlSummaryInput]) -> list[ConversationTurn]:
    turns: list[ConversationTurn] = []
    for item in contents:
        turns.extend(parse_turns(item.text))
    return turns


def parse_turns(text: str) -> list[ConversationTurn]:
    turns: list[ConversationTurn] = []
    current_role: str | None = None
    buffer: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if line in {"User:", "Assistant:", "Tool:", "Message:"}:
            if current_role and buffer:
                turns.append(ConversationTurn(current_role, clean_joined_text(buffer)))
            current_role = line[:-1]
            buffer = []
            continue
        if current_role is not None:
            buffer.append(line)

    if current_role and buffer:
        turns.append(ConversationTurn(current_role, clean_joined_text(buffer)))
    return [turn for turn in turns if turn.text]


def build_fallback_what_we_did(turns: list[ConversationTurn], contents: list[UrlSummaryInput]) -> str:
    user_points = summarize_turns([turn.text for turn in turns if turn.role == "User"], max_items=3)
    assistant_points = summarize_turns([turn.text for turn in turns if turn.role == "Assistant"], max_items=2)

    lines = ["会話本文から、直近の論点と対応内容を整理しました。"]
    if user_points:
        lines.append("ユーザー側の主なテーマ:")
        lines.extend(f"- {point}" for point in user_points)
    if assistant_points:
        lines.append("アシスタント側の主な返答:")
        lines.extend(f"- {point}" for point in assistant_points)
    if not user_points and not assistant_points:
        lines.append(f"- {extract_url_hint(contents[0].url)} に関する会話を取り込みました。")
    return "\n".join(lines)


def build_fallback_blockers(turns: list[ConversationTurn]) -> str:
    combined = " ".join(turn.text for turn in turns)
    hints = []
    keyword_groups = {
        "仕様の曖昧さ": ["仕様", "要件", "前提", "条件"],
        "実装エラーや例外対応": ["error", "exception", "例外", "失敗", "バグ"],
        "調査不足や情報整理": ["調査", "research", "比較", "検証", "整理"],
        "設計の分岐判断": ["設計", "構成", "分離", "方針", "選定"],
    }
    lower = combined.lower()
    for label, keywords in keyword_groups.items():
        if any(keyword in combined or keyword in lower for keyword in keywords):
            hints.append(label)

    if not hints:
        return "大きな詰まりは断定できませんでしたが、会話に出てきた論点の優先順位づけが必要そうです。"
    return "、".join(hints[:3]) + " が詰まりどころとして見えます。"


def infer_fallback_status(turns: list[ConversationTurn]) -> str:
    combined = " ".join(turn.text for turn in turns)
    lower = combined.lower()
    solved_markers = ["解決済み", "解決した", "done", "fixed", "完了"]
    unsolved_markers = ["未解決", "まだ", "pending", "todo", "これから"]

    if any(marker in lower or marker in combined for marker in solved_markers):
        if not any(marker in lower or marker in combined for marker in unsolved_markers):
            return "解決済み"
    return "未解決"


def build_fallback_next_steps(turns: list[ConversationTurn], contents: list[UrlSummaryInput]) -> str:
    actions = []
    combined = " ".join(turn.text for turn in turns)
    lower = combined.lower()

    if any(keyword in combined for keyword in ["仕様", "要件", "前提"]):
        actions.append("仕様と前提条件を箇条書きで固定する")
    if any(keyword in lower for keyword in ["error", "exception", "bug"]) or "例外" in combined:
        actions.append("失敗条件と再現手順を整理して切り分ける")
    if any(keyword in combined for keyword in ["調査", "比較", "候補"]) or "research" in lower:
        actions.append("候補案を比較し、採用案と保留案を分ける")
    if any(keyword in combined for keyword in ["実装", "コード", "関数", "ルート"]) or "implement" in lower:
        actions.append("次に実装する単位を小さく切って順に進める")

    if not actions:
        hint = extract_url_hint(contents[0].url)
        if hint:
            actions.append(f"{hint} に関する次タスクを1つに絞る")
        else:
            actions.append("会話で出てきた論点を次の作業単位に分ける")

    deduped = []
    for action in actions:
        if action not in deduped:
            deduped.append(action)
    return "\n".join(f"- {action}" for action in deduped[:4])


def build_fallback_terms(
    project_name: str,
    turns: list[ConversationTurn],
    contents: list[UrlSummaryInput],
) -> list[str]:
    combined = " ".join(turn.text for turn in turns)
    lower = combined.lower()
    terms = [project_name]
    vocab = {
        "仕様": "仕様整理",
        "要件": "要件整理",
        "error": "エラー対処",
        "exception": "例外処理",
        "バグ": "バグ調査",
        "調査": "調査メモ整理",
        "research": "research notes",
        "sqlite": "sqlite 運用",
        "flask": "flask 実装",
        "api": "api 設計",
        "設計": "設計見直し",
    }
    for key, label in vocab.items():
        if key in lower or key in combined:
            terms.append(label)
    for item in contents:
        hint = extract_url_hint(item.url)
        if hint:
            terms.append(hint)

    deduped = []
    for term in terms:
        cleaned = term.strip()
        if cleaned and cleaned not in deduped:
            deduped.append(cleaned)
    return deduped[:5]


def summarize_turns(texts: list[str], max_items: int) -> list[str]:
    summaries = []
    for text in texts:
        cleaned = summarize_text_block(text)
        if cleaned and cleaned not in summaries:
            summaries.append(cleaned)
        if len(summaries) >= max_items:
            break
    return summaries


def summarize_text_block(text: str) -> str:
    text = clean_joined_text(text.splitlines())
    if not text:
        return ""

    for separator in [". ", "\n", "。", "? ", "! "]:
        parts = [part.strip() for part in text.split(separator) if part.strip()]
        if parts:
            return trim_sentence(parts[0])
    return trim_sentence(text)


def trim_sentence(text: str, limit: int = 120) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rstrip()


def extract_url_hint(url: str) -> str:
    tail = url.rstrip("/").split("/")[-1]
    if re.fullmatch(r"[0-9a-fA-F-]{20,}", tail or ""):
        return ""
    tail = tail.replace("-", " ").replace("_", " ").strip()
    return tail[:40]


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


def safe_title(value: object, project_name: str, contents: list[UrlSummaryInput]) -> str:
    title = normalize_text(value, "").strip()
    if title:
        return title[:40]

    user_turns = []
    for item in contents:
        user_turns.extend(turn.text for turn in parse_turns(item.text) if turn.role == "User")
    if user_turns:
        candidate = summarize_text_block(user_turns[0])
        if candidate:
            return shorten_title(candidate)

    hint = extract_url_hint(contents[0].url) if contents else ""
    if hint:
        return shorten_title(hint)
    return shorten_title(f"{project_name} 要約")


def normalize_text(value: object, default: str) -> str:
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned:
            return cleaned
    return default


def normalize_status(value: object) -> str:
    text = normalize_text(value, "未解決")
    if "解決済み" in text or ("解決" in text and "未" not in text):
        return "解決済み"
    return "未解決"


def normalize_terms(value: object, project_name: str, contents: list[UrlSummaryInput]) -> list[str]:
    if isinstance(value, list):
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        if cleaned:
            return cleaned[:5]
    return build_fallback_terms(project_name, [], contents)


def clean_joined_text(lines: list[str]) -> str:
    text = "\n".join(line.strip() for line in lines if line.strip())
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def shorten_title(text: str, limit: int = 40) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    for separator in ["。", ".", "?", "!", ":", " - "]:
        if separator in text:
            text = text.split(separator, 1)[0].strip()
            break
    if len(text) > limit:
        text = text[:limit].rstrip()
    return text or "要約"
