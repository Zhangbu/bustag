# Bustag v1.0 全面升级与重构开发方案

> 本方案为 Bustag 从 `v0.3.0`（Bottle + Peewee + KNN + jQuery）向 `v1.0.0`（FastAPI + SQLAlchemy 2.0 Async + SQLite + 多模型可解释推荐引擎 + React/Tailwind SPA）全面重构的权威工程规范。

---

## 1. 最终技术选型

| 层级 | 技术栈 | 说明 |
| :--- | :--- | :--- |
| **后端框架** | FastAPI + Uvicorn (ASGI) + Pydantic v2 + pydantic-settings | 原生异步、强类型、自动 OpenAPI 文档、SSE 进度推送 |
| **数据库与 ORM** | SQLite (WAL) + SQLAlchemy 2.0 (Async / `aiosqlite`) + Alembic | 单文件零运维部署；支持平滑迁移旧 `data/bus.db` |
| **认证与安全** | `argon2-cffi` (或 `bcrypt`/`passlib`) + `PyJWT` + HttpOnly Cookie | 持久化随机 JWT 密钥（存入 `data/.secret_key` 或环境变量） |
| **异步爬虫** | `httpx` (AsyncClient) + `lxml` / `beautifulsoup4` + `tenacity` | 并发信号量、HTTP/SOCKS5 代理、重试退避、插件化站点适配器、封面图本地缓存 |
| **后台任务** | AsyncIO 内存队列 + SQLite `task_jobs` 表 + `APScheduler` | 零 Redis 依赖，支持非阻塞执行、SSE 实时进度与日志追踪 |
| **机器学习** | `scikit-learn` (`ColumnTransformer` + `TfidfVectorizer` + `LogisticRegression` / `HistGradientBoostingClassifier` / `ComplementNB`) + `joblib` | 命名空间特征工程、5-Fold 分层交叉验证自动择优、概率排序、Top 特征推荐理由、主动学习 |
| **前端应用** | React 18 + TypeScript + Vite + Tailwind CSS + React Router + TanStack Query + Lucide Icons + Recharts | 构建产物输出至 `frontend/dist`，由 FastAPI 静态托管，保持单容器极简部署 |
| **测试与工程化** | `pytest` + `pytest-asyncio` + `httpx.AsyncClient` + `ruff` + 多阶段 `Dockerfile` | 后端与前端均需通过自动化测试与构建检查 |

---

## 2. 目标目录结构

重构保留顶层包结构清晰性，新架构统一在 `backend/` 与 `frontend/` 下组织（同时保留 `bustag/` 兼容入口或平滑迁移）：

```text
bustag/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                  # FastAPI app factory, Lifespan, SPA static mount
│   │   ├── core/
│   │   │   ├── config.py            # pydantic-settings 配置（支持 .env / 环境变量 / data/）
│   │   │   ├── database.py          # AsyncEngine (SQLite WAL + busy_timeout), AsyncSession
│   │   │   ├── security.py          # Password hashing (PBKDF2/Argon2), JWT, Cookie auth
│   │   │   └── logging.py           # 统一日志配置
│   │   ├── models/                  # SQLAlchemy 2.0 ORM 模型
│   │   │   ├── __init__.py
│   │   │   ├── item.py              # Item, Tag, ItemTag, ItemRate, LocalItem
│   │   │   ├── ml.py                # ModelVersion
│   │   │   ├── system.py            # User, TaskJob, PreferenceRule, AppSetting
│   │   ├── schemas/                 # Pydantic v2 请求/响应模型
│   │   │   ├── auth.py
│   │   │   ├── item.py
│   │   │   ├── ml.py
│   │   │   ├── task.py
│   │   │   └── system.py
│   │   ├── api/
│   │   │   ├── deps.py              # get_db, get_current_user 等依赖
│   │   │   └── v1/
│   │   │       ├── router.py        # 聚合所有 v1 路由
│   │   │       ├── auth.py          # 登录、登出、当前用户、修改密码
│   │   │       ├── items.py         # 推荐流、打标列表、检索筛选、详情、标签列表
│   │   │       ├── ratings.py       # 打标、纠错、撤销、批量操作
│   │   │       ├── crawl.py         # 手动触发爬取、代理测试
│   │   │       ├── ml.py            # 触发训练、模型版本列表、激活/回滚、重算推荐
│   │   │       ├── rules.py         # 黑名单/白名单硬规则 CRUD
│   │   │       ├── local.py         # 本地文件列表、目录扫描、番号导入、旧DB导入、流式播放/路径
│   │   │       ├── tasks.py         # 任务列表、详情、SSE 实时进度流
│   │   │       ├── stats.py         # 首页统计、偏好画像（演员/题材 Top 榜、趋势）
│   │   │       ├── settings.py      # 动态配置读写
│   │   │       └── media.py         # 封面图代理与本地缓存
│   │   ├── crawler/
│   │   │   ├── base.py              # BaseSiteAdapter 抽象基类
│   │   │   ├── javbus.py            # JavBusAdapter（精确正则路由、详情解析、列表解析）
│   │   │   ├── engine.py            # AsyncCrawlerEngine（Semaphore并发、代理、重试、增量早停）
│   │   │   └── image_cache.py       # 封面图下载与缓存管理
│   │   ├── ml/
│   │   │   ├── features.py          # 特征工程管道（命名空间 TF-IDF + 元数据特征）
│   │   │   ├── trainer.py           # 多模型对比（LR / HistGB / ComplementNB）+ 5-Fold CV
│   │   │   ├── predictor.py         # 概率预测、推荐理由解释（Top正负特征）、混合规则引擎
│   │   │   ├── active_learning.py   # 不确定性采样排序（接近 0.5 优先）
│   │   │   └── registry.py          # 模型制品落盘与版本管理
│   │   ├── tasks/
│   │   │   ├── manager.py           # 异步后台任务管理器（DB持久化 + 内存Queue + SSE广播）
│   │   │   └── scheduler.py         # APScheduler 定时爬取任务
│   │   └── legacy_migration.py      # 旧 data/bus.db + config.ini 无损迁移工具
│   ├── alembic/                     # Alembic 数据库迁移
│   ├── alembic.ini
│   └── tests/                       # pytest 完整测试套件
├── frontend/                        # React + TypeScript + Vite + Tailwind CSS
│   ├── src/
│   │   ├── api/                     # Axios/Fetch 客户端与 React Query hooks
│   │   ├── components/              # Layout, Navbar, ItemCard, PrivacyToggle, TagBadge, TaskDrawer 等
│   │   ├── pages/                   # Login, Recommend, Tagging, Search, ModelLab, LocalMedia, Tasks, Stats, Rules, Settings
│   │   ├── hooks/                   # usePrivacyMode, useKeyboardShortcuts, useTaskSSE
│   │   └── types/                   # TypeScript 接口定义
│   ├── package.json
│   ├── tailwind.config.js
│   └── vite.config.ts
├── docs/
│   └── DEVELOPMENT_PLAN.md
├── docker/
│   ├── Dockerfile                   # 多阶段构建（Node前端 + Python后端）
│   └── docker-compose.yml
└── pyproject.toml
```

---

## 3. 数据库 Schema 设计（SQLite + SQLAlchemy 2.0）

所有表使用 `AsyncAttrs` + `DeclarativeBase`，SQLite 启用 `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=30000;`。

1. **`items`**：`id` (PK), `fanhao` (UNIQUE, INDEX), `title`, `url` (UNIQUE), `release_date` (DATE, INDEX), `length_minutes` (INT, nullable), `series_prefix` (STR, INDEX), `cover_img_url`, `cover_local_path` (nullable), `source_site` (default `'javbus'`), `meta_json` (TEXT), `add_date` (DATETIME, INDEX).
2. **`tags`**：`id` (PK), `type` (STR: `genre`/`star`/`director`/`maker`/`publisher`/`series`, INDEX), `value` (STR), `url` (STR), UNIQUE(`type`, `value`).
3. **`item_tags`**：`id` (PK), `item_id` (FK -> `items.id`, ON DELETE CASCADE), `tag_id` (FK -> `tags.id`, ON DELETE CASCADE), UNIQUE(`item_id`, `tag_id`).
4. **`item_rates`**：`id` (PK), `item_id` (FK -> `items.id`, UNIQUE, ON DELETE CASCADE), `rate_type` (INT: `0=NOT_RATE`, `1=USER_RATE`, `2=SYSTEM_RATE`, INDEX), `rate_value` (INT: `0=DISLIKE`, `1=LIKE`, INDEX), `score` (FLOAT, nullable, 0.0~1.0 预测喜欢概率), `explain_json` (TEXT, nullable, JSON 列表 `[{"feature": "star:xxx", "weight": 0.24}, ...]`), `model_version_id` (FK -> `model_versions.id`, nullable), `rated_at` (DATETIME, INDEX).
5. **`local_items`**：`id` (PK), `item_id` (FK -> `items.id`, UNIQUE, ON DELETE CASCADE), `path` (STR), `size` (BIGINT, nullable), `add_date` (DATETIME), `last_view_date` (DATETIME, nullable), `view_times` (INT, default 0).
6. **`model_versions`**：`id` (PK), `name` (STR, e.g. `LogisticRegression`), `version` (STR, UNIQUE), `artifact_path` (STR), `sample_count` (INT), `positive_count` (INT), `negative_count` (INT), `precision` (FLOAT), `recall` (FLOAT), `f1` (FLOAT), `roc_auc` (FLOAT), `metrics_json` (TEXT), `is_active` (BOOL, default False), `created_at` (DATETIME).
7. **`task_jobs`**：`id` (PK), `job_type` (STR: `crawl`/`train`/`recommend`/`local_scan`/`import_db`), `status` (STR: `pending`/`running`/`completed`/`failed`), `progress` (INT, default 0), `total` (INT, default 0), `message` (TEXT), `result_json` (TEXT, nullable), `error` (TEXT, nullable), `created_at` (DATETIME), `started_at` (DATETIME, nullable), `finished_at` (DATETIME, nullable).
8. **`preference_rules`**：`id` (PK), `rule_type` (STR: `whitelist`/`blacklist`), `target_type` (STR: `star`/`genre`/`maker`/`series_prefix`), `target_value` (STR), `enabled` (BOOL, default True), `created_at` (DATETIME), UNIQUE(`rule_type`, `target_type`, `target_value`).
9. **`app_settings`**：`key` (PK, STR), `value` (TEXT), `updated_at` (DATETIME).
10. **`users`**：`id` (PK), `username` (UNIQUE), `password_hash` (STR), `is_admin` (BOOL, default True), `created_at` (DATETIME).

---

## 4. 分阶段开发任务与验收标准

### Phase 1：基础底座重构与历史数据迁移
**任务清单**：
1. 完善 `pyproject.toml` 依赖（FastAPI, Uvicorn, SQLAlchemy 2.0, aiosqlite, Alembic, pydantic-settings, httpx, beautifulsoup4, lxml, tenacity, scikit-learn, joblib, PyJWT, argon2-cffi, APScheduler, pytest, pytest-asyncio, ruff）。
2. 实现 `backend/app/core/`（配置、SQLite 异步连接与 WAL 初始化、Argon2 + JWT/HttpOnly Cookie 认证、日志）。
3. 实现全部 SQLAlchemy 2.0 模型（`backend/app/models/`）与 Alembic 迁移配置。
4. 实现 `backend/app/api/v1/auth.py`（`POST /login`, `POST /logout`, `GET /me`, `POST /change-password`）及健康检查 `GET /api/v1/health`。
5. 实现 `backend/app/tasks/manager.py`（后台异步任务队列 + SQLite `task_jobs` 持久化 + SSE 事件广播）及 `backend/app/api/v1/tasks.py`。
6. 实现 `backend/app/legacy_migration.py`（自动识别旧版 `data/bus.db` 表结构，自动备份并无损导入 `Item`/`Tag`/`ItemTag`/`ItemRate`/`LocalItem`/`User`）。
7. 编写 Phase 1 完整 `pytest` 单元测试（认证、ORM、任务管理器、旧库迁移）。

**验收标准**：
- `pytest backend/tests/` 全部通过；
- 无 import-time 副作用；
- 使用旧版 schema 生成的测试 SQLite 文件可被无损迁移到新库。

---

### Phase 2：异步爬虫引擎与核心业务 API
**任务清单**：
1. 实现 `backend/app/crawler/base.py`（`BaseSiteAdapter`）与 `backend/app/crawler/javbus.py`（精确提取 `fanhao`、`title`、`cover_img_url`、`release_date`、`length_minutes`、`series_prefix` 及各类带命名空间的标签；解析列表页翻页与详情链接）。
2. 实现 `backend/app/crawler/engine.py`（基于 `httpx.AsyncClient`，支持 `asyncio.Semaphore` 并发控制、HTTP/SOCKS5 代理、自定义 Headers/Cookie、`tenacity` 重试退避、连续已存在早停、实时汇报进度至 `TaskManager`）。
3. 实现 `backend/app/crawler/image_cache.py` 与 `GET /api/v1/media/cover/{fanhao}`（本地缓存优先 + 代理回源下载）。
4. 实现 `backend/app/tasks/scheduler.py`（APScheduler 定时触发爬取与自动推荐，支持动态调整间隔）。
5. 实现全套核心业务 REST API：
   - `items.py`：推荐列表（支持按 `score` 排序、阈值筛选、规则过滤）、打标列表（支持未打标/已喜欢/已不喜欢/主动学习排序）、全局多维搜索（关键词、标签、演员、日期范围）、单条详情、标签聚合。
   - `ratings.py`：单条打标 `POST /ratings/{item_id}`、纠错 `POST /ratings/{item_id}/correct`、撤销 `DELETE /ratings/{item_id}`、批量打标。
   - `crawl.py`：手动触发爬取任务（异步入队返回 `job_id`）、按番号列表补抓、代理连通性测试。
   - `rules.py`：白名单/黑名单硬规则 CRUD。
   - `local.py`：本地文件列表、本地目录正则扫描（异步任务）、文本番号批量导入、旧版 DB 文件上传导入、记录播放次数。
   - `settings.py`：动态配置读取与更新（站点地址、代理、爬取数量、间隔、并发数等）。
   - `stats.py`：仪表盘核心指标、偏好画像（Top 演员/题材/厂商、近30天趋势）。
6. 编写 Phase 2 完整测试（Mock HTTP 爬虫测试、解析器快照测试、全套 REST API 集成测试）。

**验收标准**：
- 所有爬虫解析、并发控制、早停、API 接口测试通过；
- 手动爬取接口非阻塞，立即返回 `job_id` 并通过任务表追踪状态。

---

### Phase 3：机器学习与可解释推荐引擎升级
**任务清单**：
1. 实现 `backend/app/ml/features.py`：构建 `scikit-learn` `ColumnTransformer` 特征管道：
   - 命名空间标签字符串（`star:xxx genre:yyy maker:zzz ...`）→ `TfidfVectorizer`
   - `series_prefix` → `OneHotEncoder(handle_unknown='ignore')`
   - 数值特征（`length_minutes`、`release_year`）→ `SimpleImputer` + `StandardScaler`
2. 实现 `backend/app/ml/trainer.py`：
   - 降低最小样本阈值至 `MIN_TRAIN_NUM = 50`（可通过配置调整）。
   - 5-Fold 分层交叉验证（`StratifiedKFold`）自动评估多个候选模型：`LogisticRegression(class_weight='balanced')`、`HistGradientBoostingClassifier`、`ComplementNB`（可选概率校准）。
   - 自动按 `f1` / `roc_auc` 选出最优模型，使用全量数据重训后通过 `joblib` 落盘，并写入 `model_versions` 表。
3. 实现 `backend/app/ml/predictor.py`：
   - 批量预测未评分项，输出 `predict_proba` 喜欢概率（`score`）。
   - 提取 Top 3 正向/负向贡献特征作为 `explain_json` 推荐理由。
   - 结合 `preference_rules`（白名单提权、黑名单过滤）。
   - 支持**历史系统推荐重算**（切换模型或重新训练后一键重算所有 `SYSTEM_RATE`）。
4. 实现 `backend/app/ml/active_learning.py`：计算未打标样本的不确定性分数 `1 - |2*p - 1|`，供打标页“智能排序”使用。
5. 实现 `backend/app/api/v1/ml.py`：触发异步训练任务、查看模型版本与对比指标、激活/回滚模型版本、触发重算推荐。
6. 编写 Phase 3 完整测试（合成数据集端到端训练、交叉验证、预测概率、推荐理由、规则融合、版本回滚）。

**验收标准**：
- 50+ 合成样本下端到端训练、评估、推理、可解释理由与历史重算测试全部通过；
- 未见新标签不会导致预测崩溃。

---

### Phase 4：React + Tailwind 前端重构与 Docker 工程化交付
**任务清单**：
1. 初始化 `frontend/`（Vite + React 18 + TypeScript + Tailwind CSS + React Router v6 + TanStack Query + Lucide React + Recharts）。
2. 实现全局能力：
   - 认证守卫与登录页（支持修改默认密码提示）。
   - 全局**隐私模式**（默认开启，顶部开关 + `P` 键快捷切换 + 模糊度控制 + Boss Key `Esc`/`B` 快速遮罩）。
   - 全局实时任务抽屉（订阅 SSE `/api/v1/tasks/stream`，实时展示爬取/训练进度条）。
3. 实现核心业务页面：
   - **推荐页 (`/`)**：按匹配度分值排序、阈值滑块、推荐理由徽章、规则命中标识、无刷新“正确/错误”反馈与撤销。
   - **极速打标页 (`/tagging`)**：无刷新打标卡片、支持键盘快捷键（`→` 喜欢 / `←` 不喜欢 / `Space` 大图 / `Z` 撤销）、支持切换“最新 / 智能主动学习排序”。
   - **全局检索页 (`/search`)**：关键词、标签、演员、日期、状态组合筛选，点击标签一键聚合或加黑白名单。
   - **模型实验室 (`/model`)**：当前模型状态、一键异步训练、多模型对比表格、历史版本切换/回滚、指标趋势折线图、一键重算历史推荐。
   - **偏好画像页 (`/stats`)**：Recharts 可视化 Top 演员/题材、喜欢率分布、每日更新与推荐趋势。
   - **本地媒体库 (`/local`)**：本地文件列表、目录扫描触发、番号批量导入、旧版 DB 导入、播放/路径复制。
   - **规则管理 (`/rules`)** & **系统设置 (`/settings`)** & **任务中心 (`/tasks`)**。
4. 配置 FastAPI 托管 `frontend/dist`（SPA fallback 路由），并更新多阶段 `docker/Dockerfile` 与 `docker/docker-compose.yml`。
5. 全量验证：前端 `npm run build` + `tsc --noEmit`，后端 `pytest` + `ruff check`，冒烟启动验证前后端联调。
