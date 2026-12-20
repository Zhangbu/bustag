import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  aiApi,
  authApi,
  collectionsApi,
  externalApi,
  itemsApi,
  localApi,
  mlApi,
  notificationsApi,
  ratingsApi,
  rulesApi,
  settingsApi,
  statsApi,
  subscriptionsApi,
  systemApi,
  tasksApi,
} from "./endpoints";
import type {
  ExternalActivityParams,
  RecommendationParams,
  SearchParams,
  TaggingParams,
  TaskListParams,
} from "./endpoints";
import type {
  CollectionCreate,
  CollectionUpdate,
  ConvertRatingsRequest,
  ExternalActivityType,
  ExternalPlatform,
  OnboardingApplyRequest,
  RuleCreate,
  SimilarityMode,
  SubscriptionCreate,
  SubscriptionUpdate,
} from "./types";
import { markDefaultPassword } from "../lib/storage";

export const queryKeys = {
  me: ["me"] as const,
  recommendations: (params: RecommendationParams) =>
    ["items", "recommendations", params] as const,
  tagging: (params: TaggingParams) => ["items", "tagging", params] as const,
  search: (params: SearchParams) => ["items", "search", params] as const,
  overview: ["stats", "overview"] as const,
  preferences: ["stats", "preferences"] as const,
  rules: ["rules"] as const,
  settings: ["settings"] as const,
  models: ["ml", "models"] as const,
  onboarding: ["ml", "onboarding"] as const,
  itemDetail: (itemId: number) => ["items", "detail", itemId] as const,
  similar: (itemId: number, mode: SimilarityMode) =>
    ["items", "similar", itemId, mode] as const,
  tasks: (params: TaskListParams) => ["tasks", params] as const,
  local: (page: number) => ["local", page] as const,
  collections: ["collections"] as const,
  collectionItems: (collectionId: number, page: number) =>
    ["collections", collectionId, "items", page] as const,
  subscriptions: ["subscriptions"] as const,
  subscriptionFeed: (page: number) => ["subscriptions", "feed", page] as const,
  externalActivities: (params: ExternalActivityParams) =>
    ["external", "activities", params] as const,
  externalAnalytics: ["external", "analytics"] as const,
  aiReports: ["ai", "reports"] as const,
  apiTokens: ["auth", "tokens"] as const,
  loginHistory: (limit: number) => ["auth", "login-history", limit] as const,
  storageStats: ["system", "storage"] as const,
};

export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: authApi.me,
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
}

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ username, password }: { username: string; password: string }) =>
      authApi.login(username, password),
    onSuccess: async (data, variables) => {
      client.setQueryData(queryKeys.me, data.user);
      markDefaultPassword(variables.password === "admin123");
      await client.invalidateQueries({ queryKey: queryKeys.me });
    },
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: authApi.logout,
    onSuccess: () => {
      client.clear();
    },
  });
}

export function useChangePassword() {
  return useMutation({
    mutationFn: ({ oldPassword, newPassword }: { oldPassword: string; newPassword: string }) =>
      authApi.changePassword(oldPassword, newPassword),
    onSuccess: () => {
      markDefaultPassword(false);
      window.dispatchEvent(new Event("bustag:password-changed"));
    },
  });
}

export function useRecommendations(params: RecommendationParams) {
  return useQuery({
    queryKey: queryKeys.recommendations(params),
    queryFn: () => itemsApi.recommendations(params),
    placeholderData: keepPreviousData,
  });
}

export function useTagging(params: TaggingParams) {
  return useQuery({
    queryKey: queryKeys.tagging(params),
    queryFn: () => itemsApi.tagging(params),
    placeholderData: keepPreviousData,
  });
}

export function useSearchItems(params: SearchParams) {
  return useQuery({
    queryKey: queryKeys.search(params),
    queryFn: () => itemsApi.search(params),
    placeholderData: keepPreviousData,
  });
}

export function useItemDetail(itemId: number | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.itemDetail(itemId ?? 0),
    queryFn: () => itemsApi.detail(itemId as number),
    enabled: enabled && typeof itemId === "number" && itemId > 0,
    staleTime: 30 * 1000,
  });
}

export function useSimilarItems(
  itemId: number | null | undefined,
  mode: SimilarityMode = "tags",
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.similar(itemId ?? 0, mode),
    queryFn: () => itemsApi.similar(itemId as number, 6, mode),
    enabled: enabled && typeof itemId === "number" && itemId > 0,
    staleTime: 60 * 1000,
  });
}

export function useOverview() {
  return useQuery({ queryKey: queryKeys.overview, queryFn: statsApi.overview });
}

export function usePreferences() {
  return useQuery({ queryKey: queryKeys.preferences, queryFn: statsApi.preferences });
}

export function useRules() {
  return useQuery({ queryKey: queryKeys.rules, queryFn: rulesApi.list });
}

export function useCreateRule() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: RuleCreate) => rulesApi.create(payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.rules });
      await client.invalidateQueries({ queryKey: ["items"] });
    },
  });
}

export function useUpdateRule() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: Partial<RuleCreate> }) =>
      rulesApi.update(id, payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.rules });
      await client.invalidateQueries({ queryKey: ["items"] });
    },
  });
}

export function useDeleteRule() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => rulesApi.remove(id),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.rules });
      await client.invalidateQueries({ queryKey: ["items"] });
    },
  });
}

export function useSettings() {
  return useQuery({ queryKey: queryKeys.settings, queryFn: settingsApi.get });
}

export function useSaveSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (values: Record<string, string | number | boolean>) =>
      settingsApi.update(values),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.settings });
    },
  });
}

export function useModels() {
  return useQuery({
    queryKey: queryKeys.models,
    queryFn: mlApi.models,
    refetchInterval: 15000,
  });
}

export function useTrainModel() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (autoRecompute: boolean) => mlApi.train(autoRecompute),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useRecommendModels() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (recomputeExisting: boolean) => mlApi.recommend(recomputeExisting),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useActivateModel() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (versionId: number) => mlApi.activate(versionId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.models });
    },
  });
}

export function useDeleteModel() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (versionId: number) => mlApi.remove(versionId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.models });
    },
  });
}

export function useOnboardingStatus(enabled = true) {
  return useQuery({
    queryKey: queryKeys.onboarding,
    queryFn: mlApi.onboardingStatus,
    enabled,
    staleTime: 60 * 1000,
  });
}

export function useApplyOnboarding() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: OnboardingApplyRequest) => mlApi.applyOnboarding(payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.onboarding });
      await client.invalidateQueries({ queryKey: ["items"] });
      await client.invalidateQueries({ queryKey: queryKeys.rules });
      await client.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });
}

export function useTestNotification() {
  return useMutation({
    mutationFn: ({ title, body }: { title?: string; body?: string } = {}) =>
      notificationsApi.test(title, body),
  });
}

export function useTestMirrors() {
  return useMutation({ mutationFn: tasksApi.testMirrors });
}

export function useTasks(params: TaskListParams, enabled = true) {
  return useQuery({
    queryKey: queryKeys.tasks(params),
    queryFn: () => tasksApi.list(params),
    enabled,
    refetchInterval: 5000,
  });
}

export function useRunCrawl() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: tasksApi.runCrawl,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useCrawlFanhaos() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (fanhaos: string[]) => tasksApi.crawlFanhaos(fanhaos),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useTestProxy() {
  return useMutation({ mutationFn: (url?: string) => tasksApi.testProxy(url) });
}

export function useLocalItems(page: number) {
  return useQuery({
    queryKey: queryKeys.local(page),
    queryFn: () => localApi.list(page),
    placeholderData: keepPreviousData,
    refetchInterval: 10000,
  });
}

export function useScanLocal() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ rootPath, extensions }: { rootPath: string; extensions?: string[] }) =>
      localApi.scan(rootPath, extensions),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useImportFanhaos() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ text, tagLike }: { text: string; tagLike: boolean }) =>
      localApi.importFanhaos(text, tagLike),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["local"] });
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function useImportDb() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => localApi.importDb(file),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

export function usePlayLocal() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (localId: number) => localApi.play(localId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["local"] });
    },
  });
}

export function useRateItem() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      itemId,
      value,
      strength = 1,
    }: {
      itemId: number;
      value: 0 | 1;
      strength?: number;
    }) => ratingsApi.rate(itemId, value, strength),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["items"] });
      await client.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });
}

export function useCorrectRecommendation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, isCorrect }: { itemId: number; isCorrect: boolean }) =>
      ratingsApi.correct(itemId, isCorrect),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["items"] });
      await client.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });
}

export function useUndoRating() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (itemId: number) => ratingsApi.undo(itemId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["items"] });
      await client.invalidateQueries({ queryKey: queryKeys.overview });
    },
  });
}

/* ------------------------------------------------------------------ */
/* Notes, collections and subscriptions                                 */
/* ------------------------------------------------------------------ */

export function useSaveItemNote() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      itemId,
      note,
      customTags,
    }: {
      itemId: number;
      note: string;
      customTags: string[];
    }) => itemsApi.saveNote(itemId, note, customTags),
    onSuccess: async (_data, variables) => {
      await client.invalidateQueries({
        queryKey: queryKeys.itemDetail(variables.itemId),
      });
      await client.invalidateQueries({ queryKey: ["items"] });
    },
  });
}

export function useCollections(enabled = true) {
  return useQuery({
    queryKey: queryKeys.collections,
    queryFn: collectionsApi.list,
    enabled,
    staleTime: 30 * 1000,
  });
}

export function useCollectionItems(collectionId: number | null, page: number) {
  return useQuery({
    queryKey: queryKeys.collectionItems(collectionId ?? 0, page),
    queryFn: () => collectionsApi.items(collectionId as number, page),
    enabled: typeof collectionId === "number" && collectionId > 0,
    placeholderData: keepPreviousData,
  });
}

export function useCreateCollection() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: CollectionCreate) => collectionsApi.create(payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.collections });
    },
  });
}

export function useUpdateCollection() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      collectionId,
      payload,
    }: {
      collectionId: number;
      payload: CollectionUpdate;
    }) => collectionsApi.update(collectionId, payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.collections });
    },
  });
}

export function useDeleteCollection() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (collectionId: number) =>
      collectionsApi.remove(collectionId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.collections });
    },
  });
}

export function useAddToCollection() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      collectionId,
      itemId,
    }: {
      collectionId: number;
      itemId: number;
    }) => collectionsApi.addItem(collectionId, itemId),
    onSuccess: async (_data, variables) => {
      await client.invalidateQueries({ queryKey: queryKeys.collections });
      await client.invalidateQueries({
        queryKey: queryKeys.itemDetail(variables.itemId),
      });
    },
  });
}

export function useRemoveFromCollection() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      collectionId,
      itemId,
    }: {
      collectionId: number;
      itemId: number;
    }) => collectionsApi.removeItem(collectionId, itemId),
    onSuccess: async (_data, variables) => {
      await client.invalidateQueries({ queryKey: queryKeys.collections });
      await client.invalidateQueries({
        queryKey: queryKeys.itemDetail(variables.itemId),
      });
      await client.invalidateQueries({ queryKey: ["collections"] });
    },
  });
}

export function useSubscriptions(enabled = true) {
  return useQuery({
    queryKey: queryKeys.subscriptions,
    queryFn: subscriptionsApi.list,
    enabled,
  });
}

export function useSubscriptionFeed(page: number) {
  return useQuery({
    queryKey: queryKeys.subscriptionFeed(page),
    queryFn: () => subscriptionsApi.feed(page),
    placeholderData: keepPreviousData,
  });
}

export function useCreateSubscription() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: SubscriptionCreate) =>
      subscriptionsApi.create(payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.subscriptions });
      await client.invalidateQueries({ queryKey: ["subscriptions"] });
    },
  });
}

export function useUpdateSubscription() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      subscriptionId,
      payload,
    }: {
      subscriptionId: number;
      payload: SubscriptionUpdate;
    }) => subscriptionsApi.update(subscriptionId, payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["subscriptions"] });
    },
  });
}

export function useDeleteSubscription() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (subscriptionId: number) =>
      subscriptionsApi.remove(subscriptionId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["subscriptions"] });
    },
  });
}

export function useMarkSubscriptionsRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: subscriptionsApi.markRead,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["subscriptions"] });
    },
  });
}

/* ------------------------------------------------------------------ */
/* External platform history                                            */
/* ------------------------------------------------------------------ */

export function useExternalActivities(params: ExternalActivityParams) {
  return useQuery({
    queryKey: queryKeys.externalActivities(params),
    queryFn: () => externalApi.activities(params),
    placeholderData: keepPreviousData,
  });
}

export function useExternalAnalytics() {
  return useQuery({
    queryKey: queryKeys.externalAnalytics,
    queryFn: externalApi.analytics,
  });
}

function invalidateExternal(client: ReturnType<typeof useQueryClient>) {
  return client.invalidateQueries({ queryKey: ["external"] });
}

export function useImportExternalFile() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      file,
      defaultActivityType = "watch",
    }: {
      file: File;
      defaultActivityType?: ExternalActivityType;
    }) => externalApi.importFile(file, defaultActivityType),
    onSuccess: async () => {
      await invalidateExternal(client);
    },
  });
}

export function useImportExternalJson() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      records,
      defaultActivityType = "watch",
    }: {
      records: unknown;
      defaultActivityType?: ExternalActivityType;
    }) => externalApi.importJson(records, defaultActivityType),
    onSuccess: async () => {
      await invalidateExternal(client);
    },
  });
}

export function useExternalSync() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      platform: ExternalPlatform;
      url: string;
      cookie: string;
      activity_type?: ExternalActivityType;
    }) => externalApi.sync(payload),
    onSuccess: async () => {
      await invalidateExternal(client);
    },
  });
}

export function useConvertExternalRatings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: ConvertRatingsRequest) =>
      externalApi.convertRatings(payload),
    onSuccess: async (_data, variables) => {
      if (!variables.dry_run) {
        await invalidateExternal(client);
        await client.invalidateQueries({ queryKey: ["items"] });
        await client.invalidateQueries({ queryKey: queryKeys.overview });
      }
    },
  });
}

export function useCrawlMissingExternal() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: externalApi.crawlMissing,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
      await invalidateExternal(client);
    },
  });
}

export function useDeleteExternalActivity() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (activityId: number) =>
      externalApi.deleteActivity(activityId),
    onSuccess: async () => {
      await invalidateExternal(client);
    },
  });
}

export function useClearExternalActivities() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (platform?: ExternalPlatform | string) =>
      externalApi.clearActivities(platform),
    onSuccess: async () => {
      await invalidateExternal(client);
    },
  });
}

export function useEnrichExternalTags() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: externalApi.enrichExternalTags,
    onSuccess: async () => {
      await invalidateExternal(client);
      await client.invalidateQueries({ queryKey: ["items"] });
    },
  });
}

export function useSkipItem() {
  return useMutation({
    mutationFn: (itemId: number) => itemsApi.skipItem(itemId),
  });
}

/* ------------------------------------------------------------------ */
/* AI reports, NL search and visual index                               */
/* ------------------------------------------------------------------ */

export function useTasteReport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (forceLocal: boolean) => aiApi.tasteReport(forceLocal),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.aiReports });
    },
  });
}

export function useAIReports() {
  return useQuery({
    queryKey: queryKeys.aiReports,
    queryFn: aiApi.reports,
  });
}

export function useDeleteAIReport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (reportId: number) => aiApi.removeReport(reportId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.aiReports });
    },
  });
}

export function useNlSearch() {
  return useMutation({
    mutationFn: ({
      query,
      page = 1,
      pageSize = 24,
    }: {
      query: string;
      page?: number;
      pageSize?: number;
    }) => aiApi.nlSearch(query, page, pageSize),
  });
}

export function useTestAI() {
  return useMutation({
    mutationFn: (payload: {
      api_base?: string;
      api_key?: string;
      model?: string;
      timeout_seconds?: number;
    } = {}) => aiApi.test(payload),
  });
}

export function useVisualIndex() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: mlApi.visualIndex,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["tasks"] });
    },
  });
}

/* ------------------------------------------------------------------ */
/* v1.3 Track 1: API tokens, login audit, userscript, maintenance      */
/* ------------------------------------------------------------------ */

export function useApiTokens() {
  return useQuery({ queryKey: queryKeys.apiTokens, queryFn: authApi.tokens });
}

export function useCreateApiToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => authApi.createToken(name),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.apiTokens });
    },
  });
}

export function useRevokeApiToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (tokenId: number) => authApi.revokeToken(tokenId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.apiTokens });
    },
  });
}

export function useLoginHistory(limit = 30, enabled = true) {
  return useQuery({
    queryKey: queryKeys.loginHistory(limit),
    queryFn: () => authApi.loginHistory(limit),
    enabled,
  });
}

export function useGenerateUserscript() {
  return useMutation({
    mutationFn: (platform: "missav" | "pornhub") => externalApi.userscript(platform),
  });
}

export function useStorageStats(enabled = true) {
  return useQuery({
    queryKey: queryKeys.storageStats,
    queryFn: systemApi.storage,
    enabled,
  });
}

export function useRunMaintenance() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vacuum: boolean = false) => systemApi.maintenance(vacuum),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.storageStats });
    },
  });
}
