import { useEffect, useState, type FormEvent } from "react";
import {
  Bot,
  BrainCircuit,
  CheckCircle2,
  Clock3,
  Copy,
  Database,
  Download,
  Gauge,
  HardDrive,
  Image as ImageIcon,
  KeyRound,
  Loader2,
  Plus,
  RefreshCw,
  Save,
  Send,
  ShieldCheck,
  Trash2,
  Wifi,
  XCircle,
} from "lucide-react";

import { backupApi } from "../api/endpoints";
import {
  useApiTokens,
  useChangePassword,
  useCreateApiToken,
  useLoginHistory,
  useRevokeApiToken,
  useRunMaintenance,
  useSaveSettings,
  useSettings,
  useStorageStats,
  useTestAI,
  useTestMirrors,
  useTestNotification,
  useTestProxy,
  useVisualIndex,
} from "../api/hooks";
import type {
  AITestResponse,
  ApiTokenCreated,
  MaintenanceResult,
  MirrorTestResponse,
  NotificationTestResponse,
  ProxyTestResponse,
} from "../api/types";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  SectionCard,
  Spinner,
} from "../components/ui";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { errorMessage, formatDateTime } from "../lib/utils";

interface SettingsForm {
  rootUrl: string;
  mirrorUrls: string;
  existmagCookie: boolean;
  referer: string;
  proxy: string;
  cookie: string;
  concurrency: string;
  count: string;
  intervalSeconds: string;
  schedulerEnabled: boolean;
  stopAfterExisting: string;
  delayMin: string;
  delayMax: string;
  videoExtensions: string;
  minTrainSamples: string;
  recommendThreshold: string;
  autoRecommendAfterCrawl: boolean;
  autoRetrainEnabled: boolean;
  autoRetrainEveryN: string;
  timeDecayHalfLifeDays: string;
  notifyEnabled: boolean;
  notifyChannels: string;
  notifyWebhookUrl: string;
  notifyTelegramToken: string;
  notifyTelegramChatId: string;
  notifyBarkUrl: string;
  notifyWecomUrl: string;
  aiApiBase: string;
  aiApiKey: string;
  aiModel: string;
  aiTimeoutSeconds: string;
  aiEmbeddingEndpoint: string;
  aiEmbeddingModel: string;
  aiEmbeddingApiKey: string;
  maintenanceEnabled: boolean;
  coverCacheMaxMb: string;
  taskRetentionDays: string;
  maintenanceIntervalHours: string;
}

const EMPTY_FORM: SettingsForm = {
  rootUrl: "",
  mirrorUrls: "",
  existmagCookie: false,
  referer: "",
  proxy: "",
  cookie: "",
  concurrency: "4",
  count: "100",
  intervalSeconds: "10800",
  schedulerEnabled: false,
  stopAfterExisting: "0",
  delayMin: "0.5",
  delayMax: "1.5",
  videoExtensions: ".mp4,.mkv,.avi,.wmv,.mov,.ts",
  minTrainSamples: "50",
  recommendThreshold: "0.5",
  autoRecommendAfterCrawl: true,
  autoRetrainEnabled: false,
  autoRetrainEveryN: "30",
  timeDecayHalfLifeDays: "180",
  notifyEnabled: false,
  notifyChannels: "",
  notifyWebhookUrl: "",
  notifyTelegramToken: "",
  notifyTelegramChatId: "",
  notifyBarkUrl: "",
  notifyWecomUrl: "",
  aiApiBase: "",
  aiApiKey: "",
  aiModel: "",
  aiTimeoutSeconds: "45",
  aiEmbeddingEndpoint: "",
  aiEmbeddingModel: "",
  aiEmbeddingApiKey: "",
  maintenanceEnabled: true,
  coverCacheMaxMb: "2048",
  taskRetentionDays: "30",
  maintenanceIntervalHours: "24",
};

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = value;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size >= 10 || unit === 0 ? size.toFixed(0) : size.toFixed(1)} ${units[unit]}`;
}

function toNumber(value: string): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : NaN;
}

export function SettingsPage() {
  const settingsQuery = useSettings();
  const save = useSaveSettings();
  const testProxy = useTestProxy();
  const testMirrors = useTestMirrors();
  const testNotification = useTestNotification();
  const testAI = useTestAI();
  const visualIndex = useVisualIndex();
  const changePassword = useChangePassword();
  const tokensQuery = useApiTokens();
  const createToken = useCreateApiToken();
  const revokeToken = useRevokeApiToken();
  const loginHistory = useLoginHistory(30);
  const storageStats = useStorageStats();
  const runMaintenance = useRunMaintenance();
  const { autoBlurOnHide, toggleAutoBlurOnHide } = usePrivacy();
  const toast = useToast();

  const [form, setForm] = useState<SettingsForm>(EMPTY_FORM);
  const [testResult, setTestResult] = useState<ProxyTestResponse | null>(null);
  const [mirrorResult, setMirrorResult] = useState<MirrorTestResponse | null>(null);
  const [notifyResult, setNotifyResult] = useState<NotificationTestResponse | null>(null);
  const [aiResult, setAiResult] = useState<AITestResponse | null>(null);
  const [visualJobId, setVisualJobId] = useState<number | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [tokenName, setTokenName] = useState("油猴脚本直推");
  const [createdToken, setCreatedToken] = useState<ApiTokenCreated | null>(null);
  const [maintenanceResult, setMaintenanceResult] = useState<MaintenanceResult | null>(null);

  useEffect(() => {
    const data = settingsQuery.data;
    if (!data) return;
    setForm({
      rootUrl: data["crawl.root_url"] ?? "",
      mirrorUrls: data["crawl.mirror_urls"] ?? "",
      existmagCookie: data["crawl.existmag_cookie"] === "true",
      referer: data["crawl.referer"] ?? "",
      proxy: data["crawl.proxy"] ?? "",
      cookie: data["crawl.cookie"] ?? "",
      concurrency: data["crawl.concurrency"] ?? "4",
      count: data["crawl.count"] ?? "100",
      intervalSeconds: data["crawl.interval_seconds"] ?? "10800",
      schedulerEnabled: data["crawl.enabled"] === "true",
      stopAfterExisting: data["crawl.stop_after_existing"] ?? "0",
      delayMin: data["crawl.delay_min"] ?? "0.5",
      delayMax: data["crawl.delay_max"] ?? "1.5",
      videoExtensions: data["local.video_extensions"] ?? "",
      minTrainSamples: data["ml.min_train_samples"] ?? "50",
      recommendThreshold: data["ml.recommend_threshold"] ?? "0.5",
      autoRecommendAfterCrawl: data["ml.auto_recommend_after_crawl"] !== "false",
      autoRetrainEnabled: data["ml.auto_retrain_enabled"] === "true",
      autoRetrainEveryN: data["ml.auto_retrain_every_n"] ?? "30",
      timeDecayHalfLifeDays: data["ml.time_decay_half_life_days"] ?? "180",
      notifyEnabled: data["notify.enabled"] === "true",
      notifyChannels: data["notify.channels"] ?? "",
      notifyWebhookUrl: data["notify.webhook_url"] ?? "",
      notifyTelegramToken: data["notify.telegram_token"] ?? "",
      notifyTelegramChatId: data["notify.telegram_chat_id"] ?? "",
      notifyBarkUrl: data["notify.bark_url"] ?? "",
      notifyWecomUrl: data["notify.wecom_url"] ?? "",
      aiApiBase: data["ai.api_base"] ?? "",
      aiApiKey: data["ai.api_key"] ?? "",
      aiModel: data["ai.model"] ?? "",
      aiTimeoutSeconds: data["ai.timeout_seconds"] ?? "45",
      aiEmbeddingEndpoint: data["ai.embedding_endpoint"] ?? "",
      aiEmbeddingModel: data["ai.embedding_model"] ?? "",
      aiEmbeddingApiKey: data["ai.embedding_api_key"] ?? "",
      maintenanceEnabled: data["maintenance.enabled"] !== "false",
      coverCacheMaxMb: data["maintenance.cover_cache_max_mb"] ?? "2048",
      taskRetentionDays: data["maintenance.task_retention_days"] ?? "30",
      maintenanceIntervalHours: data["maintenance.interval_hours"] ?? "24",
    });
  }, [settingsQuery.data]);

  const update = <K extends keyof SettingsForm>(key: K, value: SettingsForm[K]) =>
    setForm((current) => ({ ...current, [key]: value }));

  const validate = (): string | null => {
    if (!form.rootUrl.trim()) return "站点根地址不能为空";
    const concurrency = toNumber(form.concurrency);
    if (!Number.isFinite(concurrency) || concurrency < 1 || concurrency > 32)
      return "并发数需在 1–32 之间";
    const count = toNumber(form.count);
    if (!Number.isFinite(count) || count < 1 || count > 10000)
      return "单次抓取数量需在 1–10000 之间";
    if (!Number.isFinite(toNumber(form.intervalSeconds)) || toNumber(form.intervalSeconds) < 0)
      return "调度间隔需为非负整数";
    if (!Number.isFinite(toNumber(form.stopAfterExisting)) || toNumber(form.stopAfterExisting) < 0)
      return "连续已存在停止阈值需为非负整数";
    if (!Number.isFinite(toNumber(form.delayMin)) || toNumber(form.delayMin) < 0)
      return "最小延迟需为非负数";
    if (toNumber(form.delayMax) < toNumber(form.delayMin)) return "最大延迟不能小于最小延迟";
    const minSamples = toNumber(form.minTrainSamples);
    if (!Number.isFinite(minSamples) || minSamples < 5) return "最小训练样本数至少为 5";
    const threshold = toNumber(form.recommendThreshold);
    if (!Number.isFinite(threshold) || threshold < 0 || threshold > 1)
      return "推荐阈值需在 0–1 之间";
    const everyN = toNumber(form.autoRetrainEveryN);
    if (!Number.isFinite(everyN) || everyN < 1 || everyN > 10000)
      return "自动重训间隔需在 1–10000 之间";
    const halfLife = toNumber(form.timeDecayHalfLifeDays);
    if (!Number.isFinite(halfLife) || halfLife <= 0)
      return "时间衰减半衰期需大于 0 天";
    const aiTimeout = toNumber(form.aiTimeoutSeconds);
    if (!Number.isFinite(aiTimeout) || aiTimeout <= 0 || aiTimeout > 300)
      return "AI 请求超时需在 0–300 秒之间";
    const cacheMaxMb = toNumber(form.coverCacheMaxMb);
    if (!Number.isFinite(cacheMaxMb) || cacheMaxMb < 1)
      return "图片缓存上限需为不小于 1 的整数 MB";
    const retentionDays = toNumber(form.taskRetentionDays);
    if (!Number.isFinite(retentionDays) || retentionDays < 1)
      return "任务记录保留天数需为不小于 1 的整数";
    const maintenanceHours = toNumber(form.maintenanceIntervalHours);
    if (!Number.isFinite(maintenanceHours) || maintenanceHours < 1)
      return "维护间隔需为不小于 1 的整数小时";
    return null;
  };

  const payload = () => ({
    "crawl.root_url": form.rootUrl.trim(),
    "crawl.mirror_urls": form.mirrorUrls.trim(),
    "crawl.existmag_cookie": form.existmagCookie,
    "crawl.referer": form.referer.trim(),
    "crawl.proxy": form.proxy.trim(),
    "crawl.cookie": form.cookie.trim(),
    "crawl.concurrency": form.concurrency.trim(),
    "crawl.count": form.count.trim(),
    "crawl.interval_seconds": form.intervalSeconds.trim(),
    "crawl.enabled": form.schedulerEnabled,
    "crawl.stop_after_existing": form.stopAfterExisting.trim(),
    "crawl.delay_min": form.delayMin.trim(),
    "crawl.delay_max": form.delayMax.trim(),
    "local.video_extensions": form.videoExtensions.trim(),
    "ml.min_train_samples": form.minTrainSamples.trim(),
    "ml.recommend_threshold": form.recommendThreshold.trim(),
    "ml.auto_recommend_after_crawl": form.autoRecommendAfterCrawl,
    "ml.auto_retrain_enabled": form.autoRetrainEnabled,
    "ml.auto_retrain_every_n": form.autoRetrainEveryN.trim(),
    "ml.time_decay_half_life_days": form.timeDecayHalfLifeDays.trim(),
    "notify.enabled": form.notifyEnabled,
    "notify.channels": form.notifyChannels.trim(),
    "notify.webhook_url": form.notifyWebhookUrl.trim(),
    "notify.telegram_token": form.notifyTelegramToken.trim(),
    "notify.telegram_chat_id": form.notifyTelegramChatId.trim(),
    "notify.bark_url": form.notifyBarkUrl.trim(),
    "notify.wecom_url": form.notifyWecomUrl.trim(),
    "ai.api_base": form.aiApiBase.trim(),
    "ai.api_key": form.aiApiKey.trim(),
    "ai.model": form.aiModel.trim(),
    "ai.timeout_seconds": form.aiTimeoutSeconds.trim(),
    "ai.embedding_endpoint": form.aiEmbeddingEndpoint.trim(),
    "ai.embedding_model": form.aiEmbeddingModel.trim(),
    "ai.embedding_api_key": form.aiEmbeddingApiKey.trim(),
    "maintenance.enabled": form.maintenanceEnabled,
    "maintenance.cover_cache_max_mb": form.coverCacheMaxMb.trim(),
    "maintenance.task_retention_days": form.taskRetentionDays.trim(),
    "maintenance.interval_hours": form.maintenanceIntervalHours.trim(),
  });

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    const problem = validate();
    if (problem) {
      toast(problem, { tone: "error" });
      return;
    }
    try {
      await save.mutateAsync(payload());
      toast("设置已保存，调度器已按新配置重载", { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleTestProxy = async () => {
    if (!form.rootUrl.trim()) {
      toast("请先填写站点根地址", { tone: "info" });
      return;
    }
    const problem = validate();
    if (problem) {
      toast(problem, { tone: "error" });
      return;
    }
    try {
      // The backend tests the proxy stored in the database, so persist the
      // current form first (this keeps unsaved edits in the form intact).
      await save.mutateAsync(payload());
      const result = await testProxy.mutateAsync(form.rootUrl.trim());
      setTestResult(result);
      toast(result.ok ? "配置已保存，代理连通性正常" : "配置已保存，但连接失败，请查看测试详情", {
        tone: result.ok ? "success" : "error",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleTestMirrors = async () => {
    const problem = validate();
    if (problem) {
      toast(problem, { tone: "error" });
      return;
    }
    try {
      await save.mutateAsync(payload());
      const result = await testMirrors.mutateAsync();
      setMirrorResult(result);
      const okCount = result.mirrors.filter((mirror) => mirror.ok).length;
      toast(`镜像测试完成：${okCount}/${result.mirrors.length} 个可用`, {
        tone: okCount > 0 ? "success" : "error",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleTestNotification = async () => {
    const problem = validate();
    if (problem) {
      toast(problem, { tone: "error" });
      return;
    }
    try {
      await save.mutateAsync(payload());
      const result = await testNotification.mutateAsync({});
      setNotifyResult(result);
      if (result.results.length === 0) {
        toast("未配置任何通知通道，请填写至少一个通道地址或勾选通道", { tone: "error" });
      } else {
        toast(result.ok ? "测试通知已发送" : "部分或全部通道发送失败，请查看结果", {
          tone: result.ok ? "success" : "error",
        });
      }
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleTestAI = async () => {
    const problem = validate();
    if (problem) {
      toast(problem, { tone: "error" });
      return;
    }
    try {
      await save.mutateAsync(payload());
      const result = await testAI.mutateAsync({});
      setAiResult(result);
      toast(
        result.ok
          ? "配置已保存，AI 接口连接正常"
          : result.configured
            ? "配置已保存，但 AI 接口连接失败，请查看详情"
            : "配置已保存，但尚未填写 Base URL 与 Model",
        { tone: result.ok ? "success" : "error" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleVisualIndex = async () => {
    try {
      const result = await visualIndex.mutateAsync();
      setVisualJobId(result.job_id);
      toast(`视觉特征索引任务已提交（#${result.job_id}），可在任务中心查看进度`, {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDownload = async (kind: "sqlite" | "csv" | "json") => {
    setDownloading(kind);
    try {
      if (kind === "sqlite") {
        await backupApi.downloadSqlite();
      } else {
        await backupApi.downloadRatings(kind);
      }
      toast("下载已开始", { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    } finally {
      setDownloading(null);
    }
  };

  const handleChangePassword = async (event: FormEvent) => {
    event.preventDefault();
    if (newPassword.length < 6) {
      toast("新密码至少 6 位", { tone: "error" });
      return;
    }
    if (newPassword !== confirmPassword) {
      toast("两次输入的新密码不一致", { tone: "error" });
      return;
    }
    try {
      await changePassword.mutateAsync({ oldPassword, newPassword });
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");
      toast("密码已修改，请牢记新密码", { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleCreateToken = async () => {
    const name = tokenName.trim();
    if (!name) {
      toast("请填写 Token 名称", { tone: "error" });
      return;
    }
    try {
      const created = await createToken.mutateAsync(name);
      setCreatedToken(created);
      toast("API Token 已创建，请立即复制保存（明文仅显示一次）", {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleRevokeToken = async (tokenId: number) => {
    if (!window.confirm("确定撤销该 API Token 吗？撤销后使用它的脚本将立即失效。")) {
      return;
    }
    try {
      await revokeToken.mutateAsync(tokenId);
      if (createdToken?.id === tokenId) setCreatedToken(null);
      toast("API Token 已撤销", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleCopyToken = async (token: string) => {
    try {
      await navigator.clipboard.writeText(token);
      toast("Token 已复制", { tone: "success" });
    } catch {
      toast("复制失败，请手动选择复制", { tone: "error" });
    }
  };

  const handleRunMaintenance = async () => {
    try {
      const result = await runMaintenance.mutateAsync(false);
      setMaintenanceResult(result);
      toast(
        `维护完成：清理 ${result.pruned_images.removed} 个缓存文件，删除 ${result.deleted_tasks} 条旧任务记录`,
        { tone: "success" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="系统设置"
        description="调整抓取策略、网络代理、调度器与机器学习参数；敏感项在接口中以 *** 遮罩。"
      />

      {settingsQuery.isLoading ? (
        <Spinner label="正在加载配置…" />
      ) : settingsQuery.isError ? (
        <EmptyState
          title="配置加载失败"
          description={errorMessage(settingsQuery.error)}
          action={
            <button
              type="button"
              className="btn-primary"
              onClick={() => void settingsQuery.refetch()}
            >
              重试
            </button>
          }
        />
      ) : (
        <form className="space-y-5" onSubmit={handleSave}>
          <SectionCard title="站点与网络" description="爬虫使用的根地址、代理与 Cookie。">
            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <label className="label">站点根地址</label>
                <input
                  className="input font-mono text-xs"
                  value={form.rootUrl}
                  onChange={(event) => update("rootUrl", event.target.value)}
                  placeholder="https://www.javbus.com"
                />
              </div>
              <div>
                <label className="label">备用镜像地址（每行或逗号分隔）</label>
                <textarea
                  className="input min-h-[42px] font-mono text-xs"
                  value={form.mirrorUrls}
                  onChange={(event) => update("mirrorUrls", event.target.value)}
                  placeholder="https://mirror1.example.com&#10;https://mirror2.example.com"
                />
              </div>
              <div>
                <label className="label">自定义 Referer</label>
                <input
                  className="input font-mono text-xs"
                  value={form.referer}
                  onChange={(event) => update("referer", event.target.value)}
                  placeholder="https://www.javbus.com/"
                />
              </div>
              <div className="flex items-end">
                <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-amber-500"
                    checked={form.existmagCookie}
                    onChange={(event) => update("existmagCookie", event.target.checked)}
                  />
                  自动注入 existmag 偏好 Cookie
                </label>
              </div>
              <div>
                <label className="label">HTTP 代理</label>
                <div className="flex gap-2">
                  <input
                    className="input font-mono text-xs"
                    value={form.proxy}
                    onChange={(event) => update("proxy", event.target.value)}
                    placeholder="http://127.0.0.1:7890"
                  />
                  <button
                    type="button"
                    className="btn-secondary shrink-0"
                    disabled={testProxy.isPending}
                    onClick={() => void handleTestProxy()}
                  >
                    {testProxy.isPending ? (
                      <Loader2 size={15} className="animate-spin" />
                    ) : (
                      <Wifi size={15} />
                    )}
                    保存并测试
                  </button>
                </div>
                <p className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400">
                  显示 *** 表示已保存密钥；测试会先保存当前全部配置再发起请求。
                </p>
              </div>
              <div className="lg:col-span-2">
                <label className="label">Cookie</label>
                <textarea
                  className="input min-h-[76px] font-mono text-xs"
                  value={form.cookie}
                  onChange={(event) => update("cookie", event.target.value)}
                  placeholder="用于需要登录的站点；留空则匿名访问"
                />
              </div>
            </div>

            {testResult && (
              <div
                className={`mt-4 flex flex-wrap items-center gap-3 rounded-xl border px-3 py-2.5 text-xs ${
                  testResult.ok
                    ? "border-emerald-300/60 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
                    : "border-rose-300/60 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
                }`}
              >
                {testResult.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                <span className="font-semibold">
                  {testResult.ok ? "连接成功" : "连接失败"}
                </span>
                {testResult.status_code != null && <span>HTTP {testResult.status_code}</span>}
                {testResult.latency_ms != null && (
                  <span>{Math.round(testResult.latency_ms)} ms</span>
                )}
                <span>{testResult.proxy_used ? "经代理" : "直连"}</span>
                {testResult.url && (
                  <span className="truncate font-mono opacity-80">{testResult.url}</span>
                )}
                {testResult.error && <span className="truncate">{testResult.error}</span>}
              </div>
            )}

            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                type="button"
                className="btn-secondary"
                disabled={testMirrors.isPending}
                onClick={() => void handleTestMirrors()}
              >
                {testMirrors.isPending ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <RefreshCw size={15} />
                )}
                保存并测试全部镜像
              </button>
              <span className="text-[11px] text-zinc-500 dark:text-zinc-400">
                并发探测主站与所有备用镜像，自动叠加当前代理配置。
              </span>
            </div>

            {mirrorResult && (
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {mirrorResult.mirrors.map((mirror) => (
                  <div
                    key={mirror.url}
                    className={`flex flex-wrap items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
                      mirror.ok
                        ? "border-emerald-300/60 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
                        : "border-rose-300/60 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
                    }`}
                  >
                    {mirror.ok ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                    <span className="truncate font-mono">{mirror.url}</span>
                    {mirror.status_code != null && <span>HTTP {mirror.status_code}</span>}
                    {mirror.latency_ms != null && (
                      <span>{Math.round(mirror.latency_ms)} ms</span>
                    )}
                    {mirror.blocked && (
                      <span className="badge bg-amber-500/15 text-amber-700 dark:text-amber-300">
                        被反爬拦截
                      </span>
                    )}
                    {mirror.error && <span className="w-full truncate opacity-80">{mirror.error}</span>}
                  </div>
                ))}
              </div>
            )}
          </SectionCard>

          <div className="grid gap-5 lg:grid-cols-2">
            <SectionCard
              title="抓取策略"
              description="并发、数量与调度周期；修改后调度器即时重载。"
            >
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="label">抓取并发数</label>
                  <input
                    className="input"
                    type="number"
                    min={1}
                    max={32}
                    value={form.concurrency}
                    onChange={(event) => update("concurrency", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">单次最大抓取数</label>
                  <input
                    className="input"
                    type="number"
                    min={1}
                    max={10000}
                    value={form.count}
                    onChange={(event) => update("count", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">调度间隔（秒）</label>
                  <input
                    className="input"
                    type="number"
                    min={0}
                    value={form.intervalSeconds}
                    onChange={(event) => update("intervalSeconds", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">连续已存在停止阈值</label>
                  <input
                    className="input"
                    type="number"
                    min={0}
                    value={form.stopAfterExisting}
                    onChange={(event) => update("stopAfterExisting", event.target.value)}
                  />
                  <p className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400">
                    0 表示不提前停止
                  </p>
                </div>
                <div>
                  <label className="label">最小请求延迟（秒）</label>
                  <input
                    className="input"
                    type="number"
                    min={0}
                    step={0.1}
                    value={form.delayMin}
                    onChange={(event) => update("delayMin", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">最大请求延迟（秒）</label>
                  <input
                    className="input"
                    type="number"
                    min={0}
                    step={0.1}
                    value={form.delayMax}
                    onChange={(event) => update("delayMax", event.target.value)}
                  />
                </div>
              </div>
              <label className="mt-4 flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-amber-500"
                  checked={form.schedulerEnabled}
                  onChange={(event) => update("schedulerEnabled", event.target.checked)}
                />
                启用定时调度器
              </label>
              <div className="mt-4">
                <label className="label">本地视频扩展名</label>
                <input
                  className="input font-mono text-xs"
                  value={form.videoExtensions}
                  onChange={(event) => update("videoExtensions", event.target.value)}
                />
              </div>
            </SectionCard>

            <SectionCard
              title="机器学习"
              description="训练门槛与推荐输出阈值，影响推荐数量与规则融合。"
            >
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="label">最小训练样本数</label>
                  <input
                    className="input"
                    type="number"
                    min={5}
                    value={form.minTrainSamples}
                    onChange={(event) => update("minTrainSamples", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">推荐概率阈值</label>
                  <input
                    className="input"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={form.recommendThreshold}
                    onChange={(event) => update("recommendThreshold", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">自动重训每 N 条新样本</label>
                  <input
                    className="input"
                    type="number"
                    min={1}
                    max={10000}
                    value={form.autoRetrainEveryN}
                    onChange={(event) => update("autoRetrainEveryN", event.target.value)}
                  />
                </div>
                <div>
                  <label className="label">时间衰减半衰期（天）</label>
                  <input
                    className="input"
                    type="number"
                    min={1}
                    step={1}
                    value={form.timeDecayHalfLifeDays}
                    onChange={(event) =>
                      update("timeDecayHalfLifeDays", event.target.value)
                    }
                  />
                </div>
              </div>
              <div className="mt-4 flex items-center gap-2 rounded-xl bg-zinc-50 p-3 text-xs text-zinc-600 dark:bg-[#121216]/60 dark:text-zinc-300">
                <Gauge size={16} className="shrink-0 text-amber-500" />
                阈值越高推荐越少但更精准；当前 {Math.round(toNumber(form.recommendThreshold) * 100) || 0}%
              </div>
              <div className="mt-4 space-y-3">
                <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-amber-500"
                    checked={form.autoRecommendAfterCrawl}
                    onChange={(event) =>
                      update("autoRecommendAfterCrawl", event.target.checked)
                    }
                  />
                  抓取完成后自动生成推荐
                </label>
                <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-amber-500"
                    checked={form.autoRetrainEnabled}
                    onChange={(event) =>
                      update("autoRetrainEnabled", event.target.checked)
                    }
                  />
                  累计新评分达到阈值后自动重训模型
                </label>
              </div>
              <p className="mt-2 text-[11px] leading-5 text-zinc-500 dark:text-zinc-400">
                半衰期越小，旧评分在训练与交叉验证中的权重衰减越快；默认 180 天权重减半。
              </p>
              <div className="mt-4 flex items-start gap-2 rounded-xl border border-amber-200/60 bg-amber-50 p-3 text-xs leading-5 text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
                <BrainCircuit size={15} className="mt-0.5 shrink-0" />
                训练与推荐均在后台任务队列执行，可前往任务中心查看进度。
              </div>
            </SectionCard>
          </div>

          <SectionCard
            title="AI 大模型与视觉特征"
            description="配置任意 OpenAI-compatible 接口用于 AI 口味报告、自然语言检索与外部多模态 Embedding；未配置时自动使用本地降级。同时支持封面视觉向量索引。"
          >
            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <label className="label">AI API Base URL</label>
                <input
                  className="input font-mono text-xs"
                  value={form.aiApiBase}
                  onChange={(event) => update("aiApiBase", event.target.value)}
                  placeholder="https://api.openai.com/v1 或 http://localhost:11434/v1"
                />
              </div>
              <div>
                <label className="label">模型名称</label>
                <input
                  className="input font-mono text-xs"
                  value={form.aiModel}
                  onChange={(event) => update("aiModel", event.target.value)}
                  placeholder="gpt-4o-mini / deepseek-chat / qwen2.5"
                />
              </div>
              <div>
                <label className="label">API Key（敏感项，接口以 *** 遮罩）</label>
                <div className="flex gap-2">
                  <input
                    className="input font-mono text-xs"
                    type="password"
                    autoComplete="off"
                    value={form.aiApiKey}
                    onChange={(event) => update("aiApiKey", event.target.value)}
                    placeholder="sk-...（本地 Ollama 可留空）"
                  />
                  <button
                    type="button"
                    className="btn-secondary shrink-0"
                    disabled={testAI.isPending}
                    onClick={() => void handleTestAI()}
                  >
                    {testAI.isPending ? (
                      <Loader2 size={15} className="animate-spin" />
                    ) : (
                      <Bot size={15} />
                    )}
                    保存并测试
                  </button>
                </div>
              </div>
              <div>
                <label className="label">请求超时（秒）</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={300}
                  value={form.aiTimeoutSeconds}
                  onChange={(event) =>
                    update("aiTimeoutSeconds", event.target.value)
                  }
                />
              </div>
              <div className="sm:col-span-2">
                <label className="label">多模态 Embedding Endpoint</label>
                <input
                  className="input font-mono text-xs"
                  value={form.aiEmbeddingEndpoint}
                  onChange={(event) =>
                    update("aiEmbeddingEndpoint", event.target.value)
                  }
                  placeholder="https://api.example.com/v1/embeddings（留空使用本地 HSV/HOG）"
                />
              </div>
              <div>
                <label className="label">Embedding 模型名称</label>
                <input
                  className="input font-mono text-xs"
                  value={form.aiEmbeddingModel}
                  onChange={(event) =>
                    update("aiEmbeddingModel", event.target.value)
                  }
                  placeholder="clip-vit-large / multimodal-embedding"
                />
              </div>
              <div>
                <label className="label">Embedding API Key（敏感项，接口以 *** 遮罩）</label>
                <input
                  className="input font-mono text-xs"
                  type="password"
                  autoComplete="off"
                  value={form.aiEmbeddingApiKey}
                  onChange={(event) =>
                    update("aiEmbeddingApiKey", event.target.value)
                  }
                  placeholder="留空则回退使用上方 AI API Key"
                />
              </div>
            </div>
            <p className="mt-2 text-[11px] leading-5 text-zinc-500 dark:text-zinc-400">
              配置 Embedding Endpoint 后，封面视觉索引会优先调用外部多模态接口；单张失败会自动降级回本地 83 维特征。
            </p>

            {aiResult && (
              <div
                className={`mt-4 flex flex-wrap items-center gap-2 rounded-xl border px-3 py-2.5 text-xs ${
                  aiResult.ok
                    ? "border-emerald-300/60 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
                    : "border-rose-300/60 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
                }`}
              >
                {aiResult.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                <span className="font-semibold">
                  {aiResult.ok ? "AI 接口连接成功" : "AI 接口未就绪"}
                </span>
                {aiResult.status_code != null && (
                  <span>HTTP {aiResult.status_code}</span>
                )}
                {aiResult.latency_ms != null && (
                  <span>{Math.round(aiResult.latency_ms)} ms</span>
                )}
                {(aiResult.model || aiResult.model_name) && (
                  <span className="font-mono">
                    模型 {aiResult.model_name ?? aiResult.model}
                  </span>
                )}
                {aiResult.error && (
                  <span className="w-full truncate opacity-80">
                    {aiResult.error}
                  </span>
                )}
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-zinc-100 pt-4 dark:border-white/[0.07]">
              <button
                type="button"
                className="btn-secondary"
                disabled={visualIndex.isPending}
                onClick={() => void handleVisualIndex()}
              >
                {visualIndex.isPending ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <ImageIcon size={15} />
                )}
                构建封面视觉索引
              </button>
              <span className="text-[11px] text-zinc-500 dark:text-zinc-400">
                为已缓存的封面提取本地 HSV + 空间颜色矩 + 梯度方向视觉向量，用于「画风」与「混合」相似作品。
              </span>
              {visualJobId !== null && (
                <span className="badge bg-amber-500/10 text-amber-700 dark:text-amber-300">
                  任务 #{visualJobId} 已提交
                </span>
              )}
            </div>
          </SectionCard>

          <SectionCard
            title="推送通知"
            description="抓取与推荐任务完成后推送摘要；支持通用 Webhook、Telegram、Bark 与企业微信。"
          >
            <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
              <input
                type="checkbox"
                className="h-4 w-4 accent-amber-500"
                checked={form.notifyEnabled}
                onChange={(event) => update("notifyEnabled", event.target.checked)}
              />
              启用抓取完成通知
            </label>

            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <div className="lg:col-span-2">
                <label className="label">启用通道（留空自动识别已配置通道）</label>
                <input
                  className="input font-mono text-xs"
                  value={form.notifyChannels}
                  onChange={(event) => update("notifyChannels", event.target.value)}
                  placeholder="webhook,telegram,bark,wecom"
                />
              </div>
              <div>
                <label className="label">通用 Webhook URL</label>
                <input
                  className="input font-mono text-xs"
                  value={form.notifyWebhookUrl}
                  onChange={(event) => update("notifyWebhookUrl", event.target.value)}
                  placeholder="https://example.com/hook"
                />
              </div>
              <div>
                <label className="label">Bark 推送地址</label>
                <input
                  className="input font-mono text-xs"
                  value={form.notifyBarkUrl}
                  onChange={(event) => update("notifyBarkUrl", event.target.value)}
                  placeholder="https://api.day.app/your-key"
                />
              </div>
              <div>
                <label className="label">Telegram Bot Token</label>
                <input
                  className="input font-mono text-xs"
                  value={form.notifyTelegramToken}
                  onChange={(event) => update("notifyTelegramToken", event.target.value)}
                  placeholder="123456:ABC-DEF..."
                />
              </div>
              <div>
                <label className="label">Telegram Chat ID</label>
                <input
                  className="input font-mono text-xs"
                  value={form.notifyTelegramChatId}
                  onChange={(event) => update("notifyTelegramChatId", event.target.value)}
                  placeholder="-1001234567890"
                />
              </div>
              <div className="lg:col-span-2">
                <label className="label">企业微信机器人 Webhook</label>
                <input
                  className="input font-mono text-xs"
                  value={form.notifyWecomUrl}
                  onChange={(event) => update("notifyWecomUrl", event.target.value)}
                  placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
                />
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                type="button"
                className="btn-secondary"
                disabled={testNotification.isPending}
                onClick={() => void handleTestNotification()}
              >
                {testNotification.isPending ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Send size={15} />
                )}
                保存并发送测试通知
              </button>
              <span className="text-[11px] text-zinc-500 dark:text-zinc-400">
                敏感地址与 Token 在接口中以 *** 遮罩；测试会先保存当前全部配置。
              </span>
            </div>

            {notifyResult && (
              <div className="mt-3 space-y-2">
                {notifyResult.results.length === 0 ? (
                  <p className="rounded-xl border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
                    未配置任何通知通道
                  </p>
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {notifyResult.results.map((result) => (
                      <div
                        key={result.channel}
                        className={`flex flex-wrap items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
                          result.ok
                            ? "border-emerald-300/60 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
                            : "border-rose-300/60 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300"
                        }`}
                      >
                        {result.ok ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                        <span className="font-semibold uppercase">{result.channel}</span>
                        {result.status_code != null && <span>HTTP {result.status_code}</span>}
                        {result.error && <span className="w-full truncate">{result.error}</span>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="备份与导出"
            description="下载一致性 SQLite 热备份，或导出全部评分与推荐记录用于迁移与分析。"
          >
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="btn-secondary"
                disabled={downloading !== null}
                onClick={() => void handleDownload("sqlite")}
              >
                {downloading === "sqlite" ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Database size={15} />
                )}
                下载 SQLite 热备份
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={downloading !== null}
                onClick={() => void handleDownload("csv")}
              >
                {downloading === "csv" ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Download size={15} />
                )}
                导出评分 CSV
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={downloading !== null}
                onClick={() => void handleDownload("json")}
              >
                {downloading === "json" ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Download size={15} />
                )}
                导出评分 JSON
              </button>
            </div>
            <p className="mt-3 text-[11px] leading-5 text-zinc-500 dark:text-zinc-400">
              导出字段：fanhao、title、rate_type、rate_value、score、rated_at、tags。
            </p>
          </SectionCard>

          <SectionCard
            title="服务器自维护与存储监控"
            description="监控 SQLite 数据库、封面缓存、样品图缓存与任务记录占用；超过阈值时按 LRU 自动清理旧图片。"
          >
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <Database size={13} /> SQLite 数据库
                </p>
                <p className="mt-1 text-lg font-bold text-zinc-800 dark:text-white">
                  {formatBytes(storageStats.data?.database_bytes ?? 0)}
                </p>
              </div>
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <ImageIcon size={13} /> 封面缓存
                </p>
                <p className="mt-1 text-lg font-bold text-zinc-800 dark:text-white">
                  {formatBytes(storageStats.data?.cover_cache_bytes ?? 0)}
                </p>
                <p className="text-[10px] text-zinc-400">
                  {storageStats.data?.cover_cache_count ?? 0} 个文件
                </p>
              </div>
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <ImageIcon size={13} /> 剧照缓存
                </p>
                <p className="mt-1 text-lg font-bold text-zinc-800 dark:text-white">
                  {formatBytes(storageStats.data?.sample_cache_bytes ?? 0)}
                </p>
                <p className="text-[10px] text-zinc-400">
                  {storageStats.data?.sample_cache_count ?? 0} 个文件
                </p>
              </div>
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <Clock3 size={13} /> 任务记录
                </p>
                <p className="mt-1 text-lg font-bold text-zinc-800 dark:text-white">
                  {storageStats.data?.task_count ?? 0} 条
                </p>
              </div>
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 dark:border-amber-500/30 dark:bg-amber-500/10">
                <p className="flex items-center gap-1.5 text-[11px] text-amber-600 dark:text-amber-300">
                  <HardDrive size={13} /> 合计占用
                </p>
                <p className="mt-1 text-lg font-bold text-amber-700 dark:text-amber-200">
                  {formatBytes(storageStats.data?.total_bytes ?? 0)}
                </p>
              </div>
            </div>

            <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="label">图片缓存上限（MB）</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  value={form.coverCacheMaxMb}
                  onChange={(event) => update("coverCacheMaxMb", event.target.value)}
                />
              </div>
              <div>
                <label className="label">任务记录保留（天）</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  value={form.taskRetentionDays}
                  onChange={(event) => update("taskRetentionDays", event.target.value)}
                />
              </div>
              <div>
                <label className="label">定时维护间隔（小时）</label>
                <input
                  className="input"
                  type="number"
                  min={1}
                  value={form.maintenanceIntervalHours}
                  onChange={(event) =>
                    update("maintenanceIntervalHours", event.target.value)
                  }
                />
              </div>
              <div className="flex items-end">
                <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-amber-500"
                    checked={form.maintenanceEnabled}
                    onChange={(event) =>
                      update("maintenanceEnabled", event.target.checked)
                    }
                  />
                  启用定时自维护
                </label>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                type="button"
                className="btn-secondary"
                disabled={runMaintenance.isPending}
                onClick={() => void handleRunMaintenance()}
              >
                {runMaintenance.isPending ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <HardDrive size={15} />
                )}
                立即执行清理
              </button>
              <span className="text-[11px] text-zinc-500 dark:text-zinc-400">
                按文件修改时间从旧到新淘汰封面与样品图，直至低于上限的 90%，并清理超期任务记录。
              </span>
            </div>

            {maintenanceResult && (
              <div className="mt-3 rounded-xl border border-emerald-300/60 bg-emerald-50 px-3 py-2.5 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
                清理 {maintenanceResult.pruned_images.removed} 个文件（
                {formatBytes(maintenanceResult.pruned_images.removed_bytes)}），删除{" "}
                {maintenanceResult.deleted_tasks} 条旧任务记录；剩余缓存{" "}
                {formatBytes(maintenanceResult.pruned_images.remaining_bytes)}。
              </div>
            )}
          </SectionCard>

          <div className="sticky bottom-4 z-30 flex items-center justify-between gap-3 rounded-2xl border border-black/[0.06] bg-white/85 px-4 py-3 shadow-lg backdrop-blur-xl dark:border-white/[0.08] dark:bg-[#121216]/90">
            <span className="hidden text-xs text-zinc-500 dark:text-zinc-400 sm:block">
              修改后点击右侧按钮统一保存全部设置
            </span>
            <button type="submit" className="btn-primary shrink-0" disabled={save.isPending}>
              {save.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Save size={15} />
              )}
              保存全部设置
            </button>
          </div>
        </form>
      )}

      <SectionCard
        title="修改管理员密码"
        description="修改后当前登录 Cookie 仍然有效，下次登录使用新密码。"
        className="mt-5"
      >
        <form className="grid gap-4 lg:grid-cols-3" onSubmit={handleChangePassword}>
          <div>
            <label className="label">当前密码</label>
            <input
              className="input"
              type="password"
              autoComplete="current-password"
              value={oldPassword}
              onChange={(event) => setOldPassword(event.target.value)}
              required
            />
          </div>
          <div>
            <label className="label">新密码</label>
            <input
              className="input"
              type="password"
              autoComplete="new-password"
              minLength={6}
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              required
            />
          </div>
          <div>
            <label className="label">确认新密码</label>
            <input
              className="input"
              type="password"
              autoComplete="new-password"
              minLength={6}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
            />
          </div>
          <div className="flex items-center justify-between gap-3 lg:col-span-3">
            <span className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
              <ShieldCheck size={13} />
              至少 6 位，且不能与当前密码相同
            </span>
            <button
              type="submit"
              className="btn-secondary"
              disabled={changePassword.isPending}
            >
              {changePassword.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <KeyRound size={15} />
              )}
              修改密码
            </button>
          </div>
        </form>
      </SectionCard>

      <SectionCard
        title="移动端隐私保护"
        description="切去其他 App 时自动开启模糊保护；移动端顶栏也可一键切换隐私模式与老板键。"
        className="mt-5"
      >
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium text-zinc-800 dark:text-zinc-100">
              切后台自动模糊
            </p>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              默认移动端开启、桌面端关闭，可随时手动切换。
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={autoBlurOnHide}
            aria-label="切后台自动模糊"
            className={`relative h-6 w-11 shrink-0 rounded-full transition ${
              autoBlurOnHide ? "bg-amber-500" : "bg-zinc-300 dark:bg-zinc-700"
            }`}
            onClick={toggleAutoBlurOnHide}
          >
            <span
              className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${
                autoBlurOnHide ? "translate-x-5" : "translate-x-0.5"
              }`}
            />
          </button>
        </div>
      </SectionCard>

      <SectionCard
        title="API Token 管理"
        description="用于油猴脚本直推与外部自动化；Token 仅以 SHA-256 哈希入库，明文只在创建时显示一次。"
        className="mt-5"
      >
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[220px] flex-1">
            <label className="label">新 Token 名称</label>
            <input
              className="input text-sm"
              value={tokenName}
              maxLength={64}
              onChange={(event) => setTokenName(event.target.value)}
              placeholder="MissAV 油猴脚本"
            />
          </div>
          <button
            type="button"
            className="btn-primary"
            disabled={createToken.isPending}
            onClick={() => void handleCreateToken()}
          >
            {createToken.isPending ? (
              <Loader2 size={15} className="animate-spin" />
            ) : (
              <Plus size={15} />
            )}
            创建 Token
          </button>
        </div>

        {createdToken && (
          <div className="mt-3 rounded-xl border border-amber-300/60 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
            <p className="mb-1.5 font-semibold">
              新 Token 已生成，请立即复制保存（关闭后无法再次查看明文）：
            </p>
            <div className="flex items-center gap-2">
              <code className="min-w-0 flex-1 overflow-x-auto rounded-lg bg-white/80 px-2 py-1.5 font-mono text-[11px] dark:bg-[#121216]/60">
                {createdToken.token}
              </code>
              <button
                type="button"
                className="btn-secondary shrink-0 py-1 text-xs"
                onClick={() => void handleCopyToken(createdToken.token)}
              >
                <Copy size={13} />
                复制
              </button>
            </div>
          </div>
        )}

        <div className="mt-4 space-y-2">
          {tokensQuery.isLoading ? (
            <p className="text-xs text-zinc-400">加载 Token 列表…</p>
          ) : (tokensQuery.data?.length ?? 0) === 0 ? (
            <p className="rounded-xl border border-dashed border-zinc-200 px-3 py-4 text-center text-xs text-zinc-400 dark:border-white/[0.10]">
              暂无有效 API Token
            </p>
          ) : (
            tokensQuery.data?.map((token) => (
              <div
                key={token.id}
                className="flex flex-wrap items-center gap-2 rounded-xl border border-zinc-200 px-3 py-2 text-xs dark:border-white/[0.10]"
              >
                <KeyRound size={14} className="text-amber-500" />
                <span className="font-semibold text-zinc-700 dark:text-zinc-200">
                  {token.name}
                </span>
                <span className="font-mono text-zinc-500 dark:text-zinc-400">
                  {token.token_prefix}…
                </span>
                <span className="badge bg-zinc-100 text-zinc-500 dark:bg-[#1A1A20] dark:text-zinc-400">
                  {token.scopes}
                </span>
                <span className="text-[10px] text-zinc-400">
                  创建 {formatDateTime(token.created_at)}
                  {token.last_used_at
                    ? ` · 最近使用 ${formatDateTime(token.last_used_at)}`
                    : " · 尚未使用"}
                </span>
                <button
                  type="button"
                  className="ml-auto rounded-lg p-1.5 text-zinc-400 transition hover:bg-rose-500/10 hover:text-rose-500"
                  title="撤销 Token"
                  disabled={revokeToken.isPending}
                  onClick={() => void handleRevokeToken(token.id)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))
          )}
        </div>
      </SectionCard>

      <SectionCard
        title="近期登录审计"
        description="记录每次登录尝试的 IP、用户名与结果；连续失败超过 5 次将触发 15 分钟限流。"
        className="mt-5"
      >
        {loginHistory.isLoading ? (
          <p className="text-xs text-zinc-400">加载登录记录…</p>
        ) : (loginHistory.data?.length ?? 0) === 0 ? (
          <p className="rounded-xl border border-dashed border-zinc-200 px-3 py-4 text-center text-xs text-zinc-400 dark:border-white/[0.10]">
            暂无登录记录
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[11px] uppercase tracking-wide text-zinc-400">
                <tr>
                  <th className="px-2 py-1.5 font-medium">时间</th>
                  <th className="px-2 py-1.5 font-medium">IP</th>
                  <th className="px-2 py-1.5 font-medium">用户名</th>
                  <th className="px-2 py-1.5 font-medium">结果</th>
                </tr>
              </thead>
              <tbody>
                {loginHistory.data?.map((attempt) => (
                  <tr
                    key={attempt.id}
                    className="border-t border-zinc-100 dark:border-white/[0.07]"
                  >
                    <td className="whitespace-nowrap px-2 py-1.5 text-zinc-500 dark:text-zinc-400">
                      {formatDateTime(attempt.created_at)}
                    </td>
                    <td className="px-2 py-1.5 font-mono text-zinc-600 dark:text-zinc-300">
                      {attempt.ip}
                    </td>
                    <td className="px-2 py-1.5 text-zinc-600 dark:text-zinc-300">
                      {attempt.username}
                    </td>
                    <td className="px-2 py-1.5">
                      <span
                        className={`badge ${
                          attempt.success
                            ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                            : "bg-rose-500/10 text-rose-700 dark:text-rose-300"
                        }`}
                      >
                        {attempt.success ? "成功" : "失败"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
