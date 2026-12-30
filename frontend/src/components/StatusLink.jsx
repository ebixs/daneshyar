import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { CASE_STATUS } from "../lib/format.js";

// D-130: کلیک روی وضعیت ← همان لیست (سنجش، خدمات، فارغ‌التحصیل، راکد، کنسلی) و روی همین نفر
export async function goToList(navigate, caseId) {
  const r = await api.get(`/cases/${caseId}/locate`);
  const qs = new URLSearchParams(Object.entries(r.query || {}).map(([k, v]) => [k, String(v)])).toString();
  navigate(`${r.path}${qs ? `?${qs}` : ""}`);
}

// D-200 ۱۰-۷: توضیح کوتاه هر وضعیت با موس
const DESC = {
  SANJESH: "در سنجش: منتظر قبولی و انتقال به خدمات",
  ACTIVE: "در خدمت: دانشجوی فعال موسسه",
  GRADUATED: "فارغ‌التحصیل شده",
  DORMANT: "راکد: موقتاً متوقف",
  CANCELLED: "کنسلی / انصراف",
};

export default function StatusLink({ caseId, status, className = "", children, style, tip }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const label = CASE_STATUS[status] || status;
  return (
    <button type="button" className={`status-link ${className}`} style={style} disabled={busy}
      data-tip={`${tip || DESC[status] || label} · کلیک: رفتن به همین نفر در لیست`} aria-label={`${label} — رفتن به لیست، روی همین نفر`}
      onClick={(e) => { e.stopPropagation(); e.preventDefault(); setBusy(true); goToList(navigate, caseId).catch(() => setBusy(false)); }}>
      {children || label}
    </button>
  );
}
