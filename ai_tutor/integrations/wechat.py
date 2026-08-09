from __future__ import annotations

import base64
import hashlib
import os
import re
import struct
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass


# ── 消息加解密（安全模式）─────────────────────────────────────────

class WeChatCrypto:
    """微信公众号消息加解密（AES-128-CBC + PKCS#7）。

    用法：
        crypto = WeChatCrypto(token, encoding_aes_key, appid)
        # 解密收到的加密消息
        xml = crypto.decrypt(encrypted_xml, timestamp, nonce)
        # 加密回复消息
        encrypted = crypto.encrypt(reply_xml, timestamp, nonce)
    """

    def __init__(self, token: str, encoding_aes_key: str, appid: str):
        self.token = token
        self.appid = appid
        # EncodingAESKey 是 base64 编码的 32 字节密钥（43 字符 + 填充）
        self._aes_key = base64.b64decode(encoding_aes_key + "=")
        self._iv = self._aes_key[:16]

    def _pkcs7_pad(self, data: bytes) -> bytes:
        block_size = 32
        pad_len = block_size - (len(data) % block_size)
        return data + bytes([pad_len] * pad_len)

    def _pkcs7_unpad(self, data: bytes) -> bytes:
        pad_len = data[-1]
        return data[:-pad_len]

    def decrypt(self, encrypted_msg: str, timestamp: str, nonce: str) -> str:
        """解密微信加密消息，返回原始 XML 字符串。"""
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        root = ET.fromstring(encrypted_msg)
        encrypted = root.findtext("Encrypt", "")

        cipher_data = base64.b64decode(encrypted)
        cipher = Cipher(algorithms.AES(self._aes_key), modes.CBC(self._iv))
        decryptor = cipher.decryptor()
        plain = decryptor.update(cipher_data) + decryptor.finalize()
        plain = self._pkcs7_unpad(plain)
        # 提取内容：16 字节随机 + 4 字节长度 + 内容 + appid
        content_len = struct.unpack(">I", plain[16:20])[0]
        content = plain[20:20 + content_len].decode("utf-8")
        from_appid = plain[20 + content_len:].decode("utf-8")
        if from_appid != self.appid:
            raise ValueError(f"AppID 不匹配: 期望 {self.appid}, 收到 {from_appid}")
        return content

    def encrypt(self, reply_xml: str, timestamp: str, nonce: str) -> str:
        """加密回复消息，返回加密后的 XML 字符串。"""
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        random_16 = os.urandom(16)
        msg_bytes = reply_xml.encode("utf-8")
        content = random_16 + struct.pack(">I", len(msg_bytes)) + msg_bytes + self.appid.encode("utf-8")
        padded = self._pkcs7_pad(content)
        cipher = Cipher(algorithms.AES(self._aes_key), modes.CBC(self._iv))
        encryptor = cipher.encryptor()
        encrypted = encryptor.update(padded) + encryptor.finalize()
        encrypted_b64 = base64.b64encode(encrypted).decode("utf-8")
        # 生成签名
        sort_str = "".join(sorted([self.token, timestamp, nonce, encrypted_b64]))
        signature = hashlib.sha1(sort_str.encode("utf-8")).hexdigest()
        return (
            "<xml>"
            f"<Encrypt><![CDATA[{encrypted_b64}]]></Encrypt>"
            f"<MsgSignature><![CDATA[{signature}]]></MsgSignature>"
            f"<TimeStamp>{timestamp}</TimeStamp>"
            f"<Nonce><![CDATA[{nonce}]]></Nonce>"
            "</xml>"
        )

    def verify_msg_signature(self, timestamp: str, nonce: str, encrypted: str, msg_signature: str) -> bool:
        """校验 MsgSignature（消息体签名）。"""
        sort_str = "".join(sorted([self.token, timestamp, nonce, encrypted]))
        expected = hashlib.sha1(sort_str.encode("utf-8")).hexdigest()
        return expected == msg_signature


@dataclass(frozen=True)
class WeChatMessage:
    to_user: str
    from_user: str
    create_time: int
    msg_type: str
    content: str
    msg_id: str = ""
    event: str = ""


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
        event=text("Event"),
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
    answer = wechat_sanitize(answer)
    if len(answer) <= max_chars:
        return answer
    return answer[: max_chars - 36].rstrip() + "\n\n答案较长，发送「继续」查看完整结果。"


def wechat_sanitize(text: str) -> str:
    """将 Markdown + LaTeX 转为微信可读的纯文本。"""
    # 1) LaTeX → 纯文本
    text = latex_to_plain(text)
    # 2) 剥离 Markdown 格式
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)  # ### 标题
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)  # **加粗**
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", text)  # *斜体*
    text = re.sub(r"^[-*_]{3,}\s*$", "", text, flags=re.MULTILINE)  # --- 分割线
    text = re.sub(r"^>\s?", "", text, flags=re.MULTILINE)  # > 引用
    text = re.sub(r"^-\s+", "· ", text, flags=re.MULTILINE)  # - 列表
    text = re.sub(r"^\d+\.\s+", "", text, flags=re.MULTILINE)  # 1. 有序列表
    text = re.sub(r"```[\s\S]*?```", "", text)  # ```代码块```
    text = re.sub(r"`([^`]+)`", r"\1", text)  # `行内代码`
    # 3) 合并多余空行
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ── LaTeX → 纯文本（适配微信不支持公式渲染）─────────────────────

_GREEK = {
    r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\delta": "δ",
    r"\epsilon": "ε", r"\varepsilon": "ε", r"\zeta": "ζ",
    r"\eta": "η", r"\theta": "θ", r"\iota": "ι", r"\kappa": "κ",
    r"\lambda": "λ", r"\mu": "μ", r"\nu": "ν", r"\xi": "ξ",
    r"\pi": "π", r"\rho": "ρ", r"\sigma": "σ", r"\tau": "τ",
    r"\upsilon": "υ", r"\phi": "φ", r"\varphi": "φ",
    r"\chi": "χ", r"\psi": "ψ", r"\omega": "ω",
    r"\Gamma": "Γ", r"\Delta": "Δ", r"\Theta": "Θ",
    r"\Lambda": "Λ", r"\Xi": "Ξ", r"\Pi": "Π",
    r"\Sigma": "Σ", r"\Phi": "Φ", r"\Psi": "Ψ", r"\Omega": "Ω",
}

_SYMBOLS = {
    r"\infty": "∞", r"\pm": "±", r"\mp": "∓",
    r"\times": "×", r"\div": "÷", r"\cdot": "·",
    r"\leq": "≤", r"\geq": "≥", r"\neq": "≠",
    r"\approx": "≈", r"\equiv": "≡",
    r"\rightarrow": "→", r"\leftarrow": "←",
    r"\Rightarrow": "⇒", r"\Leftarrow": "⇐",
    r"\leftrightarrow": "↔", r"\Leftrightarrow": "⇔",
    r"\sum": "∑", r"\prod": "∏", r"\int": "∫",
    r"\partial": "∂", r"\nabla": "∇",
    r"\sqrt": "√",
    r"\angle": "∠",
}

_SUPER_MAP = str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")
_SUB_MAP = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def _replace_frac(m: re.Match) -> str:
    return f"{m.group(1)}/{m.group(2)}"


def _replace_super(m: re.Match) -> str:
    return m.group(1).translate(_SUPER_MAP)


def _replace_sub(m: re.Match) -> str:
    return m.group(1).translate(_SUB_MAP)


def latex_to_plain(text: str) -> str:
    """将 LaTeX 公式转为微信可读的纯文本。"""
    # 先处理 display math ($$...$$) 再处理 inline math ($...$)
    result = text

    def _convert_formula(formula: str) -> str:
        f = formula
        # \frac{a}{b} → a/b  (处理嵌套大括号)
        f = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", _replace_frac, f)
        # \frac ab → a/b (单字符形式)
        f = re.sub(r"\\frac\s+(\S)\s+(\S)", r"\1/\2", f)
        # ^{...} → 上标
        f = re.sub(r"\^\{([^{}]+)\}", _replace_super, f)
        f = re.sub(r"\^(\w)", lambda m: m.group(1).translate(_SUPER_MAP), f)
        # _{...} → 下标
        f = re.sub(r"_\{([^{}]+)\}", _replace_sub, f)
        f = re.sub(r"_(\w)", lambda m: m.group(1).translate(_SUB_MAP), f)
        # \sqrt{x} → √(x)
        f = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", f)
        # \overline{x} → x̅
        f = re.sub(r"\\overline\{([^{}]+)\}", r"\1̅", f)
        # \dot{x} → ẋ
        f = re.sub(r"\\dot\{([^{}]+)\}", r"\1̇", f)
        # \vec{x} → x⃗
        f = re.sub(r"\\vec\{([^{}]+)\}", r"\1→", f)
        # 希腊字母
        for latex, uni in _GREEK.items():
            f = f.replace(latex, uni)
        # 符号
        for latex, uni in _SYMBOLS.items():
            f = f.replace(latex, uni)
        # \left \right 去掉
        f = f.replace(r"\left", "").replace(r"\right", "")
        # 去掉残留的 \text{...}、\mathrm{...} 等
        f = re.sub(r"\\(?:text|mathrm|mathbf|mathit)\{([^{}]+)\}", r"\1", f)
        # 去掉 \quad \; \, \! 等空白命令
        f = re.sub(r"\\[qQ]uad|\\[;,!]", " ", f)
        # 去掉剩余的反斜杠命令（兜底）
        f = re.sub(r"\\[a-zA-Z]+", "", f)
        return f

    # $$...$$ display math
    result = re.sub(r"\$\$([\s\S]+?)\$\$", lambda m: _convert_formula(m.group(1)), result)
    # $...$ inline math
    result = re.sub(r"\$([^\$]+?)\$", lambda m: _convert_formula(m.group(1)), result)
    # 清理多余空白
    result = re.sub(r"[ \t]+", " ", result)
    return result
