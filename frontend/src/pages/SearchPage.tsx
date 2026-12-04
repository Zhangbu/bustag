import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Search, ShieldCheck, ShieldX } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { useCreateRule, useSearchItems } from "../api/hooks";
import type { TargetType } from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { useToast } from "../components/Toast";
import { EmptyState, PageHeader, Pagination, Spinner } from "../components/ui";
import { errorMessage } from "../lib/utils";

const TAG_TYPES = [
  ["", "全部标签类型"],
  ["star", "演员"],
  ["genre", "题材"],
  ["maker", "厂商"],
  ["director", "导演"],
  ["publisher", "发行商"],
  ["series", "系列"],
] as const;

const RATE_STATUS = [
  ["", "全部评分状态"],
  ["unrated", "未评分"],
  ["liked", "已喜欢"],
  ["disliked", "已不喜欢"],
  ["rated", "已评分"],
  ["recommended", "已有系统推荐"],
] as const;

interface SearchForm {
  q: string;
  tag_type: string;
  tag_value: string;
  series_prefix: string;
  date_from: string;
  date_to: string;
  rate_status: string;
}

function formFrom(params: URLSearchParams): SearchForm {
  return {
    q: params.get("q") ?? "",
    tag_type: params.get("tag_type") ?? "",
    tag_value: params.get("tag_value") ?? "",
    series_prefix: params.get("series_prefix") ?? "",
    date_from: params.get("date_from") ?? "",
    date_to: params.get("date_to") ?? "",
    rate_status: params.get("rate_status") ?? "",
  };
}

export function SearchPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const paramsKey = searchParams.toString();
  const [form, setForm] = useState<SearchForm>(() => formFrom(searchParams));
  const toast = useToast();
  const createRule = useCreateRule();

  useEffect(() => {
    setForm(formFrom(new URLSearchParams(paramsKey)));
  }, [paramsKey]);

  const page = Math.max(1, Number(searchParams.get("page") ?? 1) || 1);
  const queryParams = useMemo(
    () => ({
      q: searchParams.get("q") ?? undefined,
      tag_type: searchParams.get("tag_type") ?? undefined,
      tag_value: searchParams.get("tag_value") ?? undefined,
      series_prefix: searchParams.get("series_prefix") ?? undefined,
      date_from: searchParams.get("date_from") ?? undefined,
      date_to: searchParams.get("date_to") ?? undefined,
      rate_status: searchParams.get("rate_status") ?? undefined,
      page,
      page_size: 24,
    }),
    [paramsKey, page],
  );
  const query = useSearchItems(queryParams);

  const activeSeries = searchParams.get("series_prefix");
  const activeTagType = searchParams.get("tag_type");
  const activeTagValue = searchParams.get("tag_value");
  const ruleTarget: { target_type: TargetType; target_value: string; label: string } | null =
    activeSeries
      ? { target_type: "series_prefix", target_value: activeSeries, label: `系列 ${activeSeries}` }
      : activeTagType &&
          activeTagValue &&
          ["star", "genre", "maker"].includes(activeTagType)
        ? {
            target_type: activeTagType as TargetType,
            target_value: activeTagValue,
            label: `${activeTagType} · ${activeTagValue}`,
          }
        : null;

  const update = (key: keyof SearchForm, value: string) =>
    setForm((current) => ({ ...current, [key]: value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next = new URLSearchParams();
    for (const [key, value] of Object.entries(form)) {
      if (value.trim()) next.set(key, value.trim());
    }
    setSearchParams(next);
  };

  const reset = () => {
    setForm(formFrom(new URLSearchParams()));
    setSearchParams({});
  };

  const addRule = async (ruleType: "whitelist" | "blacklist") => {
    if (!ruleTarget) return;
    try {
      await createRule.mutateAsync({
        rule_type: ruleType,
        target_type: ruleTarget.target_type,
        target_value: ruleTarget.target_value,
        enabled: true,
      });
      toast(`已加入${ruleType === "whitelist" ? "白名单" : "黑名单"}：${ruleTarget.label}`, {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="全局检索"
        description="按番号、标题、标签、系列与发行日期组合筛选；点击任意标签可自动回填条件。"
        actions={
          <button type="button" className="btn-ghost" onClick={reset}>
            清空条件
          </button>
        }
      />

      <form className="card mb-5 space-y-4 p-4" onSubmit={submit}>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <div className="xl:col-span-2">
            <label className="label">关键词</label>
            <input
              className="input"
              placeholder="番号或标题，例如 ABC-123"
              value={form.q}
              onChange={(event) => update("q", event.target.value)}
            />
          </div>
          <div>
            <label className="label">标签类型</label>
            <select
              className="input"
              value={form.tag_type}
              onChange={(event) => update("tag_type", event.target.value)}
            >
              {TAG_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">标签值</label>
            <input
              className="input"
              placeholder="例如 三上悠亚"
              value={form.tag_value}
              onChange={(event) => update("tag_value", event.target.value)}
            />
          </div>
          <div>
            <label className="label">系列前缀</label>
            <input
              className="input"
              placeholder="例如 SSIS"
              value={form.series_prefix}
              onChange={(event) => update("series_prefix", event.target.value)}
            />
          </div>
          <div>
            <label className="label">发行日期从</label>
            <input
              className="input"
              type="date"
              value={form.date_from}
              onChange={(event) => update("date_from", event.target.value)}
            />
          </div>
          <div>
            <label className="label">发行日期到</label>
            <input
              className="input"
              type="date"
              value={form.date_to}
              onChange={(event) => update("date_to", event.target.value)}
            />
          </div>
          <div>
            <label className="label">评分状态</label>
            <select
              className="input"
              value={form.rate_status}
              onChange={(event) => update("rate_status", event.target.value)}
            >
              {RATE_STATUS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-slate-500 dark:text-slate-400">
            当前共 {query.data?.total ?? 0} 条结果
          </div>
          <button type="submit" className="btn-primary">
            <Search size={15} />
            检索
          </button>
        </div>
      </form>

      {ruleTarget && (
        <div className="mb-5 flex flex-wrap items-center gap-2 rounded-2xl border border-indigo-300/50 bg-indigo-50 px-4 py-3 text-sm dark:border-indigo-500/30 dark:bg-indigo-500/10">
          <span className="font-medium text-indigo-800 dark:text-indigo-200">
            快速规则：{ruleTarget.label}
          </span>
          <button
            type="button"
            className="btn-success py-1.5"
            disabled={createRule.isPending}
            onClick={() => void addRule("whitelist")}
          >
            <ShieldCheck size={14} />
            加入白名单
          </button>
          <button
            type="button"
            className="btn-danger py-1.5"
            disabled={createRule.isPending}
            onClick={() => void addRule("blacklist")}
          >
            <ShieldX size={14} />
            加入黑名单
          </button>
        </div>
      )}

      {query.isLoading ? (
        <Spinner label="正在检索…" />
      ) : query.isError ? (
        <EmptyState
          title="检索失败"
          description={errorMessage(query.error)}
          action={
            <button type="button" className="btn-primary" onClick={() => void query.refetch()}>
              重试
            </button>
          }
        />
      ) : (query.data?.items.length ?? 0) === 0 ? (
        <EmptyState icon={Search} title="没有匹配的作品" description="尝试减少筛选条件或更换关键词。" />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {query.data?.items.map((item) => (
              <ItemCard key={item.id} item={item} />
            ))}
          </div>
          <Pagination
            page={query.data?.page ?? page}
            pages={query.data?.pages ?? 1}
            total={query.data?.total ?? 0}
            onPage={(next) => {
              const updated = new URLSearchParams(searchParams);
              updated.set("page", String(next));
              setSearchParams(updated);
            }}
          />
        </>
      )}
    </div>
  );
}
