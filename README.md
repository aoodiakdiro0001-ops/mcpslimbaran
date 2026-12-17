# mcpslimbaran - keep MCP tool schemas inside a token budget

**Every MCP tool schema is re-sent on every turn, and a global MCP server is sent to projects that never use it. This measures the real cost per tool, flags the silent 256-tool ceiling, fingerprints the tools prefix so a one-byte change cannot quietly break the prompt cache, and slices a per-project `.mcp.json`.**

```bash
mcpslimbaran audit --config ~/.claude.json --tools tools.json
mcpslimbaran compact tools.json --out schema.slim.json
mcpslimbaran profile create web-app --enable github,playwright --disable svelte
mcpslimbaran slice --profile web-app --config .mcp.json --out .mcp.web.json
mcpslimbaran gate --tools tools.json --baseline .cacheguard-lock.json --max-prefix-tokens 8000
```

Python 3.8+ standard library. `tiktoken` is used for exact counts **when installed locally**; no network call is ever made.

## The problem it solves

- 500-1,024 tokens per tool per turn before the model writes a word; Pydantic/Zod adapters add `$schema`, `title` and `additionalProperties` noise.
- A globally enabled MCP server is sent to every unrelated project.
- Past 256 combined tools, clients drop tools **silently**.
- Any one-byte change in the tools prefix invalidates the prompt cache.

## What you get

- **`audit`** - per-tool token cost, adapter-noise percentage, total per turn and per 1k turns at your price (`--price`), the 256 limit warning, and the prefix hash. Reads `.mcp.json`, `mcp.json`, `cline_mcp_settings.json`, `~/.claude.json`, `~/.cursor/mcp.json`, or `--spawn` asks each stdio server for `tools/list` (initialize handshake, 8 s timeout, no shell).
- **`compact`** - removes `$schema`/`title` recursively while keeping `required`, `enum`, `properties` names, `items`, `anyOf`, `pattern`, ... `--drop-additional-properties` is opt-in because dropping it weakens validation.
- **`profile create` / `slice`** - per-project server profiles written to `.mcpslim/profiles.json`, then a filtered `.mcp.json` per project.
- **`gate`** - compares the tools prefix hash and token count with a baseline; fails (exit 1) when the prefix changed (cache miss) or grew past `--max-prefix-tokens`. `--update` rewrites the baseline.
- **`--json`** everywhere it matters.

## Proof from this build

A generated `tools.json` with 300 tools and one bloated schema:

```
tools: 300 · tokens: ... · $... per turn
WARNING: 44 tool(s) over the 256 limit - clients may drop them silently
prefix hash: <sha256>
```

**20/20 unit tests pass** (`pytest tests -q`): token fallback, adapter bloat, the 256 limit, cost math, sort order, stable/order-sensitive/one-byte-sensitive hashes, diff, compaction preserving required/enum and recursing, opt-in `additionalProperties`, profile round trip and application, config probing, both tools JSON shapes, the audit/compact/profile/slice/gate CLI paths, and the gate's failure modes.

## Requirements

Python 3.8+. Nothing else. Optional: `tiktoken` for exact BPE counts.

## Honest scope

- Token counts are exact only with tiktoken installed; otherwise ~4 chars per token - use them as relative numbers.
- The prefix hash covers the **tools block**, not the whole system prompt; include the rest in your baseline if you change it.
- `--spawn` runs the configured server command locally; it is a probe, not a sandbox.
- `compact` keeps the schema semantics it knows; a schema using an unusual keyword should be diffed before use.
- No cloud, no account, no telemetry.

---

# العربية - mcpslimbaran

**كل مخطط أداة MCP يُرسل من جديد في كل جولة، والخادم المفعّل عالمياً يُرسل لمشاريع لا تحتاجه. هذه الأداة تقيس التكلفة الحقيقية لكل أداة، وتكشف سقف 256 أداة الصامت، وتُبصم مقدمة الأدوات لكشف أي بايت واحد يكسر prompt cache، وتُنتج `.mcp.json` مخصّصاً لكل مشروع.**

- **`audit`**: تكلفة كل أداة بالتوكنات، ونسبة حشو المحولات (`$schema` · `title`)، والإجمالي لكل جولة ولكل 1000 جولة، وتحذير حدّ 256، وبصمة المقدمة.
- **`compact`**: يحذف الحشو متكرراً مع الحفاظ على `required` و`enum` وأسماء `properties` و`items`؛ وحذف `additionalProperties` اختياري لأنه يُضعف التحقق.
- **`profile create` + `slice`**: ملفات تعريف لكل مشروع ثم `.mcp.json` مفلتر.
- **`gate`**: يفشل (خروج 1) إذا تغيّرت البصمة أو تجاوزت المقدمة الحد.
- **20/20 اختباراً ناجحاً** · Python 3.8+ والمكتبة المعيارية فقط (tiktoken اختياري للعدّ الدقيق).
- **النطاق بصدق:** العدّ تقديري بدون tiktoken؛ والبصمة لمقدمة الأدوات فقط لا لكل system prompt؛ و`--spawn` يشغّل أمر الخادم محلياً وليس صندوق عزل؛ بلا سحابة أو حساب أو تتبع.

---

**License:** MIT © 2026 Baran Avisat - free to use, modify and redistribute with the copyright notice kept.
