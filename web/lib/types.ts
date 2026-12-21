export type Service = {
  id: string;
  key: string;
  category: string;
  name: string;
  body_part: string;
  protocol: string;
  contrast: boolean;
  department: string | null;
};

export type CatalogState = {
  state: string;
  hospitals: number;
};

export type CatalogSpeciality = {
  speciality: string;
  facilities: number;
};

export type ModelledFacility = {
  id: string;
  name: string;
  city: string | null;
  state: string | null;
  address: string | null;
  phone: string | null;
  hospital_category: string | null;
  ownership: string | null;
  accreditation: string | null;
  specialties: string[];
  geo_precision: string;
  lat: number | null;
  lon: number | null;
  directions_url: string;
  source_url: string;
  source_name: string;
  verification_label: string;
  has_published_price: boolean;
  modelled_amount: number;
  modelled_min: number;
  modelled_max: number;
  modelled_basis: string;
  price_nature: "modelled_estimate";
  label_text: string;
};

export type ModelledEstimate = {
  status: "modelled" | "no_benchmark";
  service: Service | null;
  scope: "city" | "state" | "national";
  city: string | null;
  state: string | null;
  facilities_total: number;
  facilities_matched: number;
  city_tier: { tier: string; factor: number; basis: string };
  label: "modelled_estimate";
  label_text: string;
  directory_note: string;
  benchmark:
    | { schedule_row?: BenchmarkRow; note?: string }
    | { available: false; match_quality: "none"; rows: BenchmarkRow[]; note: string; message?: string };
  summary: {
    minimum: number;
    expected: number;
    maximum: number;
    facilities_used: number;
    method: string;
    band_percent: number;
  } | null;
  facilities: ModelledFacility[];
  message: string | null;
};

export type Catalog = {
  categories: string[];
  services: Service[];
  locations: string[];
  currency: string;
  dataset_version: string;
  notes: string[];
  states?: CatalogState[];
  specialities?: CatalogSpeciality[];
  benchmark_states_note?: string | null;
};

export type BenchmarkRow = {
  code: string | null;
  procedure_name: string;
  amount: number;
  base_amount: number;
  currency: string;
  unit: string | null;
  category: string | null;
  specialty: string | null;
  city_tier: string | null;
  ward: string | null;
  accreditation: string | null;
  multiplier_policy: string | null;
  source_name: string;
  source_url: string;
  verification_status: string;
  is_government_reference: boolean;
  label: string;
};

export type NationalBenchmark = {
  available: boolean;
  match_quality: "exact" | "related" | "none";
  rows: BenchmarkRow[];
  note: string;
  message?: string;
};

export type BenchmarkDirectory = {
  state: string | null;
  scope: "state" | "national";
  hospitals: number;
  speciality_hospitals: number | null;
  speciality_hint: string | null;
  samples: {
    id: string;
    name: string;
    city: string | null;
    state: string | null;
    phone: string | null;
    accreditation: string | null;
    source_url: string;
    verification_status: string;
    verification_label: string;
  }[];
  note: string;
};

export type CostBenchmark = {
  scope: "state" | "national";
  state: string | null;
  service: Service | null;
  national_benchmark: NationalBenchmark;
  directory: BenchmarkDirectory;
  verified_provider_prices: { available: boolean; cities: string[]; note: string };
  notes: string[];
};

export type ProviderPrice = {
  provider_id: string;
  provider_slug: string;
  provider_name: string;
  provider_type: string;
  provider_category: string;
  locality: string | null;
  address: string | null;
  phone: string | null;
  price: number;
  standard_price: number;
  discounted_price: number | null;
  price_nature: string;
  verification_status: string;
  source_url: string;
  source_type: string;
  last_verified_at: string;
  confidence: string;
  notes: string | null;
  service_name_raw: string;
  record_id: string;
  flags: string[];
  geo_precision?: string | null;
};

export type Estimate = {
  status: string;
  service?: Service;
  city?: string;
  currency?: string;
  estimate: { minimum: number; expected: number; maximum: number; method: string } | null;
  confidence?: string;
  confidence_level?: string;
  confidence_score?: number | null;
  confidence_basis?: string[];
  providers_compared?: number;
  official_price_count?: number;
  third_party_price_count?: number;
  providers: ProviderPrice[];
  available_provider_prices?: ProviderPrice[];
  comparability_warnings?: string[];
  data_source?: string;
  last_updated?: string | null;
  disclaimer?: string;
  insufficient_data_reason?: string;
  message?: string;
  requested?: Record<string, unknown>;
  city_scope?: { requested: string; matched_providers: number; excluded_other_cities: number; note: string };
};

export type Tokens = { access_token: string; refresh_token: string; expires_in: number };

export type Provider = {
  id: string;
  slug: string;
  name: string;
  provider_type: string;
  category: string;
  branch: string | null;
  address: string | null;
  locality: string | null;
  city: string;
  phone: string | null;
  website: string | null;
  lat: number | null;
  lon: number | null;
  geo_precision: string;
  services_summary: string | null;
  listing_status: string;
  emergency_capability: string;
  notes: string | null;
  source_url: string | null;
  retrieved_at: string | null;
  distance_km: number | null;
  has_price_for_requested_service?: boolean | null;
  directions_url: string;
};

export type DirectoryHospital = {
  id: string;
  external_id: string;
  name: string;
  hospital_category: string | null;
  care_type: string | null;
  ownership: string | null;
  address: string | null;
  city: string | null;
  district: string | null;
  state: string | null;
  pincode: string | null;
  phone: string | null;
  emergency_phone: string | null;
  website: string | null;
  lat: number | null;
  lon: number | null;
  geo_precision: string;
  specialties: string[];
  facilities: string[];
  accreditation: string | null;
  beds: number | null;
  source_name: string;
  source_url: string;
  verification_status: string;
  is_verified: boolean;
  verification_label: string;
  directions_url: string;
};

export type DirectorySearch = {
  results: DirectoryHospital[];
  count: number;
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  filters: { q: string | null; city: string | null; state: string | null };
  note: string;
};

export type DirectoryCity = {
  city: string;
  state: string | null;
  hospitals: number;
};

export type DirectoryCities = {
  cities: DirectoryCity[];
  total_cities: number;
  total_hospitals: number;
  note: string;
};

export type DirectoryStates = {
  states: { state: string; hospitals: number }[];
  total_states: number;
  total_hospitals: number;
  note: string;
};

/** A facility line in a cost answer: amount, phone and a Google Maps directions link. */
export type ChatFacilityCard = {
  kind: "facility";
  label?: string;
  name: string;
  city?: string | null;
  state?: string | null;
  locality?: string | null;
  amount_text?: string | null;
  amount_min?: number | null;
  amount_max?: number | null;
  amount_point?: number | null;
  price_nature: "verified_price" | "modelled_estimate" | "no_price_data";
  /** Cheapest attributable option in this answer, so the UI can mark it. */
  is_lowest?: boolean;
  badge?: string;
  phone?: string | null;
  directions_url: string;
  source_url?: string | null;
};

export type ChatReply = {
  conversation_id: string;
  message_id: string;
  answer: string;
  sources: { title: string; source_url?: string | null; verification_status?: string; slug?: string; score?: number }[];
  cards?: ChatFacilityCard[];
  safety_flags: string[];
  engine: string;
  language: string;
  disclaimer: string;
};

export type PlanItem = {
  id: string;
  plan_id: string;
  kind: string;
  title: string;
  due_date: string | null;
  estimated_cost: number | null;
  actual_cost: number | null;
  status: string;
  notes: string | null;
};

export type Plan = {
  id: string;
  title: string;
  description: string | null;
  budget: number | null;
  currency: string;
  status: string;
  start_date: string | null;
  end_date: string | null;
  created_at: string;
  items: PlanItem[];
  totals: {
    items: number;
    estimated: number;
    actual: number;
    budget: number | null;
    remaining: number | null;
    progress_percent: number | null;
    currency: string;
  };
};

export type User = {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: string;
  preferred_language: string;
  created_at: string;
};

export type Analytics = {
  providers: { total: number; with_published_price: number; by_type: Record<string, number>; by_listing_status: Record<string, number> };
  pricing_records: { total: number; by_verification_status: Record<string, number>; by_source_type: Record<string, number>; official_share: number };
  sources: { total: number; by_type: Record<string, number> };
  categories: { category: string; records: number; min: number; median: number; max: number }[];
  catalog_coverage: { services_in_catalog: number; services_with_price: number; services_without_price: number; coverage_percent: number };
  users: { total: number; patients: number; admins: number };
  activity: Record<string, number>;
  models: { name: string; version: string; algorithm: string; status: string; sample_count: number; metrics: Record<string, unknown>; trained_at: string | null }[];
  note: string;
};

/** Cost-intelligence engine payload (additive; see docs/COST_ENGINE_INTEGRATION.md). */
export type CostIntelligenceRange = {
  minimum: number;
  expected: number;
  maximum: number;
  currency: string;
  source: string;
  method: string;
  samples?: number | null;
  label?: string;
  interval_source?: string;
  note?: string;
};

export type CostIntelligence = {
  status: "ok" | "insufficient_data" | "no_data" | "unsupported_service";
  message?: string | null;
  service?: Service | null;
  service_key: string;
  city?: string | null;
  state?: string | null;
  currency: string;
  label?: string | null;
  range_inr: CostIntelligenceRange | null;
  model_range: CostIntelligenceRange | null;
  verified_range: CostIntelligenceRange | null;
  observed_range: CostIntelligenceRange | null;
  model: {
    name: string;
    version: string;
    status: string;
    served_for_estimates: boolean;
    model_name?: string | null;
    candidate_model?: string | null;
    model_version?: string | null;
    sample_count?: number | null;
    unique_services?: number | null;
    feature_version?: string | null;
    metrics?: Record<string, unknown>;
    baseline?: { value: number; source: string; basis: string; note: string };
  };
  sample_count?: number | null;
  service_record_count: number;
  unique_services?: number | null;
  data_freshness: {
    records: number;
    oldest_verified_at: string | null;
    newest_verified_at: string | null;
    days_since_newest: number | null;
  };
  confidence: { level: string; label: string; score?: number | null; basis: string[] };
  provenance: {
    sources: { url?: string | null; publisher?: string | null; source_type?: string | null; verification_status?: string | null; retrieved_at?: string | null }[];
    notes: string[];
  };
  trust_tiers: Record<string, number>;
  estimated_vs_observed: {
    delta_percent: number;
    within_observed_band: boolean;
    model_expected: number;
    observed_expected: number;
    observed_samples: number;
  } | null;
  explanation:
    | {
        method: string;
        backend?: string;
        base_value?: number;
        note?: string;
        features: { feature: string; label: string; group: string; impact_inr: number; direction: string }[];
      }
    | null;
  comparison: {
    providers_compared: number;
    cheapest: number | null;
    costliest: number | null;
    spread_ratio: number | null;
  };
  limitations: string[];
  engine: { name: string; version: string; upstream: string; upstream_license: string };
  research_benchmark: {
    label: string;
    market: string;
    currency: string;
    served_for_estimates: boolean;
    why_not_served: string;
  };
  served_for_estimates: boolean;
};
