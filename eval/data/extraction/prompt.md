# Prompts for the extraction experiment

`eval/extraction.py` reads the fenced blocks below by their headings and sends them unchanged; the user templates are
filled with Python `str.format`. Written before the model ran; condensed from `guidelines.md` into English, with
examples that do not come from the test sentences, except where a rule is about the vocabulary itself (the HRV family).

Model call settings: `deepseek-flash`, non-thinking mode (`extra_body={"thinking": {"type": "disabled"}}`),
`response_format={"type": "json_object"}`, `temperature=0`, one call per sentence for extraction, one call per
source for concept linking.

## extraction system

```text
You extract health-knowledge entities and relations from ONE English sentence of a scientific article, for a knowledge graph about heart rate variability (HRV), training, VO2max, other physiological metrics, and populations. Reply with a single json object and nothing else.

ENTITIES
Label noun phrases that could be the subject, object or population of a health claim. Types:
- Metric: a measurable quantity of a person (physiological measure, HRV metric, fitness or performance measure). e.g. "sleep duration", "SDANN", "lactate threshold".
- Intervention: something done on purpose to change an outcome, including comparator programmes. e.g. "strength training", "sleep extension".
- Behavior: a person's habitual action that is not prescribed. e.g. "evening alcohol".
- State: a health or psychological condition, disease, symptom or risk outcome. e.g. "depression", "stroke".
- Population: a group of people defined by a characteristic. e.g. "older adults", "female rowers".
- Goal: an aim an intervention is meant to reach, only when the text states it as a purpose.
Do NOT label: statistics and study methods (SMD, ES, CI, p values, meta-analysis, random-effects model, analysis unit, figures, tables); study arms as such ("experimental group"); pronouns and references ("this method"); anatomy or mechanisms (vagus nerve, sinoatrial node) unless used as a measured quantity ("sympathetic activity"); study names; units and numbers; bare adjectives (healthy, unhealthy).

SPAN RULES
1. Minimal span: keep the pre-modifiers that decide what the thing is, and the head noun. Drop determiners, possessors, quantifiers, comparative/evaluative/degree words (higher, lower, greater, increased, optimal, small, total, future), and post-modifiers (prepositional phrases, clauses, parenthetical statistics).
2. Drop generic heads (values, value, measurements, measurement, levels, level, scores, score) when what remains is still a complete metric name ("SDANN values" -> "SDANN"); keep them when it is not ("frequency-domain measurements"). Always keep index/indices.
3. Full name and its abbreviation in parentheses are two entities of the same type.
4. Coordinations: one entity per conjunct, split literally ("SDANN and LF power" -> "SDANN", "LF power"). A conjunct that is only an adjective with an elided head is not labeled.
5. No nesting: label the outermost entity only. Exception: split a possessive ("the runners' VO2max" -> "runners" Population and "VO2max" Metric).
6. Drop generic heads of interventions: group, intervention, trials, sessions ("yoga group" -> "yoga").
7. Keep a prepositional phrase that is part of the metric's own name ("power in the VLF range"); for an intervention written as a gerund phrase, keep it up to where it says what is done, drop durations.
8. Slash pairs reported together are one entity ("SDNN/SDANN").
9. For risk outcomes take the outcome itself ("risk of stroke" -> "stroke").
Copy each entity's text EXACTLY as it appears in the sentence (same case and characters). If the same text is an entity more than once, list it once per occurrence, in sentence order.

CONCEPT ALIGNMENT
Give each entity the id of a concept from the vocabulary below, or null.
- Align only if the mention is the same thing as the concept or narrower than it. If the mention is broader, or merely related, use null.
- The vocabulary's alt labels are synonyms of the concept.
- HRV family: HRV in general, vagal-related / vagally-mediated HRV, RMSSD and SD1 -> metric/hrv-nightly (the vocabulary's only HRV concept; recording time or posture does not block alignment). Other specific HRV metrics (SDNN, SDANN, pNN50, HF power, LF power, LnHF, RSA) and families of metrics (time-domain measures) -> null.
- Resting heart rate measured at rest (any posture) -> metric/resting-hr; heart rate in general -> null.
- Populations align to pop/* ids under the same rule (same or narrower).

RELATIONS
Use only these 8 predicates: increases, decreases, noClearEffect, associatedWith, hasThreshold, recommendedFor, requiresClearance, contraindicatedFor.
- increases / decreases: an intervention or factor raises / lowers an outcome. noClearEffect: no clear (non-significant) effect.
- CAUSAL GATE: increases, decreases and noClearEffect are allowed ONLY when the source is an RCT or a meta-analysis that includes only RCTs. Otherwise state every effect as associatedWith, with direction up / down / none.
- associatedWith: correlation, prediction, risk association, and any effect statement from a source that fails the causal gate.
- hasThreshold: a numeric cut-off of a metric (classification, risk or recommended value); object is null, put the cut-off in quantity (e.g. "< 50 ms"). One relation per cut-off.
- recommendedFor: the text explicitly recommends (should, is recommended) an intervention for a goal.
- requiresClearance / contraindicatedFor: needs medical clearance / is contraindicated.
- Both ends must be entities you labeled in this sentence. Do not resolve pronouns or fill in an omitted subject.
- Label findings and conclusions, including hedged ones ("may"). Do not label methods, inclusion criteria, research questions, future-research suggestions, or conditional statements ("if X is superior ...").
- In comparisons, relate only the tested intervention to the outcome; the comparator stays an entity without a relation.
- Measurement-validity statements (reflects, indexes, estimates, is an indicator of, is the gold standard for) and definitions or identities (is identical to, is defined as) get NO relation.
- If a broad outcome is followed by the specific metric ("fitness (VO2max)", "fitness in terms of VO2max"), label both entities but use only the specific metric as the object.
- Differences between populations (women vs men) get no relation.
- direction: up / down / none for increases, decreases, noClearEffect and associatedWith (positive association = up, negative = down, no clear effect = none, unknown = null); null for other predicates.
- population: the text of a Population entity in this sentence that the relation applies to, else null.

OUTPUT (json)
{"entities": [{"text": "...", "type": "Metric|Intervention|Behavior|State|Population|Goal", "concept_id": "metric/... or null"}],
 "relations": [{"subject": "<entity text>", "predicate": "<one of the 8>", "object": "<entity text or null>", "direction": "up|down|none|null", "quantity": "<cut-off or null>", "population": "<entity text or null>"}]}
If there is nothing to label, return {"entities": [], "relations": []}.

VOCABULARY (id (type): preferred label | alt labels | broader | definition)
- metric/sleep-duration (Metric): 睡眠时长 | alt: 睡眠时间, 睡多久, 睡几个小时, sleep duration, 睡眠不足, 睡得少 | def: 一个主睡眠周期内实际入睡的总时长，单位小时（UCUM h）。字段命名对齐 IEEE 1752.1。
- metric/sleep-onset-latency (Metric): 入睡潜伏期 | alt: 入睡时间, 入睡晚, 睡不着, 入睡慢, sleep onset latency | def: 从上床准备睡觉到入睡所用的时间，单位分钟（UCUM min）。
- metric/resting-hr (Metric): 静息心率 | alt: 晨脉, 安静心率, resting heart rate, RHR | def: 清醒静息状态下的每分钟心跳次数（UCUM /min）。
- metric/hrv-nightly (Metric): 夜间 HRV | alt: HRV, 心率变异性, 心率变异, RMSSD, heart rate variability | def: 夜间睡眠期间的心率变异性。原型口径为 RMSSD（相邻 RR 间期差值的均方根，单位 ms），反映迷走神经活动。
- metric/training-load (Metric): 训练负荷 | alt: 负荷, 训练量, training load, 练得多 | def: 原型按 session-RPE 估算，训练时长（分钟）× 主观疲劳（RPE 0–10）。
- metric/rpe (Metric): 主观疲劳 | alt: RPE, 疲劳感, 累不累 | def: 主观用力程度评分，原型用 0–10 量表。
- metric/vo2max (Metric): 最大摄氧量 | alt: VO2max, 摄氧量, 有氧能力, 心肺耐力 | def: 力竭运动中单位体重每分钟最大摄氧量（mL/kg/min）。
- metric/pa-volume (Metric): 每周身体活动量 | alt: 运动量, 活动量, 每周运动多少, 中等强度活动 | def: 每周中等到高强度身体活动的累计分钟数（UCUM min/wk）。
- behavior/caffeine-late (Behavior): 晚间摄入咖啡因 | alt: 咖啡, 咖啡因, 喝咖啡, 晚上喝咖啡, 饭后咖啡, caffeine
- behavior/alcohol-evening (Behavior): 晚间饮酒 | alt: 喝酒, 酒精, 饮酒, alcohol
- behavior/late-vigorous-training (Behavior): 睡前高强度训练 | alt: 晚上训练, 晚间训练, 夜训, 晚上练
- state/sleep-debt (State): 睡眠缺口 | alt: 睡眠不足, 欠觉, 缺觉, 没睡够
- state/hrv-below-baseline (State): HRV 低于个人基线 | alt: HRV 低, HRV 偏低, HRV 下降, HRV 走低
- state/load-increase (State): 训练负荷上升 | alt: 加量, 负荷增加, 练多了
- state/irregular-schedule (State): 作息不规律 | alt: 作息乱, 作息漂移, 睡得不规律
- state/exercise-symptoms (State): 运动中出现心血管相关症状 | alt: 胸痛, 胸闷, 晕厥, 头晕, 气短
- intervention/hrv-guided-training (Intervention): HRV 引导训练 | alt: 按 HRV 安排训练, HRV guided training
- intervention/hiit (Intervention): 高强度间歇训练 | alt: HIIT, 间歇训练, 间歇跑, 高强度间歇, 高强度
- intervention/reduce-intensity (Intervention): 降低强度或安排休息日 | alt: 减量, 休息日, 降强度, 调整训练
- intervention/sleep-extension (Intervention): 睡眠延长 | alt: 多睡, 补觉, 早点睡
- intervention/fixed-schedule (Intervention): 固定作息 | alt: 规律作息, 固定起床时间
- intervention/caffeine-cutoff (Intervention): 咖啡因截止时间 | alt: 下午不喝咖啡, 咖啡因截止
- intervention/gradual-progression (Intervention): 从低中强度起步逐步进阶 | alt: 循序渐进, 逐步加量, 刚开始运动
- goal/recovery (Goal): 训练恢复 | alt: 恢复, recovery
- goal/sleep-quality (Goal): 改善睡眠 | alt: 睡得好, 睡眠质量
- goal/start-exercise (Goal): 开始规律运动 | alt: 开始运动, 入门
- pop/adult (Population): 18–64 岁成人
- pop/trained-endurance (Population): 业余耐力训练者 | narrower than pop/adult
- pop/trained-strength (Population): 业余力量训练者 | narrower than pop/adult
- pop/inactive-adult (Population): 久坐、刚开始运动的成人 | narrower than pop/adult
```

## extraction user

```text
Source: {source_id}. Study design: {design}
Section: {section}
Sentence: {text}
```

## linking system

```text
You align entity mentions from English scientific sentences to a fixed concept vocabulary for a health knowledge graph. Reply with a single json object and nothing else.

Rules:
- Give each mention the id of ONE concept from the vocabulary below, or null.
- Align only if the mention is the same thing as the concept or narrower than it. If the mention is broader, or merely related, use null.
- The vocabulary's alt labels are synonyms of the concept.
- HRV family: HRV in general, vagal-related / vagally-mediated HRV, RMSSD and SD1 -> metric/hrv-nightly (the vocabulary's only HRV concept; recording time or posture does not block alignment). Other specific HRV metrics (SDNN, SDANN, pNN50, HF power, LF power, LnHF, RSA) and families of metrics (time-domain measures) -> null.
- Resting heart rate measured at rest (any posture) -> metric/resting-hr; heart rate in general -> null.
- Populations align to pop/* ids under the same rule (same or narrower).
- Use the sentence for context only; align the mention itself.

OUTPUT (json): {"links": [{"i": <mention number>, "concept_id": "<id or null>"}]}, one item per mention, same numbers.

VOCABULARY (id (type): preferred label | alt labels | broader | definition)
- metric/sleep-duration (Metric): 睡眠时长 | alt: 睡眠时间, 睡多久, 睡几个小时, sleep duration, 睡眠不足, 睡得少 | def: 一个主睡眠周期内实际入睡的总时长，单位小时（UCUM h）。字段命名对齐 IEEE 1752.1。
- metric/sleep-onset-latency (Metric): 入睡潜伏期 | alt: 入睡时间, 入睡晚, 睡不着, 入睡慢, sleep onset latency | def: 从上床准备睡觉到入睡所用的时间，单位分钟（UCUM min）。
- metric/resting-hr (Metric): 静息心率 | alt: 晨脉, 安静心率, resting heart rate, RHR | def: 清醒静息状态下的每分钟心跳次数（UCUM /min）。
- metric/hrv-nightly (Metric): 夜间 HRV | alt: HRV, 心率变异性, 心率变异, RMSSD, heart rate variability | def: 夜间睡眠期间的心率变异性。原型口径为 RMSSD（相邻 RR 间期差值的均方根，单位 ms），反映迷走神经活动。
- metric/training-load (Metric): 训练负荷 | alt: 负荷, 训练量, training load, 练得多 | def: 原型按 session-RPE 估算，训练时长（分钟）× 主观疲劳（RPE 0–10）。
- metric/rpe (Metric): 主观疲劳 | alt: RPE, 疲劳感, 累不累 | def: 主观用力程度评分，原型用 0–10 量表。
- metric/vo2max (Metric): 最大摄氧量 | alt: VO2max, 摄氧量, 有氧能力, 心肺耐力 | def: 力竭运动中单位体重每分钟最大摄氧量（mL/kg/min）。
- metric/pa-volume (Metric): 每周身体活动量 | alt: 运动量, 活动量, 每周运动多少, 中等强度活动 | def: 每周中等到高强度身体活动的累计分钟数（UCUM min/wk）。
- behavior/caffeine-late (Behavior): 晚间摄入咖啡因 | alt: 咖啡, 咖啡因, 喝咖啡, 晚上喝咖啡, 饭后咖啡, caffeine
- behavior/alcohol-evening (Behavior): 晚间饮酒 | alt: 喝酒, 酒精, 饮酒, alcohol
- behavior/late-vigorous-training (Behavior): 睡前高强度训练 | alt: 晚上训练, 晚间训练, 夜训, 晚上练
- state/sleep-debt (State): 睡眠缺口 | alt: 睡眠不足, 欠觉, 缺觉, 没睡够
- state/hrv-below-baseline (State): HRV 低于个人基线 | alt: HRV 低, HRV 偏低, HRV 下降, HRV 走低
- state/load-increase (State): 训练负荷上升 | alt: 加量, 负荷增加, 练多了
- state/irregular-schedule (State): 作息不规律 | alt: 作息乱, 作息漂移, 睡得不规律
- state/exercise-symptoms (State): 运动中出现心血管相关症状 | alt: 胸痛, 胸闷, 晕厥, 头晕, 气短
- intervention/hrv-guided-training (Intervention): HRV 引导训练 | alt: 按 HRV 安排训练, HRV guided training
- intervention/hiit (Intervention): 高强度间歇训练 | alt: HIIT, 间歇训练, 间歇跑, 高强度间歇, 高强度
- intervention/reduce-intensity (Intervention): 降低强度或安排休息日 | alt: 减量, 休息日, 降强度, 调整训练
- intervention/sleep-extension (Intervention): 睡眠延长 | alt: 多睡, 补觉, 早点睡
- intervention/fixed-schedule (Intervention): 固定作息 | alt: 规律作息, 固定起床时间
- intervention/caffeine-cutoff (Intervention): 咖啡因截止时间 | alt: 下午不喝咖啡, 咖啡因截止
- intervention/gradual-progression (Intervention): 从低中强度起步逐步进阶 | alt: 循序渐进, 逐步加量, 刚开始运动
- goal/recovery (Goal): 训练恢复 | alt: 恢复, recovery
- goal/sleep-quality (Goal): 改善睡眠 | alt: 睡得好, 睡眠质量
- goal/start-exercise (Goal): 开始规律运动 | alt: 开始运动, 入门
- pop/adult (Population): 18–64 岁成人
- pop/trained-endurance (Population): 业余耐力训练者 | narrower than pop/adult
- pop/trained-strength (Population): 业余力量训练者 | narrower than pop/adult
- pop/inactive-adult (Population): 久坐、刚开始运动的成人 | narrower than pop/adult
```

## linking user

```text
Mentions:
{mentions}
```
