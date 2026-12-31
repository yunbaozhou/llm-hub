"""Strength taxonomy, benchmark registry and task vocabulary.

A *strength* is a claim that a model is good at something. Every claim carries a
basis so consumers can tell measured results from vendor statements:

- ``benchmark``: backed by a published score on a named benchmark.
- ``provider_declared``: stated by the model developer in official documentation.
- ``rule_derived``: follows deterministically from verified facts (see
  ``llm_hub.catalog.strength_rules``).

LLM Hub does not assign scores of its own.
"""

from dataclasses import dataclass
from enum import StrEnum


class StrengthBasis(StrEnum):
    BENCHMARK = "benchmark"
    PROVIDER_DECLARED = "provider_declared"
    RULE_DERIVED = "rule_derived"


# Ordering used when several claims compete: measured > declared > derived.
BASIS_WEIGHT: dict[str, int] = {
    StrengthBasis.BENCHMARK: 3,
    StrengthBasis.PROVIDER_DECLARED: 2,
    StrengthBasis.RULE_DERIVED: 1,
}

BASIS_LABELS: dict[str, dict[str, str]] = {
    "benchmark": {"en": "Benchmark", "zh": "基准实测"},
    "provider_declared": {"en": "Vendor-stated", "zh": "厂商声明"},
    "rule_derived": {"en": "Derived from specs", "zh": "规格推导"},
}


@dataclass(frozen=True)
class Dimension:
    id: str
    group: str
    en: str
    zh: str
    description_en: str
    description_zh: str

    def label(self, lang: str) -> str:
        return self.zh if lang == "zh" else self.en

    def description(self, lang: str) -> str:
        return self.description_zh if lang == "zh" else self.description_en


_DIMENSIONS = [
    Dimension(
        "overall_intelligence",
        "quality",
        "General intelligence",
        "综合智能",
        "Broad capability across reasoning, coding and knowledge tasks.",
        "跨推理、代码与知识任务的综合能力。",
    ),
    Dimension(
        "coding",
        "quality",
        "Software engineering",
        "代码工程",
        "Writing, refactoring and debugging code in real repositories.",
        "在真实代码库中编写、重构与调试代码。",
    ),
    Dimension(
        "agentic",
        "quality",
        "Long-horizon agents",
        "长程智能体",
        "Multi-step autonomous work with tools over long sessions.",
        "长时间自主规划并调用工具完成多步骤任务。",
    ),
    Dimension(
        "reasoning",
        "quality",
        "Complex reasoning",
        "复杂推理",
        "Hard multi-step problems in math, science and analysis.",
        "数学、科学与分析类的高难度多步推理。",
    ),
    Dimension(
        "knowledge_work",
        "quality",
        "Knowledge work",
        "知识工作",
        "Research, document analysis and professional deliverables.",
        "研究、文档分析与专业成果产出。",
    ),
    Dimension(
        "writing",
        "quality",
        "Writing",
        "写作表达",
        "Clear, natural drafting and revision.",
        "清晰自然的起草与改写。",
    ),
    Dimension(
        "factuality",
        "quality",
        "Factual reliability",
        "事实可靠",
        "Low hallucination rate and grounded answers.",
        "幻觉率低、回答有据。",
    ),
    Dimension(
        "web_research",
        "quality",
        "Web research",
        "联网检索",
        "Autonomous browsing and information retrieval.",
        "自主浏览网页并检索信息。",
    ),
    Dimension(
        "vision",
        "modality",
        "Visual understanding",
        "视觉理解",
        "Reading images, charts, screenshots and documents.",
        "理解图片、图表、截图与文档。",
    ),
    Dimension(
        "multimodal",
        "modality",
        "Audio & video input",
        "音视频理解",
        "Accepts audio or video in addition to text and images.",
        "除文本和图片外还能直接理解音频或视频。",
    ),
    Dimension(
        "computer_use",
        "modality",
        "Computer use",
        "电脑操作",
        "Operating application screens and GUIs.",
        "操作应用界面与图形化软件。",
    ),
    Dimension(
        "multilingual",
        "modality",
        "Multilingual",
        "多语言",
        "Strong performance across many languages.",
        "多种语言下表现稳定。",
    ),
    Dimension(
        "long_context",
        "scale",
        "Long context",
        "长上下文",
        "Fits whole codebases or hundreds of pages in one request.",
        "单次请求可容纳整个代码库或数百页文档。",
    ),
    Dimension(
        "long_output",
        "scale",
        "Long output",
        "长输出",
        "Can produce very long responses in one call.",
        "单次调用可生成超长输出。",
    ),
    Dimension(
        "speed",
        "economy",
        "Low latency",
        "低延迟",
        "Fast responses for interactive use.",
        "响应快，适合实时交互。",
    ),
    Dimension(
        "high_volume",
        "economy",
        "High-volume tasks",
        "高吞吐任务",
        "Classification, extraction and routing at scale.",
        "大规模分类、抽取与路由。",
    ),
    Dimension(
        "cost_efficiency",
        "economy",
        "Cost efficiency",
        "性价比",
        "Low price per token for its capability tier.",
        "同能力档位中单位 token 价格低。",
    ),
    Dimension(
        "self_hosting",
        "economy",
        "Open weights",
        "开放权重",
        "Weights are published and can be self-hosted.",
        "权重公开，可自行部署。",
    ),
]

DIMENSIONS: dict[str, Dimension] = {item.id: item for item in _DIMENSIONS}

GROUPS: dict[str, dict[str, str]] = {
    "quality": {"en": "Quality", "zh": "能力"},
    "modality": {"en": "Modality", "zh": "模态"},
    "scale": {"en": "Scale", "zh": "容量"},
    "economy": {"en": "Economy", "zh": "成本与部署"},
}


@dataclass(frozen=True)
class Benchmark:
    id: str
    name: str
    dimension: str
    unit: str
    publisher: str
    url: str
    description_en: str
    description_zh: str
    higher_is_better: bool = True
    # What the number is: "task" (share of tasks done right, or a scale built from such
    # results), "preference" (which answer people preferred in blind votes) or "usage"
    # (estimated from real sessions of people using the model).
    method: str = "task"

    def description(self, lang: str) -> str:
        return self.description_zh if lang == "zh" else self.description_en


# The benchmark whose score breaks ties between equally evidenced models.
GENERAL_INDEX = "epoch-capabilities-index"

_BENCHMARKS = [
    Benchmark(
        GENERAL_INDEX,
        "Epoch Capabilities Index",
        "overall_intelligence",
        "index",
        "Epoch AI",
        "https://epoch.ai/eci",
        "Independent composite that places models on one capability scale by combining "
        "results from dozens of benchmarks of different difficulty. Open data, CC BY 4.0.",
        "独立机构 Epoch AI 把数十项难度不同的基准合成到同一把能力标尺上。数据开放，CC BY 4.0。",
    ),
    Benchmark(
        "mirrorcode",
        "MirrorCode (Epoch AI)",
        "coding",
        "%",
        "Epoch AI",
        "https://epoch.ai/benchmarks",
        "Epoch AI's own coding benchmark, built to resist training-data contamination: "
        "share of tasks solved.",
        "Epoch AI 自建、抗训练数据污染的编码基准：任务解决率。",
    ),
    Benchmark(
        "frontiermath",
        "FrontierMath Tiers 1-3 (Epoch AI)",
        "reasoning",
        "%",
        "Epoch AI",
        "https://epoch.ai/benchmarks",
        "Share of original, expert-written research-level mathematics problems solved.",
        "专家原创的研究级数学题的解出比例。",
    ),
    Benchmark(
        "simpleqa-verified",
        "SimpleQA Verified (Epoch AI run)",
        "factuality",
        "%",
        "Epoch AI",
        "https://epoch.ai/benchmarks",
        "Share of short fact questions answered correctly without tools.",
        "不借助工具时，简短事实题答对的比例。",
    ),
    Benchmark(
        "furniture-assembly",
        "Furniture Assembly (Epoch AI)",
        "vision",
        "%",
        "Epoch AI",
        "https://epoch.ai/benchmarks/furniture-assembly",
        "Given a photo of a flat-pack furniture build and its manual, say whether the build "
        "is right and which step went wrong. Image understanding is the whole task.",
        "给出一张家具组装实拍照片和说明书，判断组装是否正确、错在哪一步。考的就是看图理解。",
    ),
    Benchmark(
        "metr-time-horizon",
        "METR time horizon (50% success)",
        "agentic",
        "minutes",
        "METR",
        "https://metr.org/time-horizons/",
        "Length of task, in human expert time, that the model completes half the time when "
        "working as an agent. Published by METR under CC BY 4.0; METR stopped updating it in "
        "September 2026, so newer models have no value.",
        "模型作为智能体工作时，有一半把握完成的任务长度（按人类专家耗时计）。METR 按 CC BY 4.0 发布；"
        "2026 年 9 月起不再更新，更新的模型没有这项成绩。",
    ),
    Benchmark(
        "browsecomp",
        "BrowseComp",
        "web_research",
        "score",
        "OpenAI",
        "https://openai.com/index/browsecomp/",
        "Measures how well an agent finds hard-to-locate information on the web.",
        "衡量智能体在网页上查找难以定位信息的能力。",
    ),
    Benchmark(
        "arena-agent-index",
        "Arena agent index",
        "agentic",
        "index",
        "Arena",
        "https://arena.ai/leaderboard/agent",
        "Estimated from real agent sessions on Arena's site: whether tasks were completed, "
        "how users reacted, how well the agent took direction and ran commands. Not a fixed "
        "test set. Open data, CC BY 4.0.",
        "根据 Arena 网站上真实的智能体使用会话估算：任务是否完成、用户的反应、是否听从纠正、"
        "命令执行是否可靠。不是固定题库。数据开放，CC BY 4.0。",
        method="usage",
    ),
    Benchmark(
        "arena-search",
        "Search Arena",
        "web_research",
        "rating",
        "Arena",
        "https://arena.ai/leaderboard/search",
        "Rating from blind side-by-side votes on answers that used web search. It measures "
        "which answer people preferred, not whether it was correct. Open data, CC BY 4.0.",
        "联网检索回答的盲测对比投票评分。它衡量的是人们更喜欢哪个回答，不是回答是否正确。"
        "数据开放，CC BY 4.0。",
        method="preference",
    ),
    Benchmark(
        "arena-vision",
        "Vision Arena",
        "vision",
        "rating",
        "Arena",
        "https://arena.ai/leaderboard/vision",
        "Rating from blind side-by-side votes on answers about images. It measures which "
        "answer people preferred, not whether it was correct. Open data, CC BY 4.0.",
        "看图回答的盲测对比投票评分。它衡量的是人们更喜欢哪个回答，不是回答是否正确。"
        "数据开放，CC BY 4.0。",
        method="preference",
    ),
    Benchmark(
        "arena-webdev",
        "WebDev Arena",
        "coding",
        "rating",
        "Arena",
        "https://arena.ai/leaderboard/webdev",
        "Rating from blind side-by-side votes on web apps the models built from the same "
        "request. It measures which result people preferred. Open data, CC BY 4.0.",
        "让模型按同一个需求生成网页应用，再做盲测对比投票得到的评分。它衡量的是人们更喜欢哪个结果。"
        "数据开放，CC BY 4.0。",
        method="preference",
    ),
]

BENCHMARKS: dict[str, Benchmark] = {item.id: item for item in _BENCHMARKS}


# Deterministic task vocabulary: free text is mapped to dimensions by keyword
# only, so the same input always yields the same interpretation.
TASK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "coding": (
        "code",
        "coding",
        "program",
        "refactor",
        "debug",
        "software",
        "repo",
        "pull request",
        "代码",
        "编程",
        "写程序",
        "重构",
        "调试",
        "开发",
        "工程",
        "unit test",
        "frontend",
        "backend",
        "sql",
        "python",
        "javascript",
        "typescript",
        "api",
        "bug",
        "修 bug",
        "前端",
        "后端",
        "写测试",
        "单元测试",
    ),
    "agentic": (
        "agent",
        "agentic",
        "autonomous",
        "tool use",
        "tool calling",
        "workflow",
        "orchestrat",
        "智能体",
        "自主",
        "工具调用",
        "工作流",
        "自动化",
        "multi-step",
        "long-running",
        "多步",
        "长任务",
        "长时间运行",
    ),
    "reasoning": (
        "reason",
        "math",
        "proof",
        "science",
        "logic",
        "analysis",
        "hard problem",
        "推理",
        "数学",
        "证明",
        "科学",
        "逻辑",
        "分析",
        "puzzle",
        "derive",
        "推导",
        "解题",
        "难题",
    ),
    "knowledge_work": (
        "research",
        "report",
        "document",
        "contract",
        "summar",
        "knowledge work",
        "finance",
        "研究",
        "报告",
        "文档",
        "合同",
        "总结",
        "摘要",
        "知识工作",
        "财务",
        "legal",
        "spreadsheet",
        "slides",
        "presentation",
        "法律",
        "法务",
        "表格",
        "幻灯片",
        "汇报",
    ),
    "writing": (
        "write",
        "writing",
        "draft",
        "copy",
        "edit",
        "essay",
        "写作",
        "文案",
        "起草",
        "润色",
        "改写",
        "blog",
        "email",
        "newsletter",
        "marketing",
        "邮件",
        "博客",
        "营销",
        "公众号",
    ),
    "factuality": (
        "hallucinat",
        "factual",
        "accurate",
        "grounded",
        "幻觉",
        "准确",
        "事实",
        "citation",
        "cite",
        "fact check",
        "fact-check",
        "引用",
        "出处",
        "查证",
        "不能出错",
    ),
    "web_research": (
        "browse",
        "web search",
        "search the web",
        "research the web",
        "web research",
        "search online",
        "online research",
        "联网",
        "搜索",
        "浏览",
        "检索",
        "deep research",
        "latest news",
        "深度研究",
        "查资料",
        "最新资讯",
    ),
    "vision": (
        "image",
        "vision",
        "screenshot",
        "chart",
        "photo",
        "ocr",
        "diagram",
        "图片",
        "图像",
        "视觉",
        "截图",
        "图表",
        "识图",
        "看图",
        "扫描",
        "照片",
        "invoice",
        "receipt",
        "发票",
        "票据",
    ),
    "multimodal": (
        "audio",
        "video",
        "speech",
        "音频",
        "视频",
        "语音",
        "voice",
        "podcast",
        "meeting recording",
        "录音",
        "播客",
    ),
    "computer_use": (
        "computer use",
        "gui",
        "browser automation",
        "click",
        "电脑操作",
        "界面操作",
        "操作电脑",
        "操作浏览器",
        "操作界面",
        "desktop app",
        "fill in forms",
        "填表",
        "操作网页",
    ),
    "multilingual": (
        "multilingual",
        "translat",
        "language",
        "多语言",
        "翻译",
        "localiz",
        "localis",
        "本地化",
        "多语种",
        "小语种",
    ),
    "long_context": (
        "long context",
        "large codebase",
        "whole repo",
        "long document",
        "book",
        "1m",
        "长上下文",
        "长文档",
        "长文本",
        "整个代码库",
        "大文件",
        "long contract",
        "long report",
        "long pdf",
        "long transcript",
        "hundreds of pages",
        "entire codebase",
        "长合同",
        "长篇",
        "整本",
        "几百页",
        "上百页",
        "大型代码库",
    ),
    "long_output": (
        "long output",
        "long response",
        "长输出",
        "超长生成",
    ),
    "speed": (
        "fast",
        "latency",
        "realtime",
        "real-time",
        "interactive",
        "低延迟",
        "实时",
        "快速",
        "速度快",
        "响应快",
        "很快",
        "chatbot",
        "autocomplete",
        "customer support",
        "客服",
        "聊天机器人",
        "对话机器人",
        "补全",
    ),
    "high_volume": (
        "classif",
        "extract",
        "routing",
        "batch",
        "high volume",
        "bulk",
        "分类",
        "抽取",
        "提取",
        "路由",
        "批量",
        "高并发",
        "海量",
        "大量",
        "量很大",
        "量大",
        "大批量",
        "tagging",
        "labeling",
        "labelling",
        "moderation",
        "打标",
        "标注",
        "审核",
        "清洗",
    ),
    "cost_efficiency": (
        "cheap",
        "cost",
        "budget",
        "price",
        "affordable",
        "便宜",
        "成本",
        "省钱",
        "性价比",
        "低价",
        "预算",
        "low cost",
        "inexpensive",
        "save money",
    ),
    "self_hosting": (
        "open weight",
        "open-weight",
        "open source",
        "self-host",
        "self host",
        "on-prem",
        "locally",
        "local model",
        "own gpu",
        "own hardware",
        "开源",
        "开放权重",
        "自部署",
        "私有化",
        "本地部署",
        "air-gapped",
        "offline",
        "private deployment",
        "离线",
        "内网",
        "自建",
        "自己部署",
    ),
    "overall_intelligence": (
        "smartest",
        "most capable",
        "best model",
        "frontier",
        "最强",
        "最聪明",
        "旗舰",
    ),
}


def interpret_task(task: str) -> list[str]:
    """Map free text to dimension ids, in taxonomy order.

    The matching rule lives in the decision engine, so the service, the pages and the
    command line read a sentence the same way.
    """
    from llm_hub.catalog.engine import interpret_task as read

    ordered = {dimension: list(TASK_KEYWORDS.get(dimension, ())) for dimension in DIMENSIONS}
    return read(task, ordered)


def validate_dimensions(values: list[str]) -> list[str]:
    invalid = sorted(set(values) - DIMENSIONS.keys())
    if invalid:
        raise ValueError(f"Unsupported strength: {', '.join(invalid)}")
    return values


# --- Decisions -----------------------------------------------------------------

PRIORITY_TEXT: dict[str, dict[str, dict[str, str]]] = {
    "quality": {
        "label": {"en": "Quality first", "zh": "质量优先"},
        "rule": {
            "en": "Strongest evidence wins, then the independent capability index; price is "
            "ignored.",
            "zh": "证据最强的胜出，证据相同时看独立能力指数，不看价格。",
        },
    },
    "balanced": {
        "label": {"en": "Balanced", "zh": "均衡"},
        "rule": {
            "en": "The cheapest of the top third (at least two) by evidence and independent "
            "capability index.",
            "zh": "按证据和独立能力指数排在前三分之一（至少两个）的候选里，选最便宜的。",
        },
    },
    "budget": {
        "label": {"en": "Budget first", "zh": "省钱优先"},
        "rule": {
            "en": "The cheapest model that meets every requirement wins.",
            "zh": "满足全部要求的模型里选最便宜的。",
        },
    },
}

REASON_TEXT: dict[str, dict[str, str]] = {
    "no_candidates": {
        "en": "No model meets these constraints.",
        "zh": "没有模型同时满足这些条件。",
    },
    "over_budget": {
        "en": "{count} candidates were left out: for this workload they cost more than "
        "${cap} a month, or have no price on record.",
        "zh": "排除了 {count} 个候选：按这份用量它们每月超过 ${cap}，或者没有价格记录。",
    },
    "no_evidence": {
        "en": "None of these models has evidence for the requested strengths, so they are "
        "ordered by the independent capability index and price alone.",
        "zh": "这些模型对所要的长处都没有证据，只能按独立能力指数和价格排。",
    },
    "only_deprecated": {
        "en": "Every callable model in the list has been deprecated by its provider.",
        "zh": "清单里还能调用的模型都已被厂商废弃。",
    },
    "partial_coverage": {
        "en": "No model evidences all {wanted} strengths; the best covers {matched}.",
        "zh": "没有模型覆盖全部 {wanted} 项长处，最多命中 {matched} 项。",
    },
    "strongest_evidence": {
        "en": "It has the strongest evidence among the models that qualify.",
        "zh": "在符合条件的模型里，它的证据最强。",
    },
    "highest_index": {
        "en": "{tied} models have equally strong evidence; it has the highest independent "
        "capability index among them ({index}).",
        "zh": "证据同样强的有 {tied} 个，其中它的独立能力指数最高（{index}）。",
    },
    "tied_recent": {
        "en": "{tied} models have equally strong evidence and none has an independent "
        "capability index, so the most recently released or verified one was taken.",
        "zh": "证据同样强的有 {tied} 个，都没有独立能力指数，取最近发布或核验的一个。",
    },
    "cheapest_in_top_tier": {
        "en": "{measured} candidates have an independent capability index; among the top "
        "{tier} by evidence and index it is the cheapest for this workload.",
        "zh": "{measured} 个候选有独立能力指数；按证据和指数排在前 {tier} 的里面，按这份用量它最便宜。",
    },
    "top_tier": {
        "en": "{measured} candidates have an independent capability index; it leads the top "
        "{tier} by evidence and index, none of which has a price on record.",
        "zh": "{measured} 个候选有独立能力指数；按证据和指数排在前 {tier} 的都没有价格记录，取其中领先的。",
    },
    "cheapest_meeting_all": {
        "en": "It is the cheapest model that meets the requirements for this workload.",
        "zh": "在满足要求的模型里，按这份用量它最便宜。",
    },
    "cheapest_among_strongest": {
        "en": "Among the models with the strongest evidence, it is the cheapest for this workload.",
        "zh": "在证据最强的一组里，按这份用量它最便宜。",
    },
    "no_prices": {
        "en": "No candidate has a price on record, so evidence decided.",
        "zh": "候选模型都没有价格记录，改按证据强弱选择。",
    },
    "unpriced_skipped": {
        "en": "{count} candidate(s) without a price on record were left out of the price "
        "comparison.",
        "zh": "有 {count} 个候选没有价格记录，没有参与比价。",
    },
}

# Warnings for ``engine.price_cliffs``: where a price jumps for this workload.
CLIFF_TEXT: dict[str, dict[str, str]] = {
    "size_above": {
        "en": "Each request sends more than {at} input tokens, so it is billed at the higher "
        "tier: input x{input_factor}, output x{output_factor}.",
        "zh": "单次输入超过 {at} tokens，这次请求按高档计价：输入 {input_factor} 倍，"
        "输出 {output_factor} 倍。",
    },
    "size_near": {
        "en": "Close to a price step: above {at} input tokens a request is billed at input "
        "x{input_factor}, output x{output_factor}.",
        "zh": "接近价格台阶：单次输入超过 {at} tokens 后，这次请求按输入 {input_factor} 倍、"
        "输出 {output_factor} 倍计价。",
    },
    "date": {
        "en": "Price rises on {from}, in {days} days: input x{input_factor}, "
        "output x{output_factor}.",
        "zh": "{from} 起涨价（还有 {days} 天）：输入 {input_factor} 倍，输出 {output_factor} 倍。",
    },
    "peak": {
        "en": "Peak hours cost more (input x{input_factor}, output x{output_factor}): {window}",
        "zh": "高峰时段更贵（输入 {input_factor} 倍，输出 {output_factor} 倍）：{window}",
    },
}

# Said when a checked string is not a fixed API id on record (``matched_by`` in ``engine.check``).
MATCH_TEXT: dict[str, dict[str, str]] = {
    "alias": {
        "en": "`{query}` is an alias. It points to {name} today and the provider can repoint "
        "it to a newer version; use a fixed version id where behaviour must not change.",
        "zh": "`{query}` 是别名，目前指向 {name}。厂商可能把它改指向更新的版本；"
        "需要行为稳定的地方请写固定版本 ID。",
    },
    "name": {
        "en": "Matched by name to `{id}`.",
        "zh": "按名称匹配到 `{id}`。",
    },
}

# Sentences for ``engine.migration``: what changes when moving to another model.
MIGRATION_TEXT: dict[str, dict[str, str]] = {
    "target_official": {
        "en": "The provider names {to} as the replacement.",
        "zh": "厂商指定的替代型号是 {to}。",
    },
    "target_same_provider": {
        "en": "Compared with {to}: the same provider's current model for the same strengths. "
        "The provider's own replacement is not named, or not in this catalog yet.",
        "zh": "这里和 {to} 比较：它是同一厂商里按同样长处选出的当前型号。"
        "厂商没有指定替代型号，或指定的型号还没有收录。",
    },
    "target_catalog": {
        "en": "Compared with {to}: the pick for the same strengths across every provider, "
        "because this provider has no current model on record that fits.",
        "zh": "这里和 {to} 比较：同一厂商没有合适的当前型号，它是整个目录里按同样长处选出的。",
    },
    "target_aging": {
        "en": "{to} is itself listed as legacy or deprecated by its provider. Check its page "
        "for the model the provider recommends now before moving.",
        "zh": "{to} 本身已被厂商列为旧版或已废弃。换过去之前，先到它的页面看厂商现在建议的型号。",
    },
    "price": {
        "en": "Price per million tokens: input {input_from} to {input_to} (x{input_factor}), "
        "output {output_from} to {output_to} (x{output_factor}).",
        "zh": "每百万 tokens 单价：输入 {input_from} → {input_to}（{input_factor} 倍），"
        "输出 {output_from} → {output_to}（{output_factor} 倍）。",
    },
    "price_same": {
        "en": "Price per million tokens is unchanged: input {input_to}, output {output_to}.",
        "zh": "每百万 tokens 单价不变：输入 {input_to}，输出 {output_to}。",
    },
    "price_unknown": {
        "en": "One of the two has no price on record, so prices cannot be compared.",
        "zh": "两个型号里有一个没有价格记录，无法比较单价。",
    },
    "cost": {
        "en": "On the reference workload the monthly bill goes from {from} to {to} (x{factor}).",
        "zh": "按参考用量，每月费用从 {from} 变为 {to}（{factor} 倍）。",
    },
    "context_smaller": {
        "en": "Context window shrinks from {from} to {to} tokens: check that long inputs "
        "still fit.",
        "zh": "上下文上限变小：{from} → {to} tokens，长输入要先确认装得下。",
    },
    "context_larger": {
        "en": "Context window grows from {from} to {to} tokens.",
        "zh": "上下文上限变大：{from} → {to} tokens。",
    },
    "output_smaller": {
        "en": "Maximum output shrinks from {from} to {to} tokens: long answers may be cut off.",
        "zh": "单次最大输出变小：{from} → {to} tokens，长回答可能被截断。",
    },
    "output_larger": {
        "en": "Maximum output grows from {from} to {to} tokens.",
        "zh": "单次最大输出变大：{from} → {to} tokens。",
    },
    "inputs_lost": {
        "en": "No longer accepted as input: {items}.",
        "zh": "不再接受这些输入：{items}。",
    },
    "features_lost": {
        "en": "Not on record for the new model: {items}.",
        "zh": "新型号没有这些接口能力的记录：{items}。",
    },
    "strengths_lost": {
        "en": "No evidence for the new model on: {items}.",
        "zh": "新型号在这些长处上没有证据：{items}。",
    },
    "inputs_gained": {
        "en": "Newly accepted as input: {items}.",
        "zh": "新增可接受的输入：{items}。",
    },
    "features_gained": {
        "en": "On record for the new model only: {items}.",
        "zh": "只有新型号有记录的接口能力：{items}。",
    },
    "strengths_gained": {
        "en": "The new model has evidence the old one lacks on: {items}.",
        "zh": "新型号多出这些长处的证据：{items}。",
    },
    "index": {
        "en": "Independent capability index: {from} to {to}.",
        "zh": "独立能力指数：{from} → {to}。",
    },
    "not_covered": {
        "en": "Request parameters and default behaviour are not tracked here: read the "
        "provider's migration notes and rerun your own cases before switching.",
        "zh": "这里不记录请求参数和默认行为的差异：切换前请对照厂商的迁移说明，"
        "并用自己的用例重新跑一遍。",
    },
}

# Names for input types and API features, shared by pages, briefs and the catalog file.
INPUT_TEXT: dict[str, dict[str, str]] = {
    "text": {"en": "text", "zh": "文本"},
    "image": {"en": "image", "zh": "图片"},
    "audio": {"en": "audio", "zh": "音频"},
    "video": {"en": "video", "zh": "视频"},
    "file": {"en": "file", "zh": "文件"},
}

FEATURE_TEXT: dict[str, dict[str, str]] = {
    "tool_calling": {"en": "tool calling", "zh": "工具调用"},
    "structured_output": {"en": "structured output", "zh": "结构化输出"},
    "streaming": {"en": "streaming", "zh": "流式输出"},
    "batch": {"en": "batch", "zh": "批处理"},
    "prompt_caching": {"en": "prompt caching", "zh": "提示缓存"},
    "fine_tuning": {"en": "fine-tuning", "zh": "微调"},
}

COST_NOTE_TEXT: dict[str, dict[str, str]] = {
    "tiered": {"en": "Price depends on request size or date.", "zh": "价格随请求长度或日期分档。"},
    "peak_pricing": {
        "en": "Off-peak rate shown; peak hours cost more.",
        "zh": "按非高峰价计算，高峰时段更贵。",
    },
    "starting_price": {"en": "Published as a starting price.", "zh": "官方标注为起步价。"},
    "converted": {
        "en": "Converted to USD at a fixed reference rate of 7 CNY.",
        "zh": "按 1 美元 = 7 元的固定参考汇率折算。",
    },
}

VERDICT_TEXT: dict[str, dict[str, str]] = {
    "current": {"en": "Current: safe to keep using.", "zh": "在售：可以继续使用。"},
    "unverified": {
        "en": "Not re-verified for over a year: confirm with the provider before relying on it.",
        "zh": "超过一年没有复核：使用前请向厂商确认。",
    },
    "deprecated": {
        "en": "Deprecated: still callable, but plan the move now.",
        "zh": "已废弃：目前还能调用，但应尽快安排迁移。",
    },
    "legacy": {
        "en": "Legacy: still callable, but the provider has newer models. Plan to move.",
        "zh": "旧版：还能调用，但厂商已有更新的型号，建议安排迁移。",
    },
    "announced": {
        "en": "Announced: not available to call yet.",
        "zh": "已公布：还不能调用。",
    },
    "retired": {"en": "Retired: calls will fail.", "zh": "已下线：调用会失败。"},
    "unknown": {"en": "Not in the catalog.", "zh": "目录里没有这个模型。"},
}


@dataclass(frozen=True)
class AgentRole:
    id: str
    en: str
    zh: str
    description_en: str
    description_zh: str
    strengths: tuple[str, ...]
    priority: str


# Roles a multi-agent system commonly splits work into. Each maps to the
# strengths it needs and how much price should weigh for that kind of work.
AGENT_ROLES: dict[str, AgentRole] = {
    role.id: role
    for role in [
        AgentRole(
            "planner",
            "Planner",
            "规划与调度",
            "Breaks a goal into steps and delegates them.",
            "拆解目标、制定步骤、分派任务。",
            ("reasoning", "agentic"),
            "quality",
        ),
        AgentRole(
            "coder",
            "Coder",
            "编码执行",
            "Writes and changes code across a repository.",
            "在代码库里编写和修改代码。",
            ("coding", "agentic"),
            "balanced",
        ),
        AgentRole(
            "researcher",
            "Researcher",
            "研究与资料整理",
            "Reads long material and produces analysis.",
            "阅读长篇资料并产出分析。",
            ("knowledge_work", "long_context"),
            "balanced",
        ),
        AgentRole(
            "reviewer",
            "Reviewer",
            "审查与把关",
            "Checks other agents' work for errors.",
            "检查其他智能体的产出是否有误。",
            ("reasoning", "coding"),
            "quality",
        ),
        AgentRole(
            "vision",
            "Vision reader",
            "看图与读屏",
            "Reads images, charts, screenshots and documents.",
            "读取图片、图表、截图与文档。",
            ("vision",),
            "balanced",
        ),
        AgentRole(
            "writer",
            "Writer",
            "写作与润色",
            "Drafts and revises text for people.",
            "为人起草和改写文字。",
            ("writing",),
            "balanced",
        ),
        AgentRole(
            "extractor",
            "Extractor / router",
            "分类、抽取与路由",
            "High-volume classification, extraction and routing.",
            "大批量的分类、抽取与请求路由。",
            ("high_volume", "speed"),
            "budget",
        ),
        AgentRole(
            "summarizer",
            "Summarizer",
            "长文摘要",
            "Condenses long inputs cheaply.",
            "低成本地压缩长输入。",
            ("long_context", "cost_efficiency"),
            "budget",
        ),
    ]
}


# Texts for ``engine.route``: ordering the caller's own list of models.
# Sentences for ``engine.review``: what a caller should know about its own models.
REVIEW_TEXT: dict[str, dict[str, dict[str, str]]] = {
    "findings": {
        "unknown": {
            "en": "Not in the catalog: check the spelling, or it may not be recorded yet.",
            "zh": "目录里没有这个模型：检查拼写，或者它还没被收录。",
        },
        "retired": {
            "en": "Retired: calls to it fail.{target}",
            "zh": "已下线，调用会失败。{target}",
        },
        "deprecated": {
            "en": "Deprecated: it shuts down on {retires}, in {days_left} days.{target}",
            "zh": "已被废弃：{retires} 下线，还有 {days_left} 天。{target}",
        },
        "deprecated_undated": {
            "en": "Deprecated: no shutdown date has been published.{target}",
            "zh": "已被废弃，下线日期还没有公布。{target}",
        },
        "legacy": {
            "en": "Listed as legacy by its provider; it still answers.{target}",
            "zh": "厂商已把它列为旧版，目前还能调用。{target}",
        },
        "announced": {
            "en": "Announced, not yet available to call.",
            "zh": "已公布，还不能调用。",
        },
        "unverified": {
            "en": "Its record was last verified on {verified}, over a year ago.",
            "zh": "记录最后核验于 {verified}，已超过一年。",
        },
        "alias": {
            "en": "This id is an alias: its provider can point it at another version.",
            "zh": "这个 ID 是别名，厂商可以把它改指向另一个版本。",
        },
        "changed": {"en": "{date}: {summary}", "zh": "{date}：{summary}"},
        "successor": {
            "en": "The same provider has the later {name} ({id}): index {to} against {from}, "
            "at about the same price.",
            "zh": "同厂商有更新的 {name}（{id}）：独立能力指数 {to}，这个是 {from}，价格相近。",
        },
        "successor_cheaper": {
            "en": "The same provider has the later {name} ({id}): index {to} against {from}, "
            "and {saving}% cheaper for the reference workload.",
            "zh": "同厂商有更新的 {name}（{id}）：独立能力指数 {to}，这个是 {from}，"
            "按参考用量便宜 {saving}%。",
        },
        "cheaper_peer": {
            "en": "{name} ({id}) takes the same kinds of input, scores at least as high on the "
            "independent index ({to} against {from}) and is {saving}% cheaper for the "
            "reference workload.",
            "zh": "{name}（{id}）支持同样的输入类型，独立能力指数不低于它（{to} 对 {from}），"
            "按参考用量便宜 {saving}%。",
        },
    },
    # Appended to a finding about a model that is leaving: where to move.
    "targets": {
        "official": {
            "en": " Its provider names {name} ({id}) as the replacement.",
            "zh": "官方指定的替代是 {name}（{id}）。",
        },
        "same_provider": {
            "en": " The same provider's current model for this work is {name} ({id}).",
            "zh": "同厂商在售的对应型号是 {name}（{id}）。",
        },
        "catalog": {
            "en": " The closest model in the catalog is {name} ({id}).",
            "zh": "目录里最接近的是 {name}（{id}）。",
        },
    },
    "summary": {
        "attention": {
            "en": "{models} models checked: {need_attention} need action.",
            "zh": "查了 {models} 个模型，{need_attention} 个需要处理。",
        },
        "clear": {
            "en": "{models} models checked: none needs action.",
            "zh": "查了 {models} 个模型，目前都不需要处理。",
        },
        "new_model": {"en": "{date}: {summary}", "zh": "{date}：{summary}"},
    },
}

ROUTE_TEXT: dict[str, dict[str, dict[str, str]]] = {
    "flags": {
        "no_evidence": {
            "en": "No evidence on record for the requested strengths.",
            "zh": "目录里没有它在这些长处上的证据。",
        },
        "deprecated": {
            "en": "Deprecated by its provider, so it goes last.",
            "zh": "已被厂商废弃，排在最后。",
        },
        "unverified": {
            "en": "Record not re-verified for over a year.",
            "zh": "记录超过一年没有复核。",
        },
        "same_provider": {
            "en": "Same provider as the step before it: one outage takes out both.",
            "zh": "和上一步是同一家厂商，这家出故障时两步会一起失效。",
        },
        "same_endpoint": {
            "en": "Called through the same endpoint as the step before it.",
            "zh": "和上一步走同一个接口地址。",
        },
    },
    # Why a step stands where it does. {rank} is its place by the rule alone.
    "why": {
        "rule_first": {
            "en": "First by the rule.",
            "zh": "按规则排第一。",
        },
        "rule_order": {
            "en": "Number {rank} by the rule.",
            "zh": "按规则排第 {rank}。",
        },
        "moved_up": {
            "en": "Number {rank} by the rule, placed here because {spread}. "
            "Ranked higher but placed later: {past}.",
            "zh": "按规则排第 {rank}，提前到这里是因为{spread}。规则上排在它前面、现在往后放的：{past}。",
        },
        "moved_back": {
            "en": "Number {rank} by the rule, placed later so that the step before it "
            "does not share its provider or endpoint.",
            "zh": "按规则排第 {rank}，往后放是为了不让相邻两步同属一家厂商或同一个接口地址。",
        },
        "less_coverage": {
            "en": "Has evidence for {matched} of the requested strengths; the best in "
            "your list has {best}.",
            "zh": "在你要的长处里它有 {matched} 项依据，清单里最好的有 {best} 项。",
        },
    },
    "spread": {
        "provider": {
            "en": "a fallback should come from another provider",
            "zh": "回退要换一家厂商",
        },
        "endpoint": {
            "en": "a fallback should go through another endpoint",
            "zh": "回退要换一个接口地址",
        },
    },
    "excluded": {
        "unknown": {
            "en": "Not in the catalog: check the spelling, or it may not be recorded yet.",
            "zh": "目录里没有这个模型：检查拼写，或者它还没被收录。",
        },
        "retired": {
            "en": "Retired: calls to it fail.",
            "zh": "已下线，调用会失败。",
        },
        "unreachable": {
            "en": "Did not answer when you tested it{detail}.",
            "zh": "你实测时它没有应答{detail}。",
        },
        "constraint": {
            "en": "Fails a hard requirement: {unmet}.",
            "zh": "不满足硬性要求：{unmet}。",
        },
    },
    "constraints": {
        "min_context": {"en": "context window too small", "zh": "上下文不够长"},
        "inputs": {"en": "cannot take the required input type", "zh": "不支持要求的输入类型"},
        "features": {"en": "lacks a required API feature", "zh": "缺少要求的接口特性"},
        "open_weights": {"en": "weights access does not match", "zh": "权重开放情况不符"},
        "max_input_price": {"en": "input price above the ceiling", "zh": "输入单价超过上限"},
        "max_monthly_usd": {
            "en": "over the monthly budget for this workload, or no price on record",
            "zh": "按这份用量超过每月预算，或没有价格记录",
        },
        "provider": {"en": "different provider", "zh": "不是指定的厂商"},
        "exclude": {"en": "explicitly excluded", "zh": "被明确排除"},
        "only": {"en": "not in the allowed list", "zh": "不在允许的清单里"},
    },
    "warnings": {
        "no_fallback": {
            "en": "Only one usable model: there is nothing to fall back to.",
            "zh": "只有一个可用模型，没有可回退的对象。",
        },
        "single_provider": {
            "en": "Every usable model is from one provider, so an outage there stops everything.",
            "zh": "可用模型都来自同一家厂商，这家出故障时会全部失效。",
        },
        "single_endpoint": {
            "en": "Every model is called through one endpoint ({endpoint}). Changing provider "
            "covers an outage at a provider, not a failure of that endpoint: add a second "
            "endpoint for a real fallback.",
            "zh": "所有模型都走同一个接口地址（{endpoint}）。换厂商只能防某一家出故障，"
            "防不了这个地址本身失效：要真正容灾，需要再接一个接口地址。",
        },
    },
}
