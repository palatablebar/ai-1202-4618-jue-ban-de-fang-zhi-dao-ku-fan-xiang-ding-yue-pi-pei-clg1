# 绝版地方志到库反向订阅匹配架构与工程深度登记

- **所属领域**：AI/ML — 搜索与推荐（反向检索订阅匹配与解禁通知）
- **服务角色**：面向特藏图书馆文献采编员，承接读者绝版地方志缺书登记单与新入库编目批次并输出按版权解禁与入库世代触发的精准到馆通知清单
- **运行依赖**：Python 3.11 纯标准库（零第三方依赖），持久化基于 SQLite WAL 与原子 JSON 导出
- **跨模块版本传播**：词典（lexicon）、目录（catalog）、限制/授权（restriction）、遥测（telemetry）四维世代号经 SQLite 台账单调推进，并在回执核验与反馈提交时严格校对

## 功能模块

| 编号 | 模块名称 | 职责摘要 | 核心文件 | 验证测试 |
| --- | --- | --- | --- | --- |
| M1 | 古籍年号与地名解析 | 统一旧县名、异体字与刊刻年号并保留原始登记偏移。 | `src/bookwatch/request_parser/contracts.py`, `src/bookwatch/request_parser/era_aliases.py`, `src/bookwatch/request_parser/service.py` | `tests/test_request_parser.py` |
| M2 | 新入库编目增量签发 | 隔离缺索书号的入库行，支持乐观锁签发与编目撤回。 | `src/bookwatch/arrival_catalog/contracts.py`, `src/bookwatch/arrival_catalog/accession_delta.py`, `src/bookwatch/arrival_catalog/service.py` | `tests/test_arrival_catalog.py` |
| M3 | 修复禁借与版权解禁 | 按半开版权解禁窗与特藏修复状态拦截未解禁文献。 | `src/bookwatch/copyright_gate/contracts.py`, `src/bookwatch/copyright_gate/embargo_rules.py`, `src/bookwatch/copyright_gate/service.py` | `tests/test_copyright_gate.py` |
| M4 | 反向订阅倒排匹配 | 以新入库文献反向检索读者缺书订阅条件并执行秩融合。 | `src/bookwatch/reverse_matcher/contracts.py`, `src/bookwatch/reverse_matcher/watch_index.py`, `src/bookwatch/reverse_matcher/service.py` | `tests/test_reverse_matcher.py` |
| M5 | 品相评级双时点记录 | 读取双时点合规的文献品相与修复评分并提供编目兜底。 | `src/bookwatch/circulation_stats/contracts.py`, `src/bookwatch/circulation_stats/condition_feed.py`, `src/bookwatch/circulation_stats/service.py` | `tests/test_circulation_stats.py` |
| M6 | 到馆通知优先级编排 | 按登记先后、品相等级与匹配度生成幂等通知队列。 | `src/bookwatch/alert_prioritizer/contracts.py`, `src/bookwatch/alert_prioritizer/notify_rank.py`, `src/bookwatch/alert_prioritizer/service.py` | `tests/test_alert_prioritizer.py` |
| M7 | 通知回执与幂等去重 | 持久化到馆通知回执防止重复触发，编目撤回后作废旧通知。 | `src/bookwatch/notify_receipt/contracts.py`, `src/bookwatch/notify_receipt/alert_ledger.py`, `src/bookwatch/notify_receipt/service.py` | `tests/test_notify_receipt.py` |

## 深度陷阱登记表

| 陷阱编号 | 业务边界与故障场景 | 处理位置 | 验证测试 |
| --- | --- | --- | --- |
| TRAP-19 | 禁售与授权有效窗口严格按左闭右开 [start, end) 判定，起止边界不误放也不误杀 | `src/bookwatch/copyright_gate/embargo_rules.py` | `tests/test_copyright_gate.py::TestGazetteerVolRestriction::test_half_open_window_boundary` |
| TRAP-22 | 词典同义等价组按对称关系归并，并对生效窗口重叠且映射冲突的规则发出告警 | `src/bookwatch/request_parser/era_aliases.py` | `tests/test_request_parser.py::TestGazetteerVolLexicon::test_equivalence_and_overlap_detection` |
| TRAP-23 | 目录发布与回滚校验预期世代号（乐观锁），冲突返回冲突异常，回滚时世代继续单调递增 | `src/bookwatch/arrival_catalog/service.py` | `tests/test_arrival_catalog.py::TestGazetteerVolCatalog::test_optimistic_lock_and_monotonic_restore` |
| TRAP-26 | 回执与审计快照经临时文件刷盘后原子替换写入，服务重启后可完整回读状态 | `src/bookwatch/notify_receipt/alert_ledger.py` | `tests/test_notify_receipt.py::TestGazetteerVolAudit::test_atomic_receipt_export_and_reload` |
| TRAP-35 | 回执绑定词典/目录/限制/遥测四维世代摘要，任一上游变更后沿用旧回执立即拦截 | `src/bookwatch/notify_receipt/service.py` | `tests/test_notify_receipt.py::TestGazetteerVolAudit::test_stale_receipt_rejected_after_mutation` |
| TRAP-42 | 结合词条倒排与代码编码双路召回并采用倒数秩融合（RRF）生成稳定候选集 | `src/bookwatch/reverse_matcher/watch_index.py` | `tests/test_reverse_matcher.py::TestGazetteerVolRecall::test_dual_channel_rrf_fusion` |
| TRAP-43 | 禁售/停权规则独立于目录快照持久化，目录回滚至旧世代后不会复活已禁售项 | `src/bookwatch/copyright_gate/service.py` | `tests/test_copyright_gate.py::TestGazetteerVolRestriction::test_restriction_survives_catalog_restore` |
| TRAP-45 | 严格匹配无命中时按预设层级记录放宽轨迹或返回明确零结果/拒答状态码 | `src/bookwatch/reverse_matcher/watch_index.py` | `tests/test_reverse_matcher.py::TestGazetteerVolRecall::test_zero_result_or_relaxation_trace` |
| TRAP-50 | 监测实验分组流量配比偏斜（SRM）及异常失败率，超阈值立即触发护栏告警与熔断 | `src/bookwatch/circulation_stats/condition_feed.py` | `tests/test_circulation_stats.py::TestGazetteerVolTelemetry::test_srm_guardrail_breach_detection` |
| TRAP-53 | 上游词典、目录、禁售或遥测任一变更均推进对应世代位并向回执与审计模块实时传播 | `src/bookwatch/notify_receipt/service.py` | `tests/test_notify_receipt.py::TestGazetteerVolAudit::test_edition_vector_propagation` |
| TRAP-54 | 脏查询、空白字符或过期凭据进入请求链时优雅退化并返回清晰可观测状态，不崩溃 | `src/bookwatch/request_parser/service.py` | `tests/test_request_parser.py::TestGazetteerVolLexicon::test_dirty_query_graceful_degradation` |
| TRAP-55 | 复检未到的卷册只能用编目品相临时占位，且必须排满实测卷册后才可补足剩余名额，不得挤掉已有实测 | `src/bookwatch/alert_prioritizer/notify_rank.py` | `tests/test_alert_prioritizer.py::TestGazetteerVolRanker::test_measured_signals_reserved_before_catalog_fallback` |
| TRAP-56 | 采样或入账晚于查询时刻的复检读数不得参与当次排序；查询时刻已采样、事后补录的读数才可在复检中重放 | `src/bookwatch/circulation_stats/condition_feed.py` | `tests/test_circulation_stats.py::TestGazetteerVolTelemetry::test_recheck_admits_sampled_before_query_even_if_ingested_late` |
| TRAP-57 | 禁借卷册不进入可借卷册的特征标准化口径，其品相变化不得影响可借卷册的排序分与顺位 | `src/bookwatch/circulation_stats/service.py` | `tests/test_alert_prioritizer.py::TestGazetteerVolRanker::test_blocked_volume_signal_change_keeps_visible_order` |
| TRAP-58 | 回执复检以签发时查询参数与评估时刻重跑，仅当通知名单或顺位变化时才失效；仅品相分数漂移不失效 | `src/bookwatch/notify_receipt/service.py` | `tests/test_notify_receipt.py::TestGazetteerVolAudit::test_recheck_unchanged_receipt_stays_valid` |
