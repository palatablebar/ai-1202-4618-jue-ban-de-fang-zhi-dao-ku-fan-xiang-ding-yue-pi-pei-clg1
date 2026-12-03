> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 绝版地方志到库反向订阅匹配（`bookwatch`）

面向**特藏图书馆文献采编员**的纯 Python 3.11 标准库后端服务，围绕**读者绝版地方志缺书登记单与新入库编目批次**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**按版权解禁与入库世代触发的精准到馆通知清单**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `request_parser`（古籍年号与地名解析）**：统一旧县名、异体字与刊刻年号并保留原始登记偏移。
- **M2 `arrival_catalog`（新入库编目增量签发）**：隔离缺索书号的入库行，支持乐观锁签发与编目撤回。
- **M3 `copyright_gate`（修复禁借与版权解禁）**：按半开版权解禁窗与特藏修复状态拦截未解禁文献。
- **M4 `reverse_matcher`（反向订阅倒排匹配）**：以新入库文献反向检索读者缺书订阅条件并执行秩融合。
- **M5 `circulation_stats`（品相评级双时点记录）**：读取双时点合规的文献品相与修复评分并提供编目兜底。
- **M6 `alert_prioritizer`（到馆通知优先级编排）**：按登记先后、品相等级与匹配度生成幂等通知队列。
- **M7 `notify_receipt`（通知回执与幂等去重）**：持久化到馆通知回执防止重复触发，编目撤回后作废旧通知。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m bookwatch init-db
PYTHONPATH=src python3 -m bookwatch status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m bookwatch match-arrivals --query "民国松江府志 水利" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m bookwatch demo-dirty

# 3. 启动 HTTP 服务（默认端口 18257）
PYTHONPATH=src python3 -m bookwatch serve --host 0.0.0.0 --port 18257
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18257/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。
