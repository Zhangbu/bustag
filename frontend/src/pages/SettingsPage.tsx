import { useEffect, useState, type FormEvent } from "react";
import {
  BrainCircuit,
  CheckCircle2,
  Gauge,
  KeyRound,
  Loader2,
  Save,
  ShieldCheck,
  Wifi,
  XCircle,
} from "lucide-react";

import {
  useChangePassword,
  useSaveSettings,
  useSettings,
  useTestProxy,
} from "../api/hooks";
import type { ProxyTestResponse } from "../api/types";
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
}

const EMPTY_FORM: SettingsForm = {
  rootUrl: "",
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
};

function toNumber(value: string): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : NaN;
}

export function SettingsPage() {
  const settingsQuery = useSettings();
  const save = useSaveSettings();
  const testProxy = useTestProxy();
  const changePassword = useChangePassword();
  const toast = useToast();

  const [form, setForm] = useState<SettingsForm>(EMPTY_FORM);
  const [testResult, setTestResult] = useState<ProxyTestResponse | null>(null);
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  useEffect(() => {
    const data = settingsQuery.data;
    if (!data) return;
    setForm({
      rootUrl: data["crawl.root_url"] ?? "",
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
    return null;
  };

  const payload = () => ({
    "crawl.root_url": form.rootUrl.trim(),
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
              </div>
              <div className="mt-4 flex items-center gap-2 rounded-xl bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-900/60 dark:text-slate-300">
                <Gauge size={16} className="shrink-0 text-indigo-500" />
                阈值越高推荐越少但更精准；当前 {Math.round(toNumber(form.recommendThreshold) * 100) || 0}%
              </div>
              <label className="mt-4 flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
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
              <div className="mt-4 flex items-start gap-2 rounded-xl border border-indigo-200/60 bg-indigo-50 p-3 text-xs leading-5 text-indigo-700 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-300">
                <BrainCircuit size={15} className="mt-0.5 shrink-0" />
                训练与推荐均在后台任务队列执行，可前往任务中心查看进度。
              </div>
            </SectionCard>
          </div>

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
