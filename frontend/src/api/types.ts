/** Types mirroring backend/app/schemas/* exactly. */

export interface User {
  id: number;
  username: string;
  is_admin: boolean;
  created_at: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface MessageResponse {
  message: string;
}

export interface ExplainReason {
  feature: string;
  weight: number;
}

export interface TagRead {
  id: number;
  type: string;
  value: string;
  url: string | null;
}

export interface RateRead {
  rate_type: number;
  rate_value: number;
  strength: number;
  score: number | null;
  explain: ExplainReason[];
  model_version_id: number | null;
  rated_at: string | null;
}

export interface LocalInfo {
  id: number;
  path: string | null;
  size: number | null;
  view_times: number;
  last_view_date: string | null;
}

export interface ItemRead {
  id: number;
  fanhao: string;
  title: string;
  url: string;
  release_date: string | null;
  length_minutes: number | null;
  series_prefix: string | null;
  cover_img_url: string | null;
  source_site: string;
  add_date: string;
  tags: Record<string, string[]>;
  tag_details: TagRead[];
  rate: RateRead | null;
  local: LocalInfo | null;
  score: number | null;
  explain: ExplainReason[];
  whitelisted: boolean;
  strength: number;
  sample_image_count?: number;
}

export interface ItemMagnet {
  id: number;
  magnet_uri: string;
  info_hash: string | null;
  name: string;
  size_text: string | null;
  size_bytes: number | null;
  is_hd: boolean;
  has_subtitle: boolean;
  release_date: string | null;
  created_at: string | null;
}

export interface ItemDetail extends ItemRead {
  meta: Record<string, unknown>;
  meta_json: string | null;
  cover_local_path: string | null;
  magnets: ItemMagnet[];
  sample_images: string[];
  note: string;
  custom_tags: string[];
  collection_ids: number[];
}

export interface SimilarItem extends ItemRead {
  similarity: number;
}

export interface SimilarItemsResponse {
  items: SimilarItem[];
}

export interface PaginatedItems {
  items: ItemRead[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface TagAggregate {
  type: string;
  value: string;
  url: string | null;
  count: number;
}

export interface TagListResponse {
  items: TagAggregate[];
  total: number;
}

export interface RatingResponse {
  item_id: number;
  rate_type: number;
  rate_value: number;
  strength: number;
  rated_at: string;
}

export interface ActiveModelInfo {
  id: number;
  name: string;
  version: string;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  roc_auc: number | null;
}

export interface OverviewResponse {
  total_items: number;
  rated_items: number;
  liked_items: number;
  disliked_items: number;
  today_new_items: number;
  today_recommendations: number;
  local_items: number;
  active_model: ActiveModelInfo | null;
}

export interface TagCount {
  value: string;
  count: number;
}

export interface PreferenceGroup {
  stars: TagCount[];
  genres: TagCount[];
  makers: TagCount[];
}

export interface SeriesGroup {
  liked: TagCount[];
  disliked: TagCount[];
}

export interface TrendPoint {
  date: string;
  count: number;
}

export interface PreferencesResponse {
  liked: PreferenceGroup;
  disliked: PreferenceGroup;
  series_prefixes: SeriesGroup;
  trend: {
    items: TrendPoint[];
    recommendations: TrendPoint[];
  };
}

export type RuleType = "whitelist" | "blacklist";
export type TargetType = "star" | "genre" | "maker" | "series_prefix";

export interface Rule {
  id: number;
  rule_type: RuleType;
  target_type: TargetType;
  target_value: string;
  enabled: boolean;
  created_at: string;
}

export interface RuleCreate {
  rule_type: RuleType;
  target_type: TargetType;
  target_value: string;
  enabled?: boolean;
}

export interface CandidateMetrics {
  name: string;
  model: string;
  error?: string | null;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  roc_auc: number | null;
  folds?: number;
}

export interface ModelMetrics {
  selection?: {
    criterion: string[];
    best: string;
    cv_folds: number;
  };
  time_decay_half_life_days?: number;
  time_decay_enabled?: boolean;
  strength_weighting_enabled?: boolean;
  visual_features_enabled?: boolean;
  visual_dim?: number;
  visual_coverage?: number;
  external_tags_enabled?: boolean;
  skip_negative_count?: number;
  candidates?: CandidateMetrics[];
}

export interface ModelVersion {
  id: number;
  name: string;
  version: string;
  artifact_path: string | null;
  sample_count: number;
  positive_count: number;
  negative_count: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  roc_auc: number | null;
  metrics_json: string | null;
  metrics: ModelMetrics;
  is_active: boolean;
  created_at: string;
}

export interface ModelListResponse {
  items: ModelVersion[];
  active_id: number | null;
}

export interface TaskJob {
  id: number;
  job_type: string;
  status: "pending" | "running" | "completed" | "failed";
  progress: number;
  total: number;
  message: string | null;
  result_json: string | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface TaskListResponse {
  items: TaskJob[];
  total: number;
}

export interface CrawlJobResponse {
  job_id: number;
  status: string;
}

export interface MLJobResponse {
  job_id: number;
  job_type: string;
  status: string;
}

export interface ProxyTestResponse {
  ok: boolean;
  status_code: number | null;
  latency_ms: number | null;
  url: string | null;
  proxy_used: boolean;
  blocked: boolean;
  error: string | null;
}

export interface MirrorStatus {
  url: string;
  ok: boolean;
  status_code: number | null;
  latency_ms: number | null;
  blocked: boolean;
  error: string | null;
}

export interface MirrorTestResponse {
  mirrors: MirrorStatus[];
}

export interface OnboardingStatus {
  user_rated_count: number;
  min_train_samples: number;
  has_active_model: boolean;
  needs_onboarding: boolean;
  top_stars: TagAggregate[];
  top_genres: TagAggregate[];
}

export interface OnboardingApplyRequest {
  liked_stars: string[];
  liked_genres: string[];
  disliked_genres: string[];
  seed_recommendations?: boolean;
}

export interface OnboardingApplyResponse {
  rules_created: number;
  seeded_recommendations: number;
}

export interface NotificationResult {
  channel: string;
  ok: boolean;
  status_code: number | null;
  error: string | null;
}

export interface NotificationTestResponse {
  ok: boolean;
  results: NotificationResult[];
}

export interface ImportFanhaosResponse {
  imported: number;
  local_items_created: number;
  local_items_updated: number;
  placeholders_created: number;
  liked: number;
  invalid_lines: string[];
  missing_fanhaos: string[];
  job_id: number | null;
}

export interface LocalListItem {
  id: number;
  path: string | null;
  size: number | null;
  add_date: string;
  last_view_date: string | null;
  view_times: number;
  item: ItemRead | null;
}

export interface LocalListResponse {
  items: LocalListItem[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface PlaybackResponse {
  local_id: number;
  item_id: number;
  fanhao: string;
  path: string | null;
  view_times: number;
  last_view_date: string | null;
}

export type AppSettings = Record<string, string>;

/* ------------------------------------------------------------------ */
/* Collections, notes, subscriptions (v1.2 Track C)                    */
/* ------------------------------------------------------------------ */

export interface CollectionRead {
  id: number;
  name: string;
  description: string | null;
  color: string;
  icon: string;
  is_system: boolean;
  item_count: number;
  created_at: string;
  updated_at: string;
}

export interface CollectionCreate {
  name: string;
  description?: string | null;
  color?: string;
  icon?: string;
}

export interface CollectionUpdate {
  name?: string;
  description?: string | null;
  color?: string;
  icon?: string;
}

export interface CollectionItemAddResponse {
  collection_id: number;
  item_id: number;
  added: boolean;
}

export interface ItemNoteRead {
  item_id: number;
  note: string;
  custom_tags: string[];
  updated_at: string;
}

export type SubscriptionTargetType = "star" | "series_prefix" | "maker" | "genre";

export interface SubscriptionRead {
  id: number;
  target_type: SubscriptionTargetType;
  target_value: string;
  enabled: boolean;
  notify: boolean;
  last_checked_at: string | null;
  created_at: string;
}

export interface SubscriptionCreate {
  target_type: SubscriptionTargetType;
  target_value: string;
  enabled?: boolean;
  notify?: boolean;
}

export interface SubscriptionUpdate {
  target_type?: SubscriptionTargetType;
  target_value?: string;
  enabled?: boolean;
  notify?: boolean;
}

export interface SubscriptionFeedItem extends ItemRead {
  matched_subscriptions: string[];
}

export interface SubscriptionFeedResponse {
  items: SubscriptionFeedItem[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
  unread_count: number;
}

export interface SubscriptionMarkReadResponse {
  updated: number;
  message: string;
}

/* ------------------------------------------------------------------ */
/* External platform history (v1.2 Track P)                            */
/* ------------------------------------------------------------------ */

export type ExternalPlatform = "missav" | "pornhub" | "javbus" | "javdb" | "other";
export type ExternalActivityType = "watch" | "favorite" | "playlist";

export interface ExternalActivityRead {
  id: number;
  platform: string;
  activity_type: string;
  external_id: string | null;
  url: string;
  title: string;
  fanhao: string | null;
  matched_item_id: number | null;
  matched: boolean;
  tags: string[];
  watch_count: number;
  activity_at: string | null;
  imported_at: string;
}

export interface ExternalActivityListResponse {
  items: ExternalActivityRead[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface ExternalImportResponse {
  imported: number;
  updated: number;
  skipped: number;
  matched_items: number;
  missing_fanhaos: string[];
}

export interface ExternalSyncRequest {
  platform: ExternalPlatform;
  url: string;
  cookie: string;
  activity_type?: ExternalActivityType;
}

export interface ExternalSyncResponse extends ExternalImportResponse {
  platform: string;
  parsed: number;
}

export interface PlatformBreakdown {
  platform: string;
  total: number;
  watches: number;
  favorites: number;
}

export interface KeywordCount {
  keyword: string;
  value: string;
  count: number;
}

export interface SeriesPrefixCount {
  series_prefix: string;
  value: string;
  count: number;
}

export interface RecentPlatform {
  platform: string;
  count: number;
  last_activity_at: string | null;
  last_active_at: string | null;
}

export interface ExternalAnalyticsResponse {
  total_activities: number;
  total_watches: number;
  total_favorites: number;
  matched_count: number;
  missing_fanhao_count: number;
  by_platform: PlatformBreakdown[];
  hourly_distribution: number[];
  top_keywords: KeywordCount[];
  top_series: SeriesPrefixCount[];
  recent_platforms: RecentPlatform[];
}

export interface ConvertRatingsRequest {
  dry_run?: boolean;
  include_favorites?: boolean;
  include_watches?: boolean;
  min_watch_count?: number;
  favorite_strength?: number;
  overwrite_existing?: boolean;
}

export interface ConvertRatingCandidate {
  item_id: number;
  fanhao: string | null;
  title: string | null;
  strength: number;
  activity_type: string;
  activity_types: string[];
  activity_ids: number[];
  watch_count: number;
}

export interface ConvertRatingsResponse {
  dry_run: boolean;
  candidates: ConvertRatingCandidate[];
  candidate_count: number;
  count: number;
  converted: number;
  converted_count: number;
  skipped_existing: number;
}

export interface CrawlMissingResponse {
  job_id: number | null;
  fanhaos: string[];
  count: number;
  fanhao_count: number;
  message: string;
}

export interface DeleteActivitiesResponse {
  deleted: number;
  message: string;
}

/* ------------------------------------------------------------------ */
/* AI + visual index (v1.2 Track B)                                    */
/* ------------------------------------------------------------------ */

export interface AIReportRead {
  id: number;
  report_type: string;
  provider: string;
  model_name: string | null;
  title: string;
  content_markdown: string;
  context_summary_json: string;
  context_summary: Record<string, unknown>;
  created_at: string;
}

export interface AIReportListResponse {
  items: AIReportRead[];
  total: number;
}

export interface ParsedSearchFilters {
  q: string | null;
  tag_type: string | null;
  tag_value: string | null;
  date_from: string | null;
  date_to: string | null;
  min_length: number | null;
  max_length: number | null;
  min_score: number | null;
  rate_status: string | null;
}

export interface NLSearchResponse {
  query: string;
  provider: string;
  parsed_filters: ParsedSearchFilters;
  items: ItemRead[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface AITestResponse {
  ok: boolean;
  configured: boolean;
  provider: string;
  model: string | null;
  model_name: string | null;
  api_base: string | null;
  status_code: number | null;
  latency_ms: number | null;
  error: string | null;
  message: string | null;
}

export type SimilarityMode = "tags" | "visual" | "hybrid";

/* ------------------------------------------------------------------ */
/* v1.3 Track 1: tokens, login audit, userscript, maintenance          */
/* ------------------------------------------------------------------ */

export interface ApiTokenRead {
  id: number;
  name: string;
  token_prefix: string;
  scopes: string;
  last_used_at: string | null;
  created_at: string;
  revoked_at: string | null;
}

export interface ApiTokenCreated extends ApiTokenRead {
  token: string;
}

export interface LoginAttemptRead {
  id: number;
  ip: string;
  username: string;
  success: boolean;
  user_agent: string | null;
  created_at: string;
}

export interface UserscriptResponse {
  platform: string;
  filename: string;
  script: string;
  origin_placeholder: string;
  token_placeholder: string;
}

export interface StorageStats {
  data_dir: string;
  database_bytes: number;
  cover_cache_count: number;
  cover_cache_bytes: number;
  sample_cache_count: number;
  sample_cache_bytes: number;
  cache_total_bytes: number;
  task_count: number;
  total_bytes: number;
}

export interface PrunedImagesResult {
  removed: number;
  removed_bytes: number;
  remaining_bytes: number;
  remaining_files: number;
  limit_bytes: number;
}

export interface MaintenanceResult {
  pruned_images: PrunedImagesResult;
  deleted_tasks: number;
  optimized: boolean;
  vacuumed: boolean;
  storage: StorageStats;
}

/* ------------------------------------------------------------------ */
/* v1.3 Track 2: skip feedback & external tag enrichment               */
/* ------------------------------------------------------------------ */

export interface SkipResponse {
  item_id: number;
  skip_count: number;
}

export interface EnrichTagsResponse {
  items_updated: number;
  tags_added: number;
}
