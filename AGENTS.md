# 分享卡片

用户已定稿四套卡片。后续生成卡片或更新报告时，只更新数据、日期、名称、排名、文案及数据驱动的图表数值。除非用户明确要求改版，保持版式、字体、配色、间距、图表样式、插画和背景素材不变。

沿用 `reports/html_card_renderer.py` 和 `reports/card_art.py` 的 HTML 模板。四套主题为 Editorial、Receipt、BentoLight、Terminal，每套依次为 overview、agents、rhythm、workbench，单张 1080 × 1920。优先从报告输入和内容生成层更新内容，长文本沿用模板已有的截断和换行规则。

交付定稿版 PNG 时使用本地 Chromium 渲染。旧版 Pillow 回退样式不同，不要将其作为定稿版交付。

涉及卡片的变更运行 `python -m pytest -q tests/test_card_template_v1.py`。如果版式检查失败，先排查差异。日常内容更新不得刷新定稿基准。
