"""Contract lock tests for frozen Card Template v1.0 (9:16 1080x1920)."""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import re

from analysis.statistics import build_report
from reports.html_card_renderer import (
    ASSET_DIR,
    H,
    PAGE_NAMES,
    REQUIRED_ASSETS,
    TEMPLATE_SPEC,
    TEMPLATE_VERSION,
    THEMES,
    W,
    build_deck_html,
)


def _sample_report() -> dict:
    ts = datetime(2026, 10, 19, 21, 15, 0).astimezone().isoformat()
    late_ts = datetime(2026, 11, 2, 3, 40, 0).astimezone().isoformat()
    return build_report(
        [
            {
                "source_agent": "Codex CLI",
                "title": "Build local CLI and eval harness",
                "created_at": ts,
                "updated_at": ts,
                "message_count": 42,
                "total_tokens": 120_000_000,
                "input_tokens": 6_000_000,
                "cached_input_tokens": 110_000_000,
                "output_tokens": 3_500_000,
                "reasoning_tokens": 500_000,
                "tool_call_count": 35,
                "input_text": "代码重构",
                "project_name": "agent-wrapped",
            },
            {
                "source_agent": "Claude Code",
                "title": "Late night debugging session",
                "created_at": late_ts,
                "updated_at": late_ts,
                "message_count": 28,
                "total_tokens": 85_000_000,
                "input_tokens": 4_000_000,
                "cached_input_tokens": 78_000_000,
                "output_tokens": 2_500_000,
                "reasoning_tokens": 500_000,
                "tool_call_count": 24,
                "input_text": "架构设计",
                "project_name": "agent-wrapped",
            },
        ],
        year=2026,
    )


def test_card_template_v1_spec_is_frozen():
    assert TEMPLATE_VERSION == "v1.0"
    assert (W, H) == (1080, 1920)
    assert THEMES == ("Editorial", "Receipt", "BentoLight", "Terminal")
    assert PAGE_NAMES == ("overview", "agents", "rhythm", "workbench")
    assert TEMPLATE_SPEC["aspect_ratio"] == "9:16"
    assert TEMPLATE_SPEC["min_font_px"] >= 20
    assert TEMPLATE_SPEC["unit_word"] == "Token"


def test_card_template_v1_required_assets_exist_locally():
    assert len(REQUIRED_ASSETS) == 16
    missing = [name for name in REQUIRED_ASSETS if not (ASSET_DIR / name).is_file()]
    assert missing == [], f"Missing required v1.0 card assets: {missing}"


def test_card_template_v1_html_contract():
    html_doc = build_deck_html(_sample_report())
    assert 'name="agent-wrapped-template" content="v1.0"' in html_doc
    assert 'data-template-version="v1.0"' in html_doc

    # Exact 4 themes x 4 pages = 16 cards
    for prefix in ("ed", "rc", "bt", "tm"):
        for idx in range(1, 5):
            assert f'id="{prefix}-0{idx}"' in html_doc

    # Offline & terminology invariants
    assert "https://" not in html_doc
    assert 'src="http://' not in html_doc
    assert "url('http://" not in html_doc
    assert "词元" not in html_doc
    assert "Token" in html_doc


def test_approved_card_layouts():
    # Fixed sample keeps data-driven chart geometry stable. Exclude text nodes
    # so copy edits don't require accepting a new visual baseline.
    approved = {
        "Editorial": "e06acb25eb3cbe87430ff3ee2dc9bd34654292edfb206297f53c330b54a9ee6c",
        "Receipt": "a8860e096f61d9d61f67ef504c0105d743d19596bbeb7a8f29b7e9596355cff4",
        "BentoLight": "db1fe7525a122c18dccee5ad29588526455dfef313abca48285a8f87f59de9fd",
        "Terminal": "a532a23933ac547dea9bdccdf0042873ab2a2ac990457a0dce4201fd074b15d8",
    }
    report = _sample_report()
    for theme in THEMES:
        doc = build_deck_html(report, themes=(theme,))
        _, _, styled = doc.partition("<style>")
        styles, body = styled.split("<body>", 1)
        layout = styles + re.sub(r">[^<]+<", "><", body)
        assert sha256(layout.encode()).hexdigest() == approved[theme], (
            f"{theme} layout changed. Check CSS, markup, SVG and embedded assets "
            "against the approved design before changing the baseline."
        )
