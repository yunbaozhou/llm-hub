"""Turn a routing decision into configuration for the gateways and SDKs people use.

A route is an ordered list of steps (primary first), each ``{"id", "provider",
"query"}``: the catalog's API id, the catalog's provider slug, and the caller's
own spelling. A team is a mapping of role name to such a list.

Every target expects model ids in its own form, and only some of those forms can
be derived. Where an id is built by convention rather than known, the output says
so in ``notes`` so nobody pastes an unchecked id into production. The formats
follow each tool's documentation as read on 2026-12-25 (see ``doc``).

``static/exporters.js`` mirrors this module; shared test cases keep them equal.
"""

import json
from typing import Any

# Provider slug in this catalog -> the prefix each tool uses for that provider.
# Only long-standing, widely documented prefixes are listed; anything else falls
# back to the catalog's own slug and is flagged for checking.
PREFIXES: dict[str, dict[str, str]] = {
    "litellm": {
        "openai": "openai",
        "anthropic": "anthropic",
        "google": "gemini",
        "xai": "xai",
        "deepseek": "deepseek",
        "mistral-ai": "mistral",
    },
    "slash": {  # author/model slugs used by OpenRouter and the Vercel AI Gateway
        "openai": "openai",
        "anthropic": "anthropic",
        "google": "google",
        "deepseek": "deepseek",
    },
    "colon": {  # provider:model strings used by LangChain and Pydantic AI
        "openai": "openai",
        "anthropic": "anthropic",
    },
}

TARGETS: dict[str, dict[str, str]] = {
    "litellm": {
        "title": "LiteLLM proxy (config.yaml)",
        "language": "yaml",
        "doc": "https://docs.litellm.ai/docs/proxy/reliability",
    },
    "openrouter": {
        "title": "OpenRouter (request body)",
        "language": "json",
        "doc": "https://openrouter.ai/docs/guides/routing/model-fallbacks",
    },
    "vercel": {
        "title": "Vercel AI SDK / AI Gateway",
        "language": "ts",
        "doc": "https://vercel.com/docs/ai-gateway/models-and-providers/model-fallbacks",
    },
    "portkey": {
        "title": "Portkey (config JSON)",
        "language": "json",
        "doc": "https://portkey.ai/docs/product/ai-gateway/fallbacks",
    },
    "langchain": {
        "title": "LangChain (Python)",
        "language": "python",
        "doc": "https://docs.langchain.com/oss/python/langchain/middleware/built-in",
    },
    "pydantic-ai": {
        "title": "Pydantic AI",
        "language": "python",
        "doc": "https://github.com/pydantic/pydantic-ai/blob/main/docs/models/overview.md",
    },
}

NOTES: dict[str, dict[str, str]] = {
    "check_ids": {
        "en": "These ids were built by convention and may differ from the tool's own "
        "names: {ids}. Check each before use.",
        "zh": "这些 ID 是按惯例拼出来的，可能和该工具里的实际名称不同：{ids}。使用前逐个确认。",
    },
    "litellm_keys": {
        "en": "Aliases under model_name are yours to rename. Set each API key in the "
        "environment variable shown.",
        "zh": "model_name 下的别名可以自行改名。按所示的环境变量名设置各家的 API 密钥。",
    },
    "litellm_trigger": {
        "en": "LiteLLM retries the same model first (num_retries), then walks the fallback list.",
        "zh": "LiteLLM 先在同一个模型上重试（num_retries），再按回退列表依次尝试。",
    },
    "openrouter_trigger": {
        "en": "OpenRouter tries the next model on any error, and bills the model that answered.",
        "zh": "OpenRouter 遇到任何错误都会换下一个模型，并按实际作答的模型计费。",
    },
    "vercel_trigger": {
        "en": "`model` is the primary; `models` holds fallbacks only, tried in order.",
        "zh": "`model` 是首选；`models` 只放备用模型，按顺序尝试。",
    },
    "portkey_slugs": {
        "en": "Replace each @provider with the provider slug you defined in Portkey's "
        "Model Catalog. By default any non-2xx response triggers the next target.",
        "zh": "把每个 @provider 换成你在 Portkey Model Catalog 里定义的 provider slug。"
        "默认任何非 2xx 响应都会触发下一个目标。",
    },
    "sdk_trigger": {
        "en": "Falls back when a call raises. The provider SDK's own retries run first; "
        "consider turning them down.",
        "zh": "调用抛出异常时回退。厂商 SDK 自带的重试会先执行，可以考虑调低。",
    },
    "team_roles": {
        "en": "One alias per role: call the proxy with the role name as the model.",
        "zh": "每个角色一个别名：调用代理时把角色名当作模型名。",
    },
}


def _ident(step: dict[str, Any], style: str, separator: str, unsure: list[str]) -> str:
    """The id a tool expects for one step, recording ids that are only conventional."""
    query = str(step.get("query") or step["id"])
    if style != "litellm" and separator in query:
        return query  # The caller already wrote it in this tool's form.
    prefix = PREFIXES[style].get(step["provider"])
    value = f"{prefix or step['provider']}{separator}{step['id']}"
    if prefix is None or style == "slash":
        # Unknown prefix, or a hub whose model slugs often differ from native ids.
        unsure.append(value)
    return value


def _env(provider: str) -> str:
    return "".join(char if char.isalnum() else "_" for char in provider).upper() + "_API_KEY"


def _note(code: str, **values: str) -> dict[str, str]:
    return {lang: text.format(**values) for lang, text in NOTES[code].items()}


def _finish(target: str, content: str, notes: list[dict[str, str]], unsure: list[str]) -> dict:
    if unsure:
        notes = [*notes, _note("check_ids", ids=", ".join(dict.fromkeys(unsure)))]
    return {"target": target, **TARGETS[target], "content": content, "notes": notes}


def _litellm(routes: dict[str, list[dict[str, Any]]], team: bool) -> dict[str, Any]:
    unsure: list[str] = []
    entries: list[tuple[str, dict[str, Any]]] = []
    chains: list[tuple[str, list[str]]] = []
    for role, steps in routes.items():
        aliases = []
        for position, step in enumerate(steps):
            if team:
                alias = role if position == 0 else f"{role}-fallback-{position}"
            else:
                alias = step["id"]
            aliases.append(alias)
            entries.append((alias, step))
        chains.append((aliases[0], aliases[1:]))
    lines = ["model_list:"]
    seen: set[str] = set()
    for alias, step in entries:
        if alias in seen:
            continue
        seen.add(alias)
        lines += [
            f"  - model_name: {alias}",
            "    litellm_params:",
            f"      model: {_ident(step, 'litellm', '/', unsure)}",
            f"      api_key: os.environ/{_env(step['provider'])}",
        ]
    lines += ["", "router_settings:", "  fallbacks:"]
    lines += [f"    - {json.dumps({primary: rest})}" for primary, rest in chains if rest]
    notes = [_note("litellm_keys"), _note("litellm_trigger")]
    if team:
        notes.insert(0, _note("team_roles"))
    return _finish("litellm", "\n".join(lines) + "\n", notes, unsure)


def _openrouter(steps: list[dict[str, Any]]) -> dict[str, Any]:
    unsure: list[str] = []
    body = {"models": [_ident(step, "slash", "/", unsure) for step in steps]}
    content = json.dumps(body, indent=2) + "\n"
    return _finish("openrouter", content, [_note("openrouter_trigger")], unsure)


def _vercel(steps: list[dict[str, Any]]) -> dict[str, Any]:
    unsure: list[str] = []
    ids = [_ident(step, "slash", "/", unsure) for step in steps]
    fallbacks = ", ".join(f"'{value}'" for value in ids[1:])
    content = (
        "import { generateText } from 'ai';\n\n"
        "const { text } = await generateText({\n"
        f"  model: '{ids[0]}',\n"
        "  prompt: '...',\n"
        "  providerOptions: {\n"
        f"    gateway: {{ models: [{fallbacks}] }},\n"
        "  },\n"
        "});\n"
    )
    return _finish("vercel", content, [_note("vercel_trigger")], unsure)


def _portkey(steps: list[dict[str, Any]]) -> dict[str, Any]:
    body = {
        "strategy": {"mode": "fallback"},
        "targets": [
            {"override_params": {"model": f"@{step['provider']}/{step['id']}"}} for step in steps
        ],
    }
    return _finish("portkey", json.dumps(body, indent=2) + "\n", [_note("portkey_slugs")], [])


def _langchain(steps: list[dict[str, Any]]) -> dict[str, Any]:
    unsure: list[str] = []
    ids = [_ident(step, "colon", ":", unsure) for step in steps]
    rest = "".join(f'    init_chat_model("{value}"),\n' for value in ids[1:])
    content = (
        "from langchain.chat_models import init_chat_model\n\n"
        f'primary = init_chat_model("{ids[0]}")\n'
        f"llm = primary.with_fallbacks([\n{rest}])\n"
    )
    return _finish("langchain", content, [_note("sdk_trigger")], unsure)


def _pydantic_ai(steps: list[dict[str, Any]]) -> dict[str, Any]:
    unsure: list[str] = []
    ids = [_ident(step, "colon", ":", unsure) for step in steps]
    arguments = "".join(f"    '{value}',\n" for value in ids)
    content = (
        "from pydantic_ai import Agent\n"
        "from pydantic_ai.models.fallback import FallbackModel\n\n"
        f"model = FallbackModel(\n{arguments})\n"
        "agent = Agent(model)\n"
    )
    return _finish("pydantic-ai", content, [_note("sdk_trigger")], unsure)


def export_route(steps: list[dict[str, Any]], target: str) -> dict[str, Any]:
    """Configuration for one ordered list of models (primary first)."""
    if target not in TARGETS:
        raise ValueError(f"Unknown export target: {target}")
    if not steps:
        raise ValueError("Nothing to export: the route has no models.")
    if target == "litellm":
        return _litellm({"primary": steps}, team=False)
    return {
        "openrouter": _openrouter,
        "vercel": _vercel,
        "portkey": _portkey,
        "langchain": _langchain,
        "pydantic-ai": _pydantic_ai,
    }[target](steps)


def export_team(routes: dict[str, list[dict[str, Any]]], target: str = "litellm") -> dict[str, Any]:
    """Configuration for a role -> models map. Only LiteLLM holds a whole team in one file."""
    if target != "litellm":
        raise ValueError("Team export supports LiteLLM only; export each role's route otherwise.")
    routes = {role: steps for role, steps in routes.items() if steps}
    if not routes:
        raise ValueError("Nothing to export: no role has a model.")
    return _litellm(routes, team=True)
