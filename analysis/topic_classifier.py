from __future__ import annotations

TOPIC_KEYWORDS = {
    "学习": ("学习", "课程", "考试", "教程", "知识", "study", "learn"),
    "编程": ("代码", "编程", "python", "javascript", "typescript", "bug", "debug", "api", "git", "开发"),
    "论文": ("论文", "paper", "latex", "审稿", "引用", "摘要", "文献"),
    "工作": ("工作", "会议", "汇报", "客户", "项目", "方案", "邮件"),
    "创业": ("创业", "产品", "商业", "市场", "融资", "用户", "增长"),
    "研究": ("研究", "实验", "数据", "模型", "算法", "分析", "科研"),
    "写作": ("写作", "文章", "故事", "文案", "改写", "翻译", "博客"),
    "生活": ("生活", "旅行", "健康", "食谱", "家居", "购物", "计划"),
    "娱乐": ("游戏", "电影", "音乐", "小说", "动漫", "娱乐"),
}


def classify(text: str) -> tuple[str, int]:
    lowered = text.lower()
    scores = {topic: sum(lowered.count(keyword.lower()) for keyword in keys) for topic, keys in TOPIC_KEYWORDS.items()}
    topic, score = max(scores.items(), key=lambda item: item[1])
    return (topic if score else "其他", score)
