import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";

// D-130: حذف دو مرحله‌ای (بدون پنجره‌ی مرورگر): کلیک اول «مطمئنید؟»، کلیک دوم حذف. بعد از ۴ ثانیه برمی‌گردد.
export default function DeleteButton({ onConfirm, label = "حذف", title, small = true, iconOnly = false }) {
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!ask) return undefined;
    const t = setTimeout(() => setAsk(false), 4000);
    return () => clearTimeout(t);
  }, [ask]);
  const click = async () => {
    if (!ask) { setAsk(true); return; }
    setBusy(true);
    try { await onConfirm(); } finally { setBusy(false); setAsk(false); }
  };
  return (
    <button type="button" className={`btn ${small ? "sm" : ""} ${ask ? "danger" : "ghost-danger"}`} disabled={busy} onClick={click}
      title={ask ? "برای حذف دوباره بزنید" : title || label} aria-label={ask ? `تأیید ${label}` : label}
      style={iconOnly && !ask ? { padding: "2px 6px" } : undefined}>
      <Icon name="trash" size={14} />{busy ? "…" : ask ? "مطمئنید؟ حذف" : iconOnly ? "" : label}
    </button>
  );
}
