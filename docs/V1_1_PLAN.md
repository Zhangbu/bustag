# Bustag v1.1 (Phase 5) 演进开发方案（方向 1 + 方向 2 + 方向 4）

> 本文档定义 Bustag `v1.1` 三个核心方向的数据库演进、后端 API 契约、前端交互规范及验收标准，供开发与 Code Review 严格对齐。

---

## 方向 1：爬虫可靠性与元数据富化（Track 1）

### 1.1 修复与网络容错
1. **`probe_connection` 错误信息修复 (`backend/app/crawler/engine.py`)**：
   - 当异常 `str(exc)` 为空时（如 `httpx.ConnectError`），返回 `f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__`，确保前端代理检测总能显示明确原因。
2. **多镜像域名自动故障转移（Mirror Fallback）**：
   - 新增配置项 `crawl.mirror_urls`（逗号或换行分隔的备用域名列表）与 `crawl.existmag_cookie`（布尔，默认 `false`，开启后自动附加 `existmag=all` Cookie）与 `crawl.referer`（自定义 Referer）。
   - 新增 `MirrorManager`（或集成在 `engine.py`）：按 `[root_url, *mirror_urls]` 顺序探活/尝试，主域名遭遇网络异常/TLS 错误/5xx/风控拦截时自动切换至下一个备用域名；记录各镜像本次状态与延迟，提供 `POST /api/v1/crawl/test-mirrors` 一键并发检测所有配置镜像。
3. **风控 / 反爬拦截页识别 (`backend/app/crawler/anti_bot.py` 或集成于 `engine.py`)**：
   - 定义 `BlockedByAntiBotError(RuntimeError)`；
   - 检测 HTTP 403/503 或 HTML 特征（Cloudflare `cf-challenge` / `Just a moment...` / `Attention Required` / `verify you are human` / 验证码页 / 异常空壳页）；
   - 一旦识别风控拦截，**立即中止当前镜像尝试**（触发切换备用镜像或任务失败并汇报清晰提示，绝不静默误判为空列表，也绝不尝试绕过 CAPTCHA）。

### 1.2 元数据富化（磁力链接 + 样本剧照）与新表迁移
1. **ORM 与 Alembic 迁移**：
   - 新增 `item_magnets` 表：
     - `id` (PK), `item_id` (FK -> `items.id`, ON DELETE CASCADE, INDEX)
     - `magnet_uri` (TEXT, nullable=False), `info_hash` (STR(64), nullable=True, INDEX)
     - `name` (STR(512), nullable=False), `size_text` (STR(64), nullable=True), `size_bytes` (BIGINT, nullable=True)
     - `is_hd` (BOOL, default False), `has_subtitle` (BOOL, default False)
     - `release_date` (DATE, nullable=True), `created_at` (DATETIME)
     - 唯一约束：`UNIQUE(item_id, magnet_uri)`
   - 在 `items` 表新增 `sample_images_json` (TEXT, nullable=True，存 JSON 字符串数组 `list[str]`)。
   - 生成新的 Alembic revision 迁移脚本，验证 `upgrade head` / `downgrade` 无误。
2. **解析器与落库增强 (`javbus.py` & `engine.py`)**：
   - `CrawledMagnet` 数据类与 `CrawledItem.magnets`、`CrawledItem.sample_images`；
   - `JavBusAdapter.parse_detail_page` 解析详情页样本剧照（`#sample-waterfall a.sample-box[href]` / `img[src]`）与磁力链接行（支持直接嵌在 HTML 中的磁力表格及大小/高清/字幕标记解析，兼容 `size_text` 解析为 `size_bytes`）；
   - `AsyncCrawlerEngine._save_item` 幂等同步 `ItemMagnet` 与 `sample_images_json`；
   - `GET /api/v1/items/{item_id}` (`ItemDetail`) 返回 `magnets: list[ItemMagnetRead]` 与 `sample_images: list[str]`。
3. **通用可配置 CSS 站点适配器 (`backend/app/crawler/generic_css.py`)**：
   - 实现 `GenericCSSAdapter(BaseSiteAdapter)`，支持通过 JSON 选择器配置解析任意类似站点，并在适配器注册表中注册 `javbus` 与 `generic_css`。

---

## 方向 2：推荐算法与自动化闭环进阶（Track 2）

### 2.1 自动增量重训闭环
- 新增配置项：
  - `ml.auto_retrain_enabled`（默认 `false`）
  - `ml.auto_retrain_every_n`（默认 `30`，每累计新增 N 条用户打标自动触发后台 `train` 任务，训练完成后自动重算推荐）
  - `ml.last_retrain_sample_count`（内部状态或由最近激活 `ModelVersion.sample_count` 动态计算）
- 在 `ratings.py` 完成打标/纠错/批量打标后，通过轻量钩子检查：若 `auto_retrain_enabled=true` 且当前总 `USER_RATE` 数 >= `min_train_samples` 且相比最近一次激活模型的 `sample_count` 增量 >= `auto_retrain_every_n`，且当前无 `pending/running` 的 `train` 任务，则自动提交一个后台 `train` 任务（`auto_recompute=True`）。

### 2.2 时间衰减权重（Time Decay）
- 新增配置项 `ml.time_decay_half_life_days`（默认 `180`，`0` 表示关闭衰减）。
- `ItemFeatureRecord` 增加 `rated_at: datetime | None`。
- `trainer.py` 计算每个样本的权重：`w_i = max(0.1, 0.5 ** (age_days / half_life_days))`（当 `half_life_days > 0`），并在 `cross_validate`（通过 `params={"clf__sample_weight": weights}`）和最终全量 `pipeline.fit(features, y, clf__sample_weight=weights)` 中生效。

### 2.3 相似作品推荐（Item-to-Item Similarity）
- 新增 `backend/app/ml/similarity.py`：
  - 优先复用当前激活模型的 `features` 特征转换器（无模型时临时基于库内作品标签/系列构建 `TfidfVectorizer` 降级计算），对目标作品与候选作品计算余弦相似度（`cosine_similarity`），返回 Top-K（默认 8 条）相似作品及相似度分数 `similarity`（`0.0~1.0`）。
- 新增接口：`GET /api/v1/items/{item_id}/similar?limit=8`（返回 `items: list[SimilarItemRead]`）。

### 2.4 冷启动引导（Onboarding）
- 新增接口：
  - `GET /api/v1/ml/onboarding/status`：返回 `user_rated_count`、`min_train_samples`、`needs_onboarding`（无激活模型且打标数 < 阈值）、推荐展示的高频热门演员（Top 15）与热门题材（Top 20）；
  - `POST /api/v1/ml/onboarding/apply`：接收用户勾选的 `liked_stars`、`liked_genres`、`disliked_genres`，一键批量写入 `PreferenceRule`（白名单/黑名单），并可选将命中白名单的未评分作品初始化为推荐或提示前往打标。

---

## 方向 4：前端交互、推送通知与运维工程化（Track 4）

### 4.1 后端通知与热备份能力
1. **推送通知服务 (`backend/app/services/notifications.py` & `api/v1/notifications.py`)**：
   - 支持配置与发送多通道通知（统一通过 `httpx.AsyncClient` 异步发送，支持 mock 测试）：
     - **Generic Webhook**（自定义 JSON POST）
     - **Telegram Bot**（`bot_token` + `chat_id`）
     - **Bark**（`bark_url`）
     - **企业微信机器人**（`wecom_webhook_url`）
   - 配置项存入 `app_settings`：`notify.enabled`、`notify.channels`、`notify.webhook_url`、`notify.telegram_token`、`notify.telegram_chat_id`、`notify.bark_url`、`notify.wecom_url`。
   - 提供 `POST /api/v1/notifications/test` 一键测试推送。
   - 在定时/自动爬取并完成推荐后，若 `notify.enabled=true` 且本次有新增或新推荐，异步发送摘要通知（今日新增数、高分推荐 Top 3 番号及匹配度）。
2. **在线热备份与数据导出 (`backend/app/api/v1/backup.py`)**：
   - `GET /api/v1/backup/sqlite`：使用 SQLite `VACUUM INTO`（或 `sqlite3.backup`）生成一致性热备文件并通过 `FileResponse` 下载（完成后清理临时文件）。
   - `GET /api/v1/backup/ratings?format=csv|json`：导出全部用户打标与系统推荐记录（CSV / JSON 下载）。
3. **测试警告清理**：
   - 替换任何触发 Starlette `HTTP_422_UNPROCESSABLE_ENTITY` 弃用警告的引用（如 `status.HTTP_422_UNPROCESSABLE_CONTENT` 或对应断言），确保 `pytest` 0 warnings（或尽量消除自身引发的警告）。

### 4.2 前端 React + Tailwind 升级
1. **作品详情抽屉 (`frontend/src/components/ItemDetailDrawer.tsx`)**：
   - 在推荐页、打标页、检索页点击作品标题/详情按钮打开右侧抽屉，展示：
     - 完整元数据（番号、标题、发行日期、片长、系列、完整标签）；
     - 样本剧照画廊（遵循全局隐私模式，点击灯箱放大）；
     - 磁力链接列表（高清/中字徽章、大小、一键复制磁力链接）；
     - 完整特征贡献拆解（正/负向柱状可视化条）；
     - 相似作品推荐（调用 `/api/v1/items/{id}/similar`，点击可切换查看）。
2. **移动端极速打标手势与 PWA**：
   - 添加 `frontend/public/manifest.json` 并在 `index.html` 中引入；
   - 在 `TaggingPage` 增加触摸滑动手势（Touch `onTouchStart` / `onTouchMove` / `onTouchEnd`，左滑阈值 -> 不喜欢，右滑阈值 -> 喜欢，带平滑位移与颜色反馈）与移动端底部快捷导航栏。
3. **冷启动引导面板**：
   - 在推荐页/模型页检测到 `needs_onboarding=true` 且尚无模型时，展示可关闭/可打开的冷启动偏好选择向导，一键勾选喜欢的演员和题材并应用规则。
4. **设置页与模型页增强**：
   - 设置页新增：**多镜像域名配置 + 一键测速**、**推送通知渠道配置 + 测试推送**、**自动增量重训与时间衰减半衰期配置**、**SQLite 热备份下载与打标数据 CSV/JSON 导出**。
