import type {
  ApiKeyItem, AuthConfig, AuthUser, CreateKeyResult, LoginResult, Overview, PackageItem, PackageList, ReportPayload, ReportResult, TrackEvent,
  TrackingSettings, TrackTestResult,
} from './types';

const TOKEN_KEY = 'kuaidi_token';

export const tokenStore = {
  get: () => {
    try { return localStorage.getItem(TOKEN_KEY) || ''; } catch { return ''; }
  },
  set: (t: string) => {
    try { localStorage.setItem(TOKEN_KEY, t); } catch { /* ignore */ }
  },
  clear: () => {
    try { localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
  },
};

export const UNAUTHORIZED_EVENT = 'kuaidi:unauthorized';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json();
    const d = data?.detail;
    if (typeof d === 'string') return d;
    if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg);
  } catch {
    /* ignore */
  }
  return `请求失败（${res.status}）`;
}

async function rawRequest(path: string, init: RequestInit = {}, skipAuth = false): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  const token = tokenStore.get();
  if (token && !skipAuth && !headers.has('Authorization')) headers.set('Authorization', `Bearer ${token}`);
  return fetch(path, { ...init, headers });
}

async function request<T>(path: string, init: RequestInit = {}, skipAuth = false): Promise<T> {
  const res = await rawRequest(path, init, skipAuth);
  if (!res.ok) {
    if (res.status === 401 && !skipAuth) {
      tokenStore.clear();
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(await errorMessage(res), res.status);
  }
  return (await res.json()) as T;
}

export const api = {
  authConfig: () => request<AuthConfig>('/api/auth/config', {}, true),
  loginPassword: (password: string) =>
    request<LoginResult>('/api/auth/login-password', { method: 'POST', body: JSON.stringify({ password }) }, true),
  me: () => request<AuthUser>('/api/auth/me'),
  changePassword: (old_password: string, new_password: string) =>
    request<{ ok: boolean; message: string }>('/api/auth/change-password', {
      method: 'POST', body: JSON.stringify({ old_password, new_password }),
    }),
  listKeys: () => request<ApiKeyItem[]>('/api/keys'),
  createKey: (name: string) =>
    request<CreateKeyResult>('/api/keys', { method: 'POST', body: JSON.stringify({ name }) }),
  deleteKey: (id: number) => request<{ ok: boolean }>(`/api/keys/${id}`, { method: 'DELETE' }),
  getTrackingSettings: () => request<TrackingSettings>('/api/settings/tracking'),
  saveTrackingSettings: (p: { user_key?: string; open_key?: string }) =>
    request<TrackingSettings>('/api/settings/tracking', { method: 'PUT', body: JSON.stringify(p) }),
  testTracking: (waybill: string, phone_tail: string) =>
    request<TrackTestResult>('/api/settings/tracking/test', { method: 'POST', body: JSON.stringify({ waybill, phone_tail }) }),
  overview: () => request<Overview>('/api/overview'),
  packages: (params: { state?: string; kind?: string; q?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '' && v !== null) sp.set(k, String(v));
    });
    return request<PackageList>(`/api/packages?${sp.toString()}`);
  },
  report: (payload: ReportPayload) =>
    request<ReportResult>('/api/packages/report', { method: 'POST', body: JSON.stringify(payload) }),
  refreshPackage: (id: number) => request<PackageItem>(`/api/packages/${id}/refresh`, { method: 'POST' }),
  deletePackage: (id: number) => request<{ ok: boolean }>(`/api/packages/${id}`, { method: 'DELETE' }),
  updateNote: (id: number, note: string) =>
    request<PackageItem>(`/api/packages/${id}`, { method: 'PATCH', body: JSON.stringify({ note }) }),
  events: (id: number) => request<TrackEvent[]>(`/api/packages/${id}/events`),
  exportPackages: async (): Promise<Blob> => {
    const res = await rawRequest('/api/packages/export');
    if (!res.ok) throw new ApiError(await errorMessage(res), res.status);
    return res.blob();
  },
};
