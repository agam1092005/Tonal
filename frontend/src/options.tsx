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

  const [outputDevices, setOutputDevices] = useState<Array<{ deviceId: string; label: string }>>([]);
  const [outputDeviceId, setOutputDeviceId] = useState("");
  const [micStatus, setMicStatus] = useState<string | null>(null);

  const handleEnableMic = async () => {
    setMicStatus("Requesting microphone access...");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
      setMicStatus("Microphone permission granted. You can now use Two-way mic in the popup.");
    } catch (err) {
      setMicStatus(`Microphone denied: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  useEffect(() => {
    getStoredConfig().then((cfg) => {
      setBackendUrl(cfg.backendUrl);
      setWsUrl(cfg.wsUrl);
      setOutputDeviceId(cfg.outputDeviceId || "");
    });
    if (typeof chrome !== "undefined" && chrome.runtime?.sendMessage) {
      chrome.runtime.sendMessage({ action: "listAudioOutputs" }, (resp) => {
        if (chrome.runtime.lastError || !resp?.ok) return;
        setOutputDevices(resp.devices || []);
      });
    }
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    await saveConfig({ backendUrl: backendUrl.replace(/\/$/, ""), wsUrl: wsUrl.replace(/\/$/, "") });
    setStatusMessage("Connection settings saved.");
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
      setUploadStatus("Voice sample uploaded; embedding extraction queued.");
    } catch {
      setUploadStatus("Upload failed. Check backend connectivity.");
    }
  };

  const handleLoadNote = async () => {
    if (!callIdInput.trim()) return;
    setNoteStatus("Loading draft...");
    const cfg = await getStoredConfig();
    if (!cfg.authToken) {
      setNoteStatus("Sign in via the extension popup first.");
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
      setNoteStatus("Could not load meeting note for that call ID.");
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
      setNoteStatus("Note approved and ready for Notion sync.");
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
    <main className="options-page">
      <div className="options-header">
        <div>
          <div className="brand">
            <div className="brand-mark">T</div>
            <h1 className="options-title">Tonal AI Settings</h1>
          </div>
          <p className="hint">Configure backend endpoints, voice samples, and post-call note approvals.</p>
        </div>
      </div>

      <section className="surface">
        <h2 className="section-title">Backend connection</h2>
        <form onSubmit={handleSave} className="form-stack">
          <label className="field">
            API base URL
            <input
              className="input mono"
              type="url"
              value={backendUrl}
              onChange={(e) => setBackendUrl(e.target.value)}
            />
          </label>
          <label className="field">
            WebSocket URL
            <input
              className="input mono"
              type="text"
              value={wsUrl}
              onChange={(e) => setWsUrl(e.target.value)}
            />
          </label>
          <div>
            <button type="submit" className="btn btn-primary btn-inline">
              Save settings
            </button>
          </div>
          {statusMessage && <div className="alert-info">{statusMessage}</div>}
        </form>
      </section>

      <section className="surface">
        <h2 className="section-title">Two-way virtual microphone output</h2>
        <p className="hint">
          Select your virtual audio cable (for example, BlackHole 2ch) for outgoing translated speech.
          In Google Meet, pick the same device as your Microphone.
        </p>
        <div className="inline-row">
          <button type="button" className="btn btn-inline" onClick={handleEnableMic}>
            Enable microphone
          </button>
        </div>
        {micStatus && <div className="alert-info">{micStatus}</div>}
        <select
          className="select"
          value={outputDeviceId}
          onChange={(e) => {
            const val = e.target.value;
            setOutputDeviceId(val);
            saveConfig({ outputDeviceId: val });
            setStatusMessage("Virtual mic output device saved.");
          }}
        >
          <option value="">System default output</option>
          {outputDevices.map((d) => (
            <option key={d.deviceId} value={d.deviceId}>
              {d.label}
            </option>
          ))}
        </select>
      </section>

      <section className="surface">
        <h2 className="section-title">Voice profile sample</h2>
        <p className="hint">Upload a 30–60 second WAV recording to extract your speaker embedding.</p>
        <input type="file" accept="audio/*" onChange={handleVoiceUpload} />
        {uploadStatus && <div className="alert-info">{uploadStatus}</div>}
      </section>

      <section className="surface">
        <h2 className="section-title">Post-call notes and Notion sync</h2>
        <div className="inline-row">
          <input
            className="input mono"
            type="text"
            placeholder="Call UUID"
            value={callIdInput}
            onChange={(e) => setCallIdInput(e.target.value)}
          />
          <button type="button" className="btn btn-inline" onClick={handleLoadNote}>
            Load draft
          </button>
        </div>

        {noteStatus && <div className="alert-info">{noteStatus}</div>}

        {note && (
          <div className="form-stack note-block">
            <div className="inline-row">
              <span className="hint">Status:</span>
              <span className={`badge ${note.approval_status === "approved" ? "badge-ok" : "badge-warn"}`}>
                {note.approval_status}
              </span>
              {note.notion_page_id && (
                <span className="badge badge-neutral mono">{note.notion_page_id}</span>
              )}
            </div>
            <div>
              <div className="group-label">Decisions ({note.decisions?.length || 0})</div>
              <ul className="note-list">
                {(note.decisions || []).map((d, i) => (
                  <li key={i}>{d.text}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="group-label">Follow-ups ({note.follow_ups?.length || 0})</div>
              <ul className="note-list">
                {(note.follow_ups || []).map((f, i) => (
                  <li key={i}>{f.text}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="group-label">Guardrail audit trail (PII masked)</div>
              <ul className="note-list">
                {(note.audit_trail || []).map((a) => (
                  <li key={a.id}>
                    {a.action_type} ({a.reason}): {a.result_masked}
                  </li>
                ))}
              </ul>
            </div>
            <div className="hold-actions">
              <button
                type="button"
                className="btn btn-ok"
                onClick={handleApproveNote}
                disabled={note.approval_status === "approved"}
              >
                Approve note
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleSyncNotion}
                disabled={note.approval_status !== "approved"}
              >
                Sync to Notion
              </button>
            </div>
          </div>
        )}
      </section>
    </main>
  );
}

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(<Options />);
}
