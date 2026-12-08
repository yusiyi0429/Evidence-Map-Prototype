# 抽取标注规范（实验 a：NER、关系抽取、实体对齐）

适用于 `sentences.jsonl` 里的英文句子。金标 `gold.jsonl` 按本规范标注。本规范由 Claude 起草，待本人审阅。
跨度规则参照 CMeEE（实体）和 CMeIE（关系）的做法，按本项目的图谱 schema（`schema/tbox.ttl`、`schema/shapes.ttl`）改写；与它们不同的地方逐条写明。

## 1. 标什么

只标本子领域（HRV、训练、VO2max、人群、HRV 指标及其定义、与这些指标相关的健康状态）里、能做断言主语、宾语或人群的名词短语。

不标：
- 统计量与研究方法：SMD、ES、CI、p 值、I²、random-effects model、meta-analysis、analysis unit、Figure/Table。
- 研究臂：control group、HRV-guided training group 里的 "group"（见 2.3），experimental group。
- 代词和指代：this training method、it、they。
- 生理机制与解剖结构本身：vagus nerve、SA node、baroreceptor、prefrontal cortex。例外：作为被测量的量出现时按 Metric 标，例如 "PNS activity"、"vagal tone"。
- 研究名（Javaloyes_2019）、单位、数值。
- 形容词性的评价（healthy、unhealthy、compromised health 中的形容词用法）。

## 2. 实体类型

| 类型 | 含义 | 例 |
|---|---|---|
| Metric | 人身上可测量的量：生理指标、HRV 指标、体能与运动表现 | HRV、RMSSD、SDNN、HF power、VO2max、resting HR、endurance performance、aerobic fitness |
| Intervention | 为改变结局而有意施加的做法，含对照方案 | HRV-guided training、predefined training、slow, deep breathing、HRV biofeedback |
| Behavior | 个人的习惯性行为，非处方 | evening alcohol、late caffeine（本批句子里没有） |
| State | 人所处的健康或心理状态、疾病、风险结局 | stress、anxiety、mortality、heart attack、health |
| Population | 按特征界定的人群 | endurance athletes、women、healthy individuals、sedentary participants |
| Goal | 干预想达到的目标，只在原文用"为了…/目标是…"这类目的表述时标 | （本批句子里没有） |

### 2.1 跨度（参照 CMeEE，有改动）

1. 最小跨度：保留决定"是哪个东西"的前置修饰语和中心词；去掉限定词、物主、数量词、比较、评价或程度修饰语（higher、lower、greater、increased、optimal、small、total、future）、后置修饰语（介词短语、从句、括号里的统计量）。
   - "Lower RMSSD values" → 去掉 Lower，再按第 2 条去掉 values → `RMSSD`
   - "standing vagal-related HRV indices" → `standing vagal-related HRV indices`（standing 决定测量条件，保留）
   - "daily individual HRV monitoring and training guidance balancing the sympathetic ... system" → `daily individual HRV monitoring and training guidance`（去掉后置分词短语）
2. 泛化中心词：values、value、measurements、measurement、levels、level、scores、score 在去掉后剩下的部分仍是完整指标名时去掉（`SDNN values` → `SDNN`，`24 h SDNN values` → `24 h SDNN`）；剩下的部分不成名时保留（`Time-domain measurements`、`HRV time-domain measurements`）。index/indices 一律保留（`vagal-related HRV indices`、`HRV triangular index`）。
3. 缩写：全称和括号里的缩写各标一个实体，类型相同（`Heart rate variability` 和 `HRV`）。
4. 并列：共享中心词的并列各自成实体，按原文字面切分（"pNN50 and HF power" → `pNN50`、`HF power`；"stress, panic, anxiety, or worry" → 四个 State）。
5. 嵌套：只标最外层（与 CMeEE 不同，CMeEE 允许嵌套）。`HRV-guided training` 里的 HRV 不单独标；`endurance athlete performance` 整体标 Metric，里面的人群不标。例外：物主结构拆开，"the athletes’ VO2max" → `athletes`（Population）和 `VO2max`（Metric）。
6. 研究臂与干预的泛化中心词：group、intervention、trials、sessions 不入跨度（"HRV-guided training group" → `HRV-guided training`，"HRV biofeedback trials" → `HRV biofeedback`）。
7. 偏移：字符偏移以句子字符串为准，左闭右开，Python `str` 下标。
8. 后置修饰语的例外：介词短语是指标名本身的一部分时保留（`aerobic capacity at second ventilatory threshold`、`power in the LF range`、`root mean square of successive differences between normal heartbeats`），干预写成动名词短语时保留到能说清"做什么"为止（`using daily HRV scores for training individualization and prescription`；时长 "over eight weeks" 去掉）。
9. 斜杠并列按原文作一个实体（`RMSSD/SD1`）。省略中心词的并列里只剩形容词的一项不标（"well-trained and high-level athletes" 只标 `high-level athletes`）。
10. 风险结局取结局本身："risk of mortality"、"future heart attack risk" → `mortality`、`heart attack`（State）。

### 2.2 概念对齐（concept_id）

每个实体给 `claims/concepts.yaml` 里的一个 id，或 null（词表没有）。

- 只在"同一个东西"或"提及比概念更窄"时对齐；提及比概念更宽、或只是相关，给 null。
- 词表把 alt_labels 声明为同义词，按同义处理：`aerobic fitness`、`cardiorespiratory fitness` → `metric/vo2max`（alt_labels 有"有氧能力""心肺耐力"）。
- HRV 家族：泛指的 HRV、vagal-related / vagally-mediated HRV、RMSSD，以及 SD1（Shaffer 2017 原文说 RMSSD 与 SD1 相同）→ `metric/hrv-nightly`。测量时段与姿势（standing、24 h、short-term）不阻止对齐，因为词表只有这一个 HRV 概念；这一点本身是词表缺口，见结果。其他具体指标（SDNN、SDANN、pNN50、HF power、LF power、LnHF、RSA）和按域划分的指标族（time-domain measurements）→ null。
- 静息心率：`resting HR`、`standing HR`（静息状态下站立测得）→ `metric/resting-hr`；泛指的 `heart rate`、`HR` → null。
- VO2max：`VO2max`、`maximal oxygen uptake` → `metric/vo2max`。Manresa 2021 的 `maximal aerobic capacity` 是最大功率或速度，原文与 VO2max 分开报告 → null。
- 干预：`HRV-guided training` 及其转述（"using daily HRV scores for training individualization and prescription"、"daily individual HRV monitoring and training guidance"）→ `intervention/hrv-guided-training`。predefined / traditional / standardized prescribed training → null（词表没有对照方案）。
- 人群：`recreationally trained athletes`、`amateur endurance athletes` → `pop/trained-endurance`；`sedentary participants` → `pop/inactive-adult`；`physically active adults` → `pop/adult`。`endurance athletes`（含精英）、`athletes`、`high-level athletes`、`women`、`healthy individuals`、`patients` 类 → null（比词表概念更宽或不同）。

## 3. 关系

### 3.1 谓词

只用 `schema/shapes.ttl` 允许的 8 个谓词：

| 谓词 | 何时用 |
|---|---|
| increases / decreases | 干预或因素使结局升高 / 降低，且来源设计允许因果（见 3.2） |
| noClearEffect | 干预对结局没有明确效果（不显著），且来源设计允许因果 |
| associatedWith | 相关、预测、风险关联；以及来源设计不允许因果时的一切效应陈述 |
| hasThreshold | 指标的数值切点（分级、风险或建议值）；object 为 null，切点写在 quantity |
| recommendedFor | 原文明确建议（should、is recommended）某干预用于某目标 |
| requiresClearance / contraindicatedFor | 需要医学许可 / 禁忌（本批句子里没有） |

每条关系：`subject`、`predicate`、`object`（实体文本；hasThreshold 为 null）、`direction`（效应和关联类：up / down / none；其他 null）、`quantity`（仅 hasThreshold）、`population`（句中出现的人群实体文本，没有则 null）。

### 3.2 因果闸门

`increases`、`decreases`、`noClearEffect` 只在来源是 RCT 或"只纳入 RCT 的元分析"时使用，与 `CausalClaimShape` 一致。本批三篇的设计：

| 来源 | 设计 | 允许因果谓词 |
|---|---|---|
| src/granero-2020 | 系统综述与元分析，原文："Every study included in this review was a randomized controlled trial." | 是 |
| src/manresa-2021 | 系统综述与元分析，纳入 7 个随机试验和 1 个非随机试验（原文 3.2 节） | 否 → associatedWith，direction 写方向（不显著写 none） |
| src/shaffer-2017 | 叙述性综述 | 否 → associatedWith |

副发现：种子断言 clm-0005（Manresa 2021）现在是 `noClearEffect` + `MetaAnalysisOfRCTs`，它的 locator 里写着"含非随机研究则改 associatedWith"。原文证实含 1 个非随机试验。

### 3.3 什么算一条关系

- 两端都必须是本句标出的实体；不跨句、不补全省略的主语（"The amateur level and female subgroup reported better results" 没有干预实体 → 不标关系）。
- 研究发现、结论、带 may 的谨慎结论都标；研究方法、纳入标准、研究问题、未来研究建议、条件句（"if X is superior …"）不标。
- 比较句里只标被测干预 → 结局；对照方案（versus predefined training）只作为实体，不生成关系。
- 测量效度陈述（reflects、indexes、estimates、is an indicator of、is the gold standard for）不标关系：8 个谓词里没有"测量"。
- 定义与等同（is identical to、is defined as）不标关系。
- 相关、预测（is correlated with、is linked to、predict）→ associatedWith。associatedWith 评分时不分主宾顺序。
- 宽泛结局加括号或 "in terms of" 指明具体指标（"performance (VO2max)"、"performance in terms of VO2max"）：两者都标实体，关系的宾语只取具体指标。
- 人群差异（women had lower SDNN than men）不标关系：没有合适的谓词，这类内容应进人群分层阈值。
- 一句里同一阈值有多段（"below 50 ms … 50–100 ms … above 100 ms"）各标一条 hasThreshold。

## 4. 已知的模糊点

- Manresa 的不显著结果按闸门写成 associatedWith + direction none，语义上别扭（"无明确关联"），但 schema 没有给非随机来源的"无效应"谓词。
- 词表的 `metric/hrv-nightly` 定义是夜间 RMSSD；本规范把站立、晨测、24 h 的 HRV 也对齐到它，评分时这算"对"，但入图前要拆概念。
- 人群对齐按"同一或更窄"从严，`endurance athletes` 给 null；换成从宽规则，人群对齐的数字会变。
