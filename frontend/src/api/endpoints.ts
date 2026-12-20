import { api, downloadFile, qs } from "./client";
import type {
  AIReportListResponse,
  ApiTokenCreated,
  ApiTokenRead,
  AIReportRead,
  AITestResponse,
  AppSettings,
  CollectionCreate,
  CollectionItemAddResponse,
  CollectionRead,
  CollectionUpdate,
  ConvertRatingsRequest,
  ConvertRatingsResponse,
  CrawlJobResponse,
  CrawlMissingResponse,
  DeleteActivitiesResponse,
  EnrichTagsResponse,
  ExternalActivityListResponse,
  ExternalActivityType,
  ExternalAnalyticsResponse,
  ExternalImportResponse,
  ExternalPlatform,
  ExternalSyncRequest,
  ExternalSyncResponse,
  ImportFanhaosResponse,
  ItemDetail,
  ItemNoteRead,
  LoginAttemptRead,
  LoginResponse,
  LocalListResponse,
  MaintenanceResult,
  MessageResponse,
  MirrorTestResponse,
  MLJobResponse,
  ModelListResponse,
  ModelVersion,
  NLSearchResponse,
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
  SimilarityMode,
  SkipResponse,
  StorageStats,
  SubscriptionCreate,
  SubscriptionFeedResponse,
  SubscriptionMarkReadResponse,
  SubscriptionRead,
  SubscriptionUpdate,
  TagListResponse,
  TaskJob,
  TaskListResponse,
  User,
  UserscriptResponse,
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

export interface ExternalActivityParams {
  platform?: string;
  activity_type?: string;
  matched?: boolean;
  q?: string;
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
  tokens: () => api<ApiTokenRead[]>("/auth/tokens"),
  createToken: (name: string) =>
    api<ApiTokenCreated>("/auth/tokens", {
      method: "POST",
      body: { name },
    }),
  revokeToken: (tokenId: number) =>
    api<MessageResponse>(`/auth/tokens/${tokenId}`, { method: "DELETE" }),
  loginHistory: (limit = 30) =>
    api<LoginAttemptRead[]>(`/auth/login-history${qs({ limit })}`),
};

export const itemsApi = {
  recommendations: (params: RecommendationParams) =>
    api<PaginatedItems>(`/items/recommendations${qs({ ...params })}`),
  tagging: (params: TaggingParams) =>
    api<PaginatedItems>(`/items/tagging${qs({ ...params })}`),
  search: (params: SearchParams) => api<PaginatedItems>(`/items${qs({ ...params })}`),
  detail: (itemId: number) => api<ItemDetail>(`/items/${itemId}`),
  similar: (itemId: number, limit = 6, mode: SimilarityMode = "tags") =>
    api<SimilarItemsResponse>(`/items/${itemId}/similar${qs({ limit, mode })}`),
  tags: (params: { type?: string; q?: string; limit?: number } = {}) =>
    api<TagListResponse>(`/tags${qs({ ...params })}`),
  saveNote: (itemId: number, note: string, customTags: string[]) =>
    api<ItemNoteRead>(`/items/${itemId}/note`, {
      method: "PUT",
      body: { note, custom_tags: customTags },
    }),
  skipItem: (itemId: number) =>
    api<SkipResponse>(`/items/${itemId}/skip`, { method: "POST" }),
};

export const ratingsApi = {
  rate: (itemId: number, rateValue: 0 | 1, strength = 1) =>
    api<RatingResponse>(`/ratings/${itemId}`, {
      method: "POST",
      body: { rate_value: rateValue, strength },
    }),
  correct: (itemId: number, isCorrect: boolean) =>
    api<RatingResponse>(`/ratings/${itemId}/correct`, {
      method: "POST",
      body: { is_correct: isCorrect },
    }),
  undo: (itemId: number) =>
    api<MessageResponse>(`/ratings/${itemId}`, { method: "DELETE" }),
  batch: (itemIds: number[], rateValue: 0 | 1, strength = 1) =>
    api<{ updated: number; missing: number[] }>("/ratings/batch", {
      method: "POST",
      body: { item_ids: itemIds, rate_value: rateValue, strength },
    }),
};

export const collectionsApi = {
  list: () => api<CollectionRead[]>("/collections"),
  create: (payload: CollectionCreate) =>
    api<CollectionRead>("/collections", { method: "POST", body: payload }),
  update: (collectionId: number, payload: CollectionUpdate) =>
    api<CollectionRead>(`/collections/${collectionId}`, {
      method: "PATCH",
      body: payload,
    }),
  remove: (collectionId: number) =>
    api<MessageResponse>(`/collections/${collectionId}`, { method: "DELETE" }),
  items: (collectionId: number, page = 1, pageSize = 24) =>
    api<PaginatedItems>(
      `/collections/${collectionId}/items${qs({ page, page_size: pageSize })}`,
    ),
  addItem: (collectionId: number, itemId: number) =>
    api<CollectionItemAddResponse>(`/collections/${collectionId}/items`, {
      method: "POST",
      body: { item_id: itemId },
    }),
  removeItem: (collectionId: number, itemId: number) =>
    api<MessageResponse>(`/collections/${collectionId}/items/${itemId}`, {
      method: "DELETE",
    }),
};

export const subscriptionsApi = {
  list: () => api<SubscriptionRead[]>("/subscriptions"),
  create: (payload: SubscriptionCreate) =>
    api<SubscriptionRead>("/subscriptions", { method: "POST", body: payload }),
  update: (subscriptionId: number, payload: SubscriptionUpdate) =>
    api<SubscriptionRead>(`/subscriptions/${subscriptionId}`, {
      method: "PATCH",
      body: payload,
    }),
  remove: (subscriptionId: number) =>
    api<MessageResponse>(`/subscriptions/${subscriptionId}`, {
      method: "DELETE",
    }),
  feed: (page = 1, pageSize = 24) =>
    api<SubscriptionFeedResponse>(
      `/subscriptions/feed${qs({ page, page_size: pageSize })}`,
    ),
  markRead: () =>
    api<SubscriptionMarkReadResponse>("/subscriptions/mark-read", {
      method: "POST",
    }),
};

export const externalApi = {
  activities: (params: ExternalActivityParams = {}) =>
    api<ExternalActivityListResponse>(
      `/external/activities${qs({ ...params })}`,
    ),
  importFile: (
    file: File,
    defaultActivityType: ExternalActivityType = "watch",
    onlySupportedPlatforms = true,
  ) => {
    const form = new FormData();
    form.append("file", file);
    return api<ExternalImportResponse>(
      `/external/import/file${qs({
        default_activity_type: defaultActivityType,
        only_supported_platforms: onlySupportedPlatforms,
      })}`,
      { method: "POST", form },
    );
  },
  importJson: (
    records: unknown,
    defaultActivityType: ExternalActivityType = "watch",
  ) =>
    api<ExternalImportResponse>(
      `/external/import/json${qs({ default_activity_type: defaultActivityType })}`,
      { method: "POST", body: records },
    ),
  sync: (payload: ExternalSyncRequest) =>
    api<ExternalSyncResponse>("/external/sync", {
      method: "POST",
      body: payload,
    }),
  analytics: () => api<ExternalAnalyticsResponse>("/external/analytics"),
  convertRatings: (payload: ConvertRatingsRequest) =>
    api<ConvertRatingsResponse>("/external/convert-ratings", {
      method: "POST",
      body: payload,
    }),
  crawlMissing: () =>
    api<CrawlMissingResponse>("/external/crawl-missing", { method: "POST" }),
  deleteActivity: (activityId: number) =>
    api<MessageResponse>(`/external/activities/${activityId}`, {
      method: "DELETE",
    }),
  clearActivities: (platform?: ExternalPlatform | string) =>
    api<DeleteActivitiesResponse>(
      `/external/activities${qs({ platform })}`,
      { method: "DELETE" },
    ),
  userscript: (platform: "missav" | "pornhub") =>
    api<UserscriptResponse>(`/external/userscript${qs({ platform })}`),
  enrichExternalTags: () =>
    api<EnrichTagsResponse>("/external/enrich-tags", { method: "POST" }),
};

export const aiApi = {
  tasteReport: (forceLocal = false) =>
    api<AIReportRead>("/ai/taste-report", {
      method: "POST",
      body: { force_local: forceLocal },
    }),
  reports: () => api<AIReportListResponse>("/ai/reports"),
  removeReport: (reportId: number) =>
    api<MessageResponse>(`/ai/reports/${reportId}`, { method: "DELETE" }),
  nlSearch: (query: string, page = 1, pageSize = 20) =>
    api<NLSearchResponse>("/ai/nl-search", {
      method: "POST",
      body: { query, page, page_size: pageSize },
    }),
  test: (payload: {
    api_base?: string;
    api_key?: string;
    model?: string;
    timeout_seconds?: number;
  } = {}) =>
    api<AITestResponse>("/ai/test", { method: "POST", body: payload }),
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
  visualIndex: () => api<MLJobResponse>("/ml/visual-index", { method: "POST" }),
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

export const systemApi = {
  storage: () => api<StorageStats>("/system/storage"),
  maintenance: (vacuum = false) =>
    api<MaintenanceResult>("/system/maintenance", {
      method: "POST",
      body: { vacuum },
    }),
};
