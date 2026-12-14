import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  authApi,
  itemsApi,
  localApi,
  mlApi,
  notificationsApi,
  ratingsApi,
  rulesApi,
  settingsApi,
  statsApi,
  tasksApi,
} from "./endpoints";
import type {
  RecommendationParams,
  SearchParams,
  TaggingParams,
  TaskListParams,
} from "./endpoints";
import type { OnboardingApplyRequest, RuleCreate } from "./types";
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
  similar: (itemId: number) => ["items", "similar", itemId] as const,
  tasks: (params: TaskListParams) => ["tasks", params] as const,
  local: (page: number) => ["local", page] as const,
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

export function useSimilarItems(itemId: number | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.similar(itemId ?? 0),
    queryFn: () => itemsApi.similar(itemId as number),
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
    mutationFn: ({ itemId, value }: { itemId: number; value: 0 | 1 }) =>
      ratingsApi.rate(itemId, value),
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
