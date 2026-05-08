from __future__ import annotations

import hashlib
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass


@dataclass(frozen=True)
class WeChatMessage:
    to_user: str
    from_user: str
    create_time: int
    msg_type: str
    content: str
    msg_id: str = ""


def verify_signature(*, token: str, timestamp: str, nonce: str, signature: str) -> bool:
    values = sorted([token, timestamp, nonce])
    expected = hashlib.sha1("".join(values).encode("utf-8")).hexdigest()
    return expected == signature


def parse_message(xml_body: str) -> WeChatMessage:
    root = ET.fromstring(xml_body)

    def text(name: str, default: str = "") -> str:
        node = root.find(name)
        return node.text if node is not None and node.text is not None else default

    return WeChatMessage(
        to_user=text("ToUserName"),
        from_user=text("FromUserName"),
        create_time=int(text("CreateTime", "0")),
        msg_type=text("MsgType"),
        content=text("Content").strip(),
        msg_id=text("MsgId"),
    )


def _cdata(text: str) -> str:
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def render_text_response(message: WeChatMessage, content: str) -> str:
    return (
        "<xml>"
        f"<ToUserName>{_cdata(message.from_user)}</ToUserName>"
        f"<FromUserName>{_cdata(message.to_user)}</FromUserName>"
        f"<CreateTime>{int(time.time())}</CreateTime>"
        "<MsgType><![CDATA[text]]></MsgType>"
        f"<Content>{_cdata(content)}</Content>"
        "</xml>"
    )


def help_text() -> str:
    return (
        "AI智控《自动控制原理》答疑助手\n"
        "1. 直接发送课程问题，如：根轨迹是什么？\n"
        "2. 发送“继续”查看后台生成的上一条答案。\n"
        "3. 发送“反馈 有用”或“反馈 没用”帮助老师优化资料库。"
    )


def compact_wechat_answer(answer: str, *, max_chars: int = 580) -> str:
    if len(answer) <= max_chars:
        return answer
    return answer[: max_chars - 36].rstrip() + "\n\n答案较长，发送“继续”查看完整结果。"
