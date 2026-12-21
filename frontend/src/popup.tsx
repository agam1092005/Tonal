import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { getStoredConfig, login, logout, saveConfig } from "./lib/auth";
import { GuardrailToggles, ServerMessage } from "./lib/websocket";

function Popup() {
  const [backendUrl, setBackendUrl] = useState("http://localhost:8000");
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [sourceLang, setSourceLang] = useState<"en" | "hi">("en");
  const [targetLang, setTargetLang] = useState<"en" | "hi">("hi");
  const [guardrails, setGuardrails] = useState<GuardrailToggles>({
    sensitiveData: true,
    register: true,
    profanity: true,
  });

  const [status, setStatus] = useState<"connecting" | "connected" | "disconnected" | "error">("disconnected");
  const [callId, setCallId] = useState<string | null>(null);
  const [pendingHold, setPendingHold] = useState<ServerMessage | null>(null);

  useEffect(() => {
    if (typeof chrome !== "undefined" && chrome.storage?.local) {
      getStoredConfig()
        .then((cfg) => {
          setBackendUrl(cfg.backendUrl);
          setIsAuthenticated(Boolean(cfg.authToken));
          setSourceLang(cfg.sourceLang);
          setTargetLang(cfg.targetLang);
          setGuardrails(cfg.guardrails);
        })
        .catch(() => {});
    }

    if (typeof chrome !== "undefined" && chrome.runtime?.sendMessage) {
      chrome.runtime.sendMessage({ action: "getState" }, (resp) => {
        if (chrome.runtime.lastError) return;
        if (resp) {
          setCallId(resp.callId || null);
          setStatus(resp.connectionStatus || "disconnected");
          setPendingHold(resp.pendingHold || null);
        }
      });
    }

    const listener = (msg: Record<string, unknown>) => {
      if (msg.action !== "stateUpdate") return;
      if (msg.callId !== undefined) setCallId((msg.callId as string) || null);
      if (msg.connectionStatus) setStatus(msg.connectionStatus as typeof status);
      if (msg.pendingHold !== undefined) setPendingHold((msg.pendingHold as ServerMessage) || null);
      if (msg.error) setError(String(msg.error));
    };
    if (typeof chrome !== "undefined" && chrome.runtime?.onMessage) {
      chrome.runtime.onMessage.addListener(listener);
      return () => chrome.runtime.onMessage.removeListener(listener);
    }
    return undefined;
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await login(backendUrl, email, password);
      setIsAuthenticated(true);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    }
  };

  const handleLogout = async () => {
    if (callId) {
      chrome.runtime.sendMessage({ action: "stopCall" });
    }
    await logout();
    setIsAuthenticated(false);
  };

  const toggleGuardrail = (key: keyof GuardrailToggles) => {
    const next = { ...guardrails, [key]: !guardrails[key] };
    setGuardrails(next);
    saveConfig({ guardrails: next });
  };

  const handleStartCall = () => {
    setError(null);
    saveConfig({ sourceLang, targetLang, guardrails });
    chrome.runtime.sendMessage({ action: "startCall", sourceLang, targetLang, guardrails });
  };

  const handleStopCall = () => {
    chrome.runtime.sendMessage({ action: "stopCall" });
  };

  const handleHoldDecision = (approved: boolean) => {
    chrome.runtime.sendMessage({
      action: "approveHold",
      holdId: pendingHold?.holdId,
      approved,
    });
    setPendingHold(null);
  };

  return (
    <div style={{ padding: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <strong style={{ fontSize: 16 }}>Tonal AI</strong>
        <span style={{ fontSize: 11, padding: "2px 8px", borderRadius: 999, background: status === "connected" ? "#065f46" : "#334155" }}>
          {status}
        </span>
      </div>

      {error && (
        <div style={{ background: "#7f1d1d", padding: 8, borderRadius: 6, fontSize: 12, marginBottom: 10 }}>
          {error}
        </div>
      )}

      {!isAuthenticated ? (
        <form onSubmit={handleLogin} style={{ display: "grid", gap: 8 }}>
          <input
            type="email"
            placeholder="Work email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            style={{ padding: 8, borderRadius: 6, border: "1px solid #334155", background: "#1e293b", color: "#fff" }}
          />
          <input
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            style={{ padding: 8, borderRadius: 6, border: "1px solid #334155", background: "#1e293b", color: "#fff" }}
          />
          <button
            type="submit"
            style={{ padding: 9, borderRadius: 6, border: "none", background: "#3b82f6", color: "#fff", fontWeight: 600, cursor: "pointer" }}
          >
            Sign in
          </button>
        </form>
      ) : (
        <div style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <label style={{ fontSize: 12 }}>
              Source
              <select
                value={sourceLang}
                onChange={(e) => setSourceLang(e.target.value as "en" | "hi")}
                style={{ width: "100%", marginTop: 4, padding: 6, borderRadius: 6, background: "#1e293b", color: "#fff", border: "1px solid #334155" }}
              >
                <option value="en">English</option>
                <option value="hi">Hindi</option>
              </select>
            </label>
            <label style={{ fontSize: 12 }}>
              Target
              <select
                value={targetLang}
                onChange={(e) => setTargetLang(e.target.value as "en" | "hi")}
                style={{ width: "100%", marginTop: 4, padding: 6, borderRadius: 6, background: "#1e293b", color: "#fff", border: "1px solid #334155" }}
              >
                <option value="hi">Hindi</option>
                <option value="en">English</option>
              </select>
            </label>
          </div>

          <div style={{ background: "#1e293b", padding: 10, borderRadius: 8, display: "grid", gap: 6 }}>
            <div style={{ fontSize: 11, textTransform: "uppercase", color: "#94a3b8" }}>Guardrails</div>
            <label style={{ fontSize: 13, display: "flex", gap: 8, alignItems: "center" }}>
              <input type="checkbox" checked={guardrails.sensitiveData} onChange={() => toggleGuardrail("sensitiveData")} />
              Sensitive Data Hold
            </label>
            <label style={{ fontSize: 13, display: "flex", gap: 8, alignItems: "center" }}>
              <input type="checkbox" checked={guardrails.register} onChange={() => toggleGuardrail("register")} />
              Formal Register Control
            </label>
            <label style={{ fontSize: 13, display: "flex", gap: 8, alignItems: "center" }}>
              <input type="checkbox" checked={guardrails.profanity} onChange={() => toggleGuardrail("profanity")} />
              Profanity Sanitization
            </label>
          </div>

          {pendingHold && (
            <div style={{ background: "#78350f", padding: 10, borderRadius: 8, fontSize: 12, display: "grid", gap: 6 }}>
              <strong>Hold: {pendingHold.holdReason}</strong>
              <div>{pendingHold.translatedText || pendingHold.originalText}</div>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  onClick={() => handleHoldDecision(true)}
                  style={{ flex: 1, padding: 6, borderRadius: 6, border: "none", background: "#16a34a", color: "#fff", cursor: "pointer" }}
                >
                  Approve
                </button>
                <button
                  onClick={() => handleHoldDecision(false)}
                  style={{ flex: 1, padding: 6, borderRadius: 6, border: "none", background: "#dc2626", color: "#fff", cursor: "pointer" }}
                >
                  Block
                </button>
              </div>
            </div>
          )}

          {!callId ? (
            <button
              onClick={handleStartCall}
              style={{ padding: 10, borderRadius: 6, border: "none", background: "#2563eb", color: "#fff", fontWeight: 600, cursor: "pointer" }}
            >
              Start Tonal
            </button>
          ) : (
            <button
              onClick={handleStopCall}
              style={{ padding: 10, borderRadius: 6, border: "none", background: "#dc2626", color: "#fff", fontWeight: 600, cursor: "pointer" }}
            >
              End Call
            </button>
          )}

          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
            <a href="options.html" target="_blank" rel="noreferrer" style={{ color: "#93c5fd" }}>
              Settings
            </a>
            <button
              onClick={handleLogout}
              style={{ background: "none", border: "none", color: "#94a3b8", cursor: "pointer", padding: 0 }}
            >
              Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const root = document.getElementById("root");
if (root) {
  try {
    flushSync(() => {
      createRoot(root).render(<Popup />);
    });
  } catch (err) {
    root.textContent = `Tonal AI failed to load: ${err instanceof Error ? err.message : String(err)}`;
    root.style.padding = "16px";
    root.style.fontSize = "12px";
    root.style.color = "#be123c";
  }
}
