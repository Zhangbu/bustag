import { useState, type FormEvent } from "react";
import {
  Bell,
  BellOff,
  CheckCheck,
  Loader2,
  Plus,
  Rss,
  Trash2,
  UserPlus,
} from "lucide-react";

import {
  useCreateSubscription,
  useDeleteSubscription,
  useMarkSubscriptionsRead,
  useSubscriptionFeed,
  useSubscriptions,
  useUpdateSubscription,
} from "../api/hooks";
import type { SubscriptionTargetType } from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  Pagination,
  SectionCard,
  Spinner,
} from "../components/ui";
import { errorMessage, formatDateTime } from "../lib/utils";

const TARGET_LABELS: Record<SubscriptionTargetType, string> = {
  star: "演员",
  series_prefix: "系列",
  maker: "厂商",
  genre: "题材",
};

export function FollowingPage() {
  const toast = useToast();
  const subscriptions = useSubscriptions();
  const createSubscription = useCreateSubscription();
  const updateSubscription = useUpdateSubscription();
  const deleteSubscription = useDeleteSubscription();
  const markRead = useMarkSubscriptionsRead();

  const [page, setPage] = useState(1);
  const feedQuery = useSubscriptionFeed(page);
  const [targetType, setTargetType] = useState<SubscriptionTargetType>("star");
  const [targetValue, setTargetValue] = useState("");
  const [notify, setNotify] = useState(true);

  const subscriptionList = subscriptions.data ?? [];

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    const value = targetValue.trim();
    if (!value) {
      toast("请输入要关注的对象", { tone: "error" });
      return;
    }
    try {
      await createSubscription.mutateAsync({
        target_type: targetType,
        target_value: value,
        enabled: true,
        notify,
      });
      setTargetValue("");
      toast(`已关注${TARGET_LABELS[targetType]}：${value}`, { tone: "success" });
    } catch (error) {
      const message = errorMessage(error);
      toast(
        message.includes("already exists") ? "该关注对象已存在" : message,
        { tone: message.includes("already exists") ? "info" : "error" },
      );
    }
  };

  const patchSubscription = async (
    subscriptionId: number,
    payload: { enabled?: boolean; notify?: boolean },
    message: string,
  ) => {
    try {
      await updateSubscription.mutateAsync({ subscriptionId, payload });
      toast(message, { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDelete = async (subscriptionId: number, value: string) => {
    if (!window.confirm(`确定取消关注「${value}」吗？`)) return;
    try {
      await deleteSubscription.mutateAsync(subscriptionId);
      toast("已取消关注", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleMarkRead = async () => {
    try {
      const result = await markRead.mutateAsync();
      toast(`已标记 ${result.updated} 个订阅为已读`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const unreadCount = feedQuery.data?.unread_count ?? 0;

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="关注动态"
        description="关注喜欢的演员、系列、厂商或题材；新片入库时在动态流中集中查看，并可接收推送提醒。"
      />

      <div className="mb-5 grid gap-5 lg:grid-cols-[360px_1fr]">
        <SectionCard
          title="添加关注"
          description="关注对象会用于匹配新入库作品与订阅动态流。"
        >
          <form className="space-y-3" onSubmit={(event) => void handleCreate(event)}>
            <div>
              <label className="label">关注类型</label>
              <select
                className="input"
                value={targetType}
                onChange={(event) =>
                  setTargetType(event.target.value as SubscriptionTargetType)
                }
              >
                {(Object.keys(TARGET_LABELS) as SubscriptionTargetType[]).map(
                  (value) => (
                    <option key={value} value={value}>
                      {TARGET_LABELS[value]}
                    </option>
                  ),
                )}
              </select>
            </div>
            <div>
              <label className="label">关注对象</label>
              <input
                className="input"
                value={targetValue}
                onChange={(event) => setTargetValue(event.target.value)}
                placeholder={
                  targetType === "star"
                    ? "例如：三上悠亚"
                    : targetType === "series_prefix"
                      ? "例如：SSIS"
                      : targetType === "maker"
                        ? "例如：S1"
                        : "例如：剧情"
                }
              />
            </div>
            <label className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-300">
              <input
                type="checkbox"
                className="h-4 w-4 accent-amber-500"
                checked={notify}
                onChange={(event) => setNotify(event.target.checked)}
              />
              新片命中时发送推送通知
            </label>
            <button
              type="submit"
              className="btn-primary w-full"
              disabled={createSubscription.isPending}
            >
              {createSubscription.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <UserPlus size={15} />
              )}
              添加关注
            </button>
          </form>
        </SectionCard>

        <SectionCard
          title={`已关注对象 · ${subscriptionList.length}`}
          description="可以单独开关是否启用匹配以及是否推送通知。"
        >
          {subscriptions.isLoading ? (
            <Spinner label="加载关注列表…" />
          ) : subscriptions.isError ? (
            <p className="text-sm text-rose-500">
              {errorMessage(subscriptions.error)}
            </p>
          ) : subscriptionList.length === 0 ? (
            <p className="rounded-xl border border-dashed border-zinc-200 px-3 py-8 text-center text-sm text-zinc-400 dark:border-white/[0.10]">
              还没有关注对象，先在左侧添加演员、系列、厂商或题材吧。
            </p>
          ) : (
            <div className="space-y-2">
              {subscriptionList.map((subscription) => (
                <div
                  key={subscription.id}
                  className="flex flex-wrap items-center gap-2 rounded-xl border border-zinc-200 px-3 py-2 dark:border-white/[0.10]"
                >
                  <span className="badge bg-amber-500/10 text-amber-700 dark:text-amber-300">
                    {TARGET_LABELS[
                      subscription.target_type as SubscriptionTargetType
                    ] ?? subscription.target_type}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-sm font-semibold text-zinc-800 dark:text-zinc-100">
                    {subscription.target_value}
                  </span>
                  {subscription.last_checked_at && (
                    <span className="hidden text-[10px] text-zinc-400 sm:inline">
                      检查于 {formatDateTime(subscription.last_checked_at)}
                    </span>
                  )}
                  <button
                    type="button"
                    className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                      subscription.enabled
                        ? "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
                        : "border-zinc-200 text-zinc-400 dark:border-white/[0.10]"
                    }`}
                    disabled={updateSubscription.isPending}
                    onClick={() =>
                      void patchSubscription(
                        subscription.id,
                        { enabled: !subscription.enabled },
                        subscription.enabled ? "已停用该关注" : "已启用该关注",
                      )
                    }
                  >
                    {subscription.enabled ? "启用中" : "已停用"}
                  </button>
                  <button
                    type="button"
                    className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                      subscription.notify
                        ? "border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300"
                        : "border-zinc-200 text-zinc-400 dark:border-white/[0.10]"
                    }`}
                    title={subscription.notify ? "关闭推送" : "开启推送"}
                    disabled={updateSubscription.isPending}
                    onClick={() =>
                      void patchSubscription(
                        subscription.id,
                        { notify: !subscription.notify },
                        subscription.notify ? "已关闭该关注推送" : "已开启该关注推送",
                      )
                    }
                  >
                    {subscription.notify ? (
                      <Bell size={12} />
                    ) : (
                      <BellOff size={12} />
                    )}
                    {subscription.notify ? "推送" : "静音"}
                  </button>
                  <button
                    type="button"
                    className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-rose-500/10 hover:text-rose-500"
                    title="取消关注"
                    disabled={deleteSubscription.isPending}
                    onClick={() =>
                      void handleDelete(subscription.id, subscription.target_value)
                    }
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <SectionCard
        title="最新关注作品流"
        description="命中任意启用中关注对象的最新入库作品。"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {unreadCount > 0 && (
              <span className="badge bg-rose-500/15 text-rose-600 dark:text-rose-300">
                {unreadCount} 条未读
              </span>
            )}
            <button
              type="button"
              className="btn-secondary py-1.5 text-xs"
              disabled={markRead.isPending || unreadCount === 0}
              onClick={() => void handleMarkRead()}
            >
              {markRead.isPending ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <CheckCheck size={14} />
              )}
              全部标记已读
            </button>
          </div>
        }
      >
        {feedQuery.isLoading ? (
          <Spinner label="加载关注动态…" />
        ) : feedQuery.isError ? (
          <EmptyState
            icon={Rss}
            title="关注动态加载失败"
            description={errorMessage(feedQuery.error)}
            action={
              <button
                type="button"
                className="btn-primary"
                onClick={() => void feedQuery.refetch()}
              >
                重试
              </button>
            }
          />
        ) : (feedQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={Rss}
            title="暂时没有命中关注的作品"
            description={
              subscriptionList.length === 0
                ? "先在左侧添加演员、系列、厂商或题材关注。"
                : "等待新片入库，或确认关注对象与已入库标签一致。"
            }
          />
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
              {feedQuery.data?.items.map((item) => (
                <ItemCard
                  key={item.id}
                  item={item}
                  actions={
                    <div className="flex flex-wrap gap-1">
                      {item.matched_subscriptions.map((label) => (
                        <span
                          key={label}
                          className="badge bg-amber-500/10 text-amber-700 dark:text-amber-300"
                        >
                          <Plus size={10} />
                          命中 {label}
                        </span>
                      ))}
                    </div>
                  }
                />
              ))}
            </div>
            <Pagination
              page={feedQuery.data?.page ?? page}
              pages={feedQuery.data?.pages ?? 1}
              total={feedQuery.data?.total ?? 0}
              onPage={setPage}
            />
          </>
        )}
      </SectionCard>
    </div>
  );
}
