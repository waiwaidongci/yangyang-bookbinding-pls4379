# 手工装订封面板样块选配

梧岫装订工作室的四人封面配板组的纯后端工作流。每批纸板先测含水、回直、翘曲和板厚，再试糊选封面。单按硬度选板会漏过合页回弹，按全部六项逐板挑选费时，同批取样也会虚高留出效果。交接按整批纸板留出验证的低维轴、两项典型装订结果及按样册格式安排的试装切样单。

## 本机启动

```bash
cp .env.example .env
python3 -c 'import pathlib,secrets; p=pathlib.Path(".env"); s=p.read_text(); p.write_text(s.replace("replace-with-a-random-string-of-32-or-more-characters",secrets.token_hex(32))); p.chmod(0o600)'
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18303/healthz
curl --fail http://127.0.0.1:18303/api/workflow
```

直接访问 API 使用端口 19303，通过网关使用 18303，PostgreSQL 映射至 17803。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `wuxiu-board-coupon-c18.json` 的合成观测及三种角色。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-bookbinding-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/cover-board-coupons` 定位 `wuxiu-board-coupon-c18.json`。自有批次通过 `POST /api/cover-board-coupons` 以名称和 JSON 行导入。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。该结果的 `handoff.review_ids` 列出待复核项。
5. 审核员检查 偏最小二乘降维（PLS） 指标 `holdout_gap_mae_mm`。门槛为 ≤ 0.70，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18303/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-bookbinding-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 容量约束交接

审批通过后，`GET /api/runs/{id}/release/cover-board-coupons?capacity=5` 生成本班次计划。
容量接受 0–500 的整数。容量为 0 时交接项为空，同时保留本批的需求摘要。下游可用返回的输入 SHA-256 定位源批次。

纸板样块的六项量测与试装本的封面缝隙、合页反弹配对。以每个有多个批次的供应点的部分整批纸板为留出，PLS 在其他批次对纸板量测和两个试装指标做标准化与降维。载荷矩阵与样块低维得分供比较；发布检查完全留出的纸板批次平均缝隙绝对误差。两项试装指标任一恒定、组件数超过可用秩或没有足够训练和验证样板时打回。训练量程外和试装预测超界的板需要复测。

容量是本班可组装的封面样本数。平贴相册、口袋本、精装硬封面轮流取一块，分别按可接受缝隙、合页反弹和最小板厚决定条件。满足条件者按三项归一化裕度中的最小值挑安全空间最大的纸板。同一纸板批次只用一个切样名额，便于拿到不同批次的确认结果。输出每种格式的测试上限、已排数量和未排容量。

模拟样本来自 12 个批次，每批 15 个纸板样块。用默认组件数核验整批隔离，打乱样块次序后比较预测，复制测量列核查秩不足，提交零容量或超出批次总量的容量核对份数。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `supplier` | 类别字符串 |
| `lot` | 类别字符串 |
| `board_mm` | 0.8–5 |
| `moisture_pct` | 2–13 |
| `bend_n` | 4–75 |
| `warp_mm` | 0–8 |
| `grain_delta_n` | 0–40 |
| `absorb_s` | 1–120 |
| `prototype_gap_mm` | 0–15 |
| `hinge_rebound_deg` | 0–50 |

调优字段为 `components`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 换尺领用规则

换板厚尺后，新尺读数不能直接当作旧尺口径入账。规则落在 `backend/src/domain/ruler_change/`，只依赖标准库，可独立于数据库离线核对：

1. **求全部相容换算**：每片校准片给出新尺读数 x、旧尺读数 t 和允差 tol，要求 `|a·x + b − t| ≤ tol`。每条记录在换算参数平面 `(a, b)` 上是一条条带（两条半平面），Sutherland–Hodgman 裁剪求交集。交集为空表示没有相容的直线换算；无界交集无法穷尽核对，同样视为换算不可用。
2. **三种指标逐项核对**：板的新尺读数 x 经换算得板厚 `a·x + b`，再由获批模型（`ApprovedModel`，在验收量程上要求单调）估计缝隙与回弹。换算厚度是 `(a, b)` 的线性函数，极值都在相容多边形顶点取得，因此枚举顶点换算即可覆盖“每一种相容换算”。板厚、缝隙、回弹三项在 *每一种* 换算下都落入指定版式（闭区间 + 样册小数位）才允许仅凭换算领板，任一项在任一换算下越界即拒绝。
3. **无解时停用新尺换算**：晚到的校准记录让交集变空后，换算停用；有旧尺实测的板按实测板厚走同一套三项核对，达标后照常领用，既无相容换算又无旧尺实测的板拦截。
4. **补录与装订确认并发**：`Ledger` 用单把可重入锁串行化所有状态迁移。换算无解时先入账的换算单转为 `held`，装订确认直接被拦；补齐合格旧尺实测后凭原领板单（同一 board_id、同一版式）回到 `accepted` 续装，补录不达标保持 `held`。旧尺实测入账的单不依赖换算，校准随后无解也不拦截。
5. **已装板冻结原判**：`bound` 状态不再随新校准重判，`readback` 按领板单回读原始判定。

离线测试：

```bash
cd backend
python3 -I -m unittest discover -s tests -v
```

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛和样本；`domain/ruler_change/` 实现换尺校准相容集（`geometry.py`、`calibration.py`）、版式核对（`formatting.py`）、获批模型与领板判定（`release.py`）以及并发台账（`ledger.py`），测试见 `backend/tests/`。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发使用 Python 3.11.2，容器构建时验证补丁版本。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
