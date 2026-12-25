// The CLI's own wording. Rules, reasons and verdicts come from the catalog's texts
// (see localize.mjs); only what the catalog does not carry is written here.

const days = (count) => `${count} day${count === 1 ? "" : "s"}`;

export const MESSAGES = {
  en: {
    colon: ": ",
    comma: ", ",
    semicolon: "; ",
    sentences: (parts) => parts.filter(Boolean).join(" "),
    retires: (date, left) => `Retires ${date} (${days(left)} left).`,
    retired: (date, ago) => (ago > 0 ? `Retired ${date} (${days(ago)} ago).` : `Retired ${date}.`),
    deprecatedOn: (date) => `Deprecated ${date}.`,
    noRetirementDate: "No retirement date announced.",
    replacement: (id, name) => `Provider's replacement: ${id}${name ? ` (${name})` : ""}.`,
    noReplacement: (id) => `The provider names no replacement; \`llm-hub check ${id}\` suggests alternatives.`,
    scanClean: (files) => `llm-hub scan: no deprecated or retired model ids in ${files} file${files === 1 ? "" : "s"}.`,
    scanSummary: ({ retired, deprecated, hitFiles, files, failed }) =>
      `llm-hub scan: ${retired} retired and ${deprecated} deprecated model id reference${retired + deprecated === 1 ? "" : "s"} ` +
      `in ${hitFiles} of ${files} file${files === 1 ? "" : "s"}${failed ? " (failing)" : ""}.`,
    taskIgnored:
      "`task` was not mapped to any strength, so it did not shape the result; name the strengths by id instead.",
    unknownStrength: (ids, known) => `Unsupported strength: ${ids}. Known strengths: ${known}.`,
    unknownRole: (ids, known) => `Unknown role: ${ids}. Known roles: ${known}.`,
    unknownExport: (target, known) => `Unknown export target: ${target}. Choose one of: ${known}.`,
    noModel: (query) => `No model matches '${query}'. Try search_models, or check the spelling.`,
    labels: {
      needs: "Ranked on",
      rule: "Rule",
      why: "Why",
      evidence: "Evidence",
      cost: "Cost",
      cheaper: "Cheaper",
      stronger: "Stronger evidence",
      fallbacks: "Fallbacks",
      excluded: "Excluded",
      warnings: "Warnings",
      instead: "Use instead",
      moving: "What the move changes",
      notice: "Provider's notices",
      config: "Configuration",
      page: "Page",
      primary: "primary",
      perMonth: "/ month",
      unpriced: "no price on record",
      reference: "reference workload",
      yours: "your workload",
    },
    workload: (load) =>
      `${load.requests.toLocaleString("en-US")} requests a month of ${load.input_tokens.toLocaleString("en-US")} input ` +
      `and ${load.output_tokens.toLocaleString("en-US")} output tokens`,
    suggestion: (name, id) => `Consider adding a model from another provider, for example ${name} (${id}).`,
  },
  zh: {
    colon: "：",
    comma: "，",
    semicolon: "；",
    sentences: (parts) => parts.filter(Boolean).join(""),
    retires: (date, left) => `${date} 下线（还剩 ${left} 天）。`,
    retired: (date, ago) => (ago > 0 ? `已于 ${date} 下线（${ago} 天前）。` : `已于 ${date} 下线。`),
    deprecatedOn: (date) => `${date} 起废弃。`,
    noRetirementDate: "尚未公布下线日期。",
    replacement: (id, name) => `官方替代：${id}${name ? `（${name}）` : ""}。`,
    noReplacement: (id) => `厂商没有指定替代；运行 \`llm-hub check ${id}\` 查看可选方案。`,
    scanClean: (files) => `llm-hub scan：扫描 ${files} 个文件，没有发现已废弃或已下线的模型 ID。`,
    scanSummary: ({ retired, deprecated, hitFiles, files, failed }) =>
      `llm-hub scan：${files} 个文件中有 ${hitFiles} 个引用了模型 ID，其中已下线 ${retired} 处、已废弃 ${deprecated} 处${failed ? "（未通过）" : ""}。`,
    taskIgnored: "`task` 没有对应到任何长处，所以没有影响结果；请改用长处 ID 指明需求。",
    unknownStrength: (ids, known) => `不支持的长处：${ids}。可用的长处：${known}。`,
    unknownRole: (ids, known) => `未知角色：${ids}。可用的角色：${known}。`,
    unknownExport: (target, known) => `不支持的导出格式：${target}。可选：${known}。`,
    noModel: (query) => `没有与 '${query}' 匹配的模型。可以用 search_models 查找，或检查拼写。`,
    labels: {
      needs: "按这些长处排",
      rule: "规则",
      why: "理由",
      evidence: "证据",
      cost: "成本",
      cheaper: "更便宜",
      stronger: "证据更强",
      fallbacks: "备用",
      excluded: "已排除",
      warnings: "提醒",
      instead: "改用",
      moving: "换过去会变的",
      notice: "厂商公告",
      config: "配置",
      page: "页面",
      primary: "首选",
      perMonth: "/ 月",
      unpriced: "价格未收录",
      reference: "参考用量",
      yours: "你的用量",
    },
    workload: (load) =>
      `每月 ${load.requests.toLocaleString("en-US")} 次请求，每次输入 ${load.input_tokens.toLocaleString("en-US")}、` +
      `输出 ${load.output_tokens.toLocaleString("en-US")} tokens`,
    suggestion: (name, id) => `可以加入其他厂商的模型，例如 ${name}（${id}）。`,
  },
};

export const LANGUAGES = Object.keys(MESSAGES);
