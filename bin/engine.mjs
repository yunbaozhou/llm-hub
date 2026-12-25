// The decision engine is the browser's UMD file; it is loaded with require so
// there is one copy of the rules for the site, the tests and this CLI.
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

export const engine = require("../src/llm_hub/static/engine.js");
export const VERSION = require("../package.json").version;
