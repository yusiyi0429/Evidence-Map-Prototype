# hkg-prototype

Prototype of 健康证据图谱方案 v0.1: the Day-0 minimal path plus the demo (B), wired end to end.
YAML claims → RDF → SHACL → Neo4j → 10 MCP tools → demo UI with an evidence panel.
Throwaway: it exists to show the design works, not to ship.

## Run

```bash
docker compose up -d                          # Neo4j 2026 community; password is generated into .env
uv run python -m pipeline.build               # SHACL-validate claims/ and rebuild Neo4j (exit 1 on violation)
uv run python -m demo.synth_data              # 3 synthetic personas, fixed seed
uv run uvicorn demo.app:app --port 8765       # http://localhost:8765
uv run pytest                                 # 46 tests; graph tests skip when Neo4j is down
uv run python -m mcp_server.server            # the MCP server over stdio
```

CI validation, exactly as in the plan: `uv run pyshacl -s schema/shapes.ttl -e schema/tbox.ttl build/claims.ttl`.

## LLM mode (DeepSeek)

Without a key the demo runs in offline mode: a keyword planner calls the same 10 tools and a template
writes the answer. Put `DEEPSEEK_API_KEY=...` in `.env` (not in a shell command, not in chat) and restart the
server to switch to LLM mode: DeepSeek's official API (OpenAI-compatible, `https://api.deepseek.com`) drives the
10 tools in a manual loop. Model: `HKG_MODEL`, default `deepseek-flash`; `deepseek-v4-pro` also works.
Thinking mode is the API default; the loop passes `reasoning_content` back on every request, as the API requires
when `tools` is set. The red-flag / out-of-scope gate runs before the model either way.

The model's text is checked after the loop, not trusted:

- No claim and no metric definition retrieved → refused as `no_evidence`, whatever the model wrote.
- Claims returned by `get_claim` do not count as evidence: it skips the population and validity filters. Nor do the
  claim ids `search_passages` returns with each passage, for the same reason. Rule 1 of the system prompt says so:
  after "标为已取代" the model used to cite the superseded claim it saw in a passage.
- The system prompt allows four kinds of line: a claim line ending in the ids it restates, a definition line ending
  in the metric id it restates (`[metric/hrv-nightly]`, from `get_metric_definition`), a personal-data line ending in
  feature ids, and a gap line ("没有依据：…", at most 40 characters, no advice). A gap line is written only when part
  of the question is not covered, and must be written when the user asks for advice or a threshold and no claim
  came back.
- Each line is typed by what it cites: `claim`, `safety` (cites only `requiresClearance` / `contraindicatedFor`
  claims), `conflict`, `definition` (cites only retrieved metric ids), `personal` (cites only the user's own
  features), `gap` (cites nothing, starts with "没有依据", at most 40 characters), `note` (cites nothing, anything
  else). A leading list marker ("- ", "1. ", "1、") is dropped first, so it cannot turn a gap line into a `note`.
- Citation check ("引用核对") = sentences whose cited claim and metric ids were all retrieved ÷ sentences other than
  `personal` and `gap`. A `note` counts as unsupported. The UI hides unsupported lines under "n 句未通过引用核对，已隐藏";
  expanded, each shows why in red.

## Demo UI

One file, `demo/static/index.html`, no build step. It follows the design board below: Noto Sans SC for text, Inter
for numbers, DM Mono for ids, and colour only where it means something (green: a backed claim; blue: a metric
definition; amber: preconditions and data worth a look; red: refusals and superseded claims).

The page opens in **user view**, written for the person asking: no ids, retrieval steps, citation check, persona
switcher, demo scripts or console. Labels are plain ("来源", "证据较强", "暂无可靠依据"), and a source card shows
population, conditions, evidence strength and source only. **Presenter mode** brings back everything described
below: open `/?presenter=1` (remembered in localStorage; `/?presenter=0` clears it) or press ⌘⇧P / Ctrl+Shift+P; a
"演示者模式" badge in the header switches it off. In code, presenter-only markup carries `pm-only` and scripts check
`pm()`. The rest of this section describes presenter mode. Three columns:

- Sidebar: persona card and switcher, the persona's four derived features (value, flag, 14-day sparkline; click one
  for its formula, window and a 28-day chart), the five demo scripts plus three more scenes (conflict, behaviour,
  not covered), and a knowledge-base card (claims, sources, reviewed) that opens the demo console (regenerate or
  wipe persona data, rebuild the graph). ⌘K / Ctrl+K starts a new chat.
- Thread: an empty chat shows a greeting, the features worth a look and four suggested questions. Retrieval steps
  stream in as the model calls tools and collapse to one line when the answer arrives ("检索了 n 次图谱 · 找到 m 条可用
  断言 · t 秒", click to expand). Above the answer, one card per cited source. Lines cite inline with numbered pills
  (hover for the claim) and chips for the user's own data. Safety lines open as a "开始之前" callout, conflicting
  claims as one block with a meter of how many point each way and a row per claim, advice under "可以怎么做", and
  gap lines as "图谱里查不到" rows. A bar under the answer shows the citation check; lines that fail it are hidden
  under "n 句未通过引用核对，已隐藏" and expand with the reason in red. Refusals are a red card ("规则在检索之前拦截"
  when the guard stopped the question before retrieval).
- Evidence panel: the turn's claims and metric definitions, cited first, under "已引用 / 本轮全部"; claims and
  definitions share one citation numbering. A claim opens to its relation, conditions, population, evidence level,
  source and locator, validity and id, plus "标为已取代" and "复制 ID". A definition shows what the metric means,
  vendor notes and the source the graph gives for it. A conflict turn gets "对比 / 逐条" (direction and effect size
  side by side); after "标为已取代", the next answer keeps "上一轮引用" with the superseded claim and its change log.
  A refusal shows "怎么读这份回答".

Below 1280 px the sidebar becomes a drawer; below 1024 px so does the evidence panel; below 768 px the page is one
column and the evidence panel a bottom sheet. Dark mode follows the system.

`POST /api/ask/stream` returns NDJSON: one `{"type": "step"}` line per tool call, then one `{"type": "result"}`
or `{"type": "error"}` line. `POST /api/ask` returns the result alone. `GET /api/labels` maps concept and
population ids to names, so a step can say what it looked up. `GET /api/claims/{claim_id}` and
`GET /api/metrics/{metric_id}` return one claim or definition, for turns reloaded from the conversation log.
`GET /api/status` also counts sources (placeholder excluded) and reviewed claims for the sidebar card.

## Design board

`design/` holds a static design board for the UI: 11 frames (cover, foundations and components, six desktop states,
three mobile states) filled from the repo's own claims, sources, personas and synthetic data, not placeholder text.

```bash
uv run python -m design.build_board           # writes design/board.html (CSS from design/board.css, inlined)
```

Open `design/board.html` in a browser, or start `hkg-design` from `.claude/launch.json` (port 8766). The same board
is imported into Figma as plain layers (no components or variables):
https://www.figma.com/design/p4GoRRNyDTW8iF5NyeKDk3.

## Deploy

`deploy/` runs the demo on a VM behind its existing Caddy, at https://demo.iamyoshi.com behind a login page: a Compose
project of its own (Neo4j and the app, each memory-capped) and `deploy/deploy.sh`, which uploads the code over ssh
and rebuilds there. The login (`demo/auth.py`, `demo/static/login.html`) is on only when `DEMO_PASSWORD_HASH` is
set, so local runs are unchanged. Steps, checks and caveats: [deploy/README.md](deploy/README.md).

## What is real and what is not

| Part | State |
| --- | --- |
| `clm-0001` | the plan's checked example, `status: active` |
| other 16 claims | `status: candidate`, `reviewed_by: pending`; written by the prototype, not reviewed. Claims whose source the prototype could not pin point to the placeholder `src/tbd`. Replace before any interview. |
| source DOIs | filled in by the prototype, unchecked |
| red-flag list | keyword list in `demo/answer.py`, not yet checked against Riebe 2015 |
| LLM mode | run against DeepSeek `deepseek-flash` on 2026-12-08, 2 rounds per prompt. Before the line-kind prompt (5 scripts + conflict): citation check 28/40, 10 uncited `note` lines, 6–19 s per answer. Line kinds, no definitions: 25/26, 10 `gap` lines. Current prompt (6 scenes incl. "HRV 是什么" and "成人每晚建议睡多久", 12 answers): 32/32, a gap line in 2 of 12 answers (both "能不能直接练高强度间歇" for P1, which no claim answers), 7–22 s per scored answer; after "标为已取代" on clm-0001, 4 of 4 answers gave the sleep-duration definition plus a gap line and none cited clm-0001 (the previous prompt cited it 4 of 4 times, picked up from `search_passages`). Rerun after the list-marker fix, 3 scenes plus the superseded case: 17/17, same gap pattern, 4–15 s. Ratios across prompts are not like for like: `gap` and `personal` lines are not scored. Loop logic also covered by a scripted stand-in (`tests/test_llm_loop.py`) |

## Deviations from the plan

- `Goal` added as a Concept subclass: `recommendedFor` points at a goal and the plan names no class for it.
- `Passage` holds the paraphrase, searched by a CJK full-text index; no embeddings or vector index (no embedding model chosen yet).
- Templates select claim ids; one `hydrate.cypher` returns the full provenance view for all of them.
- "标为已取代" in the demo ends validity in Neo4j only; "从 YAML 重建图谱" restores it. A real supersession is a reviewed YAML edit with `superseded_by`.
- No eval arms (A0/A1/A2), 60 questions or interview tooling.

## Plan items this settles

- The Cypher templates, including `check_safety`, run on Neo4j 2026.x; the `SEARCH` clause and `SET n:$(label)` are supported.
- The plan's `pyshacl` command passes without `-i rdfs`: `sh:class` follows `rdfs:subClassOf` in the ontology graph.
- `get_thresholds` / `find_effects` return the three conflicting HRV meta-analyses together with a conflict flag.
