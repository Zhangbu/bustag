# Bustag v1.3 开发方案（方向 1 + 方向 3）

> 基于 v1.2（commit `0db0c58`）演进。目标：解决线上生产部署后的实际痛点、打通油猴脚本一键直推闭环、建立 50G 服务器自维护机制，并将封面视觉特征、跨平台外部标签与隐式跳过反馈深度融合进主推荐模型。

---

## 一、总体架构与数据库变更

### 1.1 新增数据表（单次 Alembic 迁移，紧接 `42282bc3a009`）
1. **`api_tokens`（Personal API Token，用于油猴脚本直推与外部自动化）**
   - `id`: Integer PK
   - `user_id`: Integer FK -> `users.id` (ON DELETE CASCADE, index)
   - `name`: String(64), not null
   - `token_prefix`: String(16), not null（如 `bst_a1b2c3d4`，用于前端展示识别）
   - `token_hash`: String(64), unique, index, not null（SHA-256 hex，绝不明文落库）
   - `scopes`: String(255), default `"external:write,read"`
   - `last_used_at`: DateTime, nullable
   - `created_at`: DateTime, default `utcnow`, not null
   - `revoked_at`: DateTime, nullable

2. **`login_attempts`（应用层登录审计与防爆破）**
   - `id`: Integer PK
   - `ip`: String(64), index, not null
   - `username`: String(64), index, not null
   - `success`: Boolean, not null
   - `user_agent`: String(255), nullable
   - `created_at`: DateTime, default `utcnow`, index, not null

3. **`item_interactions`（隐式跳过等轻交互信号）**
   - `id`: Integer PK
   - `item_id`: Integer FK -> `items.id` (ON DELETE CASCADE, index)
   - `interaction_type`: String(32), not null（当前支持 `"skip"`）
   - `count`: Integer, default `1`, not null
   - `updated_at`: DateTime, default `utcnow`, onupdate `utcnow`, not null
   - `UniqueConstraint("item_id", "interaction_type", name="uq_item_interactions_item_type")`

### 1.2 新增动态配置项（`app/services/settings.py` `DEFAULT_SETTINGS`）
- 维护与缓存：
  - `maintenance.enabled`: `"true"`
  - `maintenance.cover_cache_max_mb`: `"2048"`
  - `maintenance.task_retention_days`: `"30"`
  - `maintenance.interval_hours`: `"24"`
- 多模态与推荐融合：
  - `ml.use_visual_features`: `"true"`
  - `ml.use_external_tags`: `"true"`
  - `ml.use_skip_feedback`: `"true"`
  - `ml.skip_negative_threshold`: `"2"`
  - `ml.skip_negative_weight`: `"0.35"`
  - `ai.embedding_model`: `""`
  - `ai.embedding_api_key`: `""`（加入 `SENSITIVE_KEYS`）

---

## 二、Track 1：线上体验打磨与外部数据闭环（方向 1）

### 2.1 详情抽屉样品剧照防盗链代理
- **后端 `backend/app/crawler/image_cache.py`**：
  - 扩展 `CoverCache` 支持样品图缓存目录 `data/cache/samples/`（与 `covers/` 同级）：
    - `sample_path_for(fanhao: str, index: int) -> Path | None`（校验 `index >= 0` 且 `is_safe_fanhao(fanhao)`，落盘为 `{fanhao}_{index}.jpg`）
    - `get_cached_sample(fanhao: str, index: int) -> Path | None`
    - `ensure_sample(fanhao: str, index: int, source_url: str, *, proxy=None, referer=None, cookie=None, user_agent=None) -> Path`（复用与封面相同的 `Referer` / `Cookie` / `User-Agent` 防盗链请求头与原子写盘逻辑）
- **后端 `backend/app/api/v1/media.py`**：
  - 新增 `GET /api/v1/media/sample/{fanhao}/{index}`：
    - 查询 `Item`，解析 `sample_images_json` 列表，越界返回 `404`；
    - 支持相对 URL（通过 `crawl.root_url` `urljoin` 补全）；
    - 命中缓存直接返回 `FileResponse`，未命中通过 `ensure_sample` 下载并返回，失败返回 `502`。
- **前端 `frontend/src/components/ItemDetailDrawer.tsx`**：
  - 样品图缩略图与 Lightbox 大图 `src` 统一改为 `/api/v1/media/sample/${encodeURIComponent(item.fanhao)}/${index}`，彻底消除 JavBus 剧照 403 裂图。

### 2.2 三段式番号与无码番号全面兼容
- **后端 `backend/app/crawler/base.py`**：
  - 将 `FANHAO_PATTERN` 从 `\d{2,6}` 扩展为 `\d{2,8}`，确保 7 位数字的 `FC2-PPV-4889513` 不会被截断为 6 位。
- **后端 `backend/app/services/external_importer.py`**：
  - 新增 `normalize_fanhao(value: str | None) -> str | None`：
    - 统一大写；
    - 规范 `FC2-4889513` / `FC2PPV-4889513` / `FC2_PPV_4889513` -> `FC2-PPV-4889513`；
    - 确保 `_extract_fanhao` 与 `_extract_fanhao_segment` 优先完整匹配三段式番号（如 `FC2-PPV-4889513`）。

### 2.3 Personal API Token 与油猴脚本一键直推
- **后端认证 `backend/app/core/security.py` & `backend/app/api/deps.py`**：
  - 新增 `generate_api_token() -> tuple[str, str, str]`（返回 `(raw_token, prefix, sha256_hash)`，格式 `bst_<32字节urlsafe>`）与 `hash_api_token(raw: str) -> str`。
  - `get_current_user` 支持：当 Bearer token 以 `bst_` 开头时，按 `token_hash` 查询未撤销的 `ApiToken`，加载对应 `User` 并异步更新 `last_used_at`；其余仍走 JWT 验证。
- **后端 Token 管理端点 `backend/app/api/v1/auth.py`**：
  - `GET /api/v1/auth/tokens`：列出当前用户的 API Token（不含明文）。
  - `POST /api/v1/auth/tokens`：创建 Token（请求体 `{ "name": "MissAV 油猴脚本" }`），仅创建时返回一次 `token` 明文。
  - `DELETE /api/v1/auth/tokens/{token_id}`：撤销 Token（写入 `revoked_at`）。
- **后端油猴脚本模板 `backend/app/api/v1/external.py`**：
  - 新增 `GET /api/v1/external/userscript?platform=missav|pornhub`：返回带有当前站点 `origin` 占位/参数的现成 Tampermonkey 脚本代码（严格遵守反爬合规边界：仅读取用户当前浏览页面 DOM，通过 `localStorage` 跨页累积，点击浮动按钮时通过 `GM_xmlhttpRequest` 直接 `POST /api/v1/external/import/json`，绝不包含任何绕过验证码或后台强行翻页的逻辑）。
- **前端 `frontend/src/pages/ExternalPage.tsx` & `SettingsPage.tsx`**：
  - 在 `ExternalPage.tsx` 新增「油猴脚本一键直推」面板：
    - 可直接一键创建/复制 `bst_...` API Token；
    - 切换 MissAV / Pornhub 模板，自动将当前访问地址（`window.location.origin`）和刚创建的 Token 填入脚本，一键复制粘贴到 Tampermonkey 即可使用。
  - 在 `SettingsPage.tsx` 新增「API Token 管理」区块（列表、创建、撤销）。

### 2.4 应用层登录防爆破与审计日志
- **后端 `backend/app/core/rate_limit.py`**：
  - 实现 `LoginRateLimiter`（按客户端 IP 滑动窗口统计最近 15 分钟失败次数，默认阈值 5 次，超限返回 `429 Too Many Requests` + `Retry-After`；登录成功清空该 IP 失败计数）。
  - 兼容反向代理头（读取 `X-Forwarded-For` 首段或 `request.client.host`）。
- **后端 `backend/app/api/v1/auth.py`**：
  - `POST /api/v1/auth/login` 接入 `LoginRateLimiter`，每次登录无论成功失败都写入 `login_attempts` 表。
  - 新增 `GET /api/v1/auth/login-history?limit=30` 返回最近登录记录。
- **前端 `frontend/src/pages/SettingsPage.tsx`**：
  - 新增「近期登录审计」精简表格（时间、IP、用户名、结果）。

### 2.5 服务器自维护与存储监控（50G 硬盘保护）
- **后端 `backend/app/services/maintenance.py`**：
  - `get_storage_stats(session, data_dir)`：统计 SQLite 数据库体积、封面缓存数量与体积、样品图缓存数量与体积、任务日志条数。
  - `prune_image_cache(dirs: list[Path], max_bytes: int) -> dict`：扫描 `covers/` + `samples/`，超过上限时按文件 `mtime` 从旧到新 LRU 淘汰直至低于上限的 90%。
  - `prune_old_tasks(session, retention_days: int) -> int`：清理超过保留天数的已完成/失败 `TaskJob`。
  - `run_maintenance(session, data_dir, *, vacuum: bool = False)`：执行上述清理并按需执行 `PRAGMA optimize`（以及可选 `VACUUM`）。
- **后端 API & 定时任务**：
  - 新增 `backend/app/api/v1/system.py`（挂载到 `api_router`）：
    - `GET /api/v1/system/storage`
    - `POST /api/v1/system/maintenance`（支持 `{ "vacuum": false }`）
  - 在 `CrawlScheduler`（`backend/app/tasks/scheduler.py`）中增加定期维护任务（`JOB_ID = "scheduled-maintenance"`），随 `reload()` 动态生效。
- **前端 `frontend/src/pages/SettingsPage.tsx`**：
  - 展示磁盘存储占用卡片（DB / 封面缓存 / 剧照缓存 / 任务记录）+ 维护阈值配置 + 「立即执行清理」按钮。

---

## 三、Track 2：推荐算法与多模态深度升级（方向 3）

### 3.1 封面视觉特征融入主推荐分类器
- **后端 `backend/app/ml/features.py`**：
  - `ItemFeatureRecord` 新增字段：
    - `visual_vector: list[float] | None = None`
    - `external_tags: list[str] = field(default_factory=list)`
    - `sample_weight_override: float | None = None`
  - `load_training_samples` / `load_recommendation_samples` / `load_unrated_samples` 批量加载：
    - `ItemEmbedding`（`modality="visual"`），将向量填充到 `record.visual_vector`；
    - 仅取维度一致的向量（与多数维度匹配，缺失或维度不匹配的条目补零向量，保证矩阵维度严格对齐）。
  - 新增 `build_feature_transformer(..., visual_dim: int = 0, use_visual: bool = False)`：
    - 保持原有 4 列（`tags`, `series_prefix`, `length_minutes`, `release_year`）完全向后兼容；
    - 当 `use_visual=True` 且 `visual_dim > 0` 时，附加 `visual` 数值列块（索引 `4 .. 4+visual_dim-1`）：
      - 针对 `LogisticRegression` / `HistGradientBoostingClassifier` 使用 `SimpleImputer(constant=0.0)` + `StandardScaler`；
      - 针对 `ComplementNB`（要求非负输入）使用 `SimpleImputer(constant=0.0)` + `MinMaxScaler()`（或 `FunctionTransformer` 裁剪非负），确保 3 个候选模型均不报错。
  - **可解释性聚合（`backend/app/ml/predictor.py`）**：
    - `friendly_feature_name` 将视觉维度命名为 `visual:__dim_N__`；
    - 在 `_format_reasons` 中将所有 `visual:__dim_*` 贡献求和汇总为一条可读解释 `visual:封面画风特征`，避免 83 个裸维度刷屏。
- **后端 `backend/app/ml/trainer.py` & `tasks/handlers.py`**：
  - `run_training` 支持 `use_visual_features: bool = True`，自动检测训练集中拥有有效视觉向量的样本数（至少 ≥ 5 条有效视觉向量时启用视觉特征列），并在 `TrainingResult.metrics_payload()` 中记录 `visual_features_enabled`、`visual_dim`、`visual_coverage`、`external_tags_enabled`、`skip_negative_count`。
  - `predict_batch` 自动适配已保存 Pipeline 所需的列数（兼容旧版 4 列模型与新版带视觉列模型，无缝过渡）。

### 3.2 外部多模态 Embedding API 支持（`ai.embedding_endpoint`）
- **后端 `backend/app/ml/vision.py`**：
  - 新增 `extract_external_embedding(image_path: Path, *, endpoint: str, api_key: str | None, model: str | None, timeout: float = 30.0, transport=None) -> list[float]`：
    - 将图片编码为 `data:image/jpeg;base64,...`，以 OpenAI 兼容格式（`{"model": ..., "input": [{"image": data_uri}]}`）发送至 `ai.embedding_endpoint`，解析 `data[0].embedding`（或顶层 `embedding`），L2 归一化返回。
  - `index_visual_embeddings` 读取 `app_settings`（或显式传入参数）：
    - 当 `ai.embedding_endpoint` 非空时优先调用外部多模态 API（`provider="external_embedding"`）；
    - 单张失败或网络不可用时自动降级回本地 `local_hsv_hog`（83 维）并记录告警日志，绝不中断批量索引任务。
- **前端 `frontend/src/pages/SettingsPage.tsx`**：
  - 在 AI 设置卡片补充 `ai.embedding_endpoint`、`ai.embedding_model`、`ai.embedding_api_key` 配置项。

### 3.3 跨平台元数据自动反哺（MissAV / Pornhub 标签融合）
- **后端 `backend/app/ml/features.py`**：
  - 当 `ml.use_external_tags` 开启时，加载特征时批量查询 `ExternalActivity`（`matched_item_id.in_(item_ids)`），将每个匹配条目的 `platform`、`activity_type` 与 `tags_json` 映射为规范化 `ext:` 特征 token（如 `ext:missav`、`ext:favorite`、`ext:chinese-subtitle`、`ext:uncensored`），合并进 `record.tags`。
- **后端 `backend/app/api/v1/external.py`**：
  - 新增 `POST /api/v1/external/enrich-tags`：把已匹配作品的外部平台标签（如中文字幕、无码等）批量同步写入 `tags`（`type="external"`）+ `item_tags`，让站内搜索和筛选也能直接检索到这些标签。
- **前端 `frontend/src/pages/ExternalPage.tsx`**：
  - 增加「同步外部标签到站内作品」操作按钮并反馈同步数量。

### 3.4 隐式跳过（Skip）弱负反馈
- **后端 `backend/app/api/v1/items.py`**：
  - 新增 `POST /api/v1/items/{item_id}/skip`：原子递增 `item_interactions(item_id, "skip").count`，返回 `{ item_id, skip_count }`。
- **后端 `backend/app/ml/features.py` & `trainer.py`**：
  - `load_training_samples(..., include_skips=True, skip_threshold=2, skip_weight=0.35)`：
    - 加载 `ItemInteraction(interaction_type="skip", count >= skip_threshold)` 且**没有用户显式评分（`USER_RATE`）**的作品作为弱负样本（`label=0`, `sample_weight_override=skip_weight`）。
    - `compute_sample_weights` 尊重 `sample_weight_override`（弱负样本权重为 `0.35`，不盖过真实显式评分）。
- **前端 `frontend/src/pages/TaggingPage.tsx` & `RecommendationsPage.tsx` & `ModelPage.tsx`**：
  - 在打标卡片与推荐卡片上增加轻量「跳过」按钮（`TaggingPage` 支持快捷键 `S`），点击后乐观隐藏当前卡片并调用 `POST /api/v1/items/{id}/skip`。
  - 在 `ModelPage.tsx` 模型指标卡片中展示：是否启用视觉特征（及覆盖率）、外部标签融合状态、隐式跳过弱负样本数量。

---

## 四、验收标准

1. **后端测试**：所有既有 212+ pytest 用例继续全绿，并新增覆盖 Track 1 & Track 2 全部能力的单元测试与 API 测试（样品图代理、FC2-PPV 番号解析、API Token 鉴权与撤销、登录限流 429 与审计、LRU 缓存清理与维护接口、视觉特征融合训练与向后兼容预测、外部 Embedding API 与降级、外部标签反哺、Skip 弱负反馈）。
2. **代码质量**：`ruff check` 0 错误，TypeScript `npx tsc --noEmit` 0 错误，`npm run build` 构建成功。
3. **安全合规**：绝不引入任何 CAPTCHA / Cloudflare 绕过逻辑；API Token 仅哈希入库；敏感设置项全部经过 `SENSITIVE_KEYS` 脱敏。
