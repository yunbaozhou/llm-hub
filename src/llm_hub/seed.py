import hashlib
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.api.security import hash_api_key
from llm_hub.catalog.flagships import seed_flagships
from llm_hub.catalog.lifecycle import apply_lifecycle_notices, apply_lifecycle_policy
from llm_hub.catalog.measurements import apply_measurements
from llm_hub.catalog.provider_metadata import provider_description
from llm_hub.catalog.strength_rules import refresh_derived_strengths
from llm_hub.config import get_settings
from llm_hub.models import (
    ApiKey,
    ChangeEvent,
    Channel,
    FieldEvidence,
    LifecycleEvent,
    ModelCapability,
    ModelFamily,
    ModelVersion,
    Offering,
    OfferingFeature,
    Provider,
    Source,
)

VERIFIED_AT = datetime(2025, 5, 8, 0, 0, tzinfo=UTC)


PROVIDERS: list[dict[str, Any]] = [
    {
        "slug": "openai",
        "name": "OpenAI",
        "headquarters": "United States",
        "website": "https://openai.com",
        "source": "https://platform.openai.com/docs/models",
        "domains": ["platform.openai.com", "api.openai.com", "openai.com"],
        "model": "GPT-4.1",
        "family": "GPT-4.1",
        "model_id": "gpt-4.1",
        "release_date": "2025-04-14",
        "context": 1_047_576,
        "input_modalities": ["text", "image"],
        "model_capabilities": [],
        "offering_features": ["tool_calling", "structured_output"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent", "vision_understanding", "long_document"],
        "description": (
            "General-purpose multimodal model optimized for instruction following and coding."
        ),
    },
    {
        "slug": "anthropic",
        "name": "Anthropic",
        "headquarters": "United States",
        "website": "https://www.anthropic.com",
        "source": "https://docs.anthropic.com/en/docs/about-claude/models/overview",
        "domains": ["docs.anthropic.com", "api.anthropic.com", "anthropic.com"],
        "model": "Claude 3.7 Sonnet",
        "family": "Claude Sonnet",
        "model_id": "claude-3-7-sonnet-20250219",
        "release_date": "2025-02-24",
        "context": 200_000,
        "input_modalities": ["text", "image"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent", "vision_understanding"],
        "description": (
            "Hybrid reasoning model for software engineering and complex knowledge work."
        ),
    },
    {
        "slug": "google",
        "name": "Google",
        "headquarters": "United States",
        "website": "https://ai.google.dev",
        "source": "https://ai.google.dev/gemini-api/docs/models",
        "domains": ["ai.google.dev", "generativelanguage.googleapis.com", "google.com"],
        "model": "Gemini 2.5 Pro",
        "family": "Gemini 2.5",
        "model_id": "gemini-2.5-pro-preview-03-25",
        "release_date": "2025-03-25",
        "status": "preview",
        "context": 1_048_576,
        "input_modalities": ["text", "image", "audio", "video"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent", "vision_understanding", "long_document"],
        "description": "Multimodal reasoning model with a long context window.",
    },
    {
        "slug": "meta",
        "name": "Meta",
        "headquarters": "United States",
        "website": "https://www.llama.com",
        "source": "https://www.llama.com/models/llama-4/",
        "domains": ["llama.com", "ai.meta.com", "meta.com"],
        "model": "Llama 4 Maverick",
        "family": "Llama 4",
        "model_id": "Llama-4-Maverick-17B-128E-Instruct-FP8",
        "release_date": "2025-04-05",
        "context": 1_048_576,
        "input_modalities": ["text", "image"],
        "model_capabilities": [],
        "offering_features": ["tool_calling"],
        "weight_access": "open",
        "use_cases": ["agent", "vision_understanding", "long_document"],
        "description": "Open-weight multimodal mixture-of-experts model in the Llama 4 family.",
    },
    {
        "slug": "microsoft",
        "name": "Microsoft",
        "headquarters": "United States",
        "website": "https://www.microsoft.com/ai",
        "source": "https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-models/concepts/models-sold-directly-by-azure",
        "domains": ["learn.microsoft.com", "azure.microsoft.com", "microsoft.com"],
        "model": "Phi-4",
        "family": "Phi",
        "model_id": "Phi-4",
        "release_date": "2024-12-12",
        "context": 16_384,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": [],
        "weight_access": "open",
        "use_cases": ["coding"],
        "description": "Compact open-weight language model focused on reasoning quality.",
    },
    {
        "slug": "amazon",
        "name": "Amazon",
        "headquarters": "United States",
        "website": "https://aws.amazon.com/ai/generative-ai/nova/",
        "source": "https://docs.aws.amazon.com/nova/latest/userguide/what-is-nova.html",
        "domains": ["docs.aws.amazon.com", "aws.amazon.com"],
        "model": "Amazon Nova Premier",
        "family": "Amazon Nova",
        "model_id": "amazon.nova-premier-v1:0",
        "release_date": "2025-04-30",
        "context": 1_000_000,
        "input_modalities": ["text", "image", "video"],
        "model_capabilities": [],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["agent", "vision_understanding", "long_document"],
        "description": "Amazon's most capable Nova model for complex multimodal tasks.",
    },
    {
        "slug": "mistral-ai",
        "name": "Mistral AI",
        "headquarters": "France",
        "website": "https://mistral.ai",
        "source": "https://docs.mistral.ai/getting-started/models/models_overview/",
        "domains": ["docs.mistral.ai", "api.mistral.ai", "mistral.ai"],
        "model": "Mistral Medium 3",
        "family": "Mistral Medium",
        "model_id": "mistral-medium-2505",
        "release_date": "2025-05-07",
        "context": 131_072,
        "input_modalities": ["text", "image"],
        "model_capabilities": [],
        "offering_features": ["tool_calling", "structured_output"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent", "vision_understanding"],
        "description": (
            "Enterprise multimodal model balancing quality, latency, and deployment cost."
        ),
    },
    {
        "slug": "cohere",
        "name": "Cohere",
        "headquarters": "Canada",
        "website": "https://cohere.com",
        "source": "https://docs.cohere.com/docs/models",
        "domains": ["docs.cohere.com", "api.cohere.com", "cohere.com"],
        "model": "Command A",
        "family": "Command",
        "model_id": "command-a-03-2025",
        "release_date": "2025-03-13",
        "context": 256_000,
        "input_modalities": ["text"],
        "model_capabilities": [],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["agent", "retrieval", "long_document"],
        "description": (
            "Enterprise model designed for agents, retrieval, and multilingual workloads."
        ),
    },
    {
        "slug": "alibaba",
        "name": "Alibaba Cloud",
        "headquarters": "China",
        "website": "https://www.alibabacloud.com/en/solutions/generative-ai/qwen",
        "source": "https://help.aliyun.com/zh/model-studio/getting-started/models",
        "domains": ["help.aliyun.com", "dashscope.aliyuncs.com", "alibabacloud.com"],
        "model": "Qwen3 235B A22B",
        "family": "Qwen3",
        "model_id": "qwen3-235b-a22b",
        "release_date": "2025-04-29",
        "context": 131_072,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "open",
        "use_cases": ["coding", "agent"],
        "description": (
            "Sparse mixture-of-experts model supporting thinking and non-thinking modes."
        ),
    },
    {
        "slug": "deepseek",
        "name": "DeepSeek",
        "headquarters": "China",
        "website": "https://www.deepseek.com",
        "source": "https://api-docs.deepseek.com/quick_start/pricing",
        "domains": ["api-docs.deepseek.com", "api.deepseek.com", "deepseek.com"],
        "model": "DeepSeek-R1",
        "family": "DeepSeek R1",
        "model_id": "deepseek-reasoner",
        "release_date": "2025-01-20",
        "context": 64_000,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": [],
        "weight_access": "open",
        "use_cases": ["coding"],
        "description": "Reasoning-focused model with an openly released model family.",
    },
    {
        "slug": "xai",
        "name": "xAI",
        "headquarters": "United States",
        "website": "https://x.ai",
        "source": "https://docs.x.ai/docs/models",
        "domains": ["docs.x.ai", "api.x.ai", "x.ai"],
        "model": "Grok 3",
        "family": "Grok 3",
        "model_id": "grok-3",
        "release_date": "2025-02-17",
        "context": 131_072,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent"],
        "description": "General reasoning model in xAI's Grok family.",
    },
    {
        "slug": "ai21-labs",
        "name": "AI21 Labs",
        "headquarters": "Israel",
        "website": "https://www.ai21.com",
        "source": "https://docs.ai21.com/docs/jamba-models",
        "domains": ["docs.ai21.com", "api.ai21.com", "ai21.com"],
        "model": "Jamba 1.5 Large",
        "family": "Jamba",
        "model_id": "jamba-1.5-large",
        "release_date": "2024-08-22",
        "context": 256_000,
        "input_modalities": ["text"],
        "model_capabilities": [],
        "offering_features": ["tool_calling", "structured_output"],
        "weight_access": "unknown",
        "use_cases": ["agent", "long_document"],
        "description": "Hybrid SSM-Transformer model for long-context enterprise workloads.",
    },
    {
        "slug": "nvidia",
        "name": "NVIDIA",
        "headquarters": "United States",
        "website": "https://build.nvidia.com",
        "source": "https://build.nvidia.com/models",
        "domains": ["build.nvidia.com", "developer.nvidia.com", "nvidia.com"],
        "model": "Llama 3.1 Nemotron Ultra 253B v1",
        "family": "Nemotron",
        "model_id": "nvidia/llama-3.1-nemotron-ultra-253b-v1",
        "release_date": "2025-04-07",
        "context": 131_072,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "open",
        "use_cases": ["agent"],
        "description": "Open reasoning model optimized by NVIDIA for agentic workloads.",
    },
    {
        "slug": "baidu",
        "name": "Baidu",
        "headquarters": "China",
        "website": "https://cloud.baidu.com/product/wenxinworkshop",
        "source": "https://cloud.baidu.com/doc/WENXINWORKSHOP/index.html",
        "domains": ["cloud.baidu.com", "qianfan.baidubce.com", "baidu.com"],
        "model": "ERNIE 4.5",
        "family": "ERNIE",
        "model_id": "ernie-4.5-8k-preview",
        "release_date": "2025-03-16",
        "status": "preview",
        "context": 8_192,
        "input_modalities": ["text", "image"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["agent", "vision_understanding"],
        "description": "Baidu foundation model generation supporting multimodal understanding.",
    },
    {
        "slug": "zhipu-ai",
        "name": "Zhipu AI",
        "headquarters": "China",
        "website": "https://www.zhipuai.cn",
        "source": "https://docs.bigmodel.cn/cn/guide/start/model-overview",
        "domains": ["docs.bigmodel.cn", "open.bigmodel.cn", "zhipuai.cn"],
        "model": "GLM-4-Plus",
        "family": "GLM-4",
        "model_id": "glm-4-plus",
        "release_date": "2024-08-29",
        "context": 128_000,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent", "long_document"],
        "description": "General-purpose GLM model for complex instructions and long-context tasks.",
    },
    {
        "slug": "tencent",
        "name": "Tencent",
        "headquarters": "China",
        "website": "https://hunyuan.tencent.com",
        "source": "https://cloud.tencent.com/document/product/1729",
        "domains": ["cloud.tencent.com", "hunyuan.tencent.com", "tencent.com"],
        "model": "Hunyuan T1",
        "family": "Hunyuan",
        "model_id": "hunyuan-t1-latest",
        "id_type": "alias",
        "release_date": "2025-03-21",
        "context": 32_768,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": ["tool_calling", "streaming"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent"],
        "description": "Reasoning model in Tencent's Hunyuan foundation model family.",
    },
    {
        "slug": "bytedance",
        "name": "ByteDance",
        "headquarters": "China",
        "website": "https://www.volcengine.com/product/doubao",
        "source": "https://www.volcengine.com/docs/82379/1330310",
        "domains": ["volcengine.com", "bytedance.com"],
        "model": "Doubao 1.5 Pro 32K",
        "family": "Doubao 1.5",
        "model_id": "doubao-1.5-pro-32k",
        "api_model_id": None,
        "release_date": "2025-01-22",
        "context": 32_768,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning"],
        "offering_features": [],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent"],
        "description": "General-purpose Doubao model for reasoning and enterprise workloads.",
    },
    {
        "slug": "moonshot-ai",
        "name": "Moonshot AI",
        "headquarters": "China",
        "website": "https://www.moonshot.cn",
        "source": "https://platform.moonshot.cn/docs/guide/start-using-kimi-api",
        "domains": ["platform.moonshot.cn", "api.moonshot.cn", "moonshot.cn"],
        "model": "Moonshot v1 128K",
        "family": "Moonshot v1",
        "model_id": "moonshot-v1-128k",
        "release_date": "2024-02-21",
        "context": 131_072,
        "input_modalities": ["text"],
        "model_capabilities": [],
        "offering_features": ["tool_calling", "streaming"],
        "weight_access": "unknown",
        "use_cases": ["agent", "long_document"],
        "description": "Long-context language model exposed through the Moonshot API.",
    },
    {
        "slug": "minimax",
        "name": "MiniMax",
        "headquarters": "China",
        "website": "https://www.minimaxi.com",
        "source": "https://platform.minimaxi.com/document/Models",
        "domains": ["platform.minimaxi.com", "api.minimax.chat", "minimaxi.com"],
        "model": "MiniMax-Text-01",
        "family": "MiniMax Text",
        "model_id": "MiniMax-Text-01",
        "release_date": "2025-01-15",
        "context": 1_000_000,
        "input_modalities": ["text"],
        "model_capabilities": [],
        "offering_features": ["tool_calling", "streaming"],
        "weight_access": "open",
        "use_cases": ["agent", "long_document"],
        "description": "Long-context text model using MiniMax's hybrid attention architecture.",
    },
    {
        "slug": "ibm",
        "name": "IBM",
        "headquarters": "United States",
        "website": "https://www.ibm.com/granite",
        "source": "https://www.ibm.com/granite/docs/models/granite/",
        "domains": ["ibm.com", "research.ibm.com"],
        "model": "Granite 3.3 8B Instruct",
        "family": "Granite 3.3",
        "model_id": "ibm-granite/granite-3.3-8b-instruct",
        "api_model_id": None,
        "release_date": "2025-04-16",
        "context": 131_072,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning", "multilingual"],
        "offering_features": [],
        "weight_access": "open",
        "use_cases": ["coding", "agent", "long_document"],
        "description": "Open enterprise language model for instruction following and reasoning.",
    },
    {
        "slug": "databricks",
        "name": "Databricks",
        "headquarters": "United States",
        "website": "https://www.databricks.com",
        "source": "https://www.databricks.com/blog/introducing-dbrx-new-state-art-open-llm",
        "domains": ["databricks.com", "docs.databricks.com"],
        "model": "DBRX Instruct",
        "family": "DBRX",
        "model_id": "databricks/dbrx-instruct",
        "api_model_id": None,
        "release_date": "2024-03-27",
        "context": 32_768,
        "input_modalities": ["text"],
        "model_capabilities": [],
        "offering_features": [],
        "weight_access": "open",
        "use_cases": ["coding"],
        "description": "Open mixture-of-experts language model developed by Databricks.",
    },
    {
        "slug": "writer",
        "name": "Writer",
        "headquarters": "United States",
        "website": "https://writer.com",
        "source": "https://dev.writer.com/home/models",
        "domains": ["dev.writer.com", "api.writer.com", "writer.com"],
        "model": "Palmyra X 004",
        "family": "Palmyra X",
        "model_id": "palmyra-x-004",
        "release_date": "2024-11-18",
        "context": 128_000,
        "input_modalities": ["text"],
        "model_capabilities": [],
        "offering_features": ["tool_calling", "structured_output"],
        "weight_access": "unknown",
        "use_cases": ["agent", "retrieval", "long_document"],
        "description": "Enterprise language model optimized for tool use and business workflows.",
    },
    {
        "slug": "tii",
        "name": "Technology Innovation Institute",
        "headquarters": "United Arab Emirates",
        "website": "https://falconllm.tii.ae",
        "source": "https://falconllm.tii.ae/falcon-models.html",
        "domains": ["falconllm.tii.ae", "tii.ae"],
        "model": "Falcon3 10B Instruct",
        "family": "Falcon3",
        "model_id": "tiiuae/Falcon3-10B-Instruct",
        "api_model_id": None,
        "release_date": "2024-12-17",
        "context": 32_768,
        "input_modalities": ["text"],
        "model_capabilities": ["multilingual"],
        "offering_features": [],
        "weight_access": "open",
        "use_cases": ["coding"],
        "description": "Open multilingual model in TII's Falcon3 family.",
    },
    {
        "slug": "lg-ai-research",
        "name": "LG AI Research",
        "headquarters": "South Korea",
        "website": "https://www.lgresearch.ai",
        "source": "https://www.lgresearch.ai/exaone",
        "domains": ["lgresearch.ai", "lgai-exaone.github.io"],
        "model": "EXAONE Deep 32B",
        "family": "EXAONE Deep",
        "model_id": "LGAI-EXAONE/EXAONE-Deep-32B",
        "api_model_id": None,
        "release_date": "2025-03-18",
        "context": 32_768,
        "input_modalities": ["text"],
        "model_capabilities": ["reasoning", "multilingual"],
        "offering_features": [],
        "weight_access": "open",
        "use_cases": ["coding"],
        "description": "Open reasoning model from LG AI Research's EXAONE family.",
    },
    {
        "slug": "upstage",
        "name": "Upstage",
        "headquarters": "South Korea",
        "website": "https://www.upstage.ai",
        "source": "https://console.upstage.ai/docs/getting-started/models",
        "domains": ["console.upstage.ai", "api.upstage.ai", "upstage.ai"],
        "model": "Solar Pro",
        "family": "Solar",
        "model_id": "solar-pro",
        "release_date": "2024-09-10",
        "context": 32_768,
        "input_modalities": ["text"],
        "model_capabilities": ["multilingual"],
        "offering_features": ["tool_calling", "structured_output"],
        "weight_access": "unknown",
        "use_cases": ["coding", "agent"],
        "description": "Enterprise language model in Upstage's Solar model family.",
    },
]


def _model(
    provider: str,
    model: str,
    family: str,
    model_id: str,
    release_date: str,
    context: int,
    *,
    input_modalities: list[str] | None = None,
    capabilities: list[str] | None = None,
    features: list[str] | None = None,
    weight_access: str = "unknown",
    use_cases: list[str] | None = None,
    api_model_id: str | None = None,
    id_type: str = "fixed",
    total_parameters: int | None = None,
    active_parameters: int | None = None,
) -> dict[str, Any]:
    return {
        "provider": provider,
        "model": model,
        "family": family,
        "model_id": model_id,
        "api_model_id": api_model_id,
        "id_type": id_type,
        "total_parameters": total_parameters,
        "active_parameters": active_parameters,
        "release_date": release_date,
        "context": context,
        "input_modalities": input_modalities or ["text"],
        "model_capabilities": capabilities or [],
        "offering_features": features or [],
        "weight_access": weight_access,
        "use_cases": use_cases or [],
        "description": f"{model} model in the {family} family.",
    }


ADDITIONAL_MODELS: list[dict[str, Any]] = [
    _model(
        "openai",
        "GPT-4.1 mini",
        "GPT-4.1",
        "gpt-4.1-mini",
        "2025-04-14",
        1_047_576,
        input_modalities=["text", "image"],
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent", "vision_understanding", "long_document"],
        api_model_id="gpt-4.1-mini",
    ),
    _model(
        "openai",
        "GPT-4.1 nano",
        "GPT-4.1",
        "gpt-4.1-nano",
        "2025-04-14",
        1_047_576,
        input_modalities=["text", "image"],
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent", "vision_understanding", "long_document"],
        api_model_id="gpt-4.1-nano",
    ),
    _model(
        "openai",
        "o3",
        "o3",
        "o3",
        "2025-04-16",
        200_000,
        input_modalities=["text", "image"],
        capabilities=["reasoning"],
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent"],
        api_model_id="o3",
    ),
    _model(
        "openai",
        "o4-mini",
        "o4",
        "o4-mini",
        "2025-04-16",
        200_000,
        input_modalities=["text", "image"],
        capabilities=["reasoning"],
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent"],
        api_model_id="o4-mini",
    ),
    _model(
        "openai",
        "GPT-4o 2024-08-06",
        "GPT-4o",
        "gpt-4o-2024-08-06",
        "2024-08-06",
        128_000,
        input_modalities=["text", "image"],
        features=["tool_calling", "structured_output"],
        use_cases=["agent", "vision_understanding"],
        api_model_id="gpt-4o-2024-08-06",
    ),
    _model(
        "openai",
        "GPT-4o mini 2024-07-18",
        "GPT-4o",
        "gpt-4o-mini-2024-07-18",
        "2024-07-18",
        128_000,
        input_modalities=["text", "image"],
        features=["tool_calling", "structured_output"],
        use_cases=["agent", "vision_understanding"],
        api_model_id="gpt-4o-mini-2024-07-18",
    ),
    _model(
        "anthropic",
        "Claude 3.5 Sonnet 2024-10-22",
        "Claude Sonnet",
        "claude-3-5-sonnet-20241022",
        "2024-10-22",
        200_000,
        input_modalities=["text", "image"],
        features=["tool_calling", "prompt_caching"],
        use_cases=["coding", "agent", "vision_understanding", "long_document"],
        api_model_id="claude-3-5-sonnet-20241022",
    ),
    _model(
        "anthropic",
        "Claude 3.5 Haiku",
        "Claude Haiku",
        "claude-3-5-haiku-20241022",
        "2024-10-22",
        200_000,
        input_modalities=["text", "image"],
        features=["tool_calling", "prompt_caching"],
        use_cases=["coding", "agent"],
        api_model_id="claude-3-5-haiku-20241022",
    ),
    _model(
        "anthropic",
        "Claude 3 Opus",
        "Claude Opus",
        "claude-3-opus-20240229",
        "2024-03-04",
        200_000,
        input_modalities=["text", "image"],
        features=["tool_calling", "prompt_caching"],
        use_cases=["agent", "vision_understanding"],
        api_model_id="claude-3-opus-20240229",
    ),
    _model(
        "anthropic",
        "Claude 3 Haiku",
        "Claude Haiku",
        "claude-3-haiku-20240307",
        "2024-03-13",
        200_000,
        input_modalities=["text", "image"],
        features=["tool_calling", "prompt_caching"],
        use_cases=["agent", "vision_understanding"],
        api_model_id="claude-3-haiku-20240307",
    ),
    _model(
        "google",
        "Gemini 2.5 Flash Preview 04-17",
        "Gemini 2.5",
        "gemini-2.5-flash-preview-04-17",
        "2025-04-17",
        1_048_576,
        input_modalities=["text", "image", "audio", "video"],
        capabilities=["reasoning"],
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent", "vision_understanding", "long_document"],
        api_model_id="gemini-2.5-flash-preview-04-17",
    ),
    _model(
        "google",
        "Gemini 2.0 Flash",
        "Gemini 2.0",
        "gemini-2.0-flash",
        "2025-02-05",
        1_048_576,
        input_modalities=["text", "image", "audio", "video"],
        features=["tool_calling", "structured_output"],
        use_cases=["agent", "vision_understanding", "long_document"],
        api_model_id="gemini-2.0-flash",
    ),
    _model(
        "google",
        "Gemini 2.0 Flash-Lite",
        "Gemini 2.0",
        "gemini-2.0-flash-lite",
        "2025-02-25",
        1_048_576,
        input_modalities=["text", "image", "audio", "video"],
        features=["structured_output"],
        use_cases=["vision_understanding", "long_document"],
        api_model_id="gemini-2.0-flash-lite",
    ),
    _model(
        "google",
        "Gemma 3 27B IT",
        "Gemma 3",
        "gemma-3-27b-it",
        "2025-03-12",
        131_072,
        input_modalities=["text", "image"],
        weight_access="open",
        use_cases=["vision_understanding", "long_document"],
        api_model_id="gemma-3-27b-it",
    ),
    _model(
        "meta",
        "Llama 4 Scout",
        "Llama 4",
        "Llama-4-Scout-17B-16E-Instruct",
        "2025-04-05",
        10_000_000,
        input_modalities=["text", "image"],
        features=["tool_calling"],
        weight_access="open",
        use_cases=["agent", "vision_understanding", "long_document"],
        api_model_id=None,
    ),
    _model(
        "meta",
        "Llama 3.3 70B Instruct",
        "Llama 3.3",
        "Llama-3.3-70B-Instruct",
        "2024-12-06",
        131_072,
        features=["tool_calling"],
        weight_access="open",
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "meta",
        "Llama 3.2 90B Vision Instruct",
        "Llama 3.2",
        "Llama-3.2-90B-Vision-Instruct",
        "2024-09-25",
        131_072,
        input_modalities=["text", "image"],
        weight_access="open",
        use_cases=["agent", "vision_understanding", "long_document"],
    ),
    _model(
        "meta",
        "Llama 3.1 405B Instruct",
        "Llama 3.1",
        "Meta-Llama-3.1-405B-Instruct",
        "2024-07-23",
        131_072,
        features=["tool_calling"],
        weight_access="open",
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "microsoft",
        "Phi-4 mini instruct",
        "Phi",
        "Phi-4-mini-instruct",
        "2025-02-26",
        131_072,
        capabilities=["reasoning"],
        features=["tool_calling"],
        weight_access="open",
        use_cases=["coding", "agent"],
    ),
    _model(
        "microsoft",
        "Phi-4 multimodal instruct",
        "Phi",
        "Phi-4-multimodal-instruct",
        "2025-02-26",
        131_072,
        input_modalities=["text", "image", "audio"],
        capabilities=["reasoning"],
        weight_access="open",
        use_cases=["vision_understanding"],
    ),
    _model(
        "microsoft",
        "Phi-3.5 mini instruct",
        "Phi",
        "Phi-3.5-mini-instruct",
        "2024-08-20",
        131_072,
        weight_access="open",
        use_cases=["coding", "long_document"],
    ),
    _model(
        "amazon",
        "Amazon Nova Pro",
        "Amazon Nova",
        "amazon.nova-pro-v1:0",
        "2024-12-03",
        300_000,
        input_modalities=["text", "image", "video"],
        features=["tool_calling"],
        use_cases=["agent", "vision_understanding", "long_document"],
        api_model_id="amazon.nova-pro-v1:0",
    ),
    _model(
        "amazon",
        "Amazon Nova Lite",
        "Amazon Nova",
        "amazon.nova-lite-v1:0",
        "2024-12-03",
        300_000,
        input_modalities=["text", "image", "video"],
        features=["tool_calling"],
        use_cases=["agent", "vision_understanding", "long_document"],
        api_model_id="amazon.nova-lite-v1:0",
    ),
    _model(
        "amazon",
        "Amazon Nova Micro",
        "Amazon Nova",
        "amazon.nova-micro-v1:0",
        "2024-12-03",
        128_000,
        features=["tool_calling"],
        use_cases=["agent", "long_document"],
        api_model_id="amazon.nova-micro-v1:0",
    ),
    _model(
        "mistral-ai",
        "Mistral Small 3.1",
        "Mistral Small",
        "mistral-small-2503",
        "2025-03-17",
        131_072,
        input_modalities=["text", "image"],
        features=["tool_calling", "structured_output"],
        weight_access="open",
        use_cases=["coding", "agent", "vision_understanding"],
        api_model_id="mistral-small-2503",
    ),
    _model(
        "mistral-ai",
        "Mistral Large 24.11",
        "Mistral Large",
        "mistral-large-2411",
        "2024-11-18",
        131_072,
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent", "long_document"],
        api_model_id="mistral-large-2411",
    ),
    _model(
        "mistral-ai",
        "Codestral 25.01",
        "Codestral",
        "codestral-2501",
        "2025-01-13",
        262_144,
        features=["tool_calling"],
        use_cases=["coding", "agent", "long_document"],
        api_model_id="codestral-2501",
    ),
    _model(
        "mistral-ai",
        "Pixtral Large 24.11",
        "Pixtral",
        "pixtral-large-2411",
        "2024-11-18",
        131_072,
        input_modalities=["text", "image"],
        features=["tool_calling", "structured_output"],
        use_cases=["agent", "vision_understanding"],
        api_model_id="pixtral-large-2411",
    ),
    _model(
        "cohere",
        "Command R+ 08-2024",
        "Command",
        "command-r-plus-08-2024",
        "2024-08-30",
        128_000,
        features=["tool_calling"],
        use_cases=["agent", "retrieval", "long_document"],
        api_model_id="command-r-plus-08-2024",
    ),
    _model(
        "cohere",
        "Command R 08-2024",
        "Command",
        "command-r-08-2024",
        "2024-08-30",
        128_000,
        features=["tool_calling"],
        use_cases=["agent", "retrieval", "long_document"],
        api_model_id="command-r-08-2024",
    ),
    _model(
        "cohere",
        "Command R7B",
        "Command",
        "command-r7b-12-2024",
        "2024-12-13",
        128_000,
        features=["tool_calling"],
        weight_access="open",
        use_cases=["agent", "retrieval"],
        api_model_id="command-r7b-12-2024",
    ),
    _model(
        "alibaba",
        "Qwen3 32B",
        "Qwen3",
        "qwen3-32b",
        "2025-04-29",
        131_072,
        capabilities=["reasoning"],
        features=["tool_calling"],
        weight_access="open",
        use_cases=["coding", "agent"],
        api_model_id="qwen3-32b",
    ),
    _model(
        "alibaba",
        "Qwen3 30B A3B",
        "Qwen3",
        "qwen3-30b-a3b",
        "2025-04-29",
        131_072,
        capabilities=["reasoning"],
        features=["tool_calling"],
        weight_access="open",
        use_cases=["coding", "agent"],
        api_model_id="qwen3-30b-a3b",
    ),
    _model(
        "alibaba",
        "Qwen2.5 Max",
        "Qwen2.5",
        "qwen-max-2025-01-25",
        "2025-01-25",
        32_768,
        features=["tool_calling", "structured_output"],
        use_cases=["coding", "agent"],
        api_model_id="qwen-max-2025-01-25",
    ),
    _model(
        "alibaba",
        "Qwen2.5 VL 72B Instruct",
        "Qwen2.5 VL",
        "Qwen2.5-VL-72B-Instruct",
        "2025-01-27",
        131_072,
        input_modalities=["text", "image", "video"],
        weight_access="open",
        use_cases=["agent", "vision_understanding", "long_document"],
    ),
    _model(
        "deepseek",
        "DeepSeek V3 0324",
        "DeepSeek V3",
        "DeepSeek-V3-0324",
        "2025-03-24",
        128_000,
        weight_access="open",
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "deepseek",
        "DeepSeek V3",
        "DeepSeek V3",
        "DeepSeek-V3",
        "2024-12-26",
        128_000,
        weight_access="open",
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "xai",
        "Grok 3 Mini",
        "Grok 3",
        "grok-3-mini",
        "2025-04-09",
        131_072,
        capabilities=["reasoning"],
        features=["tool_calling"],
        use_cases=["coding", "agent"],
        api_model_id="grok-3-mini",
    ),
    _model(
        "xai",
        "Grok 2 Vision 1212",
        "Grok 2",
        "grok-2-vision-1212",
        "2024-12-12",
        32_768,
        input_modalities=["text", "image"],
        use_cases=["vision_understanding"],
        api_model_id="grok-2-vision-1212",
    ),
    _model(
        "ai21-labs",
        "Jamba 1.5 Mini",
        "Jamba",
        "jamba-1.5-mini",
        "2024-08-22",
        256_000,
        features=["tool_calling", "structured_output"],
        use_cases=["agent", "long_document"],
        api_model_id="jamba-1.5-mini",
    ),
    _model(
        "nvidia",
        "Llama 3.3 Nemotron Super 49B v1",
        "Nemotron",
        "nvidia/llama-3.3-nemotron-super-49b-v1",
        "2025-04-07",
        131_072,
        capabilities=["reasoning"],
        features=["tool_calling"],
        weight_access="open",
        use_cases=["coding", "agent"],
    ),
    _model(
        "nvidia",
        "Llama 3.1 Nemotron Nano 8B v1",
        "Nemotron",
        "nvidia/llama-3.1-nemotron-nano-8b-v1",
        "2025-04-07",
        131_072,
        capabilities=["reasoning"],
        features=["tool_calling"],
        weight_access="open",
        use_cases=["agent"],
    ),
    _model(
        "baidu",
        "ERNIE X1",
        "ERNIE",
        "ernie-x1-32k-preview",
        "2025-03-16",
        32_768,
        capabilities=["reasoning"],
        features=["tool_calling"],
        use_cases=["coding", "agent"],
        api_model_id="ernie-x1-32k-preview",
    ),
    _model(
        "zhipu-ai",
        "GLM-4-Air",
        "GLM-4",
        "glm-4-air",
        "2024-06-05",
        128_000,
        features=["tool_calling"],
        use_cases=["coding", "agent", "long_document"],
        api_model_id="glm-4-air",
    ),
    _model(
        "zhipu-ai",
        "GLM-Z1-AirX",
        "GLM-Z1",
        "glm-z1-airx",
        "2025-04-14",
        32_768,
        capabilities=["reasoning"],
        use_cases=["coding"],
        api_model_id="glm-z1-airx",
    ),
    _model(
        "tencent",
        "Hunyuan Turbo S",
        "Hunyuan",
        "hunyuan-turbos-latest",
        "2025-02-27",
        32_768,
        features=["tool_calling", "streaming"],
        use_cases=["coding", "agent"],
        api_model_id="hunyuan-turbos-latest",
        id_type="alias",
    ),
    _model(
        "bytedance",
        "Doubao 1.5 Pro 256K",
        "Doubao 1.5",
        "doubao-1.5-pro-256k",
        "2025-01-22",
        262_144,
        capabilities=["reasoning"],
        use_cases=["agent", "long_document"],
    ),
    _model(
        "moonshot-ai",
        "Kimi k1.5",
        "Kimi k1.5",
        "kimi-k1.5",
        "2025-01-20",
        131_072,
        capabilities=["reasoning"],
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "minimax",
        "abab6.5s-chat",
        "abab 6.5",
        "abab6.5s-chat",
        "2024-04-17",
        245_760,
        features=["tool_calling", "streaming"],
        use_cases=["agent", "long_document"],
        api_model_id="abab6.5s-chat",
    ),
    _model(
        "ibm",
        "Granite 3.2 8B Instruct",
        "Granite 3.2",
        "ibm-granite/granite-3.2-8b-instruct",
        "2025-02-26",
        131_072,
        capabilities=["reasoning", "multilingual"],
        weight_access="open",
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "ibm",
        "Granite 3.1 8B Instruct",
        "Granite 3.1",
        "ibm-granite/granite-3.1-8b-instruct",
        "2024-12-18",
        131_072,
        capabilities=["multilingual"],
        weight_access="open",
        use_cases=["coding", "agent", "long_document"],
    ),
    _model(
        "writer",
        "Palmyra Creative",
        "Palmyra",
        "palmyra-creative",
        "2024-07-31",
        32_768,
        use_cases=["long_document"],
        api_model_id="palmyra-creative",
    ),
    _model(
        "tii",
        "Falcon 180B Chat",
        "Falcon",
        "tiiuae/falcon-180B-chat",
        "2023-09-06",
        2_048,
        weight_access="open",
        use_cases=["coding"],
    ),
    _model(
        "lg-ai-research",
        "EXAONE 3.5 32B Instruct",
        "EXAONE 3.5",
        "LGAI-EXAONE/EXAONE-3.5-32B-Instruct",
        "2024-12-09",
        32_768,
        capabilities=["multilingual"],
        weight_access="open",
        use_cases=["coding", "long_document"],
    ),
    _model(
        "upstage",
        "Solar Mini",
        "Solar",
        "solar-mini",
        "2024-04-30",
        32_768,
        capabilities=["multilingual"],
        features=["tool_calling"],
        use_cases=["agent"],
        api_model_id="solar-mini",
    ),
]

STRUCTURED_MODEL_APIS = {
    "openai": "https://api.openai.com/v1/models",
    "mistral-ai": "https://api.mistral.ai/v1/models",
    "deepseek": "https://api.deepseek.com/models",
    "xai": "https://api.x.ai/v1/models",
}


def seed_catalog(session: Session) -> None:
    resources: dict[str, tuple[Provider, Channel, Source]] = {}
    for item in PROVIDERS:
        provider = _ensure_provider(session, item)
        channel = _ensure_channel(session, provider, item)
        source = _ensure_document_source(session, provider, item)
        _ensure_structured_source(session, provider, item)
        resources[item["slug"]] = (provider, channel, source)

    for item in PROVIDERS:
        provider, channel, source = resources[item["slug"]]
        _seed_model(session, provider, channel, source, item)
    for item in ADDITIONAL_MODELS:
        provider, channel, source = resources[item["provider"]]
        provider_item = next(entry for entry in PROVIDERS if entry["slug"] == item["provider"])
        _seed_model(session, provider, channel, source, {**item, "source": provider_item["source"]})

    seed_flagships(session)
    apply_lifecycle_notices(session)
    apply_lifecycle_policy(session)
    apply_measurements(session)
    refresh_derived_strengths(session)
    _seed_api_key(session)
    session.commit()


def _ensure_provider(session: Session, item: dict[str, Any]) -> Provider:
    provider = session.scalar(select(Provider).where(Provider.slug == item["slug"]))
    if provider:
        if not provider.description:
            provider.description = provider_description(item["slug"], item["name"])
        return provider
    provider = Provider(
        slug=item["slug"],
        name=item["name"],
        description=provider_description(item["slug"], item["name"]),
        headquarters=item["headquarters"],
        website_url=item["website"],
    )
    session.add(provider)
    session.flush()
    return provider


def _ensure_channel(session: Session, provider: Provider, item: dict[str, Any]) -> Channel:
    slug = f"{item['slug']}-native"
    channel = session.scalar(select(Channel).where(Channel.slug == slug))
    if channel:
        return channel
    channel = Channel(
        provider_id=provider.id,
        slug=slug,
        name=f"{item['name']} API",
        channel_type="native",
        base_url=item["website"],
    )
    session.add(channel)
    session.flush()
    return channel


def _ensure_document_source(session: Session, provider: Provider, item: dict[str, Any]) -> Source:
    slug = f"{item['slug']}-models"
    source = session.scalar(select(Source).where(Source.slug == slug))
    if source:
        return source
    source = Source(
        provider_id=provider.id,
        slug=slug,
        name=f"{item['name']} official model documentation",
        source_type="documentation",
        url=item["source"],
        official_domains=item["domains"],
        adapter="official_document",
        schedule_minutes=360,
        priority=80,
        last_success_at=VERIFIED_AT,
    )
    session.add(source)
    session.flush()
    return source


def _ensure_structured_source(session: Session, provider: Provider, item: dict[str, Any]) -> None:
    api_url = STRUCTURED_MODEL_APIS.get(item["slug"])
    if not api_url:
        return
    slug = f"{item['slug']}-models-api"
    if session.scalar(select(Source).where(Source.slug == slug)):
        return
    session.add(
        Source(
            provider_id=provider.id,
            slug=slug,
            name=f"{item['name']} official models API",
            source_type="api",
            url=api_url,
            official_domains=item["domains"],
            adapter="openai_compatible",
            schedule_minutes=60,
            priority=100,
        )
    )


def _seed_model(
    session: Session,
    provider: Provider,
    channel: Channel,
    source: Source,
    item: dict[str, Any],
) -> None:
    existing = session.scalar(
        select(ModelVersion).where(
            ModelVersion.provider_id == provider.id,
            ModelVersion.external_id == item["model_id"],
        )
    )
    if existing:
        _enrich_existing_model(session, existing, source, item)
        return

    family_slug = _slug(str(item["family"]))
    family = session.scalar(
        select(ModelFamily).where(
            ModelFamily.provider_id == provider.id,
            ModelFamily.slug == family_slug,
        )
    )
    if not family:
        family = ModelFamily(
            provider_id=provider.id,
            slug=family_slug,
            name=item["family"],
            description=f"{item['family']} model family from {provider.name}.",
        )
        session.add(family)
        session.flush()

    release_date = date.fromisoformat(item["release_date"])
    first_seen_at = datetime.combine(release_date, datetime.min.time(), tzinfo=UTC)
    model = ModelVersion(
        provider_id=provider.id,
        family_id=family.id,
        external_id=item["model_id"],
        slug=f"{provider.slug}-{_slug(str(item['model_id']))}",
        display_name=item["model"],
        version_name=item["model"],
        description=item["description"],
        release_date=release_date,
        first_seen_at=first_seen_at,
        verified_at=VERIFIED_AT,
        lifecycle_status=item.get("status", "active"),
        model_type=item.get("model_type", "generative"),
        context_window=item.get("context"),
        max_output_tokens=item.get("max_output_tokens"),
        total_parameters=item.get("total_parameters"),
        active_parameters=item.get("active_parameters"),
        input_modalities=item.get("input_modalities"),
        output_modalities=item.get("output_modalities", ["text"]),
        weight_access=item.get("weight_access", "unknown"),
        license_name=item.get("license_name"),
        use_cases=[
            {"id": use_case, "basis": "provider_declared"} for use_case in item.get("use_cases", [])
        ],
        confidence="high",
    )
    session.add(model)
    session.flush()

    api_model_id = item["api_model_id"] if "api_model_id" in item else item["model_id"]
    offering: Offering | None = None
    if api_model_id:
        offering = Offering(
            model_version_id=model.id,
            channel_id=channel.id,
            api_model_id=api_model_id,
            id_type=item.get("id_type", "fixed"),
            status=item.get("status", "active"),
            valid_from=first_seen_at,
        )
        session.add(offering)
        session.flush()

    session.add_all(
        [
            ModelCapability(
                model_version_id=model.id,
                source_id=source.id,
                capability_id=capability,
                status="supported",
                basis="provider_declared",
                evidence_url=item["source"],
                verified_at=VERIFIED_AT,
            )
            for capability in item.get("model_capabilities", [])
        ]
    )
    if offering:
        session.add_all(
            [
                OfferingFeature(
                    offering_id=offering.id,
                    source_id=source.id,
                    feature_id=feature,
                    status="supported",
                    basis="provider_declared",
                    evidence_url=item["source"],
                    verified_at=VERIFIED_AT,
                )
                for feature in item.get("offering_features", [])
            ]
        )

    evidence_values: list[tuple[str, object]] = [
        ("display_name", item["model"]),
        ("release_date", item["release_date"]),
        ("lifecycle_status", item.get("status", "active")),
        ("model_type", item.get("model_type", "generative")),
        ("input_modalities", ",".join(item.get("input_modalities", []))),
        ("output_modalities", ",".join(item.get("output_modalities", ["text"]))),
        ("weight_access", item.get("weight_access", "unknown")),
    ]
    if item.get("context") is not None:
        evidence_values.append(("context_window", item["context"]))
    if item.get("total_parameters") is not None:
        evidence_values.append(("total_parameters", item["total_parameters"]))
    if item.get("active_parameters") is not None:
        evidence_values.append(("active_parameters", item["active_parameters"]))
    if api_model_id:
        evidence_values.append(("api_model_id", api_model_id))
    for field_name, value in evidence_values:
        session.add(
            FieldEvidence(
                model_version_id=model.id,
                source_id=source.id,
                field_name=field_name,
                raw_value=str(value),
                normalized_value=str(value),
                source_location=item["source"],
                confidence="high",
                verified_at=VERIFIED_AT,
            )
        )

    event_key = hashlib.sha256(f"seed:{provider.slug}:{item['model_id']}".encode()).hexdigest()
    session.add(
        ChangeEvent(
            idempotency_key=event_key,
            entity_type="model_version",
            entity_id=model.id,
            event_type="model_discovered",
            current_value={"display_name": model.display_name, "status": model.lifecycle_status},
            source_url=item["source"],
            effective_at=first_seen_at,
            discovered_at=first_seen_at,
            confidence="high",
        )
    )
    session.add(
        LifecycleEvent(
            model_version_id=model.id,
            previous_status=None,
            current_status=model.lifecycle_status,
            effective_at=first_seen_at,
            discovered_at=first_seen_at,
            source_url=item["source"],
        )
    )


def _enrich_existing_model(
    session: Session,
    model: ModelVersion,
    source: Source,
    item: dict[str, Any],
) -> None:
    model.model_type = item.get("model_type", "generative")
    model.max_output_tokens = item.get("max_output_tokens")
    if item.get("total_parameters") is not None:
        model.total_parameters = item["total_parameters"]
    if item.get("active_parameters") is not None:
        model.active_parameters = item["active_parameters"]
    model.input_modalities = item.get("input_modalities")
    model.output_modalities = item.get("output_modalities", ["text"])
    model.weight_access = item.get("weight_access", "unknown")
    model.license_name = item.get("license_name")

    evidence_values: list[tuple[str, object]] = [
        ("model_type", model.model_type),
        ("input_modalities", ",".join(model.input_modalities or [])),
        ("output_modalities", ",".join(model.output_modalities or [])),
        ("weight_access", model.weight_access),
    ]
    if model.context_window is not None:
        evidence_values.append(("context_window", model.context_window))
    if model.total_parameters is not None:
        evidence_values.append(("total_parameters", model.total_parameters))
    if model.active_parameters is not None:
        evidence_values.append(("active_parameters", model.active_parameters))
    for field_name, value in evidence_values:
        evidence = session.scalar(
            select(FieldEvidence).where(
                FieldEvidence.model_version_id == model.id,
                FieldEvidence.source_id == source.id,
                FieldEvidence.field_name == field_name,
            )
        )
        if evidence:
            continue
        session.add(
            FieldEvidence(
                model_version_id=model.id,
                source_id=source.id,
                field_name=field_name,
                raw_value=str(value),
                normalized_value=str(value),
                source_location=item["source"],
                confidence="high",
                verified_at=VERIFIED_AT,
            )
        )


def _seed_api_key(session: Session) -> None:
    raw_key = get_settings().bootstrap_api_key
    if not raw_key:
        return
    key_hash = hash_api_key(raw_key)
    if session.scalar(select(ApiKey).where(ApiKey.key_hash == key_hash)):
        return
    session.add(
        ApiKey(
            name="Bootstrap API key",
            key_prefix=raw_key[:8],
            key_hash=key_hash,
            requests_per_minute=get_settings().rate_limit_per_minute,
        )
    )


def _slug(value: str) -> str:
    return "-".join("".join(char.lower() if char.isalnum() else " " for char in value).split())
