"""WeChatCrypto 加解密测试。"""

import base64
import hashlib
import os
import struct
import unittest
import xml.etree.ElementTree as ET


class WeChatCryptoTests(unittest.TestCase):
    """测试微信消息 AES-128-CBC 加解密。"""

    def _make_crypto(self):
        from ai_tutor.integrations.wechat import WeChatCrypto
        # 生成一个 43 字符的 base64 EncodingAESKey（32 字节）
        raw_key = os.urandom(32)
        encoding_aes_key = base64.b64encode(raw_key).decode("utf-8")[:43]
        return WeChatCrypto(token="test-token", encoding_aes_key=encoding_aes_key, appid="wx_test_appid")

    def test_encrypt_decrypt_roundtrip(self):
        """加密后再解密应得到原始消息。"""
        crypto = self._make_crypto()
        original_xml = "<xml><Content><![CDATA[hello world]]></Content></xml>"
        ts = "1710000000"
        nonce = "testnonce"

        encrypted_xml = crypto.encrypt(original_xml, ts, nonce)

        # 验证加密后的 XML 结构
        root = ET.fromstring(encrypted_xml)
        self.assertIsNotNone(root.find("Encrypt"))
        self.assertIsNotNone(root.find("MsgSignature"))
        self.assertIsNotNone(root.find("TimeStamp"))
        self.assertIsNotNone(root.find("Nonce"))

        # 解密
        decrypted = crypto.decrypt(encrypted_xml, ts, nonce)
        self.assertEqual(decrypted, original_xml)

    def test_encrypt_decrypt_with_chinese_content(self):
        """中文内容加解密测试。"""
        crypto = self._make_crypto()
        original_xml = "<xml><Content><![CDATA[根轨迹用于分析闭环极点]]></Content></xml>"
        ts = "1710000001"
        nonce = "abc123"

        encrypted_xml = crypto.encrypt(original_xml, ts, nonce)
        decrypted = crypto.decrypt(encrypted_xml, ts, nonce)
        self.assertEqual(decrypted, original_xml)

    def test_decrypt_rejects_wrong_appid(self):
        """使用错误的 appid 解密应失败。"""
        from ai_tutor.integrations.wechat import WeChatCrypto
        raw_key = os.urandom(32)
        aes_key = base64.b64encode(raw_key).decode("utf-8")[:43]

        crypto_encrypt = WeChatCrypto(token="t", encoding_aes_key=aes_key, appid="wx_correct")
        crypto_decrypt = WeChatCrypto(token="t", encoding_aes_key=aes_key, appid="wx_wrong")

        encrypted = crypto_encrypt.encrypt("<xml>test</xml>", "100", "n")
        with self.assertRaises(ValueError):
            crypto_decrypt.decrypt(encrypted, "100", "n")

    def test_verify_msg_signature_valid(self):
        """验证正确的 MsgSignature。"""
        crypto = self._make_crypto()
        ts = "1710000000"
        nonce = "abc"
        encrypted = "some_encrypted_data"

        sort_str = "".join(sorted([crypto.token, ts, nonce, encrypted]))
        expected_sig = hashlib.sha1(sort_str.encode("utf-8")).hexdigest()

        self.assertTrue(crypto.verify_msg_signature(ts, nonce, encrypted, expected_sig))

    def test_verify_msg_signature_invalid(self):
        """错误的 MsgSignature 应验证失败。"""
        crypto = self._make_crypto()
        self.assertFalse(crypto.verify_msg_signature("1", "2", "data", "bad_signature"))

    def test_encrypt_produces_valid_xml(self):
        """加密输出应为合法 XML。"""
        crypto = self._make_crypto()
        result = crypto.encrypt("<xml>hi</xml>", "100", "n")
        root = ET.fromstring(result)
        encrypt_elem = root.find("Encrypt")
        self.assertIsNotNone(encrypt_elem)
        # Encrypt 内容应为合法 base64
        base64.b64decode(encrypt_elem.text)


class WeChatAccessTests(unittest.TestCase):
    """测试 WeChatMessage 解析和签名验证。"""

    def test_verify_signature(self):
        from ai_tutor.integrations.wechat import verify_signature
        self.assertTrue(verify_signature(
            token="token123",
            timestamp="1710000000",
            nonce="abc",
            signature="cbffd7794e72af474ce3d9be7a2ccb57e6a8037d",
        ))
        self.assertFalse(verify_signature(
            token="token123",
            timestamp="1710000000",
            nonce="abc",
            signature="wrong",
        ))

    def test_compact_wechat_answer_truncates_long_text(self):
        from ai_tutor.integrations.wechat import compact_wechat_answer
        long_text = "A" * 1000
        result = compact_wechat_answer(long_text, max_chars=100)
        self.assertLess(len(result), 120)
        self.assertIn("继续", result)

    def test_compact_wechat_answer_keeps_short_text(self):
        from ai_tutor.integrations.wechat import compact_wechat_answer
        short_text = "根轨迹用于分析闭环极点。"
        result = compact_wechat_answer(short_text, max_chars=580)
        self.assertEqual(result, short_text)


if __name__ == "__main__":
    unittest.main()
