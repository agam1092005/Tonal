import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { getStoredConfig, saveConfig } from "./lib/auth";

interface NoteDraft {
  id: number;
  call_id: string;
  decisions: Array<{ text: string; speaker?: string }>;
  follow_ups: Array<{ text: string; assignee?: string }>;
  audit_trail: Array<{ id: number; action_type: string; reason: string; result_masked: string }>;
  approval_status: "pending" | "approved" | "rejected";
  notion_page_id?: string | null;
}

function Options() {
  const [backendUrl, setBackendUrl] = useState("http://localhost:8000");
  const [wsUrl, setWsUrl] = useState("ws://localhost:8000");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);

  const [callIdInput, setCallIdInput] = useState("");
  const [note, setNote] = useState<NoteDraft | null>(null);
  const [noteStatus, setNoteStatus] = useState<string | null>(null);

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

  const handleLoadNote = async () => {
    if (!callIdInput.trim()) return;
    setNoteStatus("Loading draft...");
    const cfg = await getStoredConfig();
    if (!cfg.authToken) {
      setNoteStatus("Sign in via the popup first.");
      return;
    }
    try {
      const res = await fetch(`${cfg.backendUrl}/api/calls/${callIdInput.trim()}/notes`, {
        headers: { Authorization: `Bearer ${cfg.authToken}` },
      });
      if (!res.ok) throw new Error("Not found");
      setNote((await res.json()) as NoteDraft);
      setNoteStatus(null);
    } catch {
      setNoteStatus("Could not load meeting note for that Call ID.");
    }
  };

  const handleApproveNote = async () => {
    if (!note) return;
    const cfg = await getStoredConfig();
    const res = await fetch(`${cfg.backendUrl}/api/calls/${note.call_id}/notes`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${cfg.authToken}`,
      },
      body: JSON.stringify({ approval_status: "approved" }),
    });
    if (res.ok) {
      const updated = await res.json();
      setNote({ ...note, approval_status: updated.approval_status });
      setNoteStatus("Note approved. Ready for Notion sync.");
    }
  };

  const handleSyncNotion = async () => {
    if (!note) return;
    setNoteStatus("Syncing to Notion...");
    const cfg = await getStoredConfig();
    const res = await fetch(`${cfg.backendUrl}/api/calls/${note.call_id}/sync-notion`, {
      method: "POST",
      headers: { Authorization: `Bearer ${cfg.authToken}` },
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      setNote({ ...note, notion_page_id: data.notion_page_id });
      setNoteStatus("Synced to Notion.");
    } else {
      setNoteStatus(data.error || "Notion sync failed.");
    }
  };

  return (
    <div style={{ maxWidth: 640, margin: "40px auto", padding: 24, background: "#1e293b", borderRadius: 12 }}>
      <h1 style={{ marginTop: 0 }}>Tonal AI Settings & Post-Call Review</h1>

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

      <div style={{ borderTop: "1px solid #334155", paddingTop: 16, marginBottom: 24 }}>
        <h2 style={{ fontSize: 16, marginTop: 0 }}>Voice Profile Sample</h2>
        <p style={{ fontSize: 13, color: "#94a3b8" }}>
          Upload a 30–60 second WAV sample to extract your speaker embedding.
        </p>
        <input type="file" accept="audio/*" onChange={handleVoiceUpload} />
        {uploadStatus && <div style={{ marginTop: 8, fontSize: 13 }}>{uploadStatus}</div>}
      </div>

      <div style={{ borderTop: "1px solid #334155", paddingTop: 16 }}>
        <h2 style={{ fontSize: 16, marginTop: 0 }}>Post-Call Notes Approval & Notion Sync</h2>
        <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
          <input
            type="text"
            placeholder="Call UUID"
            value={callIdInput}
            onChange={(e) => setCallIdInput(e.target.value)}
            style={{ flex: 1, padding: 8, borderRadius: 6, border: "1px solid #475569", background: "#0f172a", color: "#fff" }}
          />
          <button
            type="button"
            onClick={handleLoadNote}
            style={{ padding: "8px 14px", borderRadius: 6, border: "none", background: "#334155", color: "#fff", cursor: "pointer" }}
          >
            Load Draft
          </button>
        </div>

        {noteStatus && <div style={{ marginBottom: 10, fontSize: 13, color: "#93c5fd" }}>{noteStatus}</div>}

        {note && (
          <div style={{ background: "#0f172a", padding: 14, borderRadius: 8, display: "grid", gap: 10, fontSize: 13 }}>
            <div>
              Status: <strong>{note.approval_status}</strong>
              {note.notion_page_id && <span style={{ color: "#4ade80" }}> — Synced ({note.notion_page_id})</span>}
            </div>
            <div>
              <strong>Decisions ({note.decisions?.length || 0})</strong>
              <ul style={{ margin: "4px 0" }}>
                {(note.decisions || []).map((d, i) => (
                  <li key={i}>{d.text}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Follow-ups ({note.follow_ups?.length || 0})</strong>
              <ul style={{ margin: "4px 0" }}>
                {(note.follow_ups || []).map((f, i) => (
                  <li key={i}>{f.text}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Guardrail Audit Trail (PII Masked)</strong>
              <ul style={{ margin: "4px 0" }}>
                {(note.audit_trail || []).map((a) => (
                  <li key={a.id}>
                    [{a.action_type}] {a.reason}: {a.result_masked}
                  </li>
                ))}
              </ul>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button
                type="button"
                onClick={handleApproveNote}
                disabled={note.approval_status === "approved"}
                style={{ flex: 1, padding: 8, borderRadius: 6, border: "none", background: "#16a34a", color: "#fff", cursor: "pointer" }}
              >
                Approve Note
              </button>
              <button
                type="button"
                onClick={handleSyncNotion}
                disabled={note.approval_status !== "approved"}
                style={{ flex: 1, padding: 8, borderRadius: 6, border: "none", background: "#2563eb", color: "#fff", cursor: "pointer" }}
              >
                Sync to Notion
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(<Options />);
}
