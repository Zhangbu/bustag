# Bustag Cinema Noir Design System（暗黑影院海报风）

> 灵感来源：Infuse / Plex / Letterboxd / Netflix。核心原则：**海报是主角，界面退居幕后**。彻底去除默认 AI 后台模板的蓝紫色（`indigo-*`）与冷蓝灰（`slate-*`），改用深邃炭黑（`zinc-950` / `#09090B`）+ 暖电影金（`amber-400/500`）+ 极细发丝边框（`white/[0.07]`）。

---

## 1. 色彩体系（Color Tokens）

| 角色 | Dark 模式（主推） | Light 模式 | 说明 |
| :--- | :--- | :--- | :--- |
| 页面画布 | `#09090B` (`dark:bg-[#09090B]`) | `#F5F5F7` (`bg-[#F5F5F7]`) | 纯净中性黑/浅灰，不偏蓝 |
| 一级容器（卡片/侧栏） | `#121216` (`dark:bg-[#121216]`) | `#FFFFFF` (`bg-white`) | 搭配 `border-black/[0.06] dark:border-white/[0.07]` |
| 二级抬升（输入框/悬浮） | `#1A1A20` (`dark:bg-[#1A1A20]`) | `#F4F4F5` (`bg-zinc-100`) | 悬浮边框 `dark:border-white/[0.14]` |
| 主强调色（Brand Accent） | `amber-400` / `amber-500` (`#F59E0B`) | `amber-600` (`#D97706`) | 主按钮、激活导航、焦点环、神作星标 |
| 正向/喜欢/高匹配 | `emerald-400` / `emerald-500` | `emerald-600` | 仅用于语义状态，低饱和度透明底 |
| 负向/不喜欢/危险 | `rose-400` / `rose-500` | `rose-600` | 仅用于语义状态 |
| 文本层级 | `zinc-100` / `zinc-400` / `zinc-500` | `zinc-900` / `zinc-600` / `zinc-400` | 禁止使用 `slate-*` |

**环境氛围**：Dark 模式下 `body` 顶部保留极克制的暖金影院环境光：
`background-image: radial-gradient(ellipse 70% 35% at 50% -8%, rgba(245, 158, 11, 0.07), transparent);`

---

## 2. 导航与空间架构（`Layout.tsx`）

### PC 端（`lg:` >= 1024px）：左侧极简可收起侧边栏
- 宽度：展开 `w-[224px]`，收起 `w-[68px]`（状态持久化至 `localStorage`）。
- 视觉：`bg-[#0D0D11]/95 border-r border-white/[0.06]`，顶部品牌标为 `Film` 图标 + 暖金微光底 + `Bustag` 字标。
- 分组导航（带 10px 极细分组小标题，收起时隐藏小标题仅留居中图标 + `title` 提示）：
  - **发现**：推荐（`/`）、极速打标（`/tagging`）、全局检索（`/search`）
  - **片库**：收藏夹（`/collections`）、关注动态（`/following`）、外部历史（`/external`）、本地媒体（`/local`）
  - **智能**：模型实验室（`/model`）、偏好画像（`/stats`）、规则管理（`/rules`）
  - **系统**：任务中心（`/tasks`）、系统设置（`/settings`）
- 激活态：左侧 2.5px 暖金竖条 + `bg-amber-500/12 text-amber-400`。
- 侧栏底部工具坞：主题切换、隐私模糊（`P`）、老板键（`B`）、任务抽屉（带运行数量暖金徽标）、当前用户 + 退出。
- 主内容区：`max-w-[1600px] mx-auto px-6 py-6`，把横向视野还给海报墙。

### 移动端（`< lg`）：轻盈磨砂顶栏 + 底部 Tab 栏
- 顶栏 `h-14`：左侧精简 Logo，右侧单手易点按的隐私模糊、老板键、任务抽屉、主题切换。
- 底部 Tab 栏：`bg-[#09090B]/90 backdrop-blur-2xl border-t border-white/[0.07]`，激活态暖金 `text-amber-400`。

---

## 3. 核心海报卡片（`ItemCard.tsx`）

**视觉减法原则**：海报占绝对主角，辅助操作默认隐藏、悬停浮现（Hover Reveal）。

1. **海报区**：
   - 比例 `aspect-[16/10]`，封面 `object-cover transition duration-500 group-hover:scale-[1.04]`；
   - 底部自然暗角渐变 `bg-gradient-to-t from-black/90 via-black/25 to-transparent`；
   - 左上角：毛玻璃匹配度徽章（`bg-black/60 backdrop-blur-md border border-white/10`，内含绿/红圆点 + 百分比）+ 仅在激活时显示的 `神作 ⭐` / `白名单` 微标；
   - 右上角：等宽字体番号胶囊（`font-mono text-[11px] bg-black/60 backdrop-blur-md text-zinc-100`）；
   - **海报底部 Hover 快捷操作栏**：PC 端默认 `opacity-0 translate-y-1 group-hover:opacity-100 group-hover:translate-y-0`（移动端可通过点击进入详情或始终轻显示），包含 4 个紧凑毛玻璃圆形图标按钮：强推（⭐）、加入收藏夹（🔖）、关注演员（👤）、打开详情（↗）。彻底移除卡片下方原先占满一行的 4 个边框文字按钮！
2. **精简信息区（`p-3`）**：
   - 标题：`line-clamp-2 text-[13px] font-medium leading-snug text-zinc-900 dark:text-zinc-100 hover:text-amber-500 dark:hover:text-amber-400`；
   - 单行元数据：`发行日期 · 片长 · 首位演员`（`text-[11px] text-zinc-500 dark:text-zinc-400`），最右侧保留轻量「详情」入口；
   - 推荐理由（`showReasons` 开启时）：最多展示 3 条极简细胶囊；
   - 标签：最多展示 4 个低对比度微胶囊（`bg-zinc-100 dark:bg-white/[0.05] text-zinc-600 dark:text-zinc-400`），多余折叠为 `+N`；
   - 底部 `actions` 插槽（打标/推荐操作按钮）：使用低饱和度玻璃态分段按钮，不再使用刺眼的高饱和纯绿/纯红方块。

---

## 4. 详情抽屉、登录页与通用组件

- **`ItemDetailDrawer.tsx`**：暗黑影院详情面板（`bg-white dark:bg-[#0E0E12]`），顶部封面区增加低透明度模糊封面氛围底图（Hero Backdrop），剧照墙采用影院画廊比例。
- **`LoginPage.tsx`**：极简暗黑影院入口，深黑底 `#09090B` + 暖琥珀顶部聚光灯，磨砂黑玻璃卡片，去掉所有紫色光球和网格线。
- **所有页面统一规范**：
  - 全站搜索替换残余 `indigo-*` → `amber-*`，`slate-*` → `zinc-*`；
  - 按钮规范：主按钮 `.btn-primary` 为暖金黑字（`bg-amber-500 hover:bg-amber-400 text-zinc-950 font-semibold`），克制而有高级感；
  - 保留所有既有功能、快捷键、API 绑定与移动端探探滑卡行为，零功能回归。
