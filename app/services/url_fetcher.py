from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


class SharedChatFetchError(Exception):
    pass


@dataclass(frozen=True)
class SharedChatContent:
    url: str
    text: str


def fetch_shared_chat_content(url: str) -> SharedChatContent:
    """
    Mock-friendly fetch interface.
    Replace this function with a real HTTP implementation later without
    changing the summarization or route layers.
    """
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SharedChatFetchError("URL形式が不正です。http:// または https:// で始まるURLを入力してください。")

    if "fail" in url.lower():
        raise SharedChatFetchError("モック取得で失敗しました。URLに 'fail' が含まれるため失敗扱いにしています。")

    path_hint = parsed.path.strip("/") or "shared-chat"
    normalized_hint = path_hint.replace("-", " ").replace("_", " ")
    mock_text = (
        f"共有URL: {url}\n"
        f"会話の概要: ChatGPT共有会話のモック本文です。\n"
        f"取り組み内容: {normalized_hint} に関する実装や調査を進めました。\n"
        f"詰まりポイント: {normalized_hint} の前提条件と仕様差分を確認しています。\n"
        f"状態: {normalized_hint} はまだ途中段階で、決め切れていない論点があります。\n"
        f"次の候補: {normalized_hint} を分解し、必要な検索語と実装タスクを整理します。\n"
    )
    return SharedChatContent(url=url, text=mock_text)
