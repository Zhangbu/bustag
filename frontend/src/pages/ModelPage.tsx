import { useState } from "react";
import {
  BrainCircuit,
  CheckCircle2,
  FlaskConical,
  History,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  RotateCcw,
  SkipForward,
  Tags,
  Trash2,
  TrendingUp,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  useActivateModel,
  useDeleteModel,
  useModels,
  useRecommendModels,
  useTrainModel,
} from "../api/hooks";
import type { CandidateMetrics, ModelVersion } from "../api/types";
import { OnboardingWizard } from "../components/OnboardingWizard";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  SectionCard,
  Spinner,
  StatCard,
} from "../components/ui";
import { errorMessage, formatDateTime, formatPercent } from "../lib/utils";

const CHART_COLORS = {
  precision: "#F59E0B",
  recall: "#10B981",
  f1: "#F43F5E",
  roc_auc: "#A1A1AA",
};

function metricValue(value: number | null | undefined): number | null {
  return value === null || value === undefined ? null : Math.round(value * 1000) / 10;
}

export function ModelPage() {
  const modelsQuery = useModels();
  const train = useTrainModel();
  const recommend = useRecommendModels();
  const activate = useActivateModel();
  const remove = useDeleteModel();
  const toast = useToast();
  const [autoRecompute, setAutoRecompute] = useState(true);

  const models = modelsQuery.data?.items ?? [];
  const active = models.find((model) => model.is_active) ?? null;
  const latest = models[0] ?? null;
  const focus = active ?? latest;
  const candidates = focus?.metrics?.candidates ?? [];
  const bestCandidate = focus?.metrics?.selection?.best;
  const modelMetrics = focus?.metrics;
  const visualEnabled = modelMetrics?.visual_features_enabled === true;
  const visualDim = modelMetrics?.visual_dim ?? 0;
  const visualCoverage = modelMetrics?.visual_coverage ?? 0;
  const externalTagsEnabled = modelMetrics?.external_tags_enabled === true;
  const skipNegativeCount = modelMetrics?.skip_negative_count ?? 0;

  const chartData = [...models]
    .sort((a, b) => a.created_at.localeCompare(b.created_at))
    .map((model) => ({
      version: model.version.slice(-10),
      precision: metricValue(model.precision),
      recall: metricValue(model.recall),
      f1: metricValue(model.f1),
      roc_auc: metricValue(model.roc_auc),
    }));

  const handleTrain = async () => {
    try {
      const job = await train.mutateAsync(autoRecompute);
      toast(`训练任务已提交：#${job.job_id}，可在任务抽屉查看进度`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleRecommend = async () => {
    try {
      const job = await recommend.mutateAsync(true);
      toast(`历史推荐重算已提交：#${job.job_id}`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleActivate = async (model: ModelVersion) => {
    try {
      await activate.mutateAsync(model.id);
      toast(`已激活模型 ${model.version}`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDelete = async (model: ModelVersion) => {
    if (!window.confirm(`确认删除模型版本 ${model.version} 及其磁盘制品？`)) return;
    try {
      await remove.mutateAsync(model.id);
      toast(`已删除模型 ${model.version}`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="模型实验室"
        description="5-Fold 分层交叉验证对比多个候选模型，自动择优、激活与回滚历史版本。"
        actions={
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void modelsQuery.refetch()}
            disabled={modelsQuery.isFetching}
          >
            <RefreshCw size={15} className={modelsQuery.isFetching ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      <OnboardingWizard onApplied={() => void modelsQuery.refetch()} />

      {modelsQuery.isLoading ? (
        <Spinner label="正在加载模型版本…" />
      ) : modelsQuery.isError ? (
        <EmptyState
          title="模型信息加载失败"
          description={errorMessage(modelsQuery.error)}
          action={
            <button type="button" className="btn-primary" onClick={() => void modelsQuery.refetch()}>
              重试
            </button>
          }
        />
      ) : (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="当前版本"
              value={
                <span className="block truncate font-mono text-base" title={active?.version}>
                  {active?.version ?? "未激活"}
                </span>
              }
              hint={active?.name ?? "先训练一个模型"}
              icon={BrainCircuit}
            />
            <StatCard
              label="F1"
              value={formatPercent(active?.f1, 1)}
              hint={`样本 ${active?.sample_count ?? 0} 条`}
              icon={TrendingUp}
              accent="text-amber-500"
            />
            <StatCard
              label="ROC-AUC"
              value={formatPercent(active?.roc_auc, 2)}
              hint={`Precision ${formatPercent(active?.precision, 1)}`}
              icon={FlaskConical}
              accent="text-emerald-500"
            />
            <StatCard
              label="历史版本"
              value={models.length}
              hint={latest ? `最近训练 ${formatDateTime(latest.created_at)}` : "尚无记录"}
              icon={History}
              accent="text-amber-500"
            />
          </div>

          <SectionCard
            title="v1.3 多模态与反馈融合状态"
            description={
              focus
                ? `来自 ${focus.version} 的训练特征快照：封面视觉特征、外部标签与隐式跳过弱负样本。`
                : "训练后展示视觉特征、外部标签融合与隐式跳过弱负样本状态。"
            }
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <ImageIcon size={13} /> 封面视觉特征
                </p>
                <p className="mt-1 flex items-center gap-2 text-sm font-semibold text-zinc-800 dark:text-white">
                  <span
                    className={`badge ${
                      visualEnabled
                        ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
                        : "bg-zinc-500/10 text-zinc-500 dark:text-zinc-400"
                    }`}
                  >
                    {visualEnabled ? "已启用" : "未启用"}
                  </span>
                  {visualEnabled && (
                    <span className="text-xs font-normal text-zinc-500 dark:text-zinc-400">
                      {visualDim} 维
                    </span>
                  )}
                </p>
                <p className="mt-1 text-[11px] text-zinc-400">
                  视觉样本覆盖率 {formatPercent(visualCoverage, 1)}
                </p>
              </div>
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <Tags size={13} /> 外部标签融合
                </p>
                <p className="mt-1">
                  <span
                    className={`badge ${
                      externalTagsEnabled
                        ? "bg-amber-500/15 text-amber-600 dark:text-amber-300"
                        : "bg-zinc-500/10 text-zinc-500 dark:text-zinc-400"
                    }`}
                  >
                    {externalTagsEnabled ? "已融合" : "未启用"}
                  </span>
                </p>
                <p className="mt-1 text-[11px] text-zinc-400">
                  ext: 命名空间外部平台与标签特征
                </p>
              </div>
              <div className="rounded-xl border border-zinc-200 p-3 dark:border-white/[0.10]">
                <p className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                  <SkipForward size={13} /> 隐式跳过弱负样本
                </p>
                <p className="mt-1 text-lg font-bold text-zinc-800 dark:text-white">
                  {skipNegativeCount}
                </p>
                <p className="mt-1 text-[11px] text-zinc-400">
                  低权重弱负反馈参与训练
                </p>
              </div>
            </div>
          </SectionCard>

          <div className="grid gap-5 lg:grid-cols-[1fr_1.2fr]">
            <SectionCard
              title="训练与重算"
              description="训练在后台任务队列中执行，不阻塞当前请求。"
            >
              <label className="mb-4 flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-amber-500"
                  checked={autoRecompute}
                  onChange={(event) => setAutoRecompute(event.target.checked)}
                />
                训练完成后自动为新入库未评分作品生成推荐
              </label>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  className="btn-primary"
                  disabled={train.isPending}
                  onClick={() => void handleTrain()}
                >
                  {train.isPending ? (
                    <Loader2 size={15} className="animate-spin" />
                  ) : (
                    <FlaskConical size={15} />
                  )}
                  开始训练
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={recommend.isPending || !active}
                  onClick={() => void handleRecommend()}
                >
                  <RotateCcw size={15} />
                  重算历史推荐
                </button>
              </div>
              <p className="mt-3 text-xs leading-5 text-zinc-500 dark:text-zinc-400">
                训练至少需要 50 条已打标样本，且正负类各不少于 5 条；候选模型为
                LogisticRegression、HistGradientBoosting 与 ComplementNB。
              </p>
            </SectionCard>

            <SectionCard
              title="指标历史趋势"
              description="每次训练后的交叉验证指标（百分比）。"
            >
              {chartData.length === 0 ? (
                <div className="flex h-56 items-center justify-center text-sm text-zinc-500">
                  暂无训练记录
                </div>
              ) : (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                      <XAxis dataKey="version" tick={{ fontSize: 10, fill: "#A1A1AA" }} />
                      <YAxis
                        domain={[0, 100]}
                        tick={{ fontSize: 10, fill: "#A1A1AA" }}
                        unit="%"
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#121216",
                          border: "1px solid rgba(255,255,255,0.1)",
                          borderRadius: 12,
                          color: "#E4E4E7",
                          fontSize: 12,
                        }}
                        formatter={(value) => `${value}%`}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line
                        type="monotone"
                        dataKey="precision"
                        name="Precision"
                        stroke={CHART_COLORS.precision}
                        strokeWidth={2}
                        dot={{ r: 2 }}
                        connectNulls
                      />
                      <Line
                        type="monotone"
                        dataKey="recall"
                        name="Recall"
                        stroke={CHART_COLORS.recall}
                        strokeWidth={2}
                        dot={{ r: 2 }}
                        connectNulls
                      />
                      <Line
                        type="monotone"
                        dataKey="f1"
                        name="F1"
                        stroke={CHART_COLORS.f1}
                        strokeWidth={2}
                        dot={{ r: 2 }}
                        connectNulls
                      />
                      <Line
                        type="monotone"
                        dataKey="roc_auc"
                        name="ROC-AUC"
                        stroke={CHART_COLORS.roc_auc}
                        strokeWidth={2}
                        dot={{ r: 2 }}
                        connectNulls
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </SectionCard>
          </div>

          <SectionCard
            title="候选模型对比"
            description={
              focus
                ? `来自 ${focus.version} 的 5-Fold 交叉验证结果${
                    bestCandidate ? `，择优：${bestCandidate}` : ""
                  }`
                : "尚无模型"
            }
          >
            {candidates.length === 0 ? (
              <p className="py-6 text-center text-sm text-zinc-500">暂无候选模型指标</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="table-base min-w-[720px]">
                  <thead>
                    <tr>
                      <th>候选</th>
                      <th>算法</th>
                      <th>Precision</th>
                      <th>Recall</th>
                      <th>F1</th>
                      <th>ROC-AUC</th>
                      <th>状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    {candidates.map((candidate: CandidateMetrics) => (
                      <tr key={candidate.name}>
                        <td className="font-medium text-zinc-800 dark:text-zinc-100">
                          {candidate.name}
                        </td>
                        <td className="text-zinc-500 dark:text-zinc-400">{candidate.model}</td>
                        <td>{formatPercent(candidate.precision, 2)}</td>
                        <td>{formatPercent(candidate.recall, 2)}</td>
                        <td>{formatPercent(candidate.f1, 2)}</td>
                        <td>{formatPercent(candidate.roc_auc, 2)}</td>
                        <td>
                          {candidate.error ? (
                            <span className="badge bg-rose-500/10 text-rose-600 dark:text-rose-300">
                              失败
                            </span>
                          ) : candidate.name === bestCandidate ? (
                            <span className="badge bg-emerald-500/15 text-emerald-600 dark:text-emerald-300">
                              已选择
                            </span>
                          ) : (
                            <span className="badge bg-zinc-500/10 text-zinc-500">候选</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="历史模型版本"
            description="可激活任意历史版本进行回滚；激活版本不可删除。"
          >
            {models.length === 0 ? (
              <EmptyState
                icon={BrainCircuit}
                title="还没有训练过模型"
                description="积累足够打标样本后，点击上方开始训练。"
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="table-base min-w-[820px]">
                  <thead>
                    <tr>
                      <th>版本</th>
                      <th>算法</th>
                      <th>样本</th>
                      <th>F1</th>
                      <th>ROC-AUC</th>
                      <th>创建时间</th>
                      <th>状态</th>
                      <th className="text-right">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {models.map((model) => (
                      <tr key={model.id}>
                        <td className="font-mono text-xs text-zinc-800 dark:text-zinc-100">
                          {model.version}
                        </td>
                        <td className="text-zinc-500 dark:text-zinc-400">{model.name}</td>
                        <td>
                          {model.sample_count}
                          <span className="ml-1 text-[11px] text-zinc-400">
                            ({model.positive_count}+/{model.negative_count}-)
                          </span>
                        </td>
                        <td>{formatPercent(model.f1, 2)}</td>
                        <td>{formatPercent(model.roc_auc, 2)}</td>
                        <td className="text-xs text-zinc-500 dark:text-zinc-400">
                          {formatDateTime(model.created_at)}
                        </td>
                        <td>
                          {model.is_active ? (
                            <span className="badge bg-emerald-500/15 text-emerald-600 dark:text-emerald-300">
                              <CheckCircle2 size={11} />
                              激活中
                            </span>
                          ) : (
                            <span className="badge bg-zinc-500/10 text-zinc-500">历史</span>
                          )}
                        </td>
                        <td>
                          <div className="flex justify-end gap-1.5">
                            <button
                              type="button"
                              className="btn-ghost px-2 py-1 text-xs"
                              disabled={model.is_active || activate.isPending}
                              onClick={() => void handleActivate(model)}
                            >
                              激活
                            </button>
                            <button
                              type="button"
                              className="btn-ghost px-2 py-1 text-xs text-rose-500"
                              disabled={model.is_active || remove.isPending}
                              onClick={() => void handleDelete(model)}
                            >
                              <Trash2 size={13} />
                              删除
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        </div>
      )}
    </div>
  );
}
