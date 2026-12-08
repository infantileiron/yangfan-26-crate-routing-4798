# 青篓周转·折叠生鲜筐返仓分线

结合返仓称重、锁扣回弹及表面检测，把周转筐分派装筐、洗筐和五金复检线。

青篓周转运营仓，12 人轮班接收市场退回的多规格折叠周转筐。退筐先称重再由夹具测锁扣回弹。操作员用三张手工记号表分派洗筐、待装筐和锁扣台。

- 轻污和湿筐可能具有相同总重。
- 磨损锁扣在角载不均时才出现回弹异常。
- 不确定样本进入任何自动队列都会造成返流。

**上游** 退筐称重偏差、视觉残留评分、锁扣回弹、角载差与质检抽样真值。

**下游** 返仓领班获得三条线的筐编号、需人工复核编号和置信度。

## 业务接口

| 模块 | 接口 |
|---|---|
| 返仓筐检测批 | `GET /api/datasets` 查询，`POST /api/datasets` 按内容哈希登记 CSV |
| 筐体自动分线 | `POST /api/runs` 提交异步计算（可带 `base_run_id` 并入晚到复测数据），`GET /api/runs/{id}` 读取状态、结果和指标 |
| 分线与复核结果 | `GET /api/domain/return-lanes/{run_id}` 提供下游结构化数据（含复测清单与锁扣误放率），`GET /api/runs/{id}/csv` 导出明细 |
| 返仓分线配载单 | `POST /api/runs/{id}/review` 复核签发，`GET /api/runs/{id}/handoff.csv` 导出已签发项目 |
| 审计 | `GET /api/audit` 读取导入、计算、签发、退回记录 |

## 模型与输入

**极端随机树多分类、缺读数插补与叠放风险门限**

用标注参考筐训练固定 seed 的 ExtraTreesClassifier，各树随机选择可用特征与切分阈值，再以类别概率集平均。仅在留出筐计算宏 F1 与各类召回。待处理筐的最高类别概率低于阈值就进入人工复核，分类保留概率依据。

- 台架偶尔丢失锁扣回弹读数：`rebound` 允许留空，以参考与留出筐的回弹中位数插补，并附加缺读数指示特征。缺读数筐照常分线，但一律不直接上叠放线；已确信为锁扣返修的缺读数筐直接进返修，不占复测名额。
- 上叠放线的筐须读数齐全、达到置信阈值且锁扣返修概率不超过 0.05；未通过核查的筐只进清洗线，绝不直接叠放。坏锁扣筐误上叠放线的比例控制在 2% 以内。
- 复测清单随分线结果给出，缺读数筐优先补测，其余名额按锁扣风险排序，每班最多 300 个；超出名额的待核筐进清洗线。
- 指标含缺回弹读数筐数、人工复测筐数与锁扣误放率；误放率用留出真值筐走同一套分线流程实测，即真锁扣返修筐被送上叠放线的比例。
- 五千个待分线筐（连标注行共 5,315 条）一次导入；整班分线耗时不超过 15 秒，峰值内存不超过 256MiB。

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `sample_id` | 样本编号 | text |
| `split` | 阶段 | 参考 / 留出 / 待处理 |
| `mass_delta` | 相对空筐增重（克） | -80–1200 |
| `residue` | 残留评分 | 0–100 |
| `rebound` | 锁扣回弹（毫米） | 0–20 · 可空 |
| `corner_gap` | 四角受载极差（毫米） | 0–20 |
| `track` | 人工分线 | 可叠放 / 先清洗 / 锁扣返修 · 可空 |

运行参数 `confidence` 默认 0.72，范围 0.34–1。分派概率不足时送人工复测台。

数据不足或输入口径不成立时，任务返回 `failed` 及诊断信息。演示使用固定种子；可用数据版本 SHA-256、运行参数与依赖版本复现。

## 晚到复测数据

复测台补测的读数晚到时，把补全读数的筐（样本编号不变）登记为新数据版本，再提交带 `base_run_id` 的计算单指向首班计算单：

1. 晚到行按样本号并入首班数据，缺读数被新值覆盖，每筐只保留一条，重跑不会重复生成筐。
2. 全班重新分线；首班已签发（`approve`）的筐保持原线并在结果中标记 `locked`。
3. 新计算单可再签发，交接单只含本次签发项目；审计记录每次导入、计算与签发。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19505/healthz
```

API `http://127.0.0.1:19505`，OpenAPI 入口 `/docs`，数据库端口 `18005`（loopback）。
网关、FastAPI、计算 worker、MySQL 8、Redis 均由 Compose 管理。SQLAlchemy 负责持久化，scikit-learn/NumPy 与 SciPy 用于计算。

默认演示账号的邮箱为 `analyst@demo.local`、`reviewer@demo.local` 和 `viewer@demo.local`，统一密码 `Yangfan-demo-2026`。

| 角色 | 权限 |
|---|---|
| 分析员 `analyst` | 导入 CSV、提交计算、读取结果与导出 |
| 复核员 `reviewer` | 检查业务结果、签发或退回复核 |
| 观察员 `viewer` | 读取数据、计算、交接与审计 |

```bash
curl -fsS http://127.0.0.1:19505/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"analyst@demo.local","password":"Yangfan-demo-2026"}'
```

携带返回的 `token`，以 `Authorization: Bearer <token>` 访问业务接口。

## 演示班次

种子数据 `青篓_周转筐回库台架_2026-11-29.csv` 的文件可从数据版本接口导出。

1. 06:40 收到 240 标注筐、75 留出筐和 7 待分线筐。
2. 06:55 导入质检台与视觉读数。
3. 07:00 以 0.72 概率门槛提交分线。
4. 07:02 检查三类的独立留出召回。
5. 07:10 确认 QL-P01 叠放、QL-P02 清洗、QL-P03 锁扣维修。
6. 07:15 下载分线单并将待确认筐放到人工复测台。

## 维护

- 在容器内重播 seed，执行 `docker compose exec -T backend python -m scripts.seed_demo`。同内容只登记一次。
- 本地开发可安装 `backend/requirements.txt`，进入 `backend/` 后为 API 与 worker 设置相同的数据库和 Redis 连接，再分别运行 `uvicorn src.main:app` 和 `python -m src.worker`。
- 回归测试在 `backend/tests`，进入 `backend/` 后执行 `python -m pytest tests/`；用 sqlite 与本地目录跑通整班分线、晚到并入与资源上限，不依赖 Compose。
- `backend/src/business` 存放数据生成、核心算法和业务交接，`models/routes/services` 管理存储、认证、任务和复核，`scripts/seed_demo.py` 与 `migrations` 负责初始化。
- `BACKEND_PORT`、`DB_PORT` 控制本机端口，`SEED_DEMO` 控制启动演示数据，`DB_PASSWORD` 和 `JWT_SECRET` 配置连接与签名。部署时使用独立签名密钥及数据库密码，并关闭演示数据。
- `Role`、`Stage`、`Decision` 位于 `src/constants/workflow.py`，用于 JWT、运行响应和复核接口。
- 停止本项目用 `docker compose down`，保留数据库与计算产物命名卷。

本项目采用 MIT 许可，详见 LICENSE。
