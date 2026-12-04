import { useMemo, useState, type FormEvent } from "react";
import { Loader2, Plus, RefreshCw, ShieldCheck, ShieldX, Trash2 } from "lucide-react";

import { useCreateRule, useDeleteRule, useRules, useUpdateRule } from "../api/hooks";
import type { Rule, RuleType, TargetType } from "../api/types";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  SectionCard,
  Spinner,
} from "../components/ui";
import { errorMessage, formatDateTime } from "../lib/utils";

const TARGET_LABELS: Record<TargetType, string> = {
  star: "演员",
  genre: "题材",
  maker: "厂商",
  series_prefix: "系列前缀",
};

export function RulesPage() {
  const rulesQuery = useRules();
  const createRule = useCreateRule();
  const updateRule = useUpdateRule();
  const deleteRule = useDeleteRule();
  const toast = useToast();

  const [ruleType, setRuleType] = useState<RuleType>("whitelist");
  const [targetType, setTargetType] = useState<TargetType>("star");
  const [targetValue, setTargetValue] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [filter, setFilter] = useState<"all" | RuleType>("all");

  const rules = rulesQuery.data ?? [];
  const visible = useMemo(
    () => (filter === "all" ? rules : rules.filter((rule) => rule.rule_type === filter)),
    [rules, filter],
  );
  const whitelistCount = rules.filter((rule) => rule.rule_type === "whitelist").length;
  const blacklistCount = rules.length - whitelistCount;

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const value = targetValue.trim();
    if (!value) {
      toast("请填写规则目标值", { tone: "info" });
      return;
    }
    try {
      await createRule.mutateAsync({
        rule_type: ruleType,
        target_type: targetType,
        target_value: value,
        enabled,
      });
      setTargetValue("");
      toast(`已添加${ruleType === "whitelist" ? "白名单" : "黑名单"}规则`, {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const toggleRule = async (rule: Rule) => {
    try {
      await updateRule.mutateAsync({ id: rule.id, payload: { enabled: !rule.enabled } });
      toast(rule.enabled ? "规则已停用" : "规则已启用", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const removeRule = async (rule: Rule) => {
    if (!window.confirm(`确认删除规则「${rule.target_value}」？`)) return;
    try {
      await deleteRule.mutateAsync(rule.id);
      toast("规则已删除", { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="规则管理"
        description="白名单会直接提升推荐并标记喜欢；黑名单会直接压分。规则会在推荐融合阶段生效。"
        actions={
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void rulesQuery.refetch()}
            disabled={rulesQuery.isFetching}
          >
            <RefreshCw size={15} className={rulesQuery.isFetching ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[360px_1fr]">
        <SectionCard title="新增规则" description="目标值需与标签值或系列前缀完全一致。">
          <form className="space-y-3" onSubmit={onSubmit}>
            <div>
              <label className="label">规则类型</label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  className={`rounded-xl border px-3 py-2 text-sm font-medium transition ${
                    ruleType === "whitelist"
                      ? "border-emerald-400 bg-emerald-50 text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/10 dark:text-emerald-300"
                      : "border-slate-200 text-slate-500 dark:border-slate-700 dark:text-slate-400"
                  }`}
                  onClick={() => setRuleType("whitelist")}
                >
                  <ShieldCheck size={15} className="mr-1 inline" />
                  白名单
                </button>
                <button
                  type="button"
                  className={`rounded-xl border px-3 py-2 text-sm font-medium transition ${
                    ruleType === "blacklist"
                      ? "border-rose-400 bg-rose-50 text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-300"
                      : "border-slate-200 text-slate-500 dark:border-slate-700 dark:text-slate-400"
                  }`}
                  onClick={() => setRuleType("blacklist")}
                >
                  <ShieldX size={15} className="mr-1 inline" />
                  黑名单
                </button>
              </div>
            </div>

            <div>
              <label className="label">目标类型</label>
              <select
                className="input"
                value={targetType}
                onChange={(event) => setTargetType(event.target.value as TargetType)}
              >
                {(Object.keys(TARGET_LABELS) as TargetType[]).map((value) => (
                  <option key={value} value={value}>
                    {TARGET_LABELS[value]}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="label">目标值</label>
              <input
                className="input"
                placeholder={
                  targetType === "series_prefix" ? "例如 SSIS" : "例如 三上悠亚"
                }
                value={targetValue}
                onChange={(event) => setTargetValue(event.target.value)}
              />
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
              <input
                type="checkbox"
                className="h-4 w-4 accent-indigo-500"
                checked={enabled}
                onChange={(event) => setEnabled(event.target.checked)}
              />
              创建后立即启用
            </label>

            <button type="submit" className="btn-primary w-full" disabled={createRule.isPending}>
              {createRule.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Plus size={15} />
              )}
              添加规则
            </button>
          </form>
        </SectionCard>

        <SectionCard
          title="规则列表"
          description={`白名单 ${whitelistCount} 条 · 黑名单 ${blacklistCount} 条`}
          actions={
            <div className="flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/80">
              {(
                [
                  ["all", "全部"],
                  ["whitelist", "白名单"],
                  ["blacklist", "黑名单"],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    filter === value
                      ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-900 dark:text-indigo-300"
                      : "text-slate-500 dark:text-slate-400"
                  }`}
                  onClick={() => setFilter(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          }
        >
          {rulesQuery.isLoading ? (
            <Spinner label="正在加载规则…" />
          ) : rulesQuery.isError ? (
            <EmptyState
              title="规则加载失败"
              description={errorMessage(rulesQuery.error)}
              action={
                <button type="button" className="btn-primary" onClick={() => void rulesQuery.refetch()}>
                  重试
                </button>
              }
            />
          ) : visible.length === 0 ? (
            <EmptyState
              icon={ShieldCheck}
              title="暂无规则"
              description="在左侧添加白名单或黑名单，或在检索页对标签一键添加。"
            />
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {visible.map((rule) => (
                <div
                  key={rule.id}
                  className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={
                        rule.rule_type === "whitelist"
                          ? "badge shrink-0 bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
                          : "badge shrink-0 bg-rose-500/15 text-rose-600 dark:text-rose-300"
                      }
                    >
                      {rule.rule_type === "whitelist" ? (
                        <ShieldCheck size={11} />
                      ) : (
                        <ShieldX size={11} />
                      )}
                      {rule.rule_type === "whitelist" ? "白名单" : "黑名单"}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-800 dark:text-slate-100">
                        {rule.target_value}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {TARGET_LABELS[rule.target_type] ?? rule.target_type} ·{" "}
                        {formatDateTime(rule.created_at)}
                      </p>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      type="button"
                      role="switch"
                      aria-checked={rule.enabled}
                      className={`relative h-5 w-9 rounded-full transition ${
                        rule.enabled ? "bg-emerald-500" : "bg-slate-300 dark:bg-slate-700"
                      }`}
                      disabled={updateRule.isPending}
                      onClick={() => void toggleRule(rule)}
                      title={rule.enabled ? "点击停用" : "点击启用"}
                    >
                      <span
                        className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${
                          rule.enabled ? "left-[18px]" : "left-0.5"
                        }`}
                      />
                    </button>
                    <span className="w-10 text-[11px] text-slate-500 dark:text-slate-400">
                      {rule.enabled ? "启用" : "停用"}
                    </span>
                    <button
                      type="button"
                      className="btn-ghost px-2 py-1 text-xs text-rose-500"
                      disabled={deleteRule.isPending}
                      onClick={() => void removeRule(rule)}
                    >
                      <Trash2 size={13} />
                      删除
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
