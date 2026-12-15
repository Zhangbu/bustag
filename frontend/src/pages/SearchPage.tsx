import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  BrainCircuit,
  Loader2,
  Search,
  ShieldCheck,
  ShieldX,
  Sparkles,
  X,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { useCreateRule, useNlSearch, useSearchItems } from "../api/hooks";
import type {
  NLSearchResponse,
  ParsedSearchFilters,
  TargetType,
} from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { useToast } from "../components/Toast";
import { EmptyState, PageHeader, Pagination, Spinner } from "../components/ui";
import { errorMessage } from "../lib/utils";

const RATE_STATUS_LABELS: Record<string, string> = {
  unrated: "未评分",
  liked: "已喜欢",
  disliked: "已不喜欢",
  rated: "已评分",
  recommended: "系统推荐",
};

function filterChips(filters: ParsedSearchFilters): Array<{ key: string; label: string }> {
  const chips: Array<{ key: string; label: string }> = [];
  if (filters.q) chips.push({ key: "q", label: `关键词：${filters.q}` });
  if (filters.tag_value) {
    chips.push({
      key: "tag",
      label: `${filters.tag_type ?? "标签"}：${filters.tag_value}`,
    });
  }
  if (filters.date_from) chips.push({ key: "date_from", label: `发行 ≥ ${filters.date_from}` });
  if (filters.date_to) chips.push({ key: "date_to", label: `发行 ≤ ${filters.date_to}` });
  if (filters.min_length !== null)
    chips.push({ key: "min_length", label: `片长 ≥ ${filters.min_length} 分钟` });
  if (filters.max_length !== null)
    chips.push({ key: "max_length", label: `片长 ≤ ${filters.max_length} 分钟` });
  if (filters.min_score !== null)
    chips.push({ key: "min_score", label: `匹配度 ≥ ${Math.round(filters.min_score * 100)}%` });
  if (filters.rate_status)
    chips.push({
      key: "rate_status",
      label: `状态：${RATE_STATUS_LABELS[filters.rate_status] ?? filters.rate_status}`,
    });
  return chips;
}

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
  const nlSearch = useNlSearch();
  const [nlQuery, setNlQuery] = useState("");
  const [nlResponse, setNlResponse] = useState<NLSearchResponse | null>(null);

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

  const submitNl = async (event: FormEvent) => {
    event.preventDefault();
    const query = nlQuery.trim();
    if (!query) {
      toast("请输入自然语言搜索描述", { tone: "info" });
      return;
    }
    try {
      const response = await nlSearch.mutateAsync({
        query,
        page: 1,
        pageSize: 24,
      });
      setNlResponse(response);
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const changeNlPage = async (next: number) => {
    if (!nlResponse) return;
    try {
      const response = await nlSearch.mutateAsync({
        query: nlResponse.query,
        page: next,
        pageSize: nlResponse.page_size,
      });
      setNlResponse(response);
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const clearNl = () => {
    setNlResponse(null);
    setNlQuery("");
  };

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

      <form
        className="card mb-5 space-y-3 border-indigo-200/70 p-4 dark:border-indigo-500/30"
        onSubmit={(event) => void submitNl(event)}
      >
        <div className="flex items-center gap-2">
          <span className="rounded-xl bg-indigo-500/10 p-2 text-indigo-600 dark:text-indigo-300">
            <BrainCircuit size={17} />
          </span>
          <div>
            <p className="text-sm font-semibold text-slate-900 dark:text-white">
              AI 自然语言搜索
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              例如：2024年之后片长120分钟以上的某演员高分推荐（未配置大模型时自动使用本地规则解析）
            </p>
          </div>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            className="input flex-1"
            placeholder="用自然语言描述你想找的作品…"
            value={nlQuery}
            onChange={(event) => setNlQuery(event.target.value)}
          />
          <button
            type="submit"
            className="btn-primary shrink-0"
            disabled={nlSearch.isPending}
          >
            {nlSearch.isPending ? (
              <Loader2 size={15} className="animate-spin" />
            ) : (
              <Sparkles size={15} />
            )}
            AI 搜索
          </button>
          {nlResponse && (
            <button
              type="button"
              className="btn-ghost shrink-0"
              onClick={clearNl}
            >
              <X size={15} />
              清空 AI 条件
            </button>
          )}
        </div>

        {nlResponse && (
          <div className="space-y-2 rounded-xl bg-slate-50 p-3 dark:bg-slate-900/60">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
              <span
                className={`badge ${
                  nlResponse.provider === "llm"
                    ? "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300"
                    : "bg-slate-200/70 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                }`}
              >
                {nlResponse.provider === "llm" ? "LLM 解析" : "本地规则解析"}
              </span>
              <span className="truncate">原始查询：{nlResponse.query}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {filterChips(nlResponse.parsed_filters).length === 0 ? (
                <span className="badge bg-slate-200/70 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                  未解析出额外筛选条件
                </span>
              ) : (
                filterChips(nlResponse.parsed_filters).map((chip) => (
                  <span
                    key={chip.key}
                    className="badge border border-indigo-300/50 bg-white px-2.5 py-1 text-indigo-700 dark:border-indigo-500/40 dark:bg-slate-900 dark:text-indigo-300"
                  >
                    {chip.label}
                  </span>
                ))
              )}
            </div>
          </div>
        )}
      </form>

      {nlResponse && (
        <div className="mb-6">
          {nlSearch.isPending ? (
            <Spinner label="AI 正在检索…" />
          ) : nlResponse.items.length === 0 ? (
            <EmptyState
              icon={Search}
              title="AI 搜索没有匹配的作品"
              description="尝试放宽条件，或点击「清空 AI 条件」返回普通检索。"
              action={
                <button type="button" className="btn-ghost" onClick={clearNl}>
                  清空 AI 条件
                </button>
              }
            />
          ) : (
            <>
              <div className="mb-3 text-xs text-slate-500 dark:text-slate-400">
                AI 检索命中 {nlResponse.total} 条结果
              </div>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                {nlResponse.items.map((item) => (
                  <ItemCard key={item.id} item={item} />
                ))}
              </div>
              <Pagination
                page={nlResponse.page}
                pages={nlResponse.pages}
                total={nlResponse.total}
                onPage={(next) => void changeNlPage(next)}
              />
            </>
          )}
        </div>
      )}

      {!nlResponse && (
        <>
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
        </>
      )}
    </div>
  );
}
