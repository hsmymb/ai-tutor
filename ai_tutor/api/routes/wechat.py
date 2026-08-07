from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from ...config import Settings
from ...integrations.wechat import (
    WeChatCrypto,
    compact_wechat_answer,
    help_text,
    parse_message,
    render_text_response,
    verify_signature,
)
from ...persistence.repositories import TutorRepository, user_hash


def create_wechat_router(
    *,
    repository: TutorRepository,
    settings: Settings,
    get_agent_application: Callable[[], Any],
    check_rate_limit: Callable[[str], None],
    crypto: WeChatCrypto | None,
    background_tasks: set[asyncio.Task[Any]],
) -> APIRouter:
    router = APIRouter()
    logger = logging.getLogger("ai_tutor.wechat")

    def wrap_reply(reply_xml: str, timestamp: str, nonce: str) -> Response:
        if crypto and timestamp and nonce:
            try:
                return Response(crypto.encrypt(reply_xml, timestamp, nonce), media_type="application/xml")
            except Exception:
                logger.exception("微信公众号回复加密失败")
        return Response(reply_xml, media_type="application/xml")

    @router.get("/wechat/ping")
    def ping() -> PlainTextResponse:
        return PlainTextResponse("pong")

    @router.get("/wechat/callback")
    def verify(signature: str, timestamp: str, nonce: str, echostr: str) -> PlainTextResponse:
        if not verify_signature(
            token=settings.wechat_token,
            timestamp=timestamp,
            nonce=nonce,
            signature=signature,
        ):
            raise HTTPException(status_code=403, detail="invalid wechat signature")
        return PlainTextResponse(echostr)

    @router.post("/wechat/callback")
    async def callback(
        request: Request,
        timestamp: str = "",
        nonce: str = "",
        msg_signature: str = "",
    ) -> Response:
        raw_body = (await request.body()).decode("utf-8")
        if crypto and "<Encrypt>" in raw_body:
            try:
                xml_body = crypto.decrypt(raw_body, timestamp, nonce)
            except Exception:
                logger.exception("微信公众号消息解密失败")
                return PlainTextResponse("invalid message", status_code=400)
        else:
            xml_body = raw_body

        message = parse_message(xml_body)
        if message.msg_type == "event" and message.event.lower() == "subscribe":
            welcome = (
                "欢迎关注 AI智控！\n\n"
                "我是《自动控制原理》AI 答疑助手，你可以直接发送课程问题，如：\n"
                "• 根轨迹怎么画？\n• 劳斯判据怎么用？\n• 什么是频域裕度？\n\n"
                "发送「帮助」查看完整功能。"
            )
            return wrap_reply(render_text_response(message, welcome), timestamp, nonce)
        if message.msg_type != "text":
            return wrap_reply(render_text_response(message, "目前仅支持文本问题。发送「帮助」查看用法。"), timestamp, nonce)
        if repository.mark_wechat_seen(message.msg_id):
            return wrap_reply(render_text_response(message, "问题已收到，请稍后发送「继续」查看结果。"), timestamp, nonce)

        content = message.content.strip()
        if content.lower() == "help" or content == "帮助":
            return wrap_reply(render_text_response(message, help_text()), timestamp, nonce)
        if content == "继续":
            pending = repository.latest_pending_answer(message.from_user)
            answer = (
                compact_wechat_answer(pending["answer"], max_chars=2000)
                if pending
                else "暂无可继续查看的答案。你可以直接发送新的课程问题。"
            )
            return wrap_reply(render_text_response(message, answer), timestamp, nonce)
        if content in {"反馈 有用", "有用", "反馈有用"}:
            question_id = repository.get_last_question_id(message.from_user)
            if question_id:
                repository.record_feedback(question_id, useful=True)
            return wrap_reply(render_text_response(message, "收到反馈，谢谢。"), timestamp, nonce)
        if content in {"反馈 没用", "没用", "反馈没用"}:
            question_id = repository.get_last_question_id(message.from_user)
            if question_id:
                repository.record_feedback(question_id, useful=False)
            return wrap_reply(
                render_text_response(message, "收到反馈，我会把这类问题列入老师复核清单。"),
                timestamp,
                nonce,
            )

        try:
            check_rate_limit(f"wechat:{message.from_user}")
        except HTTPException:
            return wrap_reply(render_text_response(message, "提问太频繁了，请稍等一会儿再试。"), timestamp, nonce)

        thread_id = f"wechat:{user_hash(message.from_user)}"
        task = asyncio.create_task(
            get_agent_application().answer(
                content,
                user_id=message.from_user,
                thread_id=thread_id,
                channel="wechat",
            )
        )
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)
        try:
            result = await asyncio.wait_for(asyncio.shield(task), settings.wechat_sync_timeout_seconds)
            compact_answer = compact_wechat_answer(
                result.answer, max_chars=settings.wechat_answer_max_chars
            )
            if compact_answer != result.answer:
                repository.cache_pending_answer(message.from_user, content, result.as_dict())
            return wrap_reply(render_text_response(message, compact_answer), timestamp, nonce)
        except asyncio.TimeoutError:
            task.add_done_callback(
                _background_cache_callback(
                    repository=repository,
                    user_id=message.from_user,
                    question=content,
                    thread_id=thread_id,
                    logger=logger,
                )
            )
            return wrap_reply(
                render_text_response(message, "已收到问题，正在结合课程资料生成答案。稍后发送「继续」查看结果。"),
                timestamp,
                nonce,
            )
        except Exception:
            logger.exception("微信公众号同步问答失败")
            return wrap_reply(render_text_response(message, "本次回答暂时无法完成，请稍后重新提问。"), timestamp, nonce)

    return router


def _background_cache_callback(
    *,
    repository: TutorRepository,
    user_id: str,
    question: str,
    thread_id: str,
    logger: logging.Logger,
) -> Callable[[asyncio.Task[Any]], None]:
    def cache(done: asyncio.Task[Any]) -> None:
        try:
            payload = done.result().as_dict()
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("微信公众号后台问答失败")
            payload = {
                "answer": "本次回答暂时无法完成，请稍后重新提问。",
                "topic": "unknown",
                "confidence": "low",
                "answered_from_materials": False,
                "sources": [],
                "thread_id": thread_id,
            }
        repository.cache_pending_answer(user_id, question, payload)

    return cache
