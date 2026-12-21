import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { getStoredConfig, login, logout, saveConfig, VoiceGender } from "./lib/auth";
import { GuardrailToggles, ServerMessage } from "./lib/websocket";

function Popup() {
  const [backendUrl, setBackendUrl] = useState("http://localhost:8000");
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [sourceLang, setSourceLang] = useState<"en" | "hi">("en");
  const [targetLang, setTargetLang] = useState<"en" | "hi">("hi");
  const [voiceGender, setVoiceGender] = useState<VoiceGender>("male");
  const [twoWayEnabled, setTwoWayEnabled] = useState(false);
  const [guardrails, setGuardrails] = useState<GuardrailToggles>({
    sensitiveData: true,
    register: true,
    profanity: true,
  });

  const [status, setStatus] = useState<"connecting" | "connected" | "disconnected" | "error">("disconnected");
  const [callId, setCallId] = useState<string | null>(null);
  const [pendingHold, setPendingHold] = useState<ServerMessage | null>(null);
  const [lastTranscript, setLastTranscript] = useState<ServerMessage | null>(null);
  const [lastOutgoing, setLastOutgoing] = useState<ServerMessage | null>(null);

  useEffect(() => {
    if (typeof chrome !== "undefined" && chrome.storage?.local) {
      getStoredConfig()
        .then((cfg) => {
          setBackendUrl(cfg.backendUrl);
          setIsAuthenticated(Boolean(cfg.authToken));
          setSourceLang(cfg.sourceLang);
          setTargetLang(cfg.targetLang);
          setVoiceGender(cfg.voiceGender);
          setTwoWayEnabled(cfg.twoWayEnabled);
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
          setLastTranscript(resp.lastTranscript || null);
          setLastOutgoing(resp.lastOutgoing || null);
        }
      });
    }

    const listener = (msg: Record<string, unknown>) => {
      if (msg.action !== "stateUpdate") return;
      if (msg.callId !== undefined) setCallId((msg.callId as string) || null);
      if (msg.connectionStatus) setStatus(msg.connectionStatus as typeof status);
      if (msg.pendingHold !== undefined) setPendingHold((msg.pendingHold as ServerMessage) || null);
      if (msg.lastTranscript !== undefined) setLastTranscript((msg.lastTranscript as ServerMessage) || null);
      if (msg.lastOutgoing !== undefined) setLastOutgoing((msg.lastOutgoing as ServerMessage) || null);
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
    setBusy(true);
    try {
      await login(backendUrl, email.trim(), password);
      setIsAuthenticated(true);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid email or password");
    } finally {
      setBusy(false);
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
    saveConfig({ sourceLang, targetLang, voiceGender, twoWayEnabled, guardrails });
    chrome.runtime.sendMessage({
      action: "startCall",
      sourceLang,
      targetLang,
      voiceGender,
      twoWayEnabled,
      guardrails,
    });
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

  const badgeClass =
    status === "connected"
      ? "badge badge-ok"
      : status === "connecting"
      ? "badge badge-warn"
      : status === "error"
      ? "badge badge-danger"
      : "badge badge-neutral";

  return (
    <div className="popup-shell">
      <header className="popup-header">
        <div className="brand">
          <div className="brand-mark">T</div>
          <span className="brand-name">Tonal AI</span>
        </div>
        <span className={badgeClass}>{status}</span>
      </header>

      {error && <div className="alert-error">{error}</div>}

      {!isAuthenticated ? (
        <form onSubmit={handleLogin} className="form-stack">
          <p className="hint">Sign in to connect Google Meet with your Tonal workspace.</p>
          <label className="field">
            Work email
            <input
              className="input"
              type="email"
              placeholder="you@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <label className="field">
            Password
            <input
              className="input"
              type="password"
              placeholder="Enter password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Signing in..." : "Sign in"}
          </button>
          <div className="popup-foot">
            <span className="mono link-muted">{backendUrl.replace(/^https?:\/\//, "")}</span>
            <a className="link-btn" href="options.html" target="_blank" rel="noreferrer">
              Settings
            </a>
          </div>
        </form>
      ) : (
        <div className="form-stack">
          <div className="lang-row">
            <label className="field">
              They speak
              <select
                className="select"
                value={sourceLang}
                onChange={(e) => setSourceLang(e.target.value as "en" | "hi")}
              >
                <option value="en">English</option>
                <option value="hi">Hindi</option>
              </select>
            </label>
            <label className="field">
              You hear
              <select
                className="select"
                value={targetLang}
                onChange={(e) => setTargetLang(e.target.value as "en" | "hi")}
              >
                <option value="hi">Hindi</option>
                <option value="en">English</option>
              </select>
            </label>
          </div>

          <div className="lang-row">
            <label className="field">
              Voice
              <select
                className="select"
                value={voiceGender}
                onChange={(e) => {
                  const v = e.target.value as VoiceGender;
                  setVoiceGender(v);
                  saveConfig({ voiceGender: v });
                }}
              >
                <option value="male">Male</option>
                <option value="female">Female</option>
              </select>
            </label>
            <label className="toggle-row" style={{ alignSelf: "end", paddingBottom: 6 }}>
              <span>Two-way mic</span>
              <input
                type="checkbox"
                checked={twoWayEnabled}
                onChange={(e) => {
                  setTwoWayEnabled(e.target.checked);
                  saveConfig({ twoWayEnabled: e.target.checked });
                }}
              />
            </label>
          </div>

          {twoWayEnabled && (
            <div className="alert-info">
              Two-way active: your mic ({targetLang} to {sourceLang}) routes to your selected virtual mic in Settings.
            </div>
          )}

          <div className="surface">
            <div className="group-label">Guardrails</div>
            <label className="toggle-row">
              <span>Sensitive data hold</span>
              <input
                type="checkbox"
                checked={guardrails.sensitiveData}
                onChange={() => toggleGuardrail("sensitiveData")}
              />
            </label>
            <label className="toggle-row">
              <span>Formal register control</span>
              <input
                type="checkbox"
                checked={guardrails.register}
                onChange={() => toggleGuardrail("register")}
              />
            </label>
            <label className="toggle-row">
              <span>Profanity sanitization</span>
              <input
                type="checkbox"
                checked={guardrails.profanity}
                onChange={() => toggleGuardrail("profanity")}
              />
            </label>
          </div>

          {lastTranscript && (
            <div className="surface">
              <div className="group-label">Incoming ({sourceLang} to {targetLang})</div>
              <div className="hint">{lastTranscript.text}</div>
              {lastTranscript.translatedText && <div>{lastTranscript.translatedText}</div>}
            </div>
          )}

          {lastOutgoing && (
            <div className="surface">
              <div className="group-label">Outgoing ({targetLang} to {sourceLang})</div>
              <div className="hint">{lastOutgoing.text}</div>
              {lastOutgoing.translatedText && <div>{lastOutgoing.translatedText}</div>}
            </div>
          )}

          {pendingHold && (
            <div className="hold-panel">
              <div className="hold-title">Hold: {pendingHold.holdReason}</div>
              <div>{pendingHold.translatedText || pendingHold.originalText}</div>
              <div className="hold-actions">
                <button className="btn btn-ok" onClick={() => handleHoldDecision(true)}>
                  Approve
                </button>
                <button className="btn btn-danger" onClick={() => handleHoldDecision(false)}>
                  Block
                </button>
              </div>
            </div>
          )}

          {!callId ? (
            <button onClick={handleStartCall} className="btn btn-primary">
              Start Tonal
            </button>
          ) : (
            <button onClick={handleStopCall} className="btn btn-danger">
              End call
            </button>
          )}

          <div className="popup-foot">
            <a className="link-btn" href="options.html" target="_blank" rel="noreferrer">
              Settings and notes
            </a>
            <button className="link-btn link-muted" onClick={handleLogout}>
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
    createRoot(root).render(<Popup />);
  } catch (err) {
    root.className = "error-fallback";
    root.textContent = `Tonal AI failed to load: ${err instanceof Error ? err.message : String(err)}`;
  }
}
