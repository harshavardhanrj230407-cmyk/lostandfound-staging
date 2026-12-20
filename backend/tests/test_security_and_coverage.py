from __future__ import annotations

import io
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from PIL import Image

from app.core.captcha import CaptchaVerificationError, CaptchaVerifier
from app.core.moderation import (
    EICAR_SIGNATURE,
    MalwareDetectedError,
    MalwareScanner,
    TextModerator,
)
from app.core.sms import SmsDeliveryError, SmsSender
from app.services.embeddings import (
    IMAGE_DIM,
    TEXT_DIM,
    EmbeddingService,
    average_vectors,
    cosine_similarity,
    normalize_tokens,
)


class TestCaptchaVerifier:
    def test_empty_and_dev_invalid_tokens(self) -> None:
        v = CaptchaVerifier("dev", None)
        with pytest.raises(CaptchaVerificationError, match="required"):
            v.verify("")
        with pytest.raises(CaptchaVerificationError, match="required"):
            v.verify("   ")
        for bad in ("invalid-123", "bot", "ab"):
            with pytest.raises(CaptchaVerificationError, match="failed"):
                v.verify(bad)
        v.verify("valid-dev-token")

    def test_missing_secret_and_unsupported_provider(self) -> None:
        with pytest.raises(CaptchaVerificationError, match="not configured"):
            CaptchaVerifier("turnstile", None).verify("tok-12345")
        with pytest.raises(CaptchaVerificationError, match="Unsupported"):
            CaptchaVerifier("unknown", "sec").verify("tok-12345")

    def test_turnstile_and_recaptcha_success_failure_and_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ok_resp = Mock()
        ok_resp.raise_for_status = Mock()
        ok_resp.json.return_value = {"success": True}
        post_mock = Mock(return_value=ok_resp)
        monkeypatch.setattr("app.core.captcha.httpx.post", post_mock)

        CaptchaVerifier("turnstile", "sec").verify("good-token", remote_ip="198.51.100.1")
        assert "turnstile" in post_mock.call_args.args[0]
        assert post_mock.call_args.kwargs["data"]["remoteip"] == "198.51.100.1"

        CaptchaVerifier("recaptcha", "sec").verify("good-token")
        assert "recaptcha" in post_mock.call_args.args[0]

        fail_resp = Mock()
        fail_resp.raise_for_status = Mock()
        fail_resp.json.return_value = {"success": False}
        monkeypatch.setattr("app.core.captcha.httpx.post", Mock(return_value=fail_resp))
        with pytest.raises(CaptchaVerificationError, match="challenge failed"):
            CaptchaVerifier("turnstile", "sec").verify("bad-token")

        monkeypatch.setattr(
            "app.core.captcha.httpx.post",
            Mock(side_effect=httpx.ConnectError("network down")),
        )
        with pytest.raises(CaptchaVerificationError, match="unreachable"):
            CaptchaVerifier("turnstile", "sec").verify("any-token")


class TestModerationAndMalwareScanner:
    def test_signature_checks_reject_eicar_and_executables(self) -> None:
        scanner = MalwareScanner(host=None, required=False)
        with pytest.raises(MalwareDetectedError, match="EICAR"):
            scanner.scan_bytes(EICAR_SIGNATURE)
        for bad in (b"MZ\x90\x00binary", b"\x7fELFdata", b"<script>alert(1)", b"<?php echo 1;"):
            with pytest.raises(MalwareDetectedError, match="malicious"):
                scanner.scan_bytes(bad)
        res = scanner.scan_bytes(b"\xff\xd8\xff\xe0cleanjpeg")
        assert res.status == "clean"

    def test_clamav_tcp_ok_found_and_unreachable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _fake_sock(response: bytes):
            sock = MagicMock()
            sock.__enter__.return_value = sock
            sock.recv.return_value = response
            return sock

        monkeypatch.setattr(
            "app.core.moderation.socket.create_connection",
            lambda *a, **kw: _fake_sock(b"stream: OK\x00"),
        )
        assert MalwareScanner("clamav", 3310).scan_bytes(b"hello").detail == "clamav"

        monkeypatch.setattr(
            "app.core.moderation.socket.create_connection",
            lambda *a, **kw: _fake_sock(b"stream: Win.Test.EICAR FOUND\x00"),
        )
        with pytest.raises(MalwareDetectedError, match="FOUND"):
            MalwareScanner("clamav", 3310).scan_bytes(b"hello")

        def _raise_oserror(*a, **kw):
            raise OSError("refused")

        monkeypatch.setattr("app.core.moderation.socket.create_connection", _raise_oserror)
        res = MalwareScanner("clamav", 3310, required=False).scan_bytes(b"hello")
        assert res.status == "skipped_unavailable"

        with pytest.raises(MalwareDetectedError, match="Mandatory ClamAV"):
            MalwareScanner("clamav", 3310, required=True).scan_bytes(b"hello")

    def test_text_moderator_public_mask_and_chat(self) -> None:
        assert not TextModerator.moderate_public_report("buy bitcoin wallet cheap").allowed
        assert not TextModerator.moderate_public_report(
            "visit https://a.test and https://b.test"
        ).allowed
        pii = TextModerator.moderate_public_report("card 4111 2222 3333 4444 lost")
        assert pii.allowed and pii.flagged and pii.warnings
        link = TextModerator.moderate_public_report("info at https://example.test/item")
        assert link.allowed and link.flagged

        masked = TextModerator.mask_sensitive_numbers(
            "card 4111 2222 3333 4444 id 1234 5678 9012 pan ABCDE1234F"
        )
        assert "4111" not in masked and "9012" not in masked and "ABCDE1234F" not in masked

        assert not TextModerator.moderate_chat_message("telegram me for payment").allowed
        chat_url = TextModerator.moderate_chat_message("see https://example.test")
        assert chat_url.allowed and chat_url.flagged
        chat_ok = TextModerator.moderate_chat_message("I can meet at the security desk at 4pm.")
        assert chat_ok.allowed and not chat_ok.flagged


class TestSmsSenderWebhook:
    def test_webhook_success_failure_and_errors(self, monkeypatch: pytest.MonkeyPatch) -> None:
        with pytest.raises(SmsDeliveryError, match="disabled"):
            SmsSender(provider="none").send_otp("+919000000001", "123456")

        with pytest.raises(SmsDeliveryError, match="requires URL"):
            SmsSender(provider="webhook").send_otp("+919000000001", "123456")

        with pytest.raises(SmsDeliveryError, match="Unsupported"):
            SmsSender(provider="bogus").send_otp("+919000000001", "123456")

        ok_resp = Mock()
        ok_resp.raise_for_status = Mock()
        post_mock = Mock(return_value=ok_resp)
        monkeypatch.setattr(httpx, "post", post_mock)
        SmsSender(
            provider="webhook",
            webhook_url="https://sms.example.test/send",
            api_key="api-key",
        ).send_otp("+919000000001", "654321")
        post_mock.assert_called_once()
        assert post_mock.call_args.kwargs["json"]["to"] == "+919000000001"

        monkeypatch.setattr(httpx, "post", Mock(side_effect=httpx.HTTPError("boom")))
        with pytest.raises(SmsDeliveryError, match="failed to deliver"):
            SmsSender(
                provider="webhook",
                webhook_url="https://sms.example.test/send",
                api_key="api-key",
            ).send_otp("+919000000001", "654321")


class TestSecurityHeadersAndCors:
    def test_security_headers_and_cors_allowlist(self, app_ctx) -> None:
        _, client, _ = app_ctx
        res = client.get("/health", headers={"Origin": "http://localhost:3000"})
        assert res.status_code == 200
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert res.headers.get("x-frame-options") in {"DENY", "SAMEORIGIN"}
        csp = res.headers.get("content-security-policy", "")
        assert "default-src" in csp
        assert res.headers.get("access-control-allow-origin") == "http://localhost:3000"

        evil = client.get("/health", headers={"Origin": "https://evil.example.test"})
        assert evil.headers.get("access-control-allow-origin") != "https://evil.example.test"


class TestEmbeddingsHelpers:
    def test_deterministic_text_image_average_and_cosine_edge_cases(self) -> None:
        svc = EmbeddingService(backend="deterministic")
        assert normalize_tokens("black backpack") == ["black", "bag"]

        v1 = svc.embed_text("black Wildcraft backpack")
        v2 = svc.embed_text("ebony Wildcraft rucksack")
        assert len(v1) == TEXT_DIM
        assert cosine_similarity(v1, v2) > 0.5
        assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0
        assert cosine_similarity([1.0], [1.0, 2.0]) == 0.0
        assert average_vectors([]) is None
        avg = average_vectors([v1, v2])
        assert avg is not None and len(avg) == TEXT_DIM

        buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(10, 20, 200)).save(buf, format="PNG")
        img_vec = svc.embed_image_bytes(buf.getvalue())
        assert len(img_vec) == IMAGE_DIM
        assert cosine_similarity(img_vec, img_vec) == pytest.approx(1.0, abs=1e-5)
