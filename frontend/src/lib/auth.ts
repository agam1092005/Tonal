export interface AuthTokens {
  access: string;
  refresh: string;
}

export type VoiceGender = "male" | "female";

export interface StoredConfig {
  backendUrl: string;
  wsUrl: string;
  authToken?: string;
  refreshToken?: string;
  sourceLang: "en" | "hi";
  targetLang: "en" | "hi";
  voiceGender: VoiceGender;
  twoWayEnabled: boolean;
  outputDeviceId: string;
  guardrails: {
    sensitiveData: boolean;
    register: boolean;
    profanity: boolean;
  };
}

export const DEFAULT_CONFIG: StoredConfig = {
  backendUrl: "http://localhost:8000",
  wsUrl: "ws://localhost:8000",
  sourceLang: "en",
  targetLang: "hi",
  voiceGender: "male",
  twoWayEnabled: false,
  outputDeviceId: "",
  guardrails: {
    sensitiveData: true,
    register: true,
    profanity: true,
  },
};

export async function getStoredConfig(): Promise<StoredConfig> {
  const result = await chrome.storage.local.get(
    Object.keys(DEFAULT_CONFIG).concat(["authToken", "refreshToken"])
  );
  return {
    backendUrl: (result.backendUrl as string) || DEFAULT_CONFIG.backendUrl,
    wsUrl: (result.wsUrl as string) || DEFAULT_CONFIG.wsUrl,
    authToken: result.authToken as string | undefined,
    refreshToken: result.refreshToken as string | undefined,
    sourceLang: (result.sourceLang as "en" | "hi") || DEFAULT_CONFIG.sourceLang,
    targetLang: (result.targetLang as "en" | "hi") || DEFAULT_CONFIG.targetLang,
    voiceGender: (result.voiceGender as VoiceGender) || DEFAULT_CONFIG.voiceGender,
    twoWayEnabled: Boolean(result.twoWayEnabled),
    outputDeviceId: (result.outputDeviceId as string) || "",
    guardrails: (result.guardrails as StoredConfig["guardrails"]) || DEFAULT_CONFIG.guardrails,
  };
}

export async function saveConfig(partial: Partial<StoredConfig>): Promise<void> {
  await chrome.storage.local.set(partial);
}

export async function login(backendUrl: string, email: string, password: string): Promise<AuthTokens> {
  const response = await fetch(`${backendUrl}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.error || "Invalid credentials");
  }

  const tokens = (await response.json()) as AuthTokens;
  await chrome.storage.local.set({
    authToken: tokens.access,
    refreshToken: tokens.refresh,
  });
  return tokens;
}

export async function logout(): Promise<void> {
  await chrome.storage.local.remove(["authToken", "refreshToken"]);
}

export async function refreshAccessToken(backendUrl: string, refreshToken: string): Promise<string | null> {
  try {
    const response = await fetch(`${backendUrl}/api/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: refreshToken }),
    });
    if (!response.ok) return null;
    const data = (await response.json()) as { access?: string };
    if (!data.access) return null;
    await chrome.storage.local.set({ authToken: data.access });
    return data.access;
  } catch {
    return null;
  }
}

export function isJwtExpired(token: string): boolean {
  try {
    const payload = JSON.parse(atob(token.split(".")[1]));
    return typeof payload.exp === "number" && Date.now() >= (payload.exp - 30) * 1000;
  } catch {
    return true;
  }
}
