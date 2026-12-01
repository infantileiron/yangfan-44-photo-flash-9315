# 闪岸影室·外拍闪光包试闪同批异常

灯光领班接收通道复测与整包留仓清单。

闪岸影室 6 人灯光组每天按箱领用可更换闪光功率包。器材员把充能至同一档位的复测读数交给值班灯光师，再按包和通道分派检查。

- 单项充电时长合规时，电压下降、回电时间和光量仍可能组合异常。
- 出库要区分偶发单通道和同包多通道同时异常。

**上游** 恒档试闪读数与已确认健康的标定记录

**下游** 灯光领班接收通道复测与整包留仓清单。

## 业务接口

| 模块 | 接口 |
|---|---|
| 闪光读数批 | `GET /api/datasets` 查询，`POST /api/datasets` 按内容哈希登记 CSV |
| 扩散异常实算 | `POST /api/runs` 提交异步计算，`GET /api/runs/{id}` 读取状态、结果和指标 |
| 通道分异常分 | `GET /api/domain/flash-dispatch/{run_id}` 提供下游结构化数据，`GET /api/runs/{id}/csv` 导出明细 |
| 领包留仓交接 | `POST /api/runs/{id}/review` 复核签发，`GET /api/runs/{id}/handoff.csv` 导出已签发项目 |
| 试闪判定版本 | `GET /api/judgement/versions` 列出版本与现用版，`GET /api/judgement/state` 读取现用版本 |
| 封存盲测批 | `POST /api/judgement/blind-batches` 登记带验明好坏标签的盲测 CSV，`GET /api/judgement/blind-batches` / `{id}` 查询 |
| 盲测试跑与换版 | `POST /api/judgement/blind-trials` 发起两版同批盲测，`GET /api/judgement/blind-trials` / `{id}` 看裁决，`GET {id}/csv` 导出两版逐条预测，`POST {id}/enable` 按判据启用候选版，`POST {id}/retest` 以当前现用版为基线重测 |
| 审计 | `GET /api/audit` 读取导入、计算、签发、退回、盲测与版本切换记录 |

## 试闪判定换版与封存盲测

换一版试闪判定（当前内置 `judge-v1` 现行版与 `judge-v2` 候选版）必须先走封存盲测，系统把下列业务规则固化为服务端状态机与判据：

1. **封存通道盲测**：盲测批是「封存且已验明好坏」的功率包通道，CSV 在标准八列后追加 `verified`（`好`/`坏`）列，`split` 填 `盲测`。种子数据 `闪岸影室_flash-blind-sealed_2026-12-01.csv` 含 6 个封存包、36 条验明好通道与 6 条验明坏通道。
2. **功率包隔离**：盲测所在功率包（`BL-*`）的**任何读数**都不得参与新旧两版的建图或定线。执行盲测时先按包从建模源（`/api/datasets` 中的建图/校准记录）剔除这些包，再分区建图与分位校准，并做泄漏防御校验。
3. **同一批读数**：两版使用完全相同的盲测行（样本编号与顺序一致），同一 `parameter`（默认 0.95）；各版本自身的定线口径差异（如 v2 的稳健分位裕度）在报告中以 `effective_parameter` 透明披露。
4. **启用判据**：以验明标签统计两版的漏检坏通道数（已知坏但判「可领用」，FN）与误拦好通道数（已知好但判「复试」，FP）。仅当
   - 新版漏检坏通道 `≤` 现行版（没增加），且
   - 新版误拦好通道 `<` 现行版（严格变少）
   
   时 `gate.passed=true`，`POST .../enable` 才会切换现用版本；否则返回 409 并说明未满足的判据，现用版不变。种子批次的固定结果为 v1 漏检 0/误拦 3、v2 漏检 0/误拦 1，判据通过。
5. **并发试跑**：每个试跑单在提交时快照当时的现用版本为基线。启用时在事务内加锁复核「基线 == 当前现用版」：若并发期间现用版已被其他启用动作改变，该试跑单置为 `stale` 并返回 409，需用 `POST .../retest` 以当前现用版为基线重测；一次成功启用会把其他排队/运行/已成功的试跑单统一置为 `stale`。
6. **切换失败回滚**：启用切换在单个数据库事务内完成（状态行锁 + 试跑单行锁 + 审计），判据不满足、基线漂移或任何异常都会回滚，`judgement_state.active_version` 保持原值，即继续使用现用版。
7. **计算单版本钉住**：`POST /api/runs` 在提交瞬间把当前现用版本写入 `runs.judgement_version`；worker 执行时按该快照版本出结果，之后换版不影响已排队/在跑的计算单。运行结果 JSON 的 `judgement_version` 标明所用版本（含请求分位与生效分位），`GET /api/runs/{id}/csv` 与交接 CSV 追加 `judgement_version` 列，`/api/domain/flash-dispatch/{run_id}` 也返回该字段。

盲测写接口（登记批次、发起试跑、启用、重测）允许分析员与复核员调用，观察员只读；所有动作写入审计。

## 模型与输入

**参考近邻图随机游走密度与独立分位校准**

只用健康建模记录估计稳健尺度、带宽和对称近邻图。每条独立校准或待发读数以高斯权重接入参考图，初始接入权和经过两步随机游走后的邻域密度共同形成异常分。待发读数互不改变图或阈值。以独立健康批分位数校准，通道异常只指示复查优先级。

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `sample_id` | 记录编号 | text |
| `split` | 用途 | 建图 / 校准 / 待发 |
| `pack` | 标定或出库包号 | text |
| `channel` | 通道 | text |
| `recycle` | 回电时间秒 | 0.1–6 |
| `drop` | 瞬时压降 V | 0–35 |
| `output` | 相对光量 % | 15–160 |
| `pulse` | 闪光脉宽 μs | 30–3000 |

普通读数批的 `split` 取 `建图` / `校准` / `待发`，且同一功率包只能出现在一种用途。封存盲测批使用同一组八列，但 `split` 固定为 `盲测`，并追加一列：

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `verified` | 封存通道的台架验明结论 | `好` / `坏` |

盲测批中的功率包号（如 `BL-01`）即隔离范围：这些包在任一版本的建图、定线中都被剔除。

运行参数 `quantile` 默认 0.95，范围 0.8–0.99。异常分超过独立校准分位的通道需复试。

数据不足或输入口径不成立时，任务返回 `failed` 及诊断信息。演示使用固定种子；可用数据版本 SHA-256、运行参数与依赖版本复现。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19533/healthz
```

API `http://127.0.0.1:19533`，OpenAPI 入口 `/docs`，数据库端口 `18033`（loopback）。
网关、FastAPI、计算 worker、MySQL 8、Redis 均由 Compose 管理。SQLAlchemy 负责持久化，scikit-learn/NumPy 与 SciPy 用于计算。

默认演示账号的邮箱为 `analyst@demo.local`、`reviewer@demo.local` 和 `viewer@demo.local`，统一密码 `Yangfan-demo-2026`。

| 角色 | 权限 |
|---|---|
| 分析员 `analyst` | 导入 CSV、提交计算、读取结果与导出 |
| 复核员 `reviewer` | 检查业务结果、签发或退回复核 |
| 观察员 `viewer` | 读取数据、计算、交接与审计 |

```bash
curl -fsS http://127.0.0.1:19533/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"analyst@demo.local","password":"Yangfan-demo-2026"}'
```

携带返回的 `token`，以 `Authorization: Bearer <token>` 访问业务接口。

## 演示班次

种子数据 `闪岸影室_flash-dispatch_2026-11-29.csv` 的文件可从数据版本接口导出；封存盲测批 `闪岸影室_flash-blind-sealed_2026-12-01.csv` 在启动播种时一并登记。

1. 导入 闪岸影室_flash-dispatch_2026-11-29.csv，核对参考、校准和待发包号。
2. 运行扩散实算，比较正常通道与同包异常通道。
3. 将指定通道签发给灯光师复试并查看整包条件。
4. `GET /api/judgement/versions` 确认现用版为 `judge-v1`；`GET /api/judgement/blind-batches` 取封存盲测批与种子数据批 ID。
5. `POST /api/judgement/blind-trials`（`candidate_version=judge-v2`、`parameter=0.95`）发起同批盲测，等待 worker 完成后 `GET /api/judgement/blind-trials/{id}` 查看两版混淆计数与 `gate`（种子结果：漏检坏通道 0→0、误拦好通道 3→1，判据通过）。
6. `POST /api/judgement/blind-trials/{id}/enable` 启用 `judge-v2`；此后新提交的计算单结果标注 `judge-v2`，而换版前已提交的计算单仍按 `judge-v1` 出结果。
7. 并发场景下若现用版已变，试跑单返回 `stale`/409，调用 `POST /api/judgement/blind-trials/{id}/retest` 重测；也可在容器内执行 `python -m scripts.blind_check` 离线复核同一裁决。

## 维护

- 在容器内重播 seed，执行 `docker compose exec -T backend python -m scripts.seed_demo`。同内容只登记一次（含封存盲测批）。
- 离线复核盲测裁决：`docker compose exec -T backend python -m scripts.blind_check`。
- 本地开发可安装 `backend/requirements.txt`（测试另装 `backend/requirements-dev.txt`），进入 `backend/` 后为 API 与 worker 设置相同的数据库和 Redis 连接，再分别运行 `uvicorn src.main:app` 和 `python -m src.worker`。
- 测试：在 `backend/` 下执行 `python -m pytest tests/ -q`（用 SQLite 临时库与内存式服务依赖，覆盖判据真值表、包隔离、API 全流程、版本钉单、并发作废/重测与切换回滚）。
- `backend/src/business` 存放数据生成、核心算法和业务交接；`src/business/judgement/` 是判定版本注册表、v2 引擎、盲测编排与启用判据；`models/routes/services` 管理存储、认证、任务、盲测试跑与复核，`scripts/seed_demo.py`、`scripts/blind_check.py` 与 `migrations` 负责初始化和核对。
- `BACKEND_PORT`、`DB_PORT` 控制本机端口，`SEED_DEMO` 控制启动演示数据，`DB_PASSWORD` 和 `JWT_SECRET` 配置连接与签名。部署时使用独立签名密钥及数据库密码，并关闭演示数据。
- `Role`、`Stage`、`TrialStage`、`Decision` 位于 `src/constants/workflow.py`，用于 JWT、运行响应、盲测试跑状态和复核接口。
- 停止本项目用 `docker compose down`，保留数据库与计算产物命名卷。

本项目采用 MIT 许可，详见 LICENSE。
