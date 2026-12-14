import { api, downloadFile, qs } from "./client";
import type {
  AppSettings,
  CrawlJobResponse,
  ImportFanhaosResponse,
  ItemDetail,
  LoginResponse,
  LocalListResponse,
  MessageResponse,
  MirrorTestResponse,
  MLJobResponse,
  ModelListResponse,
  ModelVersion,
  NotificationTestResponse,
  OnboardingApplyRequest,
  OnboardingApplyResponse,
  OnboardingStatus,
  OverviewResponse,
  PaginatedItems,
  PlaybackResponse,
  PreferencesResponse,
  ProxyTestResponse,
  RatingResponse,
  Rule,
  RuleCreate,
  SimilarItemsResponse,
  TagListResponse,
  TaskJob,
  TaskListResponse,
  User,
} from "./types";

export interface RecommendationParams {
  like?: 0 | 1;
  min_score?: number;
  sort?: "score" | "id";
  page?: number;
  page_size?: number;
}

export interface TaggingParams {
  filter?: "unrated" | "liked" | "disliked";
  sort?: "latest" | "uncertain";
  page?: number;
  page_size?: number;
}

export interface SearchParams {
  q?: string;
  tag_type?: string;
  tag_value?: string;
  series_prefix?: string;
  date_from?: string;
  date_to?: string;
  rate_status?: string;
  page?: number;
  page_size?: number;
}

export interface TaskListParams {
  status?: string;
  job_type?: string;
  limit?: number;
  offset?: number;
}

export const authApi = {
  me: () => api<User>("/auth/me"),
  login: (username: string, password: string) =>
    api<LoginResponse>("/auth/login", {
      method: "POST",
      body: { username, password },
    }),
  logout: () => api<MessageResponse>("/auth/logout", { method: "POST" }),
  changePassword: (old_password: string, new_password: string) =>
    api<MessageResponse>("/auth/change-password", {
      method: "POST",
      body: { old_password, new_password },
    }),
};

export const itemsApi = {
  recommendations: (params: RecommendationParams) =>
    api<PaginatedItems>(`/items/recommendations${qs({ ...params })}`),
  tagging: (params: TaggingParams) =>
    api<PaginatedItems>(`/items/tagging${qs({ ...params })}`),
  search: (params: SearchParams) => api<PaginatedItems>(`/items${qs({ ...params })}`),
  detail: (itemId: number) => api<ItemDetail>(`/items/${itemId}`),
  similar: (itemId: number, limit = 6) =>
    api<SimilarItemsResponse>(`/items/${itemId}/similar${qs({ limit })}`),
  tags: (params: { type?: string; q?: string; limit?: number } = {}) =>
    api<TagListResponse>(`/tags${qs({ ...params })}`),
};

export const ratingsApi = {
  rate: (itemId: number, rateValue: 0 | 1) =>
    api<RatingResponse>(`/ratings/${itemId}`, {
      method: "POST",
      body: { rate_value: rateValue },
    }),
  correct: (itemId: number, isCorrect: boolean) =>
    api<RatingResponse>(`/ratings/${itemId}/correct`, {
      method: "POST",
      body: { is_correct: isCorrect },
    }),
  undo: (itemId: number) =>
    api<MessageResponse>(`/ratings/${itemId}`, { method: "DELETE" }),
  batch: (itemIds: number[], rateValue: 0 | 1) =>
    api<{ updated: number; missing: number[] }>("/ratings/batch", {
      method: "POST",
      body: { item_ids: itemIds, rate_value: rateValue },
    }),
};

export const statsApi = {
  overview: () => api<OverviewResponse>("/stats/overview"),
  preferences: () => api<PreferencesResponse>("/stats/preferences"),
};

export const rulesApi = {
  list: () => api<Rule[]>("/rules"),
  create: (payload: RuleCreate) =>
    api<Rule>("/rules", { method: "POST", body: payload }),
  update: (ruleId: number, payload: Partial<RuleCreate>) =>
    api<Rule>(`/rules/${ruleId}`, { method: "PATCH", body: payload }),
  remove: (ruleId: number) =>
    api<MessageResponse>(`/rules/${ruleId}`, { method: "DELETE" }),
};

export const settingsApi = {
  get: () => api<AppSettings>("/settings"),
  update: (values: Record<string, string | number | boolean>) =>
    api<AppSettings>("/settings", { method: "PUT", body: values }),
};

export const mlApi = {
  models: () => api<ModelListResponse>("/ml/models"),
  active: () => api<{ active: ModelVersion | null }>("/ml/models/active"),
  train: (autoRecompute = true) =>
    api<MLJobResponse>("/ml/train", {
      method: "POST",
      body: { auto_recompute: autoRecompute },
    }),
  recommend: (recomputeExisting = false) =>
    api<MLJobResponse>("/ml/recommend", {
      method: "POST",
      body: { recompute_existing: recomputeExisting },
    }),
  activate: (versionId: number) =>
    api<ModelVersion>(`/ml/models/${versionId}/activate`, { method: "POST" }),
  remove: (versionId: number) =>
    api<MessageResponse>(`/ml/models/${versionId}`, { method: "DELETE" }),
  onboardingStatus: () => api<OnboardingStatus>("/ml/onboarding/status"),
  applyOnboarding: (payload: OnboardingApplyRequest) =>
    api<OnboardingApplyResponse>("/ml/onboarding/apply", {
      method: "POST",
      body: payload,
    }),
};

export const tasksApi = {
  list: (params: TaskListParams = {}) =>
    api<TaskListResponse>(`/tasks${qs({ ...params })}`),
  get: (jobId: number) => api<TaskJob>(`/tasks/${jobId}`),
  runCrawl: (payload: {
    start_page?: number;
    end_page?: number | null;
    max_count?: number | null;
    stop_after_existing?: number | null;
  }) => api<CrawlJobResponse>("/crawl/run", { method: "POST", body: payload }),
  crawlFanhaos: (fanhaos: string[]) =>
    api<CrawlJobResponse>("/crawl/fanhaos", {
      method: "POST",
      body: { fanhaos },
    }),
  testProxy: (url?: string) =>
    api<ProxyTestResponse>("/crawl/test-proxy", {
      method: "POST",
      body: url ? { url } : {},
    }),
  testMirrors: () =>
    api<MirrorTestResponse>("/crawl/test-mirrors", { method: "POST" }),
};

export const notificationsApi = {
  test: (title?: string, body?: string) =>
    api<NotificationTestResponse>("/notifications/test", {
      method: "POST",
      body: title || body ? { ...(title ? { title } : {}), ...(body ? { body } : {}) } : {},
    }),
  channels: () => api<string[]>("/notifications/channels"),
};

export const backupApi = {
  downloadSqlite: () => downloadFile("/backup/sqlite", "bustag-backup.db"),
  downloadRatings: (format: "csv" | "json") =>
    downloadFile(`/backup/ratings?format=${format}`, `bustag-ratings.${format}`),
};

export const localApi = {
  list: (page = 1, pageSize = 20) =>
    api<LocalListResponse>(`/local${qs({ page, page_size: pageSize })}`),
  scan: (rootPath: string, extensions?: string[]) =>
    api<CrawlJobResponse>("/local/scan", {
      method: "POST",
      body: { root_path: rootPath, extensions: extensions?.length ? extensions : null },
    }),
  importFanhaos: (text: string, tagLike: boolean) =>
    api<ImportFanhaosResponse>("/local/import-fanhaos", {
      method: "POST",
      body: { text, tag_like: tagLike },
    }),
  importDb: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<CrawlJobResponse>("/local/import-db", { method: "POST", form });
  },
  play: (localId: number) =>
    api<PlaybackResponse>(`/local/${localId}/play`, { method: "POST" }),
};
