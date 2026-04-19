from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from urllib import error, request
from urllib.parse import urlparse


class SharedChatFetchError(Exception):
    pass


@dataclass(frozen=True)
class SharedChatContent:
    url: str
    text: str


def fetch_shared_chat_content(url: str) -> SharedChatContent:
    parsed = urlparse(url)
    validate_shared_chat_url(parsed)

    html = download_shared_chat_html(url)
    text = extract_conversation_text(html)
    if not text:
        raise SharedChatFetchError("共有URLの本文を抽出できませんでした。ページ構造が変わった可能性があります。")

    return SharedChatContent(url=url, text=text)


def validate_shared_chat_url(parsed_url) -> None:
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise SharedChatFetchError("URL形式が不正です。http:// または https:// で始まるURLを入力してください。")

    host = parsed_url.netloc.lower()
    if host not in {"chatgpt.com", "www.chatgpt.com", "chat.openai.com"}:
        raise SharedChatFetchError("ChatGPTの共有URLのみ対応しています。")

    if not parsed_url.path.strip("/").startswith("share/"):
        raise SharedChatFetchError("ChatGPT共有URLの形式ではありません。`https://chatgpt.com/share/...` を入力してください。")


def download_shared_chat_html(url: str) -> str:
    req = request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        },
        method="GET",
    )
    try:
        with request.urlopen(req, timeout=30) as response:
            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                raise SharedChatFetchError("共有URLからHTMLを取得できませんでした。")
            return response.read().decode("utf-8", errors="replace")
    except error.HTTPError as exc:
        if exc.code == 404:
            raise SharedChatFetchError("共有URLが見つかりません。リンクが無効化された可能性があります。") from exc
        if exc.code in {401, 403}:
            raise SharedChatFetchError("共有URLへアクセスできませんでした。公開範囲またはアクセス制限を確認してください。") from exc
        raise SharedChatFetchError(f"共有URLの取得に失敗しました: HTTP {exc.code}") from exc
    except error.URLError as exc:
        raise SharedChatFetchError(f"共有URLへ接続できませんでした: {exc.reason}") from exc


def extract_conversation_text(html: str) -> str:
    router_stream_text = extract_from_react_router_stream(html)
    if router_stream_text:
        return router_stream_text

    json_text = extract_next_data_json(html)
    if json_text:
        try:
            data = json.loads(json_text)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            structured = extract_from_next_data(data)
            if structured:
                return structured

    dom_text = extract_from_dom(html)
    if dom_text:
        return dom_text

    return ""


def extract_from_react_router_stream(html: str) -> str:
    match = re.search(r'enqueue\((".*?")\)', html, flags=re.DOTALL)
    if not match:
        return ""

    try:
        stream = json.loads(json.loads(match.group(1)))
    except json.JSONDecodeError:
        return ""

    if not isinstance(stream, list) or not stream:
        return ""

    try:
        resolved = resolve_stream_object(stream, stream[0])
        route_data = nested_get(resolved, "loaderData", "routes/share.$shareId.($action)", "serverResponse", "data")
        if not isinstance(route_data, dict):
            return ""

        ordered_nodes = route_data.get("linear_conversation")
        if isinstance(ordered_nodes, list):
            rendered = render_linear_conversation(ordered_nodes)
            if rendered:
                return rendered

        mapping = route_data.get("mapping")
        if isinstance(mapping, dict):
            rendered = render_mapping_messages(mapping)
            if rendered:
                return rendered
    except Exception:
        return ""

    return ""


def resolve_stream_object(stream: list, obj, depth: int = 0):
    if depth > 12:
        return obj

    if isinstance(obj, dict):
        resolved = {}
        for key, value in obj.items():
            resolved_key = resolve_stream_key(stream, key)
            resolved[resolved_key] = resolve_stream_object(stream, resolve_stream_ref(stream, value), depth + 1)
        return resolved

    if isinstance(obj, list):
        return [resolve_stream_object(stream, resolve_stream_ref(stream, item), depth + 1) for item in obj]

    return obj


def resolve_stream_key(stream: list, key):
    if isinstance(key, str) and key.startswith("_") and key[1:].isdigit():
        key_index = int(key[1:])
        if 0 <= key_index < len(stream):
            return stream[key_index]
    return key


def resolve_stream_ref(stream: list, value):
    if isinstance(value, int) and 0 <= value < len(stream):
        return stream[value]
    return value


def render_linear_conversation(nodes: list) -> str:
    chunks = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        message = node.get("message", node)
        if not isinstance(message, dict):
            continue
        role = extract_role(message)
        text = extract_message_text(message)
        if not text or should_skip_message(message):
            continue
        chunks.append(f"{role}:\n{text}")
    return "\n\n".join(chunks).strip()


def render_mapping_messages(mapping: dict) -> str:
    chunks = []
    for node in mapping.values():
        if not isinstance(node, dict):
            continue
        message = node.get("message")
        if not isinstance(message, dict):
            continue
        role = extract_role(message)
        text = extract_message_text(message)
        if not text or should_skip_message(message):
            continue
        chunks.append(f"{role}:\n{text}")
    return "\n\n".join(chunks).strip()


def should_skip_message(message: dict) -> bool:
    metadata = message.get("metadata")
    if not isinstance(metadata, dict):
        return False
    if metadata.get("is_visually_hidden_from_conversation"):
        return True
    content_type = nested_get(message, "content", "content_type")
    return content_type == "model_editable_context"


def extract_next_data_json(html: str) -> str:
    match = re.search(
        r'<script[^>]+id="__NEXT_DATA__"[^>]*type="application/json"[^>]*>(.*?)</script>',
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return unescape(match.group(1).strip()) if match else ""


def extract_from_next_data(data: dict) -> str:
    candidates = [
        nested_get(data, "props", "pageProps", "sharedConversation", "messages"),
        nested_get(data, "props", "pageProps", "serverResponse", "data", "messages"),
        nested_get(data, "props", "pageProps", "conversation", "messages"),
    ]
    for messages in candidates:
        rendered = render_messages(messages)
        if rendered:
            return rendered
    return ""


def render_messages(messages) -> str:
    if not isinstance(messages, list):
        return ""

    chunks = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = extract_role(message)
        text = extract_message_text(message)
        if text:
            chunks.append(f"{role}:\n{text}")
    return "\n\n".join(chunks).strip()


def extract_role(message: dict) -> str:
    role = nested_get(message, "author", "role")
    if role == "assistant":
        return "Assistant"
    if role == "user":
        return "User"
    if role == "tool":
        return "Tool"
    return "Message"


def extract_message_text(message: dict) -> str:
    for candidate in (
        nested_get(message, "content"),
        nested_get(message, "message", "content"),
        nested_get(message, "text"),
        nested_get(message, "body"),
    ):
        text = flatten_content(candidate)
        if text:
            return text
    return ""


def flatten_content(content) -> str:
    if isinstance(content, str):
        return clean_text(content)

    if isinstance(content, list):
        return join_non_empty([flatten_content(item) for item in content])

    if not isinstance(content, dict):
        return ""

    for field in ("text", "result", "caption", "title", "value", "markdown", "plain_text"):
        value = content.get(field)
        if isinstance(value, str) and value.strip():
            return clean_text(value)

    for field in ("parts", "content", "items"):
        value = content.get(field)
        if isinstance(value, list):
            joined = join_non_empty([flatten_content(item) for item in value])
            if joined:
                return joined

    if isinstance(content.get("text"), dict):
        nested_text = flatten_content(content["text"])
        if nested_text:
            return nested_text

    return ""


def extract_from_dom(html: str) -> str:
    parser = SharedChatHTMLParser()
    parser.feed(html)
    return parser.render()


def nested_get(data, *keys):
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def clean_text(value: str) -> str:
    text = unescape(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def join_non_empty(parts: list[str]) -> str:
    return "\n".join(part for part in parts if part).strip()


class SharedChatHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.capture_depth = 0
        self.current_role = "Message"
        self.current_chunks: list[str] = []
        self.messages: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        attrs_dict = dict(attrs)
        role = attrs_dict.get("data-message-author-role")
        if role:
            self.capture_depth = 1
            self.current_role = "Assistant" if role == "assistant" else "User" if role == "user" else "Message"
            self.current_chunks = []
            return
        if self.capture_depth:
            self.capture_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if not self.capture_depth:
            return
        self.capture_depth -= 1
        if self.capture_depth == 0:
            text = clean_text("".join(self.current_chunks))
            if text:
                self.messages.append(f"{self.current_role}:\n{text}")
            self.current_role = "Message"
            self.current_chunks = []

    def handle_data(self, data: str) -> None:
        if self.capture_depth:
            self.current_chunks.append(data)

    def render(self) -> str:
        return "\n\n".join(self.messages).strip()
