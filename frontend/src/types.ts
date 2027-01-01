export type PackageGroup = 'moving' | 'pickup' | 'done';

export interface PackageItem {
  id: number;
  waybill: string;
  company_code: string;
  company_name: string;
  state: number;
  status_text: string;
  group: PackageGroup;
  latest_context: string;
  latest_time: string;
  pickup_code: string;
  eta: string;
  source: string;
  note: string;
  account_id: number | null;
  platform: string;
  item_name: string;
  order_no: string;
  order_status: string;
  order_source: string;
  order_time: string;
  cost: string;
  delivery_method: string;
  ship_time: string;
  receiver_name: string;
  receiver_phone: string;
  receiver_address: string;
  source_app: string;
  source_package: string;
  source_account: string;
  order_type: string;
  device_id: string;
  report_time: string;
  amount_fen: number;
  card_brand: string;
  card_face_value: string;
  card_no: string;
  card_pin: string;
  card_validity: string;
  first_seen_at: string;
  updated_at: string;
}

export interface ReportPayload {
  waybill?: string;
  source_app?: string;
  source_package?: string;
  source_account?: string;
  order_type?: string;
  platform?: string;
  item_name?: string;
  order_no?: string;
  order_status?: string;
  order_source?: string;
  order_time?: string;
  cost?: string;
  delivery_method?: string;
  ship_time?: string;
  receiver_name?: string;
  receiver_phone?: string;
  receiver_address?: string;
  company_name?: string;
  note?: string;
  device_id?: string;
  report_time?: string;
  amount_fen?: number;
  card_brand?: string;
  card_face_value?: string;
  card_no?: string;
  card_pin?: string;
  card_validity?: string;
}

export interface ReportResult {
  ok: boolean;
  tracked: boolean;
  message: string;
  package: PackageItem;
}

export interface PackageList {
  total: number;
  page: number;
  page_size: number;
  items: PackageItem[];
}

export interface TrackEvent {
  context: string;
  ev_time: string;
  created_at: string | null;
}

export interface Overview {
  summary: {
    total: number; physical: number; pending: number; moving: number; delivering: number;
    pickup: number; signed: number; rejected: number; card: number; card_pending: number;
  };
  accounts: number;
  events: number;
  last_updated: string | null;
}

export interface AuthConfig {
  password_login: boolean;
  single_user: boolean;
}

export interface AuthUser {
  id: number;
  email: string;
  username: string;
  created_at: string;
}

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface ApiKeyItem {
  id: number;
  name: string;
  key_prefix: string;
  created_at: string;
  last_used_at: string | null;
}

export interface CreateKeyResult extends ApiKeyItem {
  key: string;
}

export interface TrackingSettings {
  provider: 'wxapp' | 'user' | 'open' | 'free';
  wxapp_enabled: boolean;
  wxapp_accounts: number;
  wxapp_server: string;
  user_key_set: boolean;
  user_key_mask: string;
  open_key_set: boolean;
  open_key_mask: string;
  track_ttl_min: number;
}

export interface TrackTestResult {
  ok: boolean;
  message: string;
  company_name?: string;
  status_text?: string;
  latest_time?: string;
  latest_context?: string;
}
