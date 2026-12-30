import { useState } from "react";
import Icon from "./Icon.jsx";
import { ErrorBox, Field, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.heic";

// D-130: مدرک فارغ‌التحصیلی ← به مدارک پرونده اضافه می‌شود (آخرین مدرک)؛ مدارک قبلی دست نمی‌خورند
export function CertUpload({ caseId, onDone, small = false, label = "بارگذاری مدرک فارغ‌التحصیلی" }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const send = async (file) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api.upload(`/cases/${caseId}/graduation-certificate`, fd);
      onDone?.();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <label className={`btn ${small ? "sm" : ""} outline`} style={{ cursor: "pointer" }} title="به مدارک پرونده اضافه می‌شود؛ مدارک قبلی عوض نمی‌شوند">
        <Icon name="upload" size={small ? 14 : 16} />{busy ? "در حال بارگذاری…" : label}
        <input type="file" className="sr-only" accept={ACCEPT} onChange={(e) => { send(e.target.files[0]); e.target.value = ""; }} />
      </label>
      {error && <ErrorBox error={error} />}
    </>
  );
}

export function UngraduateModal({ caseId, name, onClose, onDone }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/cases/${caseId}/ungraduate`, { reason });
      onDone?.();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal title={`برگشت ${name || ""} به لیست خدمات`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy || reason.trim().length < 3} onClick={save}>برگشت به خدمات</button>
    </>}>
      <p style={{ margin: 0 }}>اگر این نفر اشتباهی فارغ‌التحصیل شده، به لیست خدمات برمی‌گردد و آخرین دوره‌ی خدمتش دوباره باز می‌شود.
        مدارک و مدرک فارغ‌التحصیلی‌اش در پرونده می‌مانند؛ کپی پوشه در «فارغ التحصیل ها» به «_حذف‌شده» منتقل می‌شود.</p>
      <ErrorBox error={error} />
      <Field label="دلیل برگشت (در تاریخچه می‌ماند)">
        <input className="input" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} placeholder="مثلاً: اشتباهی در لیست فارغ‌التحصیل‌ها رفته بود" />
      </Field>
    </Modal>
  );
}
