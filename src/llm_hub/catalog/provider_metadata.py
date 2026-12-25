from typing import NotRequired, TypedDict
from urllib.parse import urlsplit


class ProviderMetadata(TypedDict):
    description: str
    simple_icons_slug: NotRequired[str]


PROVIDER_LOGO_CSP_SOURCES = (
    "https://cdn.simpleicons.org",
    "https://www.ai21.com",
    "https://www.minimaxi.com",
    "https://www.moonshot.cn",
    "https://hunyuan.tencent.com",
    "https://falconllm.tii.ae",
    "https://www.upstage.ai",
    "https://www.zhipuai.cn",
)

PROVIDER_LOGO_FILES = {
    "ai21-labs": "ai21-labs.svg",
    "alibaba": "alibaba.png",
    "amazon": "amazon.svg",
    "anthropic": "anthropic.svg",
    "baidu": "baidu.png",
    "bytedance": "bytedance.png",
    "cohere": "cohere.svg",
    "databricks": "databricks.svg",
    "deepseek": "deepseek.svg",
    "google": "google.svg",
    "ibm": "ibm.svg",
    "meta": "meta.svg",
    "microsoft": "microsoft.svg",
    "minimax": "minimax.svg",
    "mistral-ai": "mistral-ai.svg",
    "moonshot-ai": "moonshot-ai.svg",
    "nvidia": "nvidia.svg",
    "openai": "openai.svg",
    "tencent": "tencent.png",
    "xai": "xai.svg",
    "zhipu-ai": "zhipu-ai.png",
}


PROVIDER_METADATA: dict[str, ProviderMetadata] = {
    "ai21-labs": {
        "description": "专注企业级基础模型与长上下文架构，为复杂知识工作提供模型和开发平台。",
    },
    "alibaba": {
        "description": "阿里云大模型平台，围绕通义千问提供推理、开发工具与企业部署能力。",
        "simple_icons_slug": "alibabacloud",
    },
    "amazon": {
        "description": "AWS 的生成式 AI 模型体系，Nova 系列覆盖文本、多模态与云服务集成。",
        "simple_icons_slug": "amazonwebservices",
    },
    "anthropic": {
        "description": (
            "成立于 2021 年的 AI 安全公司，由前 OpenAI 研究人员创办，研发 Claude 系列模型。"
        ),
        "simple_icons_slug": "anthropic",
    },
    "baidu": {
        "description": "百度智能云的大模型平台，以文心系列提供理解、生成与企业应用能力。",
        "simple_icons_slug": "baidu",
    },
    "bytedance": {
        "description": "通过火山引擎提供豆包大模型与企业级生成式 AI 开发和部署服务。",
        "simple_icons_slug": "bytedance",
    },
    "cohere": {
        "description": "面向企业场景构建语言模型，重点覆盖检索、智能体与多语言工作负载。",
        "simple_icons_slug": "cohere",
    },
    "databricks": {
        "description": "数据与 AI 平台厂商，研发 DBRX 等开放模型并提供企业模型开发与治理能力。",
        "simple_icons_slug": "databricks",
    },
    "deepseek": {
        "description": "中国 AI 研究机构，以高效、开放权重模型和较低推理成本受到关注。",
        "simple_icons_slug": "deepseek",
    },
    "google": {
        "description": (
            "Google DeepMind 研发 Gemini 系列，将多模态基础模型连接到开发平台和 Google 产品生态。"
        ),
        "simple_icons_slug": "google",
    },
    "ibm": {
        "description": "以 Granite 系列服务企业级生成式 AI，覆盖开放模型、治理与混合云部署。",
        "simple_icons_slug": "ibm",
    },
    "lg-ai-research": {
        "description": "LG 集团的人工智能研究机构，研发 EXAONE 系列多语言与推理模型。",
        "simple_icons_slug": "lg",
    },
    "meta": {
        "description": "通过 Llama 系列推动开放权重模型生态，覆盖研究、开发与规模化部署。",
        "simple_icons_slug": "meta",
    },
    "microsoft": {
        "description": "研发 Phi 系列小型语言模型，并通过 Azure 提供广泛的模型服务能力。",
        "simple_icons_slug": "microsoft",
    },
    "minimax": {
        "description": "研发文本、语音、图像与视频模型，并面向开发者和企业提供多模态 API。",
    },
    "mistral-ai": {
        "description": "成立于 2023 年的法国 AI 公司，提供开放权重模型、商用模型与企业部署方案。",
        "simple_icons_slug": "mistralai",
    },
    "moonshot-ai": {
        "description": (
            "中国 AI 公司，以 Kimi 为核心研发长上下文和混合专家模型，并提供开放平台服务。"
        ),
    },
    "nvidia": {
        "description": (
            "围绕 Nemotron 等模型开放权重、训练数据集与训练方案，并提供生成式 AI 加速平台。"
        ),
        "simple_icons_slug": "nvidia",
    },
    "openai": {
        "description": (
            "ChatGPT 与 GPT 系列的开发者，专注大规模语言模型，"
            "并提供通用、多模态与推理模型平台。"
        ),
        "simple_icons_slug": "openai",
    },
    "tencent": {
        "description": "以混元系列提供文本、多模态与推理模型，并接入腾讯云企业服务生态。",
    },
    "tii": {
        "description": "阿联酋技术创新研究院，研发 Falcon 系列开放权重、多语言基础模型。",
    },
    "upstage": {
        "description": "以 Solar 系列和文档智能技术为核心，提供企业级语言模型与 API 服务。",
    },
    "writer": {
        "description": "面向企业知识工作研发 Palmyra 系列模型，并提供智能体与应用开发平台。",
        "simple_icons_slug": "writer",
    },
    "xai": {
        "description": "以 Grok 系列研发通用推理模型，并面向实时信息与开发者场景提供服务。",
        "simple_icons_slug": "x",
    },
    "zhipu-ai": {
        "description": "以 GLM 系列为核心，提供通用模型、多模态能力与企业级开发平台。",
    },
}


def provider_description(slug: str, name: str) -> str:
    metadata = PROVIDER_METADATA.get(slug)
    if metadata:
        return metadata["description"]
    return f"{name} 官方模型目录与版本元数据。"


def provider_local_logo_url(slug: str) -> str:
    logo_file = PROVIDER_LOGO_FILES.get(slug)
    return f"/static/provider-logos/{logo_file}" if logo_file else ""


def provider_logo_url(slug: str, website_url: str) -> str:
    local_logo_url = provider_local_logo_url(slug)
    if local_logo_url:
        return local_logo_url

    metadata = PROVIDER_METADATA.get(slug)
    icon_slug = metadata.get("simple_icons_slug") if metadata else None
    if icon_slug:
        return f"https://cdn.simpleicons.org/{icon_slug}"

    # A site's own favicon is used only for the hosts the content security policy names.
    # Any other provider gets no image, and pages show its initial instead.
    parsed = urlsplit(website_url)
    origin = f"https://{parsed.netloc}"
    if parsed.scheme == "https" and parsed.netloc and origin in PROVIDER_LOGO_CSP_SOURCES:
        return f"{origin}/favicon.ico"
    return ""
