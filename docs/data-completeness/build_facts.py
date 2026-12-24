"""Reproduce reviewed field values from local first-party snapshots."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw/2026-10-22"
MANIFEST = {item["key"]: item for item in json.loads((RAW / "manifest.json").read_text(encoding="utf-8"))}
FACTS: list[dict[str, Any]] = []


def add(key: str, model: str, field: str, value: Any, pattern: str) -> None:
    source = MANIFEST.get(key)
    if not source or source.get("status") != 200:
        return
    text = (RAW / f"{key}.txt").read_text(encoding="utf-8")
    match = re.search(pattern, text, re.I | re.M)
    if not match:
        raise ValueError(f"Evidence not found: {key}/{model}/{field}: {pattern}")
    FACTS.append({
        "provider": source["provider"], "model_external_id": model,
        "field": field, "value": value, "quote": match.group(0),
        "source_key": key, "source_url": source["url"],
        "verified_at": source["fetched_at"],
    })


bindings = json.loads((ROOT / "card-bindings.json").read_text(encoding="utf-8"))
discoveries = json.loads((ROOT / "discovered-cards.json").read_text(encoding="utf-8"))
bindings += [["card-" + model, provider, model] for provider, model, _ in discoveries]
license_names = {
    "apache-2.0": "Apache-2.0", "mit": "MIT", "modified-mit": "Modified MIT",
    "mrl": "Mistral Research License 0.1", "mnpl": "Mistral Non-Production License 0.1",
    "exaone": "EXAONE AI Model License Agreement 1.1 - NC",
    "nvidia-open-model-license": "NVIDIA Open Model License",
    "nvidia-nemotron-open-model-license": "NVIDIA Nemotron Open Model License",
    "falcon-llm-license": "TII Falcon-LLM License 2.0",
    "deepseek": "DeepSeek Model License", "qwen": "Qwen License",
    "glm-5.3": "GLM-5.3 License", "openmdw-1.0": "OpenMDW-1.0",
    "openmdw-1.1": "OpenMDW-1.1",
    "qwen-community-1.0": "Qwen Community License 1.0",
}
for key, _, model in bindings:
    source = MANIFEST.get(key)
    if not source or source.get("status") != 200:
        continue
    text = (RAW / f"{key}.txt").read_text(encoding="utf-8")
    header = text.split("---", 2)[1] if text.startswith("---") else ""
    match = re.search(r"^license:\s*([^\n]+)", header, re.M)
    if match:
        license_id = match.group(1).strip()
        if license_id == "other":
            match = re.search(r"^license_name:\s*([^\n]+)", header, re.M)
            license_id = match.group(1).strip() if match else ""
        if license_id in license_names and match:
            add(key, model, "license_name", license_names[license_id], re.escape(match.group(0)))
    if re.search(r"^pipeline_tag: (?:text-generation|image-text-to-text)$", header, re.M):
        add(key, model, "model_type", "generative", r"^pipeline_tag: (?:text-generation|image-text-to-text)$")

# Exact, model-specific parameter declarations. Never extract from the model name.
specs = [
    ("phi4", "Phi-4", 14, None, r"14B parameters, dense decoder-only Transformer model"),
    ("phi35mini", "Phi-3.5-mini-instruct", 3.8, 3.8, r"Phi-3.5-mini has 3.8B parameters",),
    ("phi4mini", "Phi-4-mini-instruct", 3.8, None, r"Phi-4-mini-instruct has 3.8B parameters"),
    ("phi4multimodal", "Phi-4-multimodal-instruct", 5.6, None, r"Phi-4-multimodal-instruct has 5.6B parameters"),
    ("granite31", "ibm-granite/granite-3.1-8b-instruct", 8, None, r"a 8B parameter long-context instruct model"),
    ("granite32", "ibm-granite/granite-3.2-8b-instruct", 8, None, r"an 8-billion-parameter, long-context AI model"),
    ("granite33", "ibm-granite/granite-3.3-8b-instruct", 8, None, r"a 8-billion parameter 128K context length language model"),
    ("qwen3235", "qwen3-235b-a22b", 235, 22, r"Number of Parameters: 235B in total and 22B activated"),
    ("qwen330", "qwen3-30b-a3b", 30.5, 3.3, r"Number of Parameters: 30.5B in total and 3.3B activated"),
    ("qwen332", "qwen3-32b", 32.8, None, r"Number of Parameters: 32.8B"),
    ("qwen25vl", "Qwen2.5-VL-72B-Instruct", 72, None, r"This repo contains the instruction-tuned 72B Qwen2.5-VL model"),
    ("qwq32", "qwq-32b", 32.5, None, r"Number of Parameters: 32.5B"),
    ("deepseekv3", "DeepSeek-V3", 671, 37, r"671B total parameters with 37B activated for each token"),
    ("deepseekv3", "deepseek-v3-chat", 671, 37, r"671B total parameters with 37B activated for each token"),
    ("deepseekv2", "deepseek-v2", 236, 21, r"236B total parameters, of which 21B are activated for each token"),
    ("kimi2", "kimi-k2", 1000, 32, r"32 billion activated parameters and 1 trillion total parameters"),
    ("minimax01", "MiniMax-Text-01", 456, 45.9, r"456 billion total parameters, of which 45.9 billion are activated per token"),
    ("gptoss120", "gpt-oss-120b", 117, 5.1, r"117B parameters with 5.1B active parameters"),
    ("gptoss20", "gpt-oss-20b", 21, 3.6, r"21B parameters with 3.6B active parameters"),
    ("devstral-small", "devstral-small", 24, None, r"compact size of just 24 billion parameters"),
    ("magistral-small", "magistral-small", 24, None, r"reasoning model with 24B parameters"),
    ("zai-card", "glm-4.5", 355, 32, r"GLM-4.5 has \*\*355\*\* billion total parameters with \*\*32\*\* billion active parameters"),
    ("zai45air", "glm-4.5-air", 106, 12, r"GLM-4.5-Air adopts a more compact design with \*\*106\*\* billion total parameters and \*\*12\*\* billion active parameters"),
    ("zai5", "glm-5", 744, 40, r"to 744B parameters \(40B active\)"),
    ("zai53flash", "glm-5.3-flash", 320, 18, r"320B total parameters and just 18B active parameters"),
]
for key, model, total, active, quote in specs:
    add(key, model, "total_parameters", int(total * 1_000_000_000), quote)
    if active is not None:
        # Phi-3.5's explicit active declaration has its own independent passage.
        active_quote = r"3.8B active parameters" if key == "phi35mini" else quote
        add(key, model, "active_parameters", int(active * 1_000_000_000), active_quote)

for key, model in [
    ("kimi20905", "kimi-k2-(0905)"), ("kimi2thinking", "kimi-k2-thinking"),
    ("kimi25", "kimi-k2.5"),
]:
    add(key, model, "total_parameters", 1_000_000_000_000, r"\| \*\*Total Parameters\*\* \| 1T \|")
    add(key, model, "active_parameters", 32_000_000_000, r"\| \*\*Activated Parameters\*\* \| 32B \|")

for model in ("Llama-4-Scout-17B-16E-Instruct", "Llama-4-Maverick-17B-128E-Instruct-FP8"):
    add("meta-llama-cards", model, "active_parameters", 17_000_000_000, r"17B \(Activated\)")
    add("meta-llama-cards", model, "license_name", "Llama 4 Community License Agreement", r"Llama 4 Community License Agreement")
    add("meta-llama-cards", model, "capability", "multilingual", r"\*\*Supported languages:\*\*[^\n]+")
    add("meta-llama-cards", model, "input_modalities", ["text", "image"], r"Multilingual text and image")
    add("meta-llama-cards", model, "output_modalities", ["text"], r"Multilingual text and code")
add("meta-llama-cards", "Llama-4-Scout-17B-16E-Instruct", "total_parameters", 109_000_000_000, r"109B \(Total\)")
add("meta-llama-cards", "Llama-4-Maverick-17B-128E-Instruct-FP8", "total_parameters", 400_000_000_000, r"400B \(Total\)")
for key, model, total, license_name in [
    ("meta-llama31-card", "Meta-Llama-3.1-405B-Instruct", 405, "Llama 3.1 Community License"),
    ("meta-llama33-card", "Llama-3.3-70B-Instruct", 70, "Llama 3.3 Community License Agreement"),
    ("meta-llama32-card", "Llama-3.2-90B-Vision-Instruct", 90, "Llama 3.2 Community License"),
]:
    add(key, model, "license_name", license_name, re.escape(license_name))
    add(key, model, "total_parameters", total * 1_000_000_000, rf"{total}B")

# Exact OpenAI model pages, not catalog names or release dates.
for key, source in MANIFEST.items():
    if not key.startswith("openai-") or key == "openai-gptoss":
        continue
    text = (RAW / f"{key}.txt").read_text(encoding="utf-8")
    match = re.search(r"([\d,]+) context window\s+([\d,]+) max output tokens", re.sub(r"\s+", " ", text), re.I)
    if not match:
        continue
    model = key.removeprefix("openai-")
    # Keep the original newlines in the actual quote used by the validator.
    pattern = r"([\d,]+)\s+context window\s+([\d,]+)\s+max output tokens"
    add(key, model, "context_window", int(match.group(1).replace(",", "")), pattern)
    add(key, model, "max_output_tokens", int(match.group(2).replace(",", "")), pattern)

for model in ["claude-fable-5.1", "claude-opus-5.5", "claude-sonnet-5.5", "claude-haiku-5.5"]:
    add("anthropic-models", model, "context_window", 1_000_000, r"Context window 1M tokens 1M tokens 1M tokens 1M tokens")
    add("anthropic-models", model, "max_output_tokens", 128_000, r"Max output 128K tokens 128K tokens 128K tokens 128K tokens")

for key, model in [
    ("google-gemini25", "gemini-2.5-flash"),
    ("google-gemini25pro", "gemini-2.5-pro-preview-03-25"),
    ("google-gemini38", "gemini-3.8-flash"),
]:
    if model.endswith("preview-03-25"):
        continue  # Current stable specifications do not establish a historical preview limit.
    add(key, model, "context_window", 1_048_576, r"Input token limit\s+1,048,576")
    add(key, model, "max_output_tokens", 65536, r"Output token limit\s+65,536")
    add(key, model, "output_modalities", ["text"], r"Output\s+Text")
    add(key, model, "capability", "reasoning", r"Thinking\s+Supported[^\n]*")

for key, model in [
    ("cohere-command-a-docs", "command-a-03-2025"),
    ("cohere-command-r-docs", "command-r-08-2024"),
    ("cohere-command-rplus-docs", "command-r-plus-08-2024"),
    ("cohere-command-r7b-docs", "command-r7b-12-2024"),
]:
    text = (RAW / f"{key}.txt").read_text(encoding="utf-8")
    match = re.search(r"Max Output Tokens: ([\d,]+) tokens", text)
    if match:
        add(key, model, "max_output_tokens", int(match.group(1).replace(",", "")), re.escape(match.group(0)))
add("cohere-command-a-docs", "command-a-03-2025", "total_parameters", 111_000_000_000, r"At 111B parameters")

# Capabilities are added only where prose explicitly declares the model's support.
capabilities = [
    ("phi35mini", "Phi-3.5-mini-instruct", "multilingual", r"commercial and research use in multiple languages"),
    ("phi35mini", "Phi-3.5-mini-instruct", "reasoning", r"Strong reasoning \(especially code, math and logic\)"),
    ("granite31", "ibm-granite/granite-3.1-8b-instruct", "multilingual", r"\*\*Supported Languages:\*\*\s+[^\n]+"),
    ("granite32", "ibm-granite/granite-3.2-8b-instruct", "reasoning", r"fine-tuned for thinking capabilities"),
    ("granite33", "ibm-granite/granite-3.3-8b-instruct", "reasoning", r"fine-tuned for improved reasoning and instruction-following capabilities"),
    ("exaone35", "LGAI-EXAONE/EXAONE-3.5-32B-Instruct", "multilingual", r"bilingual \(English and Korean\) generative models"),
    ("exaonedeep", "LGAI-EXAONE/EXAONE-Deep-32B", "reasoning", r"This repository contains the reasoning 32B language model"),
    ("nemotronsuper", "nvidia/llama-3.3-nemotron-super-49b-v1", "reasoning", r"It is a reasoning model[^\n]+"),
    ("magistral-small", "magistral-small", "reasoning", r"with added reasoning capabilities"),
    ("magistral-small", "magistral-small", "multilingual", r"\*\*Multilingual:\*\* Supports dozens of languages[^\n]+"),
    ("mistral-small3", "mistral-small-3", "multilingual", r"\*\*Multilingual:\*\* Supports dozens of languages[^\n]+"),
    ("kimi2thinking", "kimi-k2-thinking", "reasoning", r"thinking agent that reasons step-by-step while dynamically invoking tools"),
    ("gptoss120", "gpt-oss-120b", "reasoning", r"high reasoning use cases"),
    ("gptoss20", "gpt-oss-20b", "reasoning", r"Configurable reasoning effort[^\n]+"),
    ("zai-card", "glm-4.5", "reasoning", r"hybrid reasoning models"),
    ("zai45air", "glm-4.5-air", "reasoning", r"hybrid reasoning models"),
    ("zai46", "glm-4.6", "reasoning", r"\*\*Advanced reasoning:\*\*[^\n]+"),
    ("zai47", "glm-4.7", "reasoning", r"supports thinking before acting"),
    ("zai51", "glm-5.1", "reasoning", r"By revisiting its reasoning and revising its strategy[^\n]+"),
    ("zai52", "glm-5.2", "reasoning", r"multiple thinking effort levels"),
    ("zai53", "glm-5.3", "reasoning", r"supports controlling the thinking budget[^\n]+"),
    ("zai53flash", "glm-5.3-flash", "reasoning", r"supports controlling the thinking budget[^\n]+"),
    ("meta-llama31-card", "Meta-Llama-3.1-405B-Instruct", "multilingual", r"optimized for multilingual dialogue use cases"),
    ("meta-llama33-card", "Llama-3.3-70B-Instruct", "multilingual", r"optimized for multilingual dialogue use cases"),
    ("cohere-command-a-docs", "command-a-03-2025", "multilingual", r"trained to perform well in 23 languages[^\n]+"),
    ("cohere-command-r-docs", "command-r-08-2024", "multilingual", r"strong capabilities across 10 key languages"),
    ("cohere-command-rplus-docs", "command-r-plus-08-2024", "multilingual", r"The model is optimized to perform well in the following languages[^\n]+"),
]
for key, model, capability, pattern in capabilities:
    add(key, model, "capability", capability, pattern)
for key, model in [("qwen3235", "qwen3-235b-a22b"), ("qwen330", "qwen3-30b-a3b"), ("qwen332", "qwen3-32b")]:
    add(key, model, "capability", "reasoning", r"Significantly enhancement in its reasoning capabilities")
    add(key, model, "capability", "multilingual", r"Support of 100\+ languages and dialects")

for model, total, active, pattern in [
    ("nemotron-3-super", 120, 12, r"120B \(12B active\)"),
    ("nemotron-3-ultra", 550, 55, r"550B \(55B active\)"),
    ("nemotron-3.5-bolt-74b", 74, 9, r"74B \(9B active\)"),
    ("nemotron-3.5-lightning", 30, 3, r"30B \(3B active\)"),
    ("nemotron-3.5-super-vl", 120, 12, r"120B total parameters\*\* and \*\*12B active parameters"),
    ("mistral-large-3", 675, 41, r"41B active parameters\*\* and \*\*675B total parameters"),
    ("mistral-small-4", 119, 6.5, r"119B parameters\*\*, with \*\*6.5B activated per token"),
    ("qwen3-coder-next", 80, 3, r"Number of Parameters: 80B in total and 3B activated"),
]:
    add("card-" + model, model, "total_parameters", int(total * 1_000_000_000), pattern)
    add("card-" + model, model, "active_parameters", int(active * 1_000_000_000), pattern)
add("card-mistral-medium-3.5", "mistral-medium-3.5", "total_parameters", 128_000_000_000, r"Dense 128B parameters")
add("card-qwen3.8-27b", "qwen3.8-27b", "total_parameters", 27_000_000_000, r"Number of Parameters: 27B")
# Flash-Next's embedding/MTP parameters are separate: retain the full expression,
# and fill only the unambiguous activated count.
add("card-qwen3.8-flash-next", "qwen3.8-flash-next", "active_parameters", 6_000_000_000,
    r"Number of Parameters: 125B with 6B activated, plus 51B n-gram embedding and 4B MTP")
for model, capability, pattern in [
    ("nemotron-3-nano", "reasoning", r"unified model for both reasoning and non-reasoning tasks"),
    ("nemotron-3.5-lightning", "reasoning", r"\*\*Reasoning Mode\*\*[^\n]+"),
    ("nemotron-3.5-bolt-74b", "reasoning", r"\*\*Reasoning Mode\*\*[^\n]+"),
    ("nemotron-3.5-super-vl", "reasoning", r"vision-language model for reasoning[^\n]+"),
    ("mistral-large-3", "multilingual", r"\*\*Multilingual\*\*: Supports dozens of languages[^\n]+"),
    ("mistral-medium-3.5", "reasoning", r"Reasoning effort is configurable per request[^\n]+"),
    ("mistral-small-4", "reasoning", r"capable of acting as both a general instruction model and a reasoning model"),
    ("mistral-small-4", "multilingual", r"\*\*Multilingual\*\*: Supports dozens of languages[^\n]+"),
    ("qwen3.8-27b", "reasoning", r"Thinking mode is on by default and can be disabled per request[^\n]+"),
    ("qwen3-coder-next", "reasoning", r"excels at long-horizon reasoning[^\n]+"),
    ("deepseek-v4.1-flash-1017", "reasoning", r"delivering substantial improvements across reasoning[^\n]+"),
    ("deepseek-v4-pro-0813", "reasoning", r"The `reasoning_effort` parameter now supports three levels[^\n]+"),
]:
    add("card-" + model, model, "capability", capability, pattern)

unique = {(item["provider"], item["model_external_id"], item["field"], json.dumps(item["value"], sort_keys=True), item["source_key"]): item for item in FACTS}
(ROOT / "verified-facts.json").write_text(json.dumps(list(unique.values()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Verified facts: {len(unique)}")
