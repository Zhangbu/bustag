# Bustag v1.2 (Phase 6) 开发方案（方向 B + 方向 C + 跨平台历史分析）

> 本方案延续 Bustag `v1.1`（FastAPI + SQLAlchemy 2.0 Async + SQLite WAL + Alembic + scikit-learn + React 18/Tailwind CSS 4），分三个阶段交付：
> - **Track C**：内容组织（收藏夹/待看清单/私有备注）、演员/系列订阅追踪与细粒度评分强度
> - **Track P**：外部平台观看历史与收藏分析（MissAV / Pornhub / 通用浏览器历史、书签、Chrome History SQLite 导入 + 可选授权同步 + 跨平台画像与隐式反馈转化）
> - **Track B + UI**：封面视觉特征与“以图找相似” + OpenAI-compatible AI 口味报告与自然语言检索 + 全套 React 前端页面

---

## 阶段一：Track C — 内容组织、订阅追踪与细粒度评分

### 1.1 数据库 Schema 与 Alembic 迁移
1. **`collections`**：
   - `id` (PK), `name` (STR(128), UNIQUE, INDEX), `description` (TEXT, nullable), `color` (STR(32), default `"indigo"`), `icon` (STR(32), default `"bookmark"`), `is_system` (BOOL, default False), `created_at` (DATETIME), `updated_at` (DATETIME).
   - 应用启动或首次读取收藏夹时自动确保内置系统收藏夹 `Watchlist`（`name="待看清单"`, `is_system=True`）存在。
2. **`collection_items`**：
   - `id` (PK), `collection_id` (FK -> `collections.id`, ON DELETE CASCADE, INDEX), `item_id` (FK -> `items.id`, ON DELETE CASCADE, INDEX), `added_at` (DATETIME).
   - 唯一约束：`UNIQUE(collection_id, item_id)`.
3. **`item_notes`**：
   - `id` (PK), `item_id` (FK -> `items.id`, UNIQUE, ON DELETE CASCADE, INDEX), `note` (TEXT, default `""`), `custom_tags_json` (TEXT, default `"[]"`), `updated_at` (DATETIME).
4. **`subscriptions`**：
   - `id` (PK), `target_type` (STR(32): `star` / `series_prefix` / `maker` / `genre`, INDEX), `target_value` (STR(255)), `enabled` (BOOL, default True), `notify` (BOOL, default True), `last_checked_at` (DATETIME, nullable), `created_at` (DATETIME).
   - 唯一约束：`UNIQUE(target_type, target_value)`.
5. **`item_rates.strength`**：
   - 新增列 `strength` (`INTEGER`, `server_default="1"`, `nullable=False`)：`1` = 普通喜欢/不喜欢，`2` = 强烈喜欢/神作（或强烈排斥）。

### 1.2 后端 API 与业务逻辑
- **评分强度联动 (`ratings.py` + `ml/features.py` + `ml/trainer.py`)**：
  - `POST /api/v1/ratings/{item_id}` 与 `POST /api/v1/ratings/batch` 支持可选 `strength: int = Field(default=1, ge=1, le=2)`；
  - `ItemFeatureRecord` 增加 `strength: int = 1`，`trainer.py` 计算样本权重为 `sample_weight = time_decay_weight * strength`（若关闭时间衰减则直接用 `strength` 数组），并记录 `strength_weighting_enabled` 到 `metrics_json`。
- **收藏夹 API (`api/v1/collections.py`)**：
  - `GET /api/v1/collections`（返回列表及每个收藏夹内 `item_count`）
  - `POST /api/v1/collections`、`PATCH /api/v1/collections/{id}`、`DELETE /api/v1/collections/{id}`（禁止删除 `is_system=True` 的收藏夹，返回 409）
  - `GET /api/v1/collections/{id}/items`（分页返回收藏夹内作品）
  - `POST /api/v1/collections/{id}/items`（`{"item_id": int}` 幂等添加）、`DELETE /api/v1/collections/{id}/items/{item_id}`
- **私有备注 API (`api/v1/items.py`)**：
  - `PUT /api/v1/items/{item_id}/note`（`{"note": str, "custom_tags": list[str]}` upsert）；
  - `ItemDetail` 返回 `note`、`custom_tags`、`collection_ids`、`strength`。
- **订阅追踪 API (`api/v1/subscriptions.py`) & 新片推送**：
  - `GET /api/v1/subscriptions`、`POST /api/v1/subscriptions`、`PATCH /api/v1/subscriptions/{id}`、`DELETE /api/v1/subscriptions/{id}`
  - `GET /api/v1/subscriptions/feed`（分页返回命中启用订阅的最新作品，附加 `matched_subscriptions` 列表及 `unread_count`）
  - `POST /api/v1/subscriptions/mark-read`（更新启用订阅的 `last_checked_at = utcnow()`）
  - 在 `tasks/handlers.py` 爬取完成后检测本次新入库作品是否命中 `notify=True` 的订阅，若命中且全局通知开启，发送“关注对象有新片入库”提醒。

---

## 阶段二：Track P — 外部平台观看历史与收藏分析（MissAV / Pornhub 等）

### 2.1 数据库 Schema 与 Alembic 迁移
- 新增 **`external_activities`** 表：
  - `id` (PK)
  - `platform` (STR(32): `missav` / `pornhub` / `javbus` / `javdb` / `other`, INDEX)
  - `activity_type` (STR(32): `watch` / `favorite` / `playlist`, INDEX)
  - `external_id` (STR(128), nullable, INDEX)
  - `url` (STR(2048), nullable=False)
  - `title` (STR(512), default `""`)
  - `fanhao` (STR(64), nullable, INDEX)
  - `matched_item_id` (FK -> `items.id`, ON DELETE SET NULL, nullable, INDEX)
  - `tags_json` (TEXT, default `"[]"`)
  - `watch_count` (INT, default 1)
  - `activity_at` (DATETIME, nullable, INDEX)
  - `imported_at` (DATETIME, default utcnow)
  - 唯一约束：`UNIQUE(platform, activity_type, url)`（重复导入时幂等合并，累加或取较大 `watch_count`、更新最新 `activity_at`）。

### 2.2 多源解析器与平台规则 (`backend/app/services/external_importer.py`)
1. **平台 URL 解析器**：
   - **MissAV**（`missav.com` / `missav.ws` / `missav.ai` / `missav123.com` 等）：提取路径中的番号（如 `/dm13/ssis-001` → `SSIS-001`）、过滤播放列表/分类页、识别中文字幕标记（`-uncensored-leak` / `-chinese-subtitle`）；
   - **Pornhub**（`pornhub.com` / `cn.pornhub.com` 等）：提取 `viewkey=...` 作为 `external_id`、清洗标题（去除 ` - Pornhub.com` 后缀）、从标题/URL 提取分类关键词；
   - **JavBus / JavDB / 通用站点**：通过 `FANHAO_PATTERN` 提取番号。
2. **多格式导入解析**：
   - **浏览器书签 HTML**（Chrome/Edge/Firefox 标准 Netscape Bookmark HTML，自动识别为 `favorite`）；
   - **JSON / CSV 导出文件**（支持浏览器历史导出插件格式及 Bustag 标准 JSON 格式）；
   - **Chrome/Edge `History` SQLite 副本上传**（读取 `urls` 表中的 `url, title, visit_count, last_visit_time`，自动转换 Chrome 1601 纳秒时间戳为 UTC datetime，只读安全解析并清理临时文件）。
3. **可选授权 Cookie 同步 (`backend/app/services/external_sync.py`)**：
   - 支持用户自行提供 `platform` (`missav`/`pornhub`) 与个人 `cookie` + 目标收藏页 URL，使用 `httpx.AsyncClient`（走已配置代理）尝试拉取收藏页并解析入库；
   - 严格调用 `anti_bot.ensure_not_blocked`：遇到 Cloudflare / 验证码 / 403 立即中止并返回清晰提示（引导使用浏览器导出导入，绝不绕过验证码）。

### 2.3 跨平台分析与隐式反馈 API (`backend/app/api/v1/external.py`)
- `GET /api/v1/external/activities`（分页列表，支持按 `platform`、`activity_type`、`matched`、`q` 筛选）
- `POST /api/v1/external/import/file`（上传书签 HTML / JSON / CSV / Chrome History SQLite 自动识别格式导入，自动匹配站内 `Item.fanhao` 并返回导入统计与缺失番号列表）
- `POST /api/v1/external/import/json`（直接 POST JSON 记录数组导入）
- `POST /api/v1/external/sync`（可选授权 Cookie 同步，遇风控安全中止返回明确错误）
- `GET /api/v1/external/analytics`（跨平台偏好画像：各平台数量占比、观看 vs 收藏统计、24 小时活跃分布、高频关键词/标签 Top 20、最常看番号系列 Top 10、匹配率与缺失番号数）
- `POST /api/v1/external/convert-ratings`（将匹配到站内 `Item` 的收藏/高频观看记录预览或批量转化为 `USER_RATE(LIKE)`，支持 `dry_run=true` 预览、`min_watch_count`、`favorite_strength=2`、`overwrite_existing=false` 默认绝不覆盖已有打标）
- `POST /api/v1/external/crawl-missing`（一键将外部记录中存在 `fanhao` 但站内尚未入库的番号提交给爬虫补抓）
- `DELETE /api/v1/external/activities/{id}` 与 `DELETE /api/v1/external/activities`（清理记录）

---

## 阶段三：Track B + UI — 多模态视觉、AI 大模型与全套 React 前端

### 3.1 数据库 Schema 与 Alembic 迁移
1. **`item_embeddings`**：
   - `id` (PK), `item_id` (FK -> `items.id`, ON DELETE CASCADE, INDEX), `modality` (STR(32): `visual` / `text`, INDEX), `provider` (STR(64): `local_hsv_hog` / `openai_compatible`), `dim` (INT), `vector_json` (TEXT), `updated_at` (DATETIME).
   - 唯一约束：`UNIQUE(item_id, modality)`.
2. **`ai_reports`**：
   - `id` (PK), `report_type` (STR(32): `taste_profile`), `provider` (STR(64): `llm` / `local_fallback`), `model_name` (STR(128), nullable), `title` (STR(255)), `content_markdown` (TEXT), `context_summary_json` (TEXT), `created_at` (DATETIME).

### 3.2 封面视觉特征与混合相似度 (`backend/app/ml/vision.py` & `similarity.py`)
- 新增 `Pillow` 依赖，在 `vision.py` 实现轻量、零 GPU 的本地封面视觉特征提取器：
  - 将本地缓存封面缩放至统一尺寸，提取归一化 **HSV 色彩直方图 + 空间 2×2 颜色矩 + 水平/垂直梯度方向统计（HOG-lite）+ 亮度/对比度/饱和度** 拼接为固定 L2 归一化向量（约 64~96 维）；
  - 支持批量后台任务 `extract_visual_embeddings` 提取已缓存封面的视觉向量写入 `item_embeddings`；
  - 预留外部 `ai.embedding_endpoint` 调用支持（配置后可走外部多模态/文本 Embedding API）。
- 升级 `similarity.py` 与 `GET /api/v1/items/{id}/similar?limit=8&mode=tags|visual|hybrid`：
  - `tags`：原有标签+元数据余弦相似度；
  - `visual`：基于 `item_embeddings(modality='visual')` 的封面视觉余弦相似度；
  - `hybrid`：加权融合标签相似度（0.65）与视觉相似度（0.35）（若缺失视觉向量则平滑回退到 `tags`）。

### 3.3 AI 大模型服务 (`backend/app/services/ai.py` & `api/v1/ai.py`)
- 新增配置项：`ai.api_base`、`ai.api_key`（敏感脱敏）、`ai.model`（如 `gpt-4o-mini` / `deepseek-chat` / Ollama 模型名）、`ai.timeout_seconds`。
- **`POST /api/v1/ai/taste-report`**：
  - 聚合站内打标（含 `strength=2` 神作）、Top 演员/题材/系列、收藏夹、订阅以及 **`external_activities`（MissAV/Pornhub 等跨平台观看历史与收藏摘要）**；
  - 若配置了 `ai.api_base` + `ai.model`，调用 OpenAI-compatible `/chat/completions` 生成深度 Markdown 口味报告；未配置或调用失败时优雅降级为**本地结构化统计报告**（标记 `provider="local_fallback"`），存入 `ai_reports` 并返回。
- **`GET /api/v1/ai/reports` & `DELETE /api/v1/ai/reports/{id}`**：查看与管理历史报告。
- **`POST /api/v1/ai/nl-search`**：
  - 输入 `{"query": "2024年之后片长120分钟以上的某演员高分推荐", "page": 1, "page_size": 20}`；
  - 有 LLM 时通过 JSON Schema 提示词解析出结构化条件（`q`, `tag_type`, `tag_value`, `date_from`, `date_to`, `min_length`, `max_length`, `min_score`, `rate_status`）；无 LLM 时使用内置中英文正则/规则解析器优雅降级；
  - 执行查询并返回 `parsed_filters` + `items` 分页结果。
- **`POST /api/v1/ai/test`**：测试配置的 AI 接口连通性。
- **`POST /api/v1/ml/visual-index`**：触发后台提取封面视觉向量任务。

### 3.4 React + Tailwind 前端全面升级
1. **新增 3 个页面 & 导航入口**：
   - **收藏夹与待看清单 (`/collections`)**：左侧收藏夹列表（内置待看清单 + 自定义增删改），右侧展示作品网格与移出收藏夹操作；
   - **关注动态 (`/following`)**：管理订阅的演员/系列/厂商/题材，展示最新关注作品流与一键标记已读；
   - **跨平台历史与收藏 (`/external`)**：
     - 拖拽/点击上传浏览器书签 HTML、历史 JSON/CSV、Chrome `History` SQLite；
     - 附带一键复制的通用 JSON 导出指引（MissAV / Pornhub）及可选 Cookie 同步表单；
     - 跨平台分析仪表盘（Recharts 平台分布饼图/柱图、24 小时观影活跃曲线、高频关键词 Top 榜）；
     - 一键预览并批量转化打标、缺失番号一键补抓。
2. **现有页面与组件增强**：
   - `ItemCard` & `ItemDetailDrawer`：新增 **神作/强推 ⭐（`strength=2`）按钮**、**收藏夹下拉/弹窗**、**私有备注与私有标签编辑器**、**一键关注演员/系列按钮**、以及相似作品的 **标签 / 画风(视觉) / 混合** 切换器；
   - `SearchPage`：顶部增加 **AI 自然语言搜索框**（展示解析出的结构化筛选条件芯片并支持一键清空）；
   - `StatsPage`：新增 **AI 跨平台口味报告** 面板（一键生成、查看历史报告、清晰展示 Markdown 内容）；
   - `SettingsPage`：新增 **AI 大模型配置（Base URL / API Key / Model / 连通性测试）** 与 **视觉特征向量一键索引** 入口。
