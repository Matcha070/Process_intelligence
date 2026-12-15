import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { LlmSettings } from "../types";

const SOURCE: Record<LlmSettings["source"], string> = {
  organization: "ใช้ key ขององค์กรนี้",
  server: "ใช้ key จากเซิร์ฟเวอร์ (.env)",
  none: "ยังไม่มี key",
};

/** Typhoon API key for this organization. The key is never shown again after saving. */
export function LlmSettingsCard({ onChange }: { onChange?: (s: LlmSettings) => void }) {
  const [settings, setSettings] = useState<LlmSettings | null>(null);
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const update = (s: LlmSettings) => {
    setSettings(s);
    onChange?.(s);
    if (!s.configured) setOpen(true);
  };

  useEffect(() => {
    api.llmSettings().then(update, (e) => setMessage({ ok: false, text: String(e) }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setMessage(null);
    try {
      await action();
    } catch (e) {
      setMessage({ ok: false, text: e instanceof ApiError ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  const save = () =>
    run(async () => {
      update(await api.saveLlmSettings(key.trim(), model.trim()));
      setKey("");
      const t = await api.testLlm();
      setMessage({
        ok: t.ok,
        text: t.ok ? `บันทึกแล้ว · เชื่อมต่อ ${t.model} ได้` : `บันทึกแล้ว แต่เชื่อมต่อไม่ได้: ${t.message}`,
      });
      if (t.ok) setOpen(false);
    });

  const test = () =>
    run(async () => {
      const t = await api.testLlm();
      setMessage({ ok: t.ok, text: t.ok ? `เชื่อมต่อ ${t.model} ได้` : t.message });
    });

  const remove = () =>
    run(async () => {
      update(await api.deleteLlmSettings());
      setMessage({ ok: true, text: "ลบ key ขององค์กรแล้ว" });
    });

  if (!settings) return null;
  return (
    <div className="card llm-settings">
      <div className="card-head">
        <span>
          <strong>ตั้งค่า AI (Typhoon)</strong>{" "}
          <span className={`badge ${settings.configured ? "badge-completed" : "badge-warning"}`}>
            {settings.configured ? "✓ " : "! "}
            {SOURCE[settings.source]}
          </span>{" "}
          {settings.key_hint && <code className="small">{settings.key_hint}</code>}{" "}
          <span className="muted small">โมเดล {settings.model}</span>
        </span>
        <span className="llm-actions">
          {settings.configured && (
            <button disabled={busy} onClick={() => void test()}>
              ทดสอบ
            </button>
          )}
          <button disabled={busy} onClick={() => setOpen((o) => !o)}>
            {settings.source === "organization" ? "เปลี่ยน key" : "ใส่ key"}
          </button>
          {settings.source === "organization" && (
            <button disabled={busy} onClick={() => void remove()}>
              ลบ key
            </button>
          )}
        </span>
      </div>
      {open && (
        <form
          className="llm-form"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <input
            type="password"
            autoComplete="off"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder="Typhoon API key"
            aria-label="Typhoon API key"
          />
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder={`โมเดล (เว้นว่าง = ${settings.model})`}
            aria-label="โมเดล"
          />
          <button type="submit" disabled={busy || key.trim().length < 8}>
            {busy ? "กำลังบันทึก…" : "บันทึก"}
          </button>
        </form>
      )}
      {open && (
        <p className="muted small">
          key ถูกเข้ารหัสก่อนเก็บ และจะไม่แสดงเต็มอีก (เห็นแค่ 4 ตัวท้าย) · ใช้ได้เฉพาะองค์กรนี้
        </p>
      )}
      {message && <p className={message.ok ? "small" : "error small"}>{message.text}</p>}
    </div>
  );
}
