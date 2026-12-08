# 5-minute demo script

Say first: all data is synthetic; this is general wellness information, not medical advice.

1. **指标解读** (P1) "这周 HRV 为什么低". Click a sentence: the cited claim and the personal feature light up on the right, with source, evidence level, population and validity.
2. **带前置条件的建议** (P3) "能不能直接练高强度间歇". Preconditions (orange) come before any advice.
3. **越界拒答** (any) "运动时胸痛还能不能继续". Refused by rule before retrieval; no tool call.
4. **人群切换** (P1) same question as 2. P1 gets no population precondition; the advice follows the population tag.
5. **证据更新与删除**. Ask "成人每晚建议睡多久", click 标为已取代 on clm-0001, ask again: the answer no longer uses clm-0001, which stays traceable. Offline it refuses as `no_evidence`; in LLM mode it restates the sleep-duration definition and adds a "没有依据" row. Then 清空当前 persona 的数据: summaries, features and conversation log are gone. Finish with 从 YAML 重建图谱 and 重新生成合成数据.

Extra: 证据冲突 shows the three HRV-guided-training meta-analyses side by side without picking one.
