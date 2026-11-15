"""日志脱敏测试."""

from __future__ import annotations

from baidu_automation.core.logging import MASK, get_logger, redact, setup_logging

TOKEN = "126.ee2ca5592d5289e2885eeba126bc98ff.YHmyFbqEz_EUyG0EnsTXREp9VqDJmyIDpxeA1zw.EzfneA"


def test_redact_key_value_form():
    text = "access_token=abc123456&refresh_token=def987654&dir=/apps/demo"
    result = redact(text)
    assert "abc123456" not in result
    assert "def987654" not in result
    assert "dir=/apps/demo" in result
    assert f"access_token={MASK}" in result


def test_redact_json_and_colon_form():
    text = '{"app_secret": "sk-abcdef", "client_secret":"sk-xyz"}'
    result = redact(text)
    assert "sk-abcdef" not in result
    assert "sk-xyz" not in result


def test_redact_bare_baidu_token():
    assert TOKEN not in redact(f"got token {TOKEN} now")
    assert MASK in redact(f"got token {TOKEN} now")


def test_keeps_ordinary_text():
    text = "上传完成: /apps/demo/a.txt (1024 字节)"
    assert redact(text) == text


def test_log_file_content_is_redacted(tmp_path):
    log_file = tmp_path / "logs" / "app.log"
    setup_logging("INFO", log_file=log_file)
    get_logger().info("请求参数 access_token={} dir=/apps/demo", TOKEN)
    get_logger().complete()

    content = log_file.read_text(encoding="utf-8")
    assert TOKEN not in content
    assert MASK in content
    assert "/apps/demo" in content
