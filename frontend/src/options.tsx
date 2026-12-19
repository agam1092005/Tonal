import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { getStoredConfig, saveConfig } from "./lib/auth";

function Options() {
  const [backendUrl, setBackendUrl] = useState("http://localhost:8000");
  const [wsUrl, setWsUrl] = useState("ws://localhost:8000");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);

  useEffect(() => {
    getStoredConfig().then((cfg) => {
      setBackendUrl(cfg.backendUrl);
      setWsUrl(cfg.wsUrl);
    });
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    await saveConfig({ backendUrl: backendUrl.replace(/\/$/, ""), wsUrl: wsUrl.replace(/\/$/, "") });
    setStatusMessage("Saved connection settings.");
  };

  const handleVoiceUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadStatus("Uploading...");

    const cfg = await getStoredConfig();
    if (!cfg.authToken) {
      setUploadStatus("Sign in via the extension popup first.");
      return;
    }

    const formData = new FormData();
    formData.append("audio_file", file);

    try {
      const res = await fetch(`${cfg.backendUrl}/api/users/voice-sample`, {
        method: "POST",
        headers: { Authorization: `Bearer ${cfg.authToken}` },
        body: formData,
      });
      if (!res.ok) throw new Error("Upload failed");
      setUploadStatus("Voice sample uploaded; embedding queued.");
    } catch {
      setUploadStatus("Upload failed. Check backend connectivity.");
    }
  };

  return (
    <div style={{ maxWidth: 560, margin: "40px auto", padding: 24, background: "#1e293b", borderRadius: 12 }}>
      <h1 style={{ marginTop: 0 }}>Tonal AI Settings</h1>

      <form onSubmit={handleSave} style={{ display: "grid", gap: 12, marginBottom: 24 }}>
        <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
          Backend API URL
          <input
            type="url"
            value={backendUrl}
            onChange={(e) => setBackendUrl(e.target.value)}
            style={{ padding: 8, borderRadius: 6, border: "1px solid #475569", background: "#0f172a", color: "#fff" }}
          />
        </label>
        <label style={{ display: "grid", gap: 4, fontSize: 13 }}>
          WebSocket URL
          <input
            type="text"
            value={wsUrl}
            onChange={(e) => setWsUrl(e.target.value)}
            style={{ padding: 8, borderRadius: 6, border: "1px solid #475569", background: "#0f172a", color: "#fff" }}
          />
        </label>
        <button
          type="submit"
          style={{ padding: 10, borderRadius: 6, border: "none", background: "#2563eb", color: "#fff", fontWeight: 600, cursor: "pointer" }}
        >
          Save Settings
        </button>
        {statusMessage && <div style={{ color: "#4ade80", fontSize: 13 }}>{statusMessage}</div>}
      </form>

      <div style={{ borderTop: "1px solid #334155", paddingTop: 16 }}>
        <h2 style={{ fontSize: 16, marginTop: 0 }}>Voice Profile Sample</h2>
        <p style={{ fontSize: 13, color: "#94a3b8" }}>
          Upload a 30–60 second WAV sample to extract your speaker embedding.
        </p>
        <input type="file" accept="audio/*" onChange={handleVoiceUpload} />
        {uploadStatus && <div style={{ marginTop: 8, fontSize: 13 }}>{uploadStatus}</div>}
      </div>
    </div>
  );
}

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(<Options />);
}
