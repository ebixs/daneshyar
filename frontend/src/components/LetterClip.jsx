import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";
import DeleteButton from "./DeleteButton.jsx";
import { api } from "../lib/api.js";
import { faDateTime, faDigits } from "../lib/format.js";

const ACCEPT = ".jpg,.jpeg,.png,.webp,.heic,.tif,.tiff,.pdf";

// D-134: عکس نامه‌های پرونده (کنار ابر توضیح): دیدن، افزودن، حذف. هر نامه به مدارک و پوشه‌ی «نامه ها» هم اضافه می‌شود.
export default function LetterClip({ caseId, name, count = 0, canEdit, onChanged }) {
  const [open, setOpen] = useState(false);
  if (!count && !canEdit) return null;
  return (
    <>
      <button type="button" className={"note-cloud clip" + (count ? " has" : "")} onClick={(e) => { e.stopPropagation(); setOpen(true); }}
        title={count ? `${faDigits(count)} نامه` : "افزودن عکس نامه"} aria-label={`نامه‌های ${name}${count ? ` (${count})` : ""}`}>
        <Icon name="clip" size={18} />{count > 0 && <span className="clip-n">{faDigits(count)}</span>}
      </button>
      {open && <LetterPanel caseId={caseId} name={name} canEdit={canEdit} onClose={() => setOpen(false)} onChanged={onChanged} />}
    </>
  );
}

function LetterPanel({ caseId, name, canEdit, onClose, onChanged }) {
  const [items, setItems] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const load = () => api.get(`/cases/${caseId}/letters`).then(setItems).catch((e) => setError(e?.message || String(e)));
  useEffect(() => { load(); }, [caseId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  const add = async (files) => {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    try {
      for (const f of files) {
        const fd = new FormData();
        fd.append("file", f);
        await api.upload(`/cases/${caseId}/letters`, fd);
      }
      await load();
      onChanged?.();
    } catch (e) {
      setError(e?.message || String(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (d) => {
    try {
      await api.del(`/cases/${caseId}/letters/${d.id}`);
      await load();
      onChanged?.();
    } catch (e) {
      setError(e?.message || String(e));
    }
  };
  const view = (d) => api.view(`/cases/${caseId}/documents/${d.id}/file`).catch((e) => setError(e?.message || String(e)));
  return (
    <div className="glass-back" onClick={(e) => { e.stopPropagation(); onClose(); }}>
      <div className="glass-panel" role="dialog" aria-modal="true" aria-label={`نامه‌های ${name}`} onClick={(e) => e.stopPropagation()}>
        <div className="glass-head">
          <Icon name="clip" size={20} />
          <strong>نامه‌ها · {name}</strong>
          <button type="button" className="glass-x" onClick={onClose} aria-label="بستن"><Icon name="x" size={16} /></button>
        </div>
        {items === null ? <span className="muted">…</span> : !items.length ? <span className="muted">هنوز نامه‌ای اضافه نشده.</span> : (
          <div className="letter-grid">
            {items.map((d, i) => (
              <div key={d.id} className="letter-item">
                <button type="button" className="letter-thumb" onClick={() => view(d)} aria-label={`دیدن نامه ${i + 1}`}>
                  {d.is_image ? <Thumb caseId={caseId} id={d.id} /> : <Icon name="file" size={30} />}
                </button>
                <span className="glass-meta">نامه {faDigits(i + 1)}{d.uploaded_at ? ` · ${faDateTime(d.uploaded_at)}` : ""}</span>
                {canEdit && <DeleteButton label={`حذف نامه ${i + 1}`} iconOnly onConfirm={() => remove(d)} />}
              </div>
            ))}
          </div>
        )}
        {error && <span className="glass-err">{error}</span>}
        <div className="glass-actions">
          <button type="button" className="btn sm" onClick={onClose}>بستن</button>
          {canEdit && (
            <label className="btn sm primary" style={{ cursor: "pointer" }}>
              <Icon name="upload" size={14} />{busy ? "در حال بارگذاری…" : "افزودن عکس نامه"}
              <input type="file" multiple className="sr-only" accept={ACCEPT} aria-label="افزودن عکس نامه" onChange={(e) => { add([...e.target.files]); e.target.value = ""; }} />
            </label>
          )}
        </div>
        <span className="glass-meta">هر نامه در «مدارک» و پوشه‌ی «نامه ها»ی همین پرونده هم ذخیره می‌شود.</span>
      </div>
    </div>
  );
}

function Thumb({ caseId, id }) {
  const [src, setSrc] = useState(null);
  useEffect(() => {
    let url;
    let live = true;
    api.fetchBlob(`/cases/${caseId}/documents/${id}/file`).then(({ blob }) => { url = URL.createObjectURL(blob); if (live) setSrc(url); }).catch(() => {});
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [caseId, id]);
  return src ? <img src={src} alt="" /> : <Icon name="file" size={30} />;
}
