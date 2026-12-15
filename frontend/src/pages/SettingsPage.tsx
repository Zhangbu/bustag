import { useEffect, useState, type FormEvent } from "react";
import {
  Bot,
  BrainCircuit,
  CheckCircle2,
  Database,
  Download,
  Gauge,
  Image as ImageIcon,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  Send,
  ShieldCheck,
  Wifi,
  XCircle,
} from "lucide-react";

import { backupApi } from "../api/endpoints";
import {
  useChangePassword,
  useSaveSettings,
  useSettings,
  useTestAI,
  useTestMirrors,
  useTestNotification,
  useTestProxy,
  useVisualIndex,
} from "../api/hooks";
import type {
  AITestResponse,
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
import { errorMessage } from "../lib/utils";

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
};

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
                <label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-indigo-500"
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
                <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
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
              <span className="text-[11px] text-slate-500 dark:text-slate-400">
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
                  <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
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
              <label className="mt-4 flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-indigo-500"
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
              <div className="mt-4 flex items-center gap-2 rounded-xl bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-900/60 dark:text-slate-300">
                <Gauge size={16} className="shrink-0 text-indigo-500" />
                阈值越高推荐越少但更精准；当前 {Math.round(toNumber(form.recommendThreshold) * 100) || 0}%
              </div>
              <div className="mt-4 space-y-3">
                <label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-indigo-500"
                    checked={form.autoRecommendAfterCrawl}
                    onChange={(event) =>
                      update("autoRecommendAfterCrawl", event.target.checked)
                    }
                  />
                  抓取完成后自动生成推荐
                </label>
                <label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-indigo-500"
                    checked={form.autoRetrainEnabled}
                    onChange={(event) =>
                      update("autoRetrainEnabled", event.target.checked)
                    }
                  />
                  累计新评分达到阈值后自动重训模型
                </label>
              </div>
              <p className="mt-2 text-[11px] leading-5 text-slate-500 dark:text-slate-400">
                半衰期越小，旧评分在训练与交叉验证中的权重衰减越快；默认 180 天权重减半。
              </p>
              <div className="mt-4 flex items-start gap-2 rounded-xl border border-indigo-200/60 bg-indigo-50 p-3 text-xs leading-5 text-indigo-700 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-300">
                <BrainCircuit size={15} className="mt-0.5 shrink-0" />
                训练与推荐均在后台任务队列执行，可前往任务中心查看进度。
              </div>
            </SectionCard>
          </div>

          <SectionCard
            title="AI 大模型与视觉特征"
            description="配置任意 OpenAI-compatible 接口用于 AI 口味报告与自然语言检索；未配置时自动使用本地降级。同时支持本地封面视觉向量索引。"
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
            </div>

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

            <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4 dark:border-slate-800">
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
              <span className="text-[11px] text-slate-500 dark:text-slate-400">
                为已缓存的封面提取本地 HSV + 空间颜色矩 + 梯度方向视觉向量，用于「画风」与「混合」相似作品。
              </span>
              {visualJobId !== null && (
                <span className="badge bg-indigo-500/10 text-indigo-700 dark:text-indigo-300">
                  任务 #{visualJobId} 已提交
                </span>
              )}
            </div>
          </SectionCard>

          <SectionCard
            title="推送通知"
            description="抓取与推荐任务完成后推送摘要；支持通用 Webhook、Telegram、Bark 与企业微信。"
          >
            <label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
              <input
                type="checkbox"
                className="h-4 w-4 accent-indigo-500"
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
              <span className="text-[11px] text-slate-500 dark:text-slate-400">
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
            <p className="mt-3 text-[11px] leading-5 text-slate-500 dark:text-slate-400">
              导出字段：fanhao、title、rate_type、rate_value、score、rated_at、tags。
            </p>
          </SectionCard>

          <div className="flex justify-end">
            <button type="submit" className="btn-primary" disabled={save.isPending}>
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
            <span className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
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
    </div>
  );
}
