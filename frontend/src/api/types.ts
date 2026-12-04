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
}

export interface ItemDetail extends ItemRead {
  meta: Record<string, unknown>;
  meta_json: string | null;
  cover_local_path: string | null;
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
  error: string | null;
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
