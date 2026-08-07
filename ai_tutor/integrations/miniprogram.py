from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from dataclasses import dataclass, field

logger = logging.getLogger("ai_tutor.wx_miniprogram")


@dataclass
class MiniProgramClient:
    """微信小程序 code2session 客户端"""
    appid: str
    secret: str

    # access_token 缓存
    _token_cache: dict = field(default_factory=lambda: {"token": "", "expires_at": 0.0}, init=False, repr=False)
    _token_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def code_to_session(self, code: str) -> dict:
        """用临时 code 换取 openid 和 session_key。
        返回: { openid, session_key, unionid? }
        """
        url = (
            "https://api.weixin.qq.com/sns/jscode2session"
            f"?appid={self.appid}&secret={self.secret}&js_code={code}"
            "&grant_type=authorization_code"
        )
        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(f"code2session request failed: {exc}") from exc

        if "errcode" in data and data["errcode"] != 0:
            raise RuntimeError(
                f"code2session error: errcode={data.get('errcode')} errmsg={data.get('errmsg', '')}"
            )
        return data

    def get_access_token(self) -> str:
        """获取 access_token（自动缓存，提前 5 分钟刷新）。"""
        with self._token_lock:
            if time.time() < self._token_cache["expires_at"]:
                return self._token_cache["token"]
            # 需要刷新
            logger.info("刷新 access_token...")
            url = (
                "https://api.weixin.qq.com/cgi-bin/token"
                f"?grant_type=client_credential&appid={self.appid}&secret={self.secret}"
            )
            req = urllib.request.Request(url)
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                raise RuntimeError(f"access_token request failed: {exc}") from exc

            if "errcode" in data and data["errcode"] != 0:
                raise RuntimeError(
                    f"access_token error: errcode={data.get('errcode')} errmsg={data.get('errmsg', '')}"
                )
            token = data["access_token"]
            expires_in = data.get("expires_in", 7200)
            self._token_cache["token"] = token
            self._token_cache["expires_at"] = time.time() + expires_in - 300  # 提前 5 分钟刷新
            logger.info("access_token 已刷新，有效期 %ds", expires_in)
            return token
