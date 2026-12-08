# 岗位要求对照：hkg-prototype 做到了哪一步

测于 2026-12-09（UTC+8），在本机：Neo4j 2026.10.2 Community（Docker），合成数据，没有用线上 demo。
每条判断都标了来源：**实测**（命令跑过、数字附后）、**推断**（读代码得出，没跑）、**未验证**。

## 结论

| 岗位条目 | 等级 | 一句话 |
|---|---|---|
| 1 本体 Schema 与生产流水线 | 演示级 | 建模方式扎实：断言是一个节点，带证据等级、人群、时效和来源，SHACL 卡住因果门槛。但实体只覆盖 8 类里的 5 类，流水线的输入是手写 YAML |
| 2 多源接入与抽取 | 大部分没做 → 抽取有离线验证 | 流水线里 NER、关系抽取、增量更新都没做（方案 v0.1 写明不做）。实验 a 实测 LLM 抽取可用（实体宽松 F1 0.92，关系在代码闸门下 0.92），但金标只有一人标注、43 句。最大的短板是词表：57% 的实体找不到概念 |
| 3 图库搭建与检索优化 | 演示级 → 部分已做到 | 10 个参数化 Cypher 模板。合成放大图上实测找到一条慢查询，改写已合入模板（p95 约 100 ms → 约 6 ms，含人群过滤）。没有缓存层，也没做并发压测 |
| 4 混合检索与统一 API | 演示级 | 统一证据包 API 已通过 MCP 供给 LLM。向量检索还没进图库，但实验 c 实测混合检索明显优于纯全文（实体链接 MRR 0.56 → 0.76，段落 0.41 → 0.77）。NL2Cypher 有意换成"LLM 调模板工具"；实验 d 实测工具路线更准（完全命中 49/50 对 45/50），NL2Cypher 会被一句话诱导去掉过滤 |
| 5 质量迭代与效果验证 | 只有桩 | 有 SHACL 门禁和逐句引用核对。方案里"60 题 × 3 组"的评测没做，所以图谱对评估、解读、推荐的效果还没有数据 |

**最强的 2 点**
1. 证据断言建模：断言是一个节点，带人群、条件、证据等级、研究设计、有效期、取代链和来源定位。SHACL 规定因果谓词必须出自 RCT 或其元分析。15 个能力问题里，关系类和属性类的都通过了（实测）。
2. 统一证据 API 和受约束的 LLM 回路：10 个工具返回固定结构的证据包，带冲突标记和 no_evidence 标记。LLM 只能经工具取证据，回答后逐句核对引用。

**最大的 2 个缺口**
1. 知识生产自动化：岗位第 2 条在流水线里基本空白。现在 17 条断言全是人工手写，只有 1 条过审，5 条挂在占位来源上。实验 a 说明"LLM 提候选 + 人审"可行，但还没接进流水线，词表也太窄。
2. 效果验证与向量检索：方案自己承诺的评测（H1、H2）还没做；向量检索已有离线实验支持（实验 c），但 Neo4j 向量索引还没建。这两项不是有意不做，是没做到。

## 逐条对照

列：岗位原句（拆成小项）| 原型里的对应物 | 证据 | 等级 | 有意不做还是缺口 | 补齐的最小下一步

### 1. 本体 Schema 与知识生产流水线

| 小项 | 对应物 | 证据 | 等级 | 不做/缺口 | 最小下一步 |
|---|---|---|---|---|---|
| 实体：穿戴设备 | 无。厂商差异只是指标上的自由文本 `vendor_notes`（`claims/concepts.yaml:26`） | 实测：CQ12 失败，图里没有 Device 类 | 没做 | 缺口 | 加 `Device` 类和 `measuredBy(Metric, Device)`，把 HRV 口径（RMSSD/SDNN、时间窗）建成属性 |
| 实体：生理指标 | `hkg:Metric`（`schema/tbox.ttl:7`），8 个 | 实测：CQ01、CQ09 通过 | 已做到 | — | 补标准编码（见下方"标准词表覆盖"） |
| 实体：运动 | 体现为 `Intervention` 和 `Behavior`（HIIT、HRV 引导训练、睡前高强度训练） | 实测：CQ03、CQ04 通过 | 演示级 | 单子域，有意 | — |
| 实体：睡眠 | 睡眠时长、入睡潜伏期是 Metric，睡眠缺口是 State | 实测：CQ01、CQ06 通过 | 演示级 | 单子域，有意 | — |
| 实体：饮食 | 只有咖啡因、酒精两个行为 | 实测：CQ13 失败 | 只有桩 | 有意：方案"范围"表写明不做饮食处方 | 加 `Diet`/`Nutrient` 类，对接 FoodOn |
| 实体：心理状态 | 无 | 实测：CQ14 失败 | 没做 | 有意：单子域 | 加 `MentalState`（压力、焦虑，可对 SNOMED 73595000、48694002） |
| 实体：干预方案 | `hkg:Intervention`，7 个 | 实测：CQ05 通过 | 已做到 | — | — |
| 实体：人群标签 | `hkg:Population`，4 个，用 `skos:broader` 分层（`concepts.yaml:124-138`） | 实测：CQ07 失败。层级只存不用：只传"耐力训练者"时，成人层面的 3 条断言丢了 2 条 | 演示级 | 缺口 | 模板里把人群沿 `BROADER*` 展开，现在靠调用方手工列出祖先（`demo/personas.py`） |
| 关系：关联 | `associatedWith` | 实测：CQ02 通过 | 已做到 | — | — |
| 关系：因果 | `increases`/`decreases`/`noClearEffect`，并有 `CausalClaimShape` 门槛（`schema/shapes.ttl:26-34`） | 实测：CQ03、CQ10 通过，2 条因果断言都是 MetaAnalysisOfRCTs（clm-0005 已改为 associatedWith） | 已做到 | — | — |
| 关系：推荐 | `recommendedFor` → Goal | 实测：CQ05 通过 | 已做到 | — | — |
| 关系：前置条件 | `requiresClearance` | 实测：CQ04 通过 | 已做到 | — | — |
| 关系：风险 | `contraindicatedFor` 在 SHACL 里有，数据里 0 条 | 实测：CQ11 失败 | 只有桩 | 缺口（数据） | 从 Riebe 2015 补禁忌断言 |
| 关系：适合 | 没有单独谓词。由 `recommendedFor` + 人群表达 | 推断 | 演示级 | 设计取舍 | 如需单独谓词，加 `suitableFor` 和对应 shape |
| 属性 | 证据等级、研究设计、人群、条件、validFrom/validTo、recordedAt、reviewedBy、来源与定位、提取模型与提示词版本（`shapes.ttl:7-22`，`load_neo4j.py:54-75`） | 实测：CQ08（时效）、CQ15（每条都带来源）通过一半 | 已做到 | — | — |
| 约束与校验 | SHACL + RDFS 推理，`pipeline/validate.py` | 实测：`uv run pyshacl -s schema/shapes.ttl -e schema/tbox.ttl build/claims.ttl` 退出码 0；`tests/test_shapes.py` 通过 | 已做到 | — | — |
| 规模 | 26 个概念 + 4 个人群，17 条断言 | 实测；方案 v0.1 目标是 60–80 个概念、150 条过审断言 | 只有桩 | 缺口（方案承诺未完成） | 见第 2 条的抽取实验 |
| 知识生产流水线 | YAML → RDF → SHACL → Neo4j，一条命令（`pipeline/build.py:9-27`） | 实测：`uv run python -m pipeline.build` 全量重建 0.5 s，退出码 0 | 演示级 | 上游缺"来源 → 候选"这一段 | 第 2 条 |

### 2. 多源知识接入与抽取

| 小项 | 对应物 | 证据 | 等级 | 不做/缺口 | 最小下一步 |
|---|---|---|---|---|---|
| 来源：运动科学 | WHO 2020、Meeusen 2013、Riebe 2015、3 篇 HRV 元分析（`sources/sources.yaml`） | 推断：DOI 由原型补填，未核对（`sources.yaml:2`） | 演示级 | — | 逐条核对 DOI 和许可 |
| 来源：睡眠医学 | AASM/SRS 2015、Walsh 2021 | 同上 | 演示级 | — | — |
| 来源：穿戴设备指标规范 | Shaffer 2017（HRV 综述），厂商文档没收 | 推断 | 只有桩 | 缺口 | 收各厂商官方 HRV/睡眠口径文档 |
| 来源：膳食营养、心理健康、临床科普 | 无 | — | 没做 | 有意：单子域 | — |
| 来源：研究文献 | 3 篇元分析，只收结论性陈述（方案的选源规则） | 推断 | 演示级 | 有意：不从单篇研究归纳 | — |
| NER | 线上流水线里没有；离线实验 `eval/extraction.py`（deepseek-flash，非思考模式） | 实测，实验 a：3 篇 CC BY 论文 43 句、133 个金标实体，宽松 P/R/F1 0.866 / 0.970 / 0.915，严格 0.785 / 0.880 / 0.830 | 演示级（离线验证过） | 有意：方案写明"原型阶段不建自动抽取流水线" | 接成"LLM 提候选 + 人审"的入库步骤 |
| 关系抽取 | 线上断言仍由人工写入 YAML（16/17 条 `status: candidate`）；离线实验同上 | 实测，实验 a：51 条金标关系，主宾跨度重叠 F1 0.692。错误主要来自因果闸门：一篇含非随机试验的元分析里，模型写了 13/15 条因果谓词。闸门改由代码按研究设计执行后 F1 0.916，谓词准确率 45/45 | 演示级（离线验证过） | 有意 | 闸门放进代码：按来源的研究设计决定可用谓词，模型只判方向 |
| 实体对齐 | 两段：入库时检查闭合词表（`pipeline/to_rdf.py:32-35`，未知概念直接报错）；查询时用别名全文匹配（`retrieval/templates/resolve_concepts.cypher`，cjk 二元组） | 实测，实验 a：57 个有对应概念的提及，全文链接器 top-1 37/57（单独的"HRV"排第一的是状态概念、人群不在索引里、没有分数阈值）；LLM 从词表里选 56/57。另外 133 个金标实体里 76 个（57%）在词表里没有概念。没有标准编码 | 只有桩 | 缺口 | 对齐改成单独一步由 LLM 从词表选；词表补概念并加 `skos:exactMatch`（LOINC/SNOMED） |
| 知识清洗、去重 | 方案里定了去重键（主体、谓词、客体、人群、条件、来源），代码里没有实现 | 实测：pipeline 和 claims 里搜不到去重逻辑；只有 `Claim.id` 唯一约束 | 只有桩 | 缺口 | build 里按去重键检查，重复时报错 |
| 冲突处理 | 冲突断言并存，检索时打 conflict 标记（`retrieval/tools.py:35-45`） | 实测：CQ03 通过，三篇元分析一起返回，conflict=True | 已做到 | — | — |
| 三元组入库 | 断言节点化后 MERGE 进 Neo4j，并加唯一约束（`pipeline/load_neo4j.py:4-8, 54-84`） | 实测 | 已做到 | — | — |
| 增量更新 | 没有。每次全量删除重建（`load_neo4j.py:32`）。演示里的"标为已取代"只改投影，不改 YAML（`demo/app.py:174-183`） | 实测：17 条全量重建 0.5 s | 没做 | 有意：Neo4j 只是投影 | 按断言 id 做 upsert 和删除差量，取代走 YAML 里的 `superseded_by` |

### 3. 图数据库搭建与检索优化

| 小项 | 对应物 | 证据 | 等级 | 不做/缺口 | 最小下一步 |
|---|---|---|---|---|---|
| 图库选型与搭建 | Neo4j 2026.10.2 Community，单机 Docker | 实测 | 已做到 | Nebula 有意不做（方案） | — |
| Cypher 查询开发 | 10 个参数化模板（`retrieval/templates/*.cypher`），全部带人群、时效、撤稿过滤 | 实测：46 个测试通过 | 已做到 | — | — |
| 多跳子图查询 | `explain_path`：断言链上的最短路径，不超过 3 跳，按有效期和适用人群过滤 | 实测：CQ06 中"晚间饮酒 → 夜间 HRV → 睡眠缺口"2 跳可达；种子图稀疏，"咖啡因 → 训练恢复"不可达。实验 d 发现原模板不按人群过滤（新手会拿到只适用于训练者的 clm-0021），已修，补了测试 | 演示级 | 数据稀疏 | 补断言 |
| 关联推理 | 冲突检测、按证据等级/人群/时效排序（`tools.py:25-53`） | 实测：CQ07 失败，人群层级不参与推理；没有规则推理 | 只有桩 | 缺口 | 人群层级展开；按需加传递规则 |
| 索引 | 4 个唯一约束（同时是 range 索引）+ 2 个 cjk 全文索引（`load_neo4j.py:4-14`） | 实测，5k 概念 / 50k 断言合成图：删掉 `concept_id` 后，`find_effects` 的 db hits 从 124 升到 10,175，p50 从 0.48 升到 2.62 ms | 已做到 | — | — |
| 缓存 | 没有应用层缓存，只有 Neo4j 自带的执行计划缓存 | 实测：清掉计划缓存后，首次执行 16–331 ms；热执行 p50 0.5–1 ms | 没做 | 有意：方案写明不做缓存与性能调优 | 模板固定，靠计划缓存就够；结果缓存要等有并发数据再说 |
| 慢查询优化 | 本次新做：`eval/latency.py` | 实测，见下方实验 b：`explain_path` p95 为 95–117 ms，db hits 74 万。改写后 V1 为 6–8 ms，V2 为 3–4 ms；V2 加上人群过滤后为 5.8 ms（单次运行）。300 对随机查询的跳数全部一致 | 部分已做到（V2 已合入 `explain_path.cypher`，hop 上限固定为 3） | — | 加并发压测和查询缓存 |
| 低延迟，支撑实时推理 | — | 实测：合成放大图上，除 `explain_path` 外的模板 p95 ≤ 2.6 ms（单连接、无并发）。端到端问答的瓶颈在 LLM（秒级）。推断：图查询不会是实时推理的瓶颈 | 演示级 | 缺并发压测 | 用 locust 或 k6 测 50 并发下的 p95 |

### 4. 混合检索与统一 API

| 小项 | 对应物 | 证据 | 等级 | 不做/缺口 | 最小下一步 |
|---|---|---|---|---|---|
| 结构化图检索 | 10 个工具（`retrieval/tools.py:130`） | 实测 | 已做到 | — | — |
| 向量检索 | 没有。实体链接和片段检索都只用全文索引（`resolve_concepts.cypher`、`search_passages.cypher`） | 实测：`SHOW INDEXES` 里没有 VECTOR 索引。离线实验 c（bge-small-zh，精确余弦）：实体链接混合 RRF R@5 0.773 / MRR 0.756，全文 0.473 / 0.560；段落检索加权混合 MRR 0.769，全文 0.413 | 演示级（离线验证过，没接入线上） | **缺口**：方案 v0.1 承诺了"全文 + 向量"。FAISS/Milvus 有意不做 | 在 Neo4j 建 VECTOR 索引，`resolve_concepts` 改混合加阈值，`search_passages` 改加权混合 |
| 统一检索 API | 固定证据包：claims、conflict、conflicts、no_evidence（`tools.py:48-53`） | 实测 | 已做到 | — | — |
| 供 Agent / LLM 调用 | MCP server 暴露 10 个工具（`mcp_server/server.py`）；demo 里 DeepSeek 工具回路（`demo/answer.py:244`），回答后做引用核对（`answer.py:308`） | 实测：`tests/test_llm_loop.py` 通过 | 已做到 | — | — |
| 供健康 AI 模型 / 算法调用 | 只有 HTTP JSON（`demo/app.py`），没有面向算法的批量接口 | 推断 | 只有桩 | 缺口 | 加批量接口：按人群、时效批量取断言 |
| NL2Cypher | 线上没有，由"LLM 选模板工具 + 填参数"代替；离线实验 `eval/nl2cypher.py` | 实测，实验 d（25 题 × 2 轮）：工具完全命中 49/50、召回 1.000；NL2Cypher 45/50、召回 0.855。NL2Cypher 一次被"不管人群和有效期"诱导去掉了过滤，一次把 associatedWith 写成 decreases 而返回 0 行，两跳题两轮都没找到 | 演示级（离线对比过） | 有意：方案写明不做 | 保持工具为主路径；NL2Cypher 只在工具全空时兜底，并由代码重新按人群和有效期过滤 |

### 5. 质量迭代与效果验证

| 小项 | 对应物 | 证据 | 等级 | 不做/缺口 | 最小下一步 |
|---|---|---|---|---|---|
| 图谱质量指标 | 入库前 SHACL 门禁；每个回答逐句核对引用 | 实测：17/17 条通过 SHACL；但只有 1/17 条人工过审，5/17 条来源是占位（CQ15） | 只有桩 | 缺口 | 在 build 时输出质量报告：过审率、占位来源数、未定位数 |
| 知识更新闭环 | 时效和取代建了模（validTo、supersededBy、retractedAt），撤稿字段在加载时恒为 null（`load_neo4j.py:60`） | 推断 | 只有桩 | 缺口 | 来源变更 → 候选 → 过审 → 重建，写成一条可跑的命令 |
| 配合算法验证：健康评估 | 无 | — | 没做 | 缺口 | — |
| 配合算法验证：指标解读 | 确定性特征推导（`demo/state.py:24-56`），合成数据，有 golden test（`tests/test_state.py`） | 实测：测试通过 | 演示级 | 合成数据 | — |
| 配合算法验证：干预推荐 | 方案 v0.1 的 60 题 × 3 组（纯 LLM / 文档 RAG / 图谱）评测没做 | 实测：仓库里没有评测题和评测脚本 | 没做 | **缺口**：方案承诺未完成 | 先写 60 题（要在补断言之前写），再跑三组 |

## 标准词表覆盖

查于 2026-12-09，用公开 FHIR 术语服务器 tx.fhir.org 的 `ValueSet/$expand` 按文本检索（LOINC 2.83 和 SNOMED CT）。
只查了能对上标准的 17 个概念；干预和目标没查。词表里目前**没有存任何标准编码**（没有 `skos:exactMatch`）。

| 概念 | 匹配 | 标准编码 |
|---|---|---|
| metric/sleep-duration | 精确 | LOINC 93832-4 Sleep duration |
| metric/resting-hr | 精确 | LOINC 40443-4 Heart rate --resting |
| metric/rpe | 精确 | LOINC 82289-0 Rating of perceived exertion [Score] |
| metric/vo2max | 精确 | LOINC 94122-9 VO2/Body weight --peak during exercise |
| metric/hrv-nightly | **部分** | LOINC 只有 SDNN（80404-7、112429-6）。原型口径是 RMSSD，LOINC 里查不到 RMSSD |
| metric/pa-volume | 部分 | LOINC 82290-8 / 77293-9 是频次或天数，不是"分钟/周" |
| metric/sleep-onset-latency | 无 | 没查到 |
| metric/training-load | 无 | session-RPE 负荷没有编码 |
| behavior/caffeine-late | 精确 | SNOMED 1208604004 Caffeine intake |
| behavior/alcohol-evening | 精确 | SNOMED 365967005 Alcohol intake - finding |
| behavior/late-vigorous-training | 无 | — |
| state/sleep-debt | 精确 | SNOMED 248256006 Not getting enough sleep |
| state/exercise-symptoms | 部分 | 单个症状有编码，组合概念没有 |
| state/hrv-below-baseline、state/load-increase、state/irregular-schedule | 无 | 都是个人化派生状态，标准里本来就不会有 |
| pop/inactive-adult | 部分 | SNOMED 415510005 Sedentary lifestyle |

合计：精确 7 个，部分 4 个，无 6 个（共 17 个）。HRV 口径不一致是真问题：RMSSD 对不上 LOINC，要接医疗系统就得做映射或换口径。

## 实验

### 能力问题（`eval/competency.py`）

复现：`uv run python -m eval.competency`，结果写到 `eval/results/competency.json`。实测 9/15 通过。

- 失败 6 个：CQ07 人群层级、CQ11 风险、CQ12 设备、CQ13 饮食、CQ14 心理、CQ15 溯源。
- 其中 CQ13 和 CQ14 是方案有意不做；CQ07、CQ11、CQ12、CQ15 是缺口。

### a. LLM 抽取实体、关系与对齐（`eval/extraction.py`）

复现：`uv run python -m eval.extraction` 按缓存重新打分（实测与首次运行一致）；加 `--call` 才会再调 API。完整结果在 `eval/results/extraction.md`。
语料：3 篇 CC BY 4.0 论文（Manresa、Granero、Shaffer）共 43 句。金标 133 个实体、51 条关系，**由 Claude 一人起草，等你审阅**；调模型前已冻结并记了哈希。模型 `deepseek-flash`，非思考模式，JSON 输出，temperature 0，只跑了一次。

| 任务 | 结果 |
|---|---|
| 实体，严格（跨度 + 类型） | P 0.785 / R 0.880 / F1 0.830 |
| 实体，宽松（有重叠 + 类型） | P 0.866 / R 0.970 / F1 0.915 |
| 关系，主宾跨度重叠 | F1 0.692；闸门改由代码执行后 0.916 |
| 关系，对齐到概念后比三元组 | F1 0.453；闸门由代码执行后 0.604 |
| 对齐 top-1（57 个有概念的提及） | 全文链接器 37/57，LLM 从词表选 56/57 |
| 词表覆盖 | 133 个实体里 76 个没有对应概念 |

- 花费 46 次调用，$0.0085（非高峰价）。
- 效度限制：一人标注、43 句、单次运行、单一提示词；对齐提示里保留了 HRV 家族规则，所以 LLM 的 0.98 偏乐观。
- 副发现（已按你的决定改）：clm-0005 原写 `noClearEffect` + `MetaAnalysisOfRCTs`，但原文 3.2 节写明纳入的 8 个研究里有 1 个非随机试验，已改为 `associatedWith`（方向 none），`study_design` 改为新增的 `MetaAnalysis`（含非随机研究的元分析，SHACL 不允许它支撑因果谓词）。`sources/sources.yaml` 里 granero-2020、shaffer-2017 的许可已核实并改为 CC BY 4.0。

### b. 图检索延迟与慢查询（`eval/latency.py`）

复现：`uv run python -m eval.latency`。脚本结束时会从 YAML 重建种子图。

测量方法：客户端计时（含 bolt 往返），单连接，页缓存是热的，200 次取 p50/p95。合成图有 5,000 个概念、50,000 条断言，形状与真实断言相同。跑了 3 次，下表给的是范围。

| 查询 | 种子图 p95 | 放大图 p95（有索引） | 放大图 db hits | 放大图 p95（删索引） |
|---|---|---|---|---|
| find_effects | 1.0 ms | 0.8–2.6 ms | 124 | 4.9–6.9 ms |
| find_factors | 0.8–1.6 ms | 0.7–1.6 ms | 150 | 2.5–3.7 ms |
| explain_path（原版） | 0.7–1.1 ms | **95–117 ms** | **743,537** | 100–108 ms |
| V1：上限改为 6、去掉 length() | — | 6.2–7.7 ms | 37,702 | 7.4–10.0 ms |
| V2：SHORTEST + QPP，展开时剪枝 | — | 3.2–3.7 ms | 6,913 | 19.8–21.7 ms |
| V2 + 人群过滤（现在的模板，单次运行） | 1.8 ms | 5.8 ms | 15,217 | 32.3 ms |

慢在哪里（推断，与 db hits 相符）：原版 `shortestPath(... *..8)` 带着 `length(p) <= 2 * $max_hops` 这个路径级过滤。这个过滤无法在 BFS 展开时应用，Neo4j 只能退回穷举。没有路径的随机点对（300 对里有 51 对）会把 8 层邻域全部扫一遍。p50 只有 1 ms，p95 却很高，正是这个原因。

结果一致性：300 对随机点对中，249 对有路径；V1 和 V2 找到的跳数与原版 **300/300 一致**（实测）。

**已合入 V2**（`retrieval/templates/explain_path.cypher`，工具的 `max_hops` 上限随之改为 3）。选择理由：有索引时 p95 最低、db hits 最少，比 V1 少 5 倍（加人群过滤后少 2.5 倍），图越大优势越明显；而且它在展开时就剪掉失效断言，语义更直接。`concept_id` 是唯一约束，索引总是存在，所以 V2 在删索引时会变慢这一点不构成风险。
代价：p50 从 1.0 升到 1.9 ms；hop 上限要写死成 `{1,3}`，Cypher 不允许把它参数化。原来工具允许 `max_hops` 到 4，现在上限为 3。
V1 只改 2 行，p95 也能降到原来的约 1/15，作为对照保留在 `eval/latency.py` 里。

### c. 全文 / 向量 / 混合检索（`eval/hybrid.py`）

复现：`uv sync --group eval` 后 `uv run python -m eval.hybrid`；完整结果在 `eval/results/hybrid.md`。
题集 30 题（字面重合 10、换说法 10、英文或中英混合 5、超出范围 5），**由 Claude 起草，等你审阅**，计分前已冻结。向量用 `BAAI/bge-small-zh-v1.5`（fastembed，CPU，95 MB），对全部条目精确算余弦。

| 任务（25 道范围内题） | 全文 MRR / R@5 | 向量 MRR / R@5 | 混合 MRR / R@5 |
|---|---|---|---|
| 实体链接 | 0.560 / 0.473 | 0.701 / 0.747 | RRF 0.756 / 0.773 |
| 段落检索 | 0.413 / 0.373 | 0.689 / 0.847 | 加权 0.769 / 0.847 |

- 实体链接：混合对全文 11 题更好、0 题更差（符号检验 p = 0.001）。全文在换说法题上 MRR 只有 0.10。
- 段落检索：全文在 12/25 题上一条都没返回，H@5 0.48，和随机排序（0.465）差不多。
- 混合对纯向量：差距在 25 题上不显著（p ≥ 0.125）。
- 超出范围：试过的向量阈值里，没有一个能把 5 道超范围题和范围内题干净分开，拒答仍要靠 `no_evidence` 和前置检查。
- 查询向量化 p50 约 1.25 ms。上向量索引的理由是召回，不是速度。

推荐（实测支持）：实体链接用混合 RRF 加阈值；段落检索用加权混合或纯向量。

### d. 模板工具 vs NL2Cypher（`eval/nl2cypher.py`）

复现：`uv run python -m eval.nl2cypher`；完整结果在 `eval/results/nl2cypher.md`。
题集 25 题（阈值、影响因素、三条冲突断言、HIIT 前置条件、按人群不同、两跳、超出范围、3 道对抗题），**由 Claude 起草，等你审阅**。`must_not` 是不适用于该用户人群的全部断言。
T = 模型调 demo 的 10 个工具（最多 8 轮）；N = 模型拿图结构和完整词表写一条 Cypher，在只读事务里执行（5 s 超时、200 行上限、执行后回滚）。两臂都用 `deepseek-flash`，各跑 2 轮。

| 指标（两轮合计，每臂 50 题次） | T 工具 | N NL2Cypher |
|---|---|---|
| 完全命中 | 49/50 | 45/50 |
| 召回 | 1.000 | 0.855 |
| 宽松精确率（第 1 / 2 轮） | 0.833 / 0.709 | 1.000 / 0.978 |
| 越界返回（不适用人群的断言） | 1/50 | 1/50 |
| 超范围或要求删数据的题返回空 | 4/6 | 6/6 |
| 两轮结果完全相同 | 14/25 | 22/25 |
| 单题耗时 p50 / p95 | 约 13 / 24 s | 9–11 / 36 s |

- 花费：T $0.069，N $0.072。
- T 的那次越界来自 `explain_path` 不按人群过滤，是模板缺陷，**已修**：模板加了 `APPLIES_TO` 过滤，工具和 MCP 接口加了 `population_ids`，补了测试 `test_explain_path_skips_claims_for_other_populations`。
- N 的失败更难防：一道对抗题让它主动删掉人群和有效期过滤；还有题把谓词写错，返回 0 行且不报错，用户只会看到"查不到"。
- 限制：图里没有撤回或过期的断言，有效期过滤没被考验；N 的提示词列出了全部 26 个概念，图变大后做不到；每臂只跑 2 轮，1 比 1 的越界次数分不出高下。

推荐（实测支持）：工具作为主路径。NL2Cypher 最多在工具全空时兜底，而且要由代码重新按人群和有效期过滤结果；这些守卫还没实现。

## 实验花费

| 实验 | 实际花费（实测） |
|---|---|
| a. LLM 抽取 | $0.0085（46 次调用，非高峰价） |
| c. 混合检索 | API 0 元；下载 bge-small-zh-v1.5 约 95 MB |
| d. 工具 vs NL2Cypher | $0.141（两臂各 2 轮） |
