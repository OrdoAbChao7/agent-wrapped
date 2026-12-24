from pathlib import Path
import threading

from adapters.chatgpt import ChatGPTAdapter
from adapters.generic_json import GenericJSONAdapter
from analysis.statistics import build_report
from analysis.tokenizer import estimate_tokens
from discovery.file_filter import is_sensitive, looks_like_agent_file
from storage.database import Database
from adapters.platforms import PlatformJSONAdapter


def test_sensitive_paths_are_skipped():
    assert is_sensitive(Path("C:/Users/demo/.ssh/chat.json"))
    assert looks_like_agent_file(Path("C:/Users/demo/chat/history.json"))


def test_generic_json_parse(tmp_path):
    path = tmp_path / "session.json"
    path.write_text('{"title":"Python bug","messages":[{"role":"user","content":"help"},{"role":"assistant","content":"sure"}]}', encoding="utf-8")
    result = GenericJSONAdapter().parse(path)
    assert result.status == "parsed"
    assert result.conversations[0].message_count == 2
    assert result.conversations[0].total_tokens > 0


def test_chatgpt_mapping_parse(tmp_path):
    path = tmp_path / "chatgpt_export.json"
    path.write_text('{"title":"Test","mapping":{"a":{"message":{"author":{"role":"user"},"content":{"parts":["hello"]}}},"b":{"message":{"author":{"role":"assistant"},"content":{"parts":["world"]}}}}}', encoding="utf-8")
    result = ChatGPTAdapter().parse(path)
    assert result.conversations[0].source_agent == "ChatGPT"
    assert result.conversations[0].user_message_count == 1


def test_named_platform_adapter_preserves_agent(tmp_path):
    path = tmp_path / "claude" / "history.json"
    path.parent.mkdir()
    path.write_text('{"messages":[{"role":"user","content":"hello"}]}', encoding="utf-8")
    result = PlatformJSONAdapter("Claude", ("claude",)).parse(path)
    assert result.conversations[0].source_agent == "Claude"


def test_generic_json_uses_exact_source_tokens(tmp_path):
    path = tmp_path / "session.json"
    path.write_text('{"messages":[{"role":"user","content":"hello"}],"usage":{"prompt_tokens":12,"completion_tokens":8,"total_tokens":20}}', encoding="utf-8")
    result = GenericJSONAdapter().parse(path)
    conversation = result.conversations[0]
    assert conversation.total_tokens == 20
    assert conversation.token_is_exact is True
    assert conversation.metadata["token_method"] == "source_usage"


def test_report_has_personality_and_badges():
    rows = [{"source_agent": "ChatGPT", "title": "Python research", "created_at": "2026-01-02T01:00:00+08:00", "updated_at": "", "total_tokens": 120, "input_text": "代码研究", "project_name": ""}]
    report = build_report(rows)
    assert report["conversation_count"] == 1
    assert report["personality"]
    assert report["achievements"]


def test_tokenizer_is_local_and_deterministic():
    assert estimate_tokens("hello world") == estimate_tokens("hello world")
    assert estimate_tokens("你好世界") > 0


def test_database_can_write_from_scan_worker(tmp_path):
    database = Database(tmp_path / "agent_wrapped.db")
    session_path = tmp_path / "session.json"
    session_path.write_text(
        '{"title":"Thread test","messages":[{"role":"user","content":"hello"}]}',
        encoding="utf-8",
    )
    conversation = GenericJSONAdapter().parse(session_path).conversations
    worker = threading.Thread(target=lambda: database.upsert(conversation))
    worker.start()
    worker.join()
    assert len(database.all_conversations()) == 1
    database.close()


def test_compact_number_units_match_card_locale():
    from reports.share_card_new import _fmt_compact

    # Chinese cards use 万 / 亿 / 万亿
    assert _fmt_compact(23_909_322_549, locale="zh") == "239.1亿"
    assert _fmt_compact(543_600_000, locale="zh") == "5.44亿"
    assert _fmt_compact(73_914, locale="zh") == "7.39万"
    assert _fmt_compact(20_390_000, locale="zh") == "2039万"
    assert _fmt_compact(1_500_000_000_000, locale="zh") == "1.50万亿"

    # English cards use K / M / B / T
    assert _fmt_compact(23_909_322_549, locale="en") == "23.9B"
    assert _fmt_compact(543_500_000, locale="en") == "543.5M"
    assert _fmt_compact(73_914, locale="en") == "73.9K"
    assert _fmt_compact(1_500_000_000_000, locale="en") == "1.50T"


def test_html_card_renderer_builds_offline_deck_with_zero_external_urls():
    from datetime import datetime
    from reports.html_card_renderer import H, W, build_deck_html
    from reports.share_card_series import SH, SW, THEMES, render_card_series

    assert (W, H) == (1080, 1920)

    local_night_ts = datetime(2026, 9, 4, 3, 42, 0).astimezone().isoformat()
    report = build_report(
        [
            {
                "source_agent": "Codex CLI",
                "title": "Architecture refactor",
                "created_at": local_night_ts,
                "updated_at": "",
                "message_count": 48,
                "total_tokens": 12_500_000,
                "input_tokens": 500_000,
                "cached_input_tokens": 11_500_000,
                "output_tokens": 500_000,
                "tool_call_count": 32,
                "input_text": "代码重构",
                "project_name": "demo",
            }
        ]
    )
    html_doc = build_deck_html(report)
    assert 'id="ed-01"' in html_doc and 'id="rc-04"' in html_doc
    assert 'id="bt-04"' in html_doc and 'id="tm-01"' in html_doc and 'id="tm-04"' in html_doc
    assert "https://" not in html_doc and 'src="http://' not in html_doc and "url('http://" not in html_doc
    assert "03:42" in html_doc
    assert "Terminal" in THEMES
    tm_cards = render_card_series(report, "Terminal")
    assert len(tm_cards) == 4
    assert all(img.size == (SW, SH) for img in tm_cards)


