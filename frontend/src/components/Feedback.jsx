import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { Empty, ErrorBox, Field, Loading, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { faDateTime } from "../lib/format.js";

// D-116: «گزارش اشکال / پیشنهاد» از هر صفحه — صفحه‌ی فعلی خودکار ثبت می‌شود؛ تصویر را می‌شود Ctrl+V کرد

export function FeedbackImage({ id }) {
  const [src, setSrc] = useState(null);
  useEffect(() => {
    let url = null;
    let alive = true;
    api.fetchBlob(`/feedback/${id}/image`)
      .then(({ blob }) => { if (alive) { url = URL.createObjectURL(blob); setSrc(url); } })
      .catch(() => {});
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [id]);
  return src ? <a href={src} target="_blank" rel="noreferrer"><img src={src} alt="تصویر گزارش" style={{ maxWidth: 260, maxHeight: 160, borderRadius: 8, border: "1px solid var(--line, #e3e6ea)" }} /></a> : null;
}

export default function FeedbackModal({ onClose }) {
  const loc = useLocation();
  const [tab, setTab] = useState("new");
  const [f, setF] = useState({ kind: "اشکال", text: "" });
  const [image, setImage] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const mine = useApi(() => (tab === "mine" ? api.get("/feedback") : Promise.resolve(null)), [tab]);
  const page = loc.pathname + loc.search;

  useEffect(() => {
    if (!image) { setPreview(null); return undefined; }
    const u = URL.createObjectURL(image);
    setPreview(u);
    return () => URL.revokeObjectURL(u);
  }, [image]);
  const onPaste = (e) => {
    const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
    if (item) { e.preventDefault(); setImage(new File([item.getAsFile()], "screenshot.png", { type: item.type })); }
  };
  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("kind", f.kind);
      fd.append("text", f.text.trim());
      fd.append("page", page);
      if (image) fd.append("image", image);
      await api.upload("/feedback", fd);
      setSent(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="گزارش اشکال / پیشنهاد" onClose={onClose} actions={sent || tab === "mine"
      ? <button className="btn primary" onClick={onClose}>بستن</button>
      : <><button className="btn" onClick={onClose}>انصراف</button>
        <button className="btn primary" disabled={busy || f.text.trim().length < 3} onClick={send}>{busy ? "در حال ارسال…" : "ارسال برای مدیر سامانه"}</button></>}>
      <div className="tabs" role="tablist" style={{ marginTop: -6 }}>
        <button role="tab" className="tab" aria-selected={tab === "new"} onClick={() => setTab("new")}>گزارش تازه</button>
        <button role="tab" className="tab" aria-selected={tab === "mine"} onClick={() => setTab("mine")}>گزارش‌های من و پاسخ‌ها</button>
      </div>
      {tab === "new" && (sent ? (
        <div className="alarm green"><span><strong>ارسال شد، ممنون.</strong> پاسخ و وضعیتش را در «گزارش‌های من و پاسخ‌ها» می‌بینید.</span></div>
      ) : (
        <div onPaste={onPaste} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <ErrorBox error={error} />
          <Field label="نوع" group>
            <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
              {["اشکال", "پیشنهاد", "سؤال"].map((k) => (
                <label key={k} className="check" style={{ margin: 0 }}><input type="radio" name="fbk" checked={f.kind === k} onChange={() => setF({ ...f, kind: k })} />{k}</label>
              ))}
            </div>
          </Field>
          <Field label="چه اتفاقی افتاد؟ (یا پیشنهادتان)" hint="مثلاً: روی «ذخیره» زدم و این پیام آمد… · نام دانشجو یا کد موسسه را هم بنویسید">
            <textarea className="input" rows={5} autoFocus value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} />
          </Field>
          <Field label="تصویر صفحه (اختیاری)" hint="با کلید Print Screen عکس بگیرید و این‌جا Ctrl+V بزنید، یا فایل انتخاب کنید">
            <input className="input" type="file" accept="image/*" onChange={(e) => setImage(e.target.files[0] || null)} />
          </Field>
          {preview && <img src={preview} alt="پیش‌نمایش" style={{ maxHeight: 180, objectFit: "contain", borderRadius: 8, border: "1px solid var(--line, #e3e6ea)" }} />}
          <span className="muted ltr" style={{ fontSize: 12 }}>صفحه: {decodeURI(page)}</span>
        </div>
      ))}
      {tab === "mine" && (mine.loading && !mine.data ? <Loading /> : !mine.data?.length ? <Empty>هنوز گزارشی نفرستاده‌اید.</Empty> : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10, maxHeight: 420, overflow: "auto" }}>
          {mine.data.map((r) => (
            <div key={r.id} className="card" style={{ padding: 12, gap: 6 }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <span className="badge">{r.kind}</span>
                <span className={`badge ${r.status === "DONE" ? "green" : "yellow"}`}>{r.status === "DONE" ? "رسیدگی شد" : "در انتظار"}</span>
                <span className="muted" style={{ fontSize: 12, marginInlineStart: "auto" }}>{faDateTime(r.created_at)}</span>
              </div>
              <span style={{ whiteSpace: "pre-wrap" }}>{r.text}</span>
              {r.reply && <div className="alarm blue" style={{ fontSize: 13 }}><span><strong>پاسخ: </strong>{r.reply}</span></div>}
            </div>
          ))}
        </div>
      ))}
    </Modal>
  );
}
