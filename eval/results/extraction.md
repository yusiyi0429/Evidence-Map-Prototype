# 实验 a：LLM 抽取实体与关系、实体对齐（结果）

复现：`uv run python -m eval.extraction`（只用缓存重新打分，不调 API）；`--call` 才会重新调用模型。
完整数字和逐句输出在 `eval/results/extraction.json`。

## 结论

- **实体识别能用**：宽松匹配（重叠 + 类型）F1 0.915，召回 0.97；严格匹配 F1 0.83，差距主要是边界（"SDNN values" 对 "SDNN"、带不带 "group" / "measurements"）。
- **关系抽取的主要错误是因果闸门**：Manresa 2021 纳入 1 个非随机试验，按 schema 只能写 associatedWith，模型 15 条关系里 13 条用了 increases / noClearEffect。把闸门改成代码执行（同一批输出，事后改写谓词），关系的跨度匹配 F1 从 0.692 升到 0.916，谓词准确率从 0.733 升到 1.0。
- **对齐**：单独让 LLM 从词表里选，57 个有概念的金标提及对了 56 个；现有全文链接器 `resolve_concepts` 对了 37 个（0.649），而且对词表没有的提及也照样返回结果（76 个里 15 个链错）。
- **词表覆盖是硬缺口**：133 个金标实体里 76 个（57%）在 `concepts.yaml` 里没有对应概念，State 14 个全部没有。
- 花费 **$0.0085**（46 次调用，全在非高峰时段）。

## 做了什么

- 来源：Manresa-Rocamora 2021、Granero-Gallegos 2020、Shaffer & Ginsberg 2017。三篇的出版社页面都写明 CC BY 4.0（2026-12-08 核对），没有丢弃任何一篇。
- 43 句（MAN 12、GRA 11、SHA 20），逐句核对为出版社 HTML 的原文子串：`eval/data/extraction/sentences.jsonl`。
- 先写规范 `guidelines.md`，再标金标 `gold.jsonl`：133 个实体、51 条关系。金标由 Claude 起草，**未经人工审阅**。
- 金标在调用模型前冻结：sha256 `8271e373ee0c1c7c30798020082288f20e7e33baee9cb0d5517801ce8c282368`，算于 17:19:46 UTC，第一次 API 调用在 17:19:51 UTC；脚本在打分前核对这个哈希。
- 模型：`deepseek-flash`，API 返回的 model 字段是 `deepseek-flash`，system_fingerprint `bc19ba97cbe016479903222bb1578db6`。用**非思考模式**（`extra_body={"thinking": {"type": "disabled"}}`，依据官方 Thinking Mode 文档），`response_format=json_object`，`temperature=0`。理由：抽取是格式化任务，思考模式输出 token 多、价格高；代价是没测思考模式会不会更好。
- 抽取每句一次调用；对齐每篇一次调用（给金标提及，让模型从词表选 id 或 null）。提示词原文：`eval/data/extraction/prompt.md`。
- 每次调用告诉模型来源的研究设计（例如 Manresa："7 randomized and 1 non-randomized"），闸门规则写在系统提示里，由模型自己判断。

## 数字（单次运行，n 小）

### 实体（133 个金标）

| | P | R | F1 |
|---|---|---|---|
| 严格（跨度完全一致 + 类型） | 0.785 | 0.880 | 0.830 |
| 宽松（重叠 + 类型） | 0.866 | 0.970 | 0.915 |

| 类型 | 金标数 | 严格 F1 | 宽松 F1 |
|---|---|---|---|
| Metric | 69 | 0.865 | 0.932 |
| Intervention | 34 | 0.794 | 0.971 |
| State | 14 | 0.733 | 0.800 |
| Population | 16 | 0.833 | 0.833 |

Behavior、Goal 在这批句子里没有金标，模型也没产出。模型共提出 149 个实体。

### 关系（51 条金标）

| 指标 | P | R | F1 |
|---|---|---|---|
| 三元组（对齐后：主宾用 concept id，没有 id 用规范化文本） | 0.436 | 0.471 | 0.453 |
| 三元组（主宾跨度重叠 + 同谓词） | 0.661 | 0.725 | 0.692 |
| 事后改为代码闸门：对齐后三元组 | 0.582 | 0.627 | 0.604 |
| 事后改为代码闸门：跨度重叠 | 0.875 | 0.961 | 0.916 |

- 主宾对找对时的谓词准确率：33/45 = 0.733；错的 12 条全在 Manresa，全是闸门问题。代码闸门下 45/45。
- 闸门违规：不允许因果的来源（Manresa、Shaffer，32 句）里，模型产出 45 条关系，其中 13 条用了因果谓词，全部来自 Manresa（15 条里 13 条）；Shaffer 30 条里 0 条。
- 方向（up/down/none）在跨度匹配且金标有方向的 28 条里一致 27 条。
- 没有出现 8 个谓词以外的谓词，没有 JSON 解析失败。
- "对齐后三元组"偏低的另一半原因：抽取调用里模型给的 concept id 偏保守（HRV 家族提及常给 null），金标有概念的 56 个匹配实体里只对了 46 个；没有概念时按文本比，"SDNN values" 和 "SDNN" 算两个东西。

### 对齐（57 个有概念的金标提及，76 个没有）

| 方法 | top-1 | 不含人群（53 个） | 对词表没有的提及仍给出概念 |
|---|---|---|---|
| `retrieval.tools.resolve_concepts`（全文索引） | 37/57 = 0.649（前 3 含正确答案 48/57） | 37/53 = 0.698 | 15/76 |
| LLM 从词表选（单独调用） | 56/57 = 0.982 | 52/53 = 0.981 | 5/76 |
| LLM 在抽取调用里顺带给出（宽松匹配到的实体） | 46/56 | — | 5/73 |

全文链接器的问题（实测）：
- 单独的 "HRV"、"vagal-mediated HRV" 排第一的是 `state/hrv-below-baseline`（它的别名里 HRV 出现得多），`metric/hrv-nightly` 排第三；10 个 HRV 提及因此错。
- 人群不在 `conceptLabels` 全文索引里（只索引 Concept 节点），4 个人群提及必错。
- 没有分数阈值：predefined / control / traditional training 全部链到 `metric/training-load`（11 次），"heart attack" 链到 `metric/resting-hr`。
- SD1、aerobic fitness、standing HR 这类英文说法不在别名里，返回空。

LLM 对齐错的 6 个里，5 个是我在金标里从严的判断（"endurance athletes" 给 null，模型给 `pop/trained-endurance`；Manresa 的 "maximal aerobic capacity" 给 null，模型给 `metric/vo2max`）；按从宽规则这 5 个算对。

### 词表缺口

133 个金标实体里 76 个没有概念：Metric 35/69、Intervention 15/34、State 14/14、Population 12/16。缺的主要是：对照训练方案、SDNN / pNN50 / HF power 等非 RMSSD 的 HRV 指标、耐力表现指标、死亡率与心理状态、精英运动员和按性别的人群。

### 花费

46 次调用：输入 127,812 token（缓存命中 104,704，未命中 23,108），输出 7,908 token。按非高峰价（未命中 $0.15/M、命中 $0.003/M、输出 $0.60/M）合计 **$0.00853**，预算上限 $0.30。没有调用落在高峰时段。

## 效度威胁

- 金标由 Claude 一人起草，没有第二个标注者、没有人工审阅。规范里的人群从严规则、"maximal aerobic capacity 不是 VO2max"、"测量效度陈述不标关系"这些都是我定的，换人标数字会变。
- 规范里部分例子取自这批句子；提示词里去掉了这些例子，只保留了关于词表本身的规则（HRV 家族、静息心率）。这两条规则让对齐变容易，LLM 对齐的 0.98 偏乐观。
- n 小：43 句、3 篇、51 条关系；一个百分点对应不到一个实体。单次运行，temperature 0，但没测重复运行的波动。
- 只测了非思考模式和一种提示词。
- Manresa 的闸门判断（8 个研究里 1 个非随机就不算 RCT 元分析）是严格读法；种子断言 clm-0005 和模型都做了相反的判断。

## 副发现（没有改动，需要你决定）

- `claims/seed.yaml` 的 clm-0005（Manresa 2021）写的是 `noClearEffect` + `MetaAnalysisOfRCTs`，它的 locator 写着"含非随机研究则改 associatedWith"。原文 3.2 节："Seven studies (88%) were randomized trials and one (12%) was a non-randomized trial"。
- `sources/sources.yaml` 里 granero-2020、shaffer-2017 的 license_note 是"许可类型待核对"；出版社页面写的是 CC BY 4.0。

## 建议（推断，不是测量）

"LLM 提候选、人审"在这里可行，但要改两处再上：
1. 因果闸门放进代码：按来源的研究设计（入库时就要录入）决定允许的谓词，模型只负责方向。这批数据里这一条决定了关系质量的大半。
2. 对齐单独做一步，用 LLM 从词表里选（或全文召回前 k 个再让 LLM 选），不要用全文 top-1；全文链接器至少要补分数阈值和人群索引。

审阅量（推断，按本次比例外推）：每句模型约提 3.5 个实体、1.3 条关系。43 句里人要删 20 个实体、改 12 个边界、补 4 个；关系在代码闸门下删 7 条、补 2 条。召回高（实体宽松 0.97、关系 0.96），所以审阅主要是删和改，很少要从头标；但每句仍要读全文，因为 13% 的实体提议是多余的。照这个比例，一个审阅者每句约 0.8 处实体修改（36/43）、0.2 处关系修改（9/43），外加对齐确认；词表缺口（57% 的实体无概念）会是比抽取本身更大的工作量。
