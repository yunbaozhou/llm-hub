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

    def description(self, lang: str) -> str:
        return self.description_zh if lang == "zh" else self.description_en


_BENCHMARKS = [
    Benchmark(
        "aa-intelligence-index-v5.1",
        "Artificial Analysis Intelligence Index v5.1",
        "overall_intelligence",
        "index",
        "Artificial Analysis",
        "https://artificialanalysis.ai/articles/artificial-analysis-intelligence-index-v5-1",
        "Independent composite of nine evaluations covering agentic work, coding, "
        "science and factual knowledge.",
        "独立机构发布的综合指数，由智能体、代码、科学与事实知识等九项评测合成。",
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
    ),
    "factuality": ("hallucinat", "factual", "accurate", "grounded", "幻觉", "准确", "事实"),
    "web_research": ("browse", "web search", "search the web", "联网", "搜索", "浏览", "检索"),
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
    ),
    "multimodal": ("audio", "video", "speech", "音频", "视频", "语音"),
    "computer_use": ("computer use", "gui", "browser automation", "click", "电脑操作", "界面操作"),
    "multilingual": ("multilingual", "translat", "language", "多语言", "翻译"),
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
    ),
    "long_output": ("long output", "long response", "长输出", "超长生成"),
    "speed": ("fast", "latency", "realtime", "real-time", "interactive", "快", "低延迟", "实时"),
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
    ),
    "self_hosting": (
        "open weight",
        "open-weight",
        "open source",
        "self-host",
        "self host",
        "on-prem",
        "local",
        "开源",
        "开放权重",
        "自部署",
        "私有化",
        "本地部署",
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
    """Map free text to dimension ids, in taxonomy order."""
    text = task.lower()
    return [
        dimension
        for dimension in DIMENSIONS
        if any(keyword in text for keyword in TASK_KEYWORDS.get(dimension, ()))
    ]


def validate_dimensions(values: list[str]) -> list[str]:
    invalid = sorted(set(values) - DIMENSIONS.keys())
    if invalid:
        raise ValueError(f"Unsupported strength: {', '.join(invalid)}")
    return values
