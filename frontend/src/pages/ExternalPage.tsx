import { useMemo, useRef, useState, type DragEvent, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Copy,
  ExternalLink,
  FileJson,
  FileUp,
  Globe2,
  History,
  KeyRound,
  Loader2,
  RefreshCw,
  Trash2,
  Upload,
  Wand2,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  useClearExternalActivities,
  useConvertExternalRatings,
  useCreateApiToken,
  useCrawlMissingExternal,
  useDeleteExternalActivity,
  useEnrichExternalTags,
  useExternalActivities,
  useExternalAnalytics,
  useExternalSync,
  useGenerateUserscript,
  useImportExternalFile,
} from "../api/hooks";
import type {
  ConvertRatingsResponse,
  EnrichTagsResponse,
  ExternalActivityType,
  ExternalImportResponse,
  ExternalPlatform,
  ExternalSyncResponse,
} from "../api/types";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  Pagination,
  SectionCard,
  Spinner,
  StatCard,
} from "../components/ui";
import { errorMessage, formatDateTime } from "../lib/utils";

const TOOLTIP_STYLE = {
  backgroundColor: "#121216",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: 12,
  color: "#E4E4E7",
  fontSize: 12,
};

const PIE_COLORS = ["#F59E0B", "#10B981", "#F43F5E", "#A1A1AA", "#D97706", "#71717A"];

const PLATFORM_LABELS: Record<string, string> = {
  missav: "MissAV",
  pornhub: "Pornhub",
  javbus: "JavBus",
  javdb: "JavDB",
  other: "其他",
};

const ACTIVITY_LABELS: Record<string, string> = {
  watch: "观看",
  favorite: "收藏",
  playlist: "播放列表",
};

const JSON_GUIDE = `{
  "items": [
    {
      "platform": "missav",
      "activity_type": "favorite",
      "url": "https://missav.com/dm13/ssis-001",
      "title": "SSIS-001 标题",
      "fanhao": "SSIS-001",
      "tags": ["chinese-subtitle", "hd"],
      "watch_count": 3,
      "activity_at": "2024-05-01T20:30:00"
    },
    {
      "platform": "pornhub",
      "activity_type": "watch",
      "url": "https://www.pornhub.com/view_video.php?viewkey=ph64abc123",
      "title": "Video Title",
      "tags": ["milf"],
      "watch_count": 5,
      "activity_at": "2024-06-12T22:15:00"
    }
  ]
}`;

export function ExternalPage() {
  const toast = useToast();
  const analytics = useExternalAnalytics();
  const importFile = useImportExternalFile();
  const sync = useExternalSync();
  const convertRatings = useConvertExternalRatings();
  const enrichTags = useEnrichExternalTags();
  const crawlMissing = useCrawlMissingExternal();
  const deleteActivity = useDeleteExternalActivity();
  const clearActivities = useClearExternalActivities();
  const createToken = useCreateApiToken();
  const generateUserscript = useGenerateUserscript();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [importType, setImportType] = useState<ExternalActivityType>("watch");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [importResult, setImportResult] = useState<ExternalImportResponse | null>(null);
  const [copied, setCopied] = useState(false);

  const [syncPlatform, setSyncPlatform] = useState<ExternalPlatform>("missav");
  const [syncUrl, setSyncUrl] = useState("");
  const [syncCookie, setSyncCookie] = useState("");
  const [syncType, setSyncType] = useState<ExternalActivityType>("favorite");
  const [syncResult, setSyncResult] = useState<ExternalSyncResponse | null>(null);

  const [includeFavorites, setIncludeFavorites] = useState(true);
  const [includeWatches, setIncludeWatches] = useState(false);
  const [minWatchCount, setMinWatchCount] = useState("2");
  const [favoriteStrength, setFavoriteStrength] = useState("2");
  const [overwriteExisting, setOverwriteExisting] = useState(false);
  const [convertResult, setConvertResult] = useState<ConvertRatingsResponse | null>(null);
  const [enrichResult, setEnrichResult] = useState<EnrichTagsResponse | null>(null);

  const [filterPlatform, setFilterPlatform] = useState("");
  const [filterType, setFilterType] = useState("");
  const [filterMatched, setFilterMatched] = useState("");
  const [filterQ, setFilterQ] = useState("");
  const [page, setPage] = useState(1);
  const [crawlMessage, setCrawlMessage] = useState<string | null>(null);

  const [scriptPlatform, setScriptPlatform] = useState<"missav" | "pornhub">("missav");
  const [scriptToken, setScriptToken] = useState<string | null>(null);
  const [scriptTokenPrefix, setScriptTokenPrefix] = useState<string | null>(null);
  const [scriptText, setScriptText] = useState("");
  const [scriptCopied, setScriptCopied] = useState(false);

  const activityParams = useMemo(
    () => ({
      platform: filterPlatform || undefined,
      activity_type: filterType || undefined,
      matched:
        filterMatched === "matched"
          ? true
          : filterMatched === "unmatched"
            ? false
            : undefined,
      q: filterQ.trim() || undefined,
      page,
      page_size: 10,
    }),
    [filterPlatform, filterType, filterMatched, filterQ, page],
  );
  const activities = useExternalActivities(activityParams);
  const analyticsData = analytics.data;

  const hourlyData = useMemo(
    () =>
      Array.from({ length: 24 }, (_, hour) => ({
        hour: `${String(hour).padStart(2, "0")}:00`,
        count: analyticsData?.hourly_distribution?.[hour] ?? 0,
      })),
    [analyticsData?.hourly_distribution],
  );

  const platformData = useMemo(
    () =>
      (analyticsData?.by_platform ?? []).map((entry) => ({
        name: PLATFORM_LABELS[entry.platform] ?? entry.platform,
        value: entry.total,
    })),
    [analyticsData?.by_platform],
  );

  const keywordData = useMemo(
    () =>
      (analyticsData?.top_keywords ?? []).slice(0, 10).map((entry) => ({
        keyword: entry.keyword,
        count: entry.count,
      })),
    [analyticsData?.top_keywords],
  );

  const pickFile = (file: File | null | undefined) => {
    if (!file) return;
    setSelectedFile(file);
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    pickFile(event.dataTransfer.files?.[0]);
  };

  const handleImportFile = async () => {
    if (!selectedFile) {
      toast("请先选择要导入的文件", { tone: "info" });
      return;
    }
    try {
      const result = await importFile.mutateAsync({
        file: selectedFile,
        defaultActivityType: importType,
      });
      setImportResult(result);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      toast(
        `导入完成：新增 ${result.imported}，更新 ${result.updated}，命中站内 ${result.matched_items}`,
        { tone: "success" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleCopyGuide = async () => {
    try {
      await navigator.clipboard.writeText(JSON_GUIDE);
      setCopied(true);
      toast("通用 JSON 模板已复制", { tone: "success" });
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      toast("复制失败，请手动选择文本复制", { tone: "error" });
    }
  };

  const generateScript = async (
    platform: "missav" | "pornhub",
    existingToken: string | null,
  ) => {
    try {
      let token = existingToken;
      if (!token) {
        const created = await createToken.mutateAsync(
          `油猴脚本直推 (${platform === "missav" ? "MissAV" : "Pornhub"})`,
        );
        token = created.token;
        setScriptToken(created.token);
        setScriptTokenPrefix(created.token_prefix);
      }
      const template = await generateUserscript.mutateAsync(platform);
      const rendered = template.script
        .split(template.origin_placeholder)
        .join(window.location.origin)
        .split(template.token_placeholder)
        .join(token);
      setScriptText(rendered);
      setScriptCopied(false);
      toast("油猴脚本已生成，复制后粘贴到 Tampermonkey 即可使用", {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleScriptPlatformChange = (next: "missav" | "pornhub") => {
    setScriptPlatform(next);
    setScriptText("");
    if (scriptToken) {
      void generateScript(next, scriptToken);
    }
  };

  const handleCopyScript = async () => {
    if (!scriptText) return;
    try {
      await navigator.clipboard.writeText(scriptText);
      setScriptCopied(true);
      toast("油猴脚本已复制到剪贴板", { tone: "success" });
      window.setTimeout(() => setScriptCopied(false), 2000);
    } catch {
      toast("复制失败，请手动选择脚本内容复制", { tone: "error" });
    }
  };

  const handleSync = async (event: FormEvent) => {
    event.preventDefault();
    if (!syncUrl.trim()) {
      toast("请填写收藏页 URL", { tone: "error" });
      return;
    }
    try {
      const result = await sync.mutateAsync({
        platform: syncPlatform,
        url: syncUrl.trim(),
        cookie: syncCookie.trim(),
        activity_type: syncType,
      });
      setSyncResult(result);
      toast(
        `同步完成：解析 ${result.parsed} 条，新增 ${result.imported} 条`,
        { tone: "success" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleConvert = async (dryRun: boolean) => {
    const minWatch = Number(minWatchCount);
    if (!Number.isFinite(minWatch) || minWatch < 1) {
      toast("高频观看阈值需为正整数", { tone: "error" });
      return;
    }
    try {
      const result = await convertRatings.mutateAsync({
        dry_run: dryRun,
        include_favorites: includeFavorites,
        include_watches: includeWatches,
        min_watch_count: Math.round(minWatch),
        favorite_strength: Number(favoriteStrength),
        overwrite_existing: overwriteExisting,
      });
      setConvertResult(result);
      toast(
        dryRun
          ? `预览：可转化 ${result.candidate_count} 部作品`
          : `已成功转化 ${result.converted} 部作品为喜欢`,
        { tone: "success" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleEnrichTags = async () => {
    try {
      const result = await enrichTags.mutateAsync();
      setEnrichResult(result);
      toast(
        result.tags_added > 0
          ? `已同步 ${result.items_updated} 部作品，新增 ${result.tags_added} 个外部标签`
          : "站内作品的外部标签已是最新",
        { tone: result.tags_added > 0 ? "success" : "info" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleCrawlMissing = async () => {
    try {
      const result = await crawlMissing.mutateAsync();
      setCrawlMessage(
        result.fanhao_count > 0
          ? `已提交 ${result.fanhao_count} 个缺失番号补抓任务${result.job_id ? `（#${result.job_id}）` : ""}`
          : result.message || "没有缺失番号需要补抓",
      );
      toast(
        result.fanhao_count > 0
          ? `已提交 ${result.fanhao_count} 个番号补抓`
          : "没有缺失番号需要补抓",
        { tone: result.fanhao_count > 0 ? "success" : "info" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDeleteActivity = async (activityId: number) => {
    try {
      await deleteActivity.mutateAsync(activityId);
      toast("记录已删除", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm("确定清空全部外部观看历史与收藏记录吗？")) return;
    try {
      const result = await clearActivities.mutateAsync();
      setConvertResult(null);
      toast(`已清理 ${result.deleted} 条外部记录`, { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="跨平台历史与收藏"
        description="导入 MissAV / Pornhub / JavBus / JavDB 等平台的观看历史与收藏，分析跨平台口味并将外部收藏转化为站内评分。"
        actions={
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void analytics.refetch()}
            disabled={analytics.isFetching}
          >
            <RefreshCw
              size={15}
              className={analytics.isFetching ? "animate-spin" : ""}
            />
            刷新分析
          </button>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard
          label="外部记录"
          value={analyticsData?.total_activities ?? 0}
          icon={History}
          accent="text-amber-500"
        />
        <StatCard
          label="观看次数"
          value={analyticsData?.total_watches ?? 0}
          icon={Clock3}
          accent="text-amber-500"
        />
        <StatCard
          label="收藏条数"
          value={analyticsData?.total_favorites ?? 0}
          icon={Globe2}
          accent="text-emerald-500"
        />
        <StatCard
          label="已匹配站内"
          value={analyticsData?.matched_count ?? 0}
          icon={CheckCircle2}
          accent="text-emerald-500"
        />
        <StatCard
          label="缺失番号"
          value={analyticsData?.missing_fanhao_count ?? 0}
          hint="可一键提交爬虫补抓"
          icon={AlertTriangle}
          accent="text-amber-500"
        />
      </div>

      <div className="mb-5 grid items-start gap-5 xl:grid-cols-2">
        <SectionCard
          title="导入浏览器书签 / 历史文件"
          description="支持 Netscape 书签 HTML、通用 JSON / CSV、Chrome/Edge History SQLite 副本，自动识别格式并匹配站内番号。"
        >
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-zinc-500 dark:text-zinc-400">默认活动类型</span>
            <select
              className="input w-auto py-1.5 text-xs"
              value={importType}
              onChange={(event) =>
                setImportType(event.target.value as ExternalActivityType)
              }
            >
              <option value="watch">观看历史</option>
              <option value="favorite">收藏</option>
              <option value="playlist">播放列表</option>
            </select>
          </div>
          <div
            className={`flex flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition ${
              dragging
                ? "border-amber-400 bg-amber-50 dark:bg-amber-500/10"
                : "border-zinc-300 bg-zinc-50/60 dark:border-white/[0.10] dark:bg-[#121216]/40"
            }`}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <Upload size={22} className="text-amber-500" />
            <p className="text-sm font-medium text-zinc-700 dark:text-zinc-200">
              拖拽文件到这里，或点击选择文件
            </p>
            <p className="text-[11px] text-zinc-400">
              书签 HTML / JSON / CSV / Chrome History SQLite
            </p>
            <input
              ref={fileInputRef}
              type="file"
              className="hidden"
              accept=".html,.htm,.json,.csv,.sqlite,.sqlite3,.db"
              onChange={(event) => pickFile(event.target.files?.[0])}
            />
            <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
              <button
                type="button"
                className="btn-secondary py-1.5 text-xs"
                onClick={() => fileInputRef.current?.click()}
              >
                <FileUp size={14} />
                选择文件
              </button>
              {selectedFile && (
                <button
                  type="button"
                  className="btn-primary py-1.5 text-xs"
                  disabled={importFile.isPending}
                  onClick={() => void handleImportFile()}
                >
                  {importFile.isPending ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Upload size={14} />
                  )}
                  开始导入
                </button>
              )}
            </div>
            {selectedFile && (
              <p className="mt-1 max-w-full truncate text-xs font-medium text-amber-600 dark:text-amber-300">
                已选择：{selectedFile.name}（{(selectedFile.size / 1024).toFixed(1)} KB）
              </p>
            )}
          </div>
          {importResult && (
            <div className="mt-3 space-y-2 rounded-xl border border-emerald-300/60 bg-emerald-50 p-3 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
              <div className="flex flex-wrap gap-x-4 gap-y-1 font-medium">
                <span>新增 {importResult.imported}</span>
                <span>更新 {importResult.updated}</span>
                <span>跳过 {importResult.skipped}</span>
                <span>匹配站内 {importResult.matched_items}</span>
              </div>
              {importResult.missing_fanhaos.length > 0 && (
                <div>
                  <p className="mb-1 font-semibold">
                    未匹配番号（{importResult.missing_fanhaos.length}）：
                  </p>
                  <div className="flex max-h-24 flex-wrap gap-1 overflow-auto">
                    {importResult.missing_fanhaos.slice(0, 60).map((fanhao) => (
                      <span
                        key={fanhao}
                        className="badge bg-white/80 font-mono text-emerald-800 dark:bg-[#121216]/60 dark:text-emerald-300"
                      >
                        {fanhao}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="mt-4 rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-xs font-semibold text-zinc-700 dark:text-zinc-200">
                <FileJson size={14} className="text-amber-500" />
                通用 JSON 导出指引（MissAV / Pornhub）
              </p>
              <button
                type="button"
                className="btn-ghost py-1 text-xs"
                onClick={() => void handleCopyGuide()}
              >
                {copied ? <CheckCircle2 size={13} /> : <Copy size={13} />}
                {copied ? "已复制" : "一键复制模板"}
              </button>
            </div>
            <p className="mb-2 text-[11px] leading-5 text-zinc-500 dark:text-zinc-400">
              可从浏览器书签导出 HTML、历史记录插件导出 JSON/CSV，或按以下结构整理外部记录后通过「导入 JSON」接口写入；亦可直接上传上述文件自动识别。
            </p>
            <pre className="max-h-48 overflow-auto rounded-lg bg-zinc-950 p-3 font-mono text-[10px] leading-4 text-zinc-200">
              {JSON_GUIDE}
            </pre>
          </div>
        </SectionCard>

        <SectionCard
          title="油猴脚本一键直推"
          description="在 MissAV / Pornhub 页面安装 Tampermonkey 脚本：仅读取你当前浏览页面的 DOM 并在 localStorage 累积，点击悬浮按钮通过 GM_xmlhttpRequest 直接推送到本实例，不包含任何自动翻页或验证码绕过逻辑。"
        >
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex rounded-xl bg-zinc-100 p-1 dark:bg-white/[0.04]">
              {(["missav", "pornhub"] as const).map((platform) => (
                <button
                  key={platform}
                  type="button"
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    scriptPlatform === platform
                      ? "bg-white text-amber-600 shadow-sm dark:bg-[#1E1E26] dark:text-amber-400"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                  onClick={() => handleScriptPlatformChange(platform)}
                >
                  {platform === "missav" ? "MissAV" : "Pornhub"}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn-primary py-1.5 text-xs"
              disabled={createToken.isPending || generateUserscript.isPending}
              onClick={() => void generateScript(scriptPlatform, scriptToken)}
            >
              {createToken.isPending || generateUserscript.isPending ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <KeyRound size={14} />
              )}
              {scriptToken ? "重新生成脚本" : "一键创建 Token 并生成脚本"}
            </button>
            {scriptTokenPrefix && (
              <span className="badge bg-emerald-500/10 font-mono text-emerald-700 dark:text-emerald-300">
                Token 前缀 {scriptTokenPrefix}…
              </span>
            )}
            <button
              type="button"
              className="btn-secondary py-1.5 text-xs"
              disabled={!scriptText}
              onClick={() => void handleCopyScript()}
            >
              {scriptCopied ? <CheckCircle2 size={14} /> : <Copy size={14} />}
              {scriptCopied ? "已复制" : "一键复制脚本"}
            </button>
          </div>

          {scriptText ? (
            <pre className="mt-4 max-h-72 overflow-auto rounded-xl bg-zinc-950 p-3 font-mono text-[10px] leading-4 text-zinc-200">
              {scriptText}
            </pre>
          ) : (
            <p className="mt-4 rounded-xl border border-dashed border-zinc-200 px-3 py-6 text-center text-xs text-zinc-400 dark:border-white/[0.10]">
              选择平台后点击「一键创建 Token 并生成脚本」，脚本会自动注入当前访问地址与 API Token。
            </p>
          )}

          <div className="mt-4 rounded-xl border border-amber-200/60 bg-amber-50 p-3 text-[11px] leading-5 text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
            <AlertTriangle size={13} className="mr-1 inline" />
            合规提示：脚本只采集你当前正在浏览的页面内容，不会在后台强行翻页、不绕过验证码或 Cloudflare。请仅用于推送你有权访问的个人观看/收藏数据。
          </div>
        </SectionCard>

        <SectionCard
          title="可选授权 Cookie 同步"
          description="使用你自己导出的 Cookie 尝试拉取个人收藏页；遇到 Cloudflare / 验证码 / 403 会立即安全中止，绝不绕过验证，请改用文件导入。"
        >
          <form className="space-y-3" onSubmit={(event) => void handleSync(event)}>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="label">平台</label>
                <select
                  className="input"
                  value={syncPlatform}
                  onChange={(event) =>
                    setSyncPlatform(event.target.value as ExternalPlatform)
                  }
                >
                  <option value="missav">MissAV</option>
                  <option value="pornhub">Pornhub</option>
                  <option value="javbus">JavBus</option>
                  <option value="javdb">JavDB</option>
                  <option value="other">其他</option>
                </select>
              </div>
              <div>
                <label className="label">活动类型</label>
                <select
                  className="input"
                  value={syncType}
                  onChange={(event) =>
                    setSyncType(event.target.value as ExternalActivityType)
                  }
                >
                  <option value="favorite">收藏</option>
                  <option value="watch">观看历史</option>
                  <option value="playlist">播放列表</option>
                </select>
              </div>
            </div>
            <div>
              <label className="label">目标收藏页 URL</label>
              <input
                className="input font-mono text-xs"
                value={syncUrl}
                onChange={(event) => setSyncUrl(event.target.value)}
                placeholder="https://missav.com/... 或 https://www.pornhub.com/users/.../favorites"
              />
            </div>
            <div>
              <label className="label">Cookie（仅本地请求使用，不会上传第三方）</label>
              <textarea
                className="input min-h-[76px] font-mono text-xs"
                value={syncCookie}
                onChange={(event) => setSyncCookie(event.target.value)}
                placeholder="从已登录浏览器复制 Cookie 请求头"
              />
            </div>
            <button
              type="submit"
              className="btn-secondary"
              disabled={sync.isPending}
            >
              {sync.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Globe2 size={15} />
              )}
              授权同步
            </button>
          </form>

          {syncResult && (
            <div className="mt-3 rounded-xl border border-emerald-300/60 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
              同步完成：解析 {syncResult.parsed} 条，新增 {syncResult.imported} 条，更新{" "}
              {syncResult.updated} 条，匹配站内 {syncResult.matched_items} 条
            </div>
          )}

          <div className="mt-4 rounded-xl border border-amber-300/60 bg-amber-50 p-3 text-[11px] leading-5 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
            <AlertTriangle size={13} className="mr-1 inline" />
            请遵守目标平台条款与当地法律，仅同步你有权访问的个人数据；遇到人机验证时系统会中止并提示使用浏览器导出文件导入。
          </div>
        </SectionCard>

        <SectionCard
          title="外部记录转化站内评分"
          description="将匹配到站内作品的外部收藏 / 高频观看批量转化为「喜欢」评分；默认不覆盖已有评分。"
        >
          <div className="grid gap-4 lg:grid-cols-[1fr_auto]">
            <div className="flex flex-wrap items-center gap-4 text-sm text-zinc-600 dark:text-zinc-300">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-amber-500"
                  checked={includeFavorites}
                  onChange={(event) => setIncludeFavorites(event.target.checked)}
                />
                收藏记录
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-amber-500"
                  checked={includeWatches}
                  onChange={(event) => setIncludeWatches(event.target.checked)}
                />
                高频观看
              </label>
              <label className="flex items-center gap-2 text-xs">
                观看阈值
                <input
                  type="number"
                  min={1}
                  className="input w-20 py-1 text-xs"
                  value={minWatchCount}
                  onChange={(event) => setMinWatchCount(event.target.value)}
                />
              </label>
              <label className="flex items-center gap-2 text-xs">
                收藏强度
                <select
                  className="input w-24 py-1 text-xs"
                  value={favoriteStrength}
                  onChange={(event) => setFavoriteStrength(event.target.value)}
                >
                  <option value="1">普通(1)</option>
                  <option value="2">强推(2)</option>
                </select>
              </label>
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-amber-500"
                  checked={overwriteExisting}
                  onChange={(event) => setOverwriteExisting(event.target.checked)}
                />
                覆盖已有用户评分
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="btn-secondary py-1.5 text-xs"
                disabled={convertRatings.isPending}
                onClick={() => void handleConvert(true)}
              >
                {convertRatings.isPending ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Wand2 size={14} />
                )}
                预览转化
              </button>
              <button
                type="button"
                className="btn-primary py-1.5 text-xs"
                disabled={convertRatings.isPending}
                onClick={() => void handleConvert(false)}
              >
                <CheckCircle2 size={14} />
                立即批量转化
              </button>
            </div>
          </div>

          {convertResult && (
            <div className="mt-4 rounded-xl border border-zinc-200 p-3 text-xs dark:border-white/[0.10]">
              <div className="flex flex-wrap items-center gap-3 font-medium text-zinc-700 dark:text-zinc-200">
                <span className="badge bg-amber-500/10 text-amber-700 dark:text-amber-300">
                  {convertResult.dry_run ? "预览结果" : "已执行转化"}
                </span>
                <span>可转化 {convertResult.candidate_count} 部</span>
                {!convertResult.dry_run && (
                  <span>已转化 {convertResult.converted} 部</span>
                )}
                {convertResult.skipped_existing > 0 && (
                  <span className="text-amber-600 dark:text-amber-300">
                    跳过已有评分 {convertResult.skipped_existing} 部
                  </span>
                )}
              </div>
              {convertResult.candidates.length > 0 && (
                <div className="mt-3 grid gap-1.5 sm:grid-cols-2 xl:grid-cols-3">
                  {convertResult.candidates.slice(0, 60).map((candidate) => (
                    <div
                      key={candidate.item_id}
                      className="flex items-center gap-2 rounded-lg bg-zinc-50 px-2 py-1.5 dark:bg-[#1A1A20]/60"
                    >
                      <span className="font-mono font-semibold text-zinc-700 dark:text-zinc-200">
                        {candidate.fanhao ?? `#${candidate.item_id}`}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-zinc-500 dark:text-zinc-400">
                        {candidate.title}
                      </span>
                      <span
                        className={`badge ${
                          candidate.strength >= 2
                            ? "bg-amber-400/20 text-amber-700 dark:text-amber-300"
                            : "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                        }`}
                      >
                        强度 {candidate.strength}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </SectionCard>
      </div>

      <div className="mb-5 grid gap-5 xl:grid-cols-2">
        <SectionCard
          title="平台分布"
          description="各外部平台观看与收藏记录占比。"
        >
          {analytics.isLoading ? (
            <Spinner label="加载跨平台分析…" />
          ) : platformData.length === 0 ? (
            <p className="py-10 text-center text-sm text-zinc-400">暂无外部记录</p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={platformData}
                    dataKey="value"
                    nameKey="name"
                    innerRadius={52}
                    outerRadius={88}
                    paddingAngle={3}
                  >
                    {platformData.map((entry, index) => (
                      <Cell
                        key={entry.name}
                        fill={PIE_COLORS[index % PIE_COLORS.length]}
                      />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="24 小时观影活跃分布"
          description="按外部记录时间统计全天活跃趋势。"
        >
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={hourlyData}
                margin={{ top: 8, right: 12, left: -24, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis
                  dataKey="hour"
                  tick={{ fontSize: 9, fill: "#A1A1AA" }}
                  interval={2}
                />
                <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#A1A1AA" }} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Line
                  type="monotone"
                  dataKey="count"
                  name="活跃度"
                  stroke="#F59E0B"
                  strokeWidth={2}
                  dot={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>
      </div>

      <div className="mb-5 grid gap-5 xl:grid-cols-2">
        <SectionCard
          title="高频关键词 Top 榜"
          description="来自外部标题分类标签与平台清洗标签。"
        >
          {keywordData.length === 0 ? (
            <p className="py-10 text-center text-sm text-zinc-400">暂无关键词数据</p>
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={[...keywordData].reverse()}
                  layout="vertical"
                  margin={{ top: 4, right: 18, left: 10, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" horizontal={false} />
                  <XAxis
                    type="number"
                    allowDecimals={false}
                    tick={{ fontSize: 10, fill: "#A1A1AA" }}
                  />
                  <YAxis
                    type="category"
                    dataKey="keyword"
                    width={88}
                    tick={{ fontSize: 10, fill: "#A1A1AA" }}
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" fill="#F59E0B" radius={[0, 6, 6, 0]} barSize={12} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="高频番号系列 Top 10"
          description="按外部观看次数与收藏权重聚合。"
          actions={
            (analyticsData?.missing_fanhao_count ?? 0) > 0 ? (
              <button
                type="button"
                className="btn-secondary py-1.5 text-xs"
                disabled={crawlMissing.isPending}
                onClick={() => void handleCrawlMissing()}
              >
                {crawlMissing.isPending ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Wand2 size={14} />
                )}
                一键补抓缺失番号（{analyticsData?.missing_fanhao_count ?? 0}）
              </button>
            ) : undefined
          }
        >
          {crawlMessage && (
            <p className="mb-3 rounded-xl bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
              {crawlMessage}
            </p>
          )}
          {(analyticsData?.top_series.length ?? 0) === 0 ? (
            <p className="py-10 text-center text-sm text-zinc-400">暂无系列数据</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {analyticsData?.top_series.map((series) => (
                <span
                  key={series.series_prefix}
                  className="badge bg-zinc-100 px-3 py-1.5 text-zinc-700 dark:bg-[#1A1A20] dark:text-zinc-200"
                >
                  {series.series_prefix}
                  <span className="text-zinc-400">×{series.count}</span>
                </span>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <SectionCard
        title="同步外部标签到站内作品"
        description="把已匹配作品的外部平台标签（平台、收藏信号与中文字幕/无码等清洗标签）批量写入站内 external 标签，方便搜索与筛选；重复执行会自动去重。"
        className="mb-5"
      >
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            className="btn-secondary py-1.5 text-xs"
            disabled={enrichTags.isPending}
            onClick={() => void handleEnrichTags()}
          >
            {enrichTags.isPending ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Wand2 size={14} />
            )}
            同步外部标签到站内作品
          </button>
          <span className="text-[11px] text-zinc-500 dark:text-zinc-400">
            仅处理已匹配站内作品的外部记录，不会修改已有站内标签。
          </span>
        </div>
        {enrichResult && (
          <div className="mt-3 rounded-xl border border-emerald-300/60 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
            已更新 {enrichResult.items_updated} 部作品，新增 {enrichResult.tags_added} 个标签关联。
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="外部活动记录"
        description="筛选、查看与清理已导入的外部平台观看历史与收藏。"
        actions={
          <button
            type="button"
            className="btn-ghost py-1.5 text-xs text-rose-500 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-500/10"
            disabled={clearActivities.isPending}
            onClick={() => void handleClearAll()}
          >
            {clearActivities.isPending ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Trash2 size={14} />
            )}
            清空全部记录
          </button>
        }
      >
        <div className="mb-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
          <select
            className="input text-xs"
            value={filterPlatform}
            onChange={(event) => {
              setFilterPlatform(event.target.value);
              setPage(1);
            }}
          >
            <option value="">全部平台</option>
            {["missav", "pornhub", "javbus", "javdb", "other"].map((platform) => (
              <option key={platform} value={platform}>
                {PLATFORM_LABELS[platform] ?? platform}
              </option>
            ))}
          </select>
          <select
            className="input text-xs"
            value={filterType}
            onChange={(event) => {
              setFilterType(event.target.value);
              setPage(1);
            }}
          >
            <option value="">全部类型</option>
            <option value="watch">观看</option>
            <option value="favorite">收藏</option>
            <option value="playlist">播放列表</option>
          </select>
          <select
            className="input text-xs"
            value={filterMatched}
            onChange={(event) => {
              setFilterMatched(event.target.value);
              setPage(1);
            }}
          >
            <option value="">全部匹配状态</option>
            <option value="matched">已匹配站内</option>
            <option value="unmatched">未匹配</option>
          </select>
          <input
            className="input text-xs xl:col-span-2"
            placeholder="搜索标题 / 番号 / URL"
            value={filterQ}
            onChange={(event) => {
              setFilterQ(event.target.value);
              setPage(1);
            }}
          />
        </div>

        {activities.isLoading ? (
          <Spinner label="加载外部记录…" />
        ) : activities.isError ? (
          <EmptyState
            title="外部记录加载失败"
            description={errorMessage(activities.error)}
            action={
              <button
                type="button"
                className="btn-primary"
                onClick={() => void activities.refetch()}
              >
                重试
              </button>
            }
          />
        ) : (activities.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={History}
            title="暂无外部记录"
            description="上传书签/历史文件或使用 Cookie 同步后，记录会显示在这里。"
          />
        ) : (
          <>
            <div className="space-y-2">
              {activities.data?.items.map((activity) => (
                <div
                  key={activity.id}
                  className="flex flex-wrap items-center gap-2 rounded-xl border border-zinc-200 px-3 py-2.5 dark:border-white/[0.10]"
                >
                  <span className="badge bg-zinc-100 text-zinc-600 dark:bg-[#1A1A20] dark:text-zinc-300">
                    {PLATFORM_LABELS[activity.platform] ?? activity.platform}
                  </span>
                  <span className="badge bg-amber-500/10 text-amber-700 dark:text-amber-300">
                    {ACTIVITY_LABELS[activity.activity_type] ?? activity.activity_type}
                  </span>
                  {activity.fanhao && (
                    <span className="font-mono text-xs font-semibold text-zinc-700 dark:text-zinc-200">
                      {activity.fanhao}
                    </span>
                  )}
                  <span className="min-w-0 flex-1 truncate text-xs text-zinc-600 dark:text-zinc-300">
                    {activity.title || activity.url}
                  </span>
                  <span className="badge bg-zinc-100 text-zinc-500 dark:bg-[#1A1A20] dark:text-zinc-400">
                    ×{activity.watch_count}
                  </span>
                  <span
                    className={`badge ${
                      activity.matched
                        ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                        : "bg-amber-500/10 text-amber-700 dark:text-amber-300"
                    }`}
                  >
                    {activity.matched ? "已匹配" : "未匹配"}
                  </span>
                  <span className="hidden text-[10px] text-zinc-400 md:inline">
                    {formatDateTime(activity.activity_at ?? activity.imported_at)}
                  </span>
                  <a
                    href={activity.url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-amber-500/10 hover:text-amber-500"
                    title="打开原始链接"
                  >
                    <ExternalLink size={13} />
                  </a>
                  <button
                    type="button"
                    className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-rose-500/10 hover:text-rose-500"
                    title="删除记录"
                    disabled={deleteActivity.isPending}
                    onClick={() => void handleDeleteActivity(activity.id)}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
            <Pagination
              page={activities.data?.page ?? page}
              pages={activities.data?.pages ?? 1}
              total={activities.data?.total ?? 0}
              onPage={setPage}
            />
          </>
        )}
      </SectionCard>
    </div>
  );
}
