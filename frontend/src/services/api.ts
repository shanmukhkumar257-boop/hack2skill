import type {
  AgentLogEntry,
  AuthResponse,
  ForgotEmailPayload,
  ForgotEmailResponse,
  ForgotPasswordRequestPayload,
  ForgotPasswordRequestResponse,
  ForgotPasswordResetPayload,
  ForgotPasswordResetResponse,
  HealthResponse,
  ItemCreatePayload,
  ItemCreateResponse,
  LoginPayload,
  MatchTriggerResponse,
  PublicItem,
  RegisterPayload,
  StudentProfile,
  VerificationStartResponse,
  VerificationSubmitResponse,
  WorkspaceBootstrapResponse,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
const AUTH_STORAGE_KEY = "findback_auth_session";

export interface StoredAuthSession {
  access_token: string;
  student: StudentProfile;
}

export function getStoredAuthSession(): StoredAuthSession | null {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredAuthSession>;
    if (parsed.access_token && parsed.student?.roll_number) {
      return { access_token: parsed.access_token, student: parsed.student };
    }
    return null;
  } catch {
    return null;
  }
}

export function setStoredAuthSession(session: AuthResponse): StoredAuthSession {
  const stored: StoredAuthSession = {
    access_token: session.access_token,
    student: session.student,
  };
  localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(stored));
  return stored;
}

export function clearStoredAuthSession(): void {
  localStorage.removeItem(AUTH_STORAGE_KEY);
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Content-Type") && init?.body && typeof init.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  const session = getStoredAuthSession();
  if (session?.access_token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${session.access_token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    const rawText = await response.text();
    if (rawText.trim()) {
      try {
        const errBody = JSON.parse(rawText) as {
          detail?: string | Array<{ loc?: Array<string | number>; msg?: string }>;
          message?: string;
        };
        if (typeof errBody.detail === "string" && errBody.detail.trim()) {
          detail = errBody.detail;
        } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
          detail = errBody.detail
            .map((issue) => {
              const field = issue.loc?.slice(-1)[0];
              return field ? `${String(field)}: ${issue.msg ?? "Invalid value"}` : (issue.msg ?? "Invalid input");
            })
            .join("; ");
        } else if (typeof errBody.message === "string" && errBody.message.trim()) {
          detail = errBody.message;
        }
      } catch {
        detail = rawText.trim().slice(0, 240);
      }
    }
    throw new ApiError(detail, response.status);
  }

  return (await response.json()) as T;
}

export const api = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/api/health");
  },

  register(payload: RegisterPayload): Promise<AuthResponse> {
    return requestJson<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  login(payload: LoginPayload): Promise<AuthResponse> {
    return requestJson<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  me(): Promise<StudentProfile> {
    return requestJson<StudentProfile>("/api/auth/me");
  },

  forgotEmail(payload: ForgotEmailPayload): Promise<ForgotEmailResponse> {
    return requestJson<ForgotEmailResponse>("/api/auth/forgot-email", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  requestPasswordReset(
    payload: ForgotPasswordRequestPayload
  ): Promise<ForgotPasswordRequestResponse> {
    return requestJson<ForgotPasswordRequestResponse>(
      "/api/auth/forgot-password/request",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  confirmPasswordReset(
    payload: ForgotPasswordResetPayload
  ): Promise<ForgotPasswordResetResponse> {
    return requestJson<ForgotPasswordResetResponse>(
      "/api/auth/forgot-password/reset",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  getBootstrap(): Promise<WorkspaceBootstrapResponse> {
    return requestJson<WorkspaceBootstrapResponse>("/api/bootstrap");
  },

  getLogs(): Promise<AgentLogEntry[]> {
    return requestJson<AgentLogEntry[]>("/api/logs");
  },

  createItem(payload: ItemCreatePayload): Promise<ItemCreateResponse> {
    return requestJson<ItemCreateResponse>("/api/items", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  runMatcher(itemId: string): Promise<MatchTriggerResponse> {
    return requestJson<MatchTriggerResponse>(
      `/api/items/${encodeURIComponent(itemId)}/match`,
      {
        method: "POST",
      }
    );
  },

  startVerification(itemId: string): Promise<VerificationStartResponse> {
    return requestJson<VerificationStartResponse>(
      `/api/verify/${encodeURIComponent(itemId)}/start`,
      { method: "POST" }
    );
  },

  submitVerification(
    itemId: string,
    answer: string,
    sessionId?: string
  ): Promise<VerificationSubmitResponse> {
    return requestJson<VerificationSubmitResponse>(
      `/api/verify/${encodeURIComponent(itemId)}/submit`,
      {
        method: "POST",
        body: JSON.stringify({ answer, session_id: sessionId }),
      }
    );
  },

  markRecovered(itemId: string): Promise<PublicItem> {
    return requestJson<PublicItem>(
      `/api/items/${encodeURIComponent(itemId)}/recover`,
      {
        method: "POST",
      }
    );
  },
};
