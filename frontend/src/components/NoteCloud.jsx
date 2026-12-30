import { useEffect, useRef, useState } from "react";
import Icon from "./Icon.jsx";
import { api } from "../lib/api.js";
import { faDateTime } from "../lib/format.js";

// D-128/D-133: توضیحِ هر ردیف سنجش و هر پرونده — ابر روی ردیف؛ با کلیک یک پنجره‌ی کوچک شیشه‌ای باز می‌شود
// (خواندن برای هر کسی که ردیف را می‌بیند؛ نوشتن برای کسی که ردیف را تغییر می‌دهد)
export default function NoteCloud({ entry, onSaved, url, placeholder }) {
  const [open, setOpen] = useState(false);
  const has = !!entry.note;
  return (
    <>
      <button type="button" className={"note-cloud" + (has ? " has" : "")} onClick={(e) => { e.stopPropagation(); setOpen(true); }}
        title={has ? entry.note : entry.can_edit ? "نوشتن توضیح" : "توضیحی ندارد"} aria-label={`توضیح ${entry.full_name}`}>
        <Icon name="cloud" size={20} fill={has ? "currentColor" : "none"} />
      </button>
      {open && <NotePanel entry={entry} url={url || `/sanjesh/entries/${entry.id}/note`} placeholder={placeholder} onClose={() => setOpen(false)} onSaved={(x) => { setOpen(false); onSaved?.(x); }} />}
    </>
  );
}

function NotePanel({ entry, url, placeholder, onClose, onSaved }) {
  const [text, setText] = useState(entry.note || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.focus();
    const esc = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.put(url, { note: text }));
    } catch (e) {
      setError(e?.message || String(e));
      setBusy(false);
    }
  };
  return (
    <div className="glass-back" onClick={(e) => { e.stopPropagation(); onClose(); }}>
      <div className="glass-panel" role="dialog" aria-modal="true" aria-label={`توضیح ${entry.full_name}`} onClick={(e) => e.stopPropagation()}>
        <div className="glass-head">
          <Icon name="cloud" size={22} fill="currentColor" />
          <strong>توضیح · {entry.full_name}</strong>
          <button type="button" className="glass-x" onClick={onClose} aria-label="بستن"><Icon name="x" size={16} /></button>
        </div>
        {entry.can_edit ? (
          <textarea ref={ref} className="glass-text" rows={5} maxLength={2000} placeholder={placeholder || "توضیح درباره‌ی این داوطلب…"} value={text} onChange={(e) => setText(e.target.value)} />
        ) : (
          <div ref={ref} tabIndex={-1} className="glass-text read">{entry.note || <span className="muted">توضیحی نوشته نشده.</span>}</div>
        )}
        {entry.note_by && <span className="glass-meta">آخرین بار: {entry.note_by}{entry.note_at ? ` · ${faDateTime(entry.note_at)}` : ""}</span>}
        {error && <span className="glass-err">{error}</span>}
        <div className="glass-actions">
          <button type="button" className="btn sm" onClick={onClose}>بستن</button>
          {entry.can_edit && <button type="button" className="btn sm primary" disabled={busy || text === (entry.note || "")} onClick={save}>{busy ? "…" : "ذخیره"}</button>}
        </div>
      </div>
    </div>
  );
}
