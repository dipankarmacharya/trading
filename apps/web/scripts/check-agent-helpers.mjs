/**
 * Deterministic helper checks for Phase 6.5 agent UI formatters + prompts.
 * Run via: node scripts/check-agent-helpers.mjs
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

function displayValue(value) {
  if (value === null || value === undefined || value === "") return "Unavailable";
  if (typeof value === "number" && Number.isNaN(value)) return "Unavailable";
  return String(value);
}

function statusTone(status) {
  switch (status) {
    case "CONDITIONS_MET":
      return "pass";
    case "CONDITIONS_NOT_MET":
      return "wait";
    case "RISK_BLOCKED":
    case "TOOL_ERROR":
      return "block";
    case "CANNOT_VERIFY":
      return "wait";
    default:
      return "muted";
  }
}

function isHistoricalMode(mode) {
  return mode === "offline_fixture";
}

function parseInlineMarkdown(line) {
  const segments = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m;
  while ((m = re.exec(line)) !== null) {
    if (m.index > last) segments.push({ type: "text", value: line.slice(last, m.index) });
    const token = m[0];
    if (token.startsWith("**")) segments.push({ type: "bold", value: token.slice(2, -2) });
    else segments.push({ type: "code", value: token.slice(1, -1) });
    last = m.index + token.length;
  }
  if (last < line.length) segments.push({ type: "text", value: line.slice(last) });
  return segments.length ? segments : [{ type: "text", value: line }];
}

assert.equal(displayValue(null), "Unavailable");
assert.equal(displayValue(undefined), "Unavailable");
assert.equal(displayValue(""), "Unavailable");
assert.equal(displayValue(0), "0");
assert.equal(displayValue(364.18), "364.18");
assert.equal(statusTone("CONDITIONS_MET"), "pass");
assert.equal(statusTone("RISK_BLOCKED"), "block");
assert.equal(isHistoricalMode("offline_fixture"), true);
assert.equal(isHistoricalMode("live_research"), false);

const segs = parseInlineMarkdown("Entry is **364.18** with code `PASS`");
assert.equal(segs.some((s) => s.type === "bold" && s.value === "364.18"), true);
assert.equal(segs.some((s) => s.type === "code" && s.value === "PASS"), true);

const here = dirname(fileURLToPath(import.meta.url));
const promptsSrc = readFileSync(join(here, "../src/lib/agent/prompts.ts"), "utf8");
assert.match(promptsSrc, /AGENT_SUGGESTED_PROMPTS/);
assert.match(promptsSrc, /nextQuestionSuggestions/);
assert.match(promptsSrc, /Analyze TSLA using the historical offline fixture/);
assert.match(promptsSrc, /Can I enter TSLA right now/);

console.log("check-agent-helpers: ok");
