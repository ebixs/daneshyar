import { useEffect, useRef } from "react";
import { APPROVAL } from "../lib/format.js";

export function ErrorBox({ error }) {
  if (!error) return null;
  return <div className="error-box" role="alert">{String(error.message || error)}</div>;
}

// D-199 ۷-۳: اسکلت خاکستریِ در حال بارگذاری به جای متن خالی
export function Loading({ text = "در حال بارگذاری…" }) {
  return (
    <div className="skeleton" role="status" aria-label={text}>
      <i className="h" /><i /><i style={{ width: "88%" }} /><i style={{ width: "94%" }} /><i style={{ width: "70%" }} />
      <span className="sr-only">{text}</span>
    </div>
  );
}

// D-199 ۹-۸: صفحه‌ی خالیِ تصویری
export function Empty({ children, hint }) {
  return (
    <div className="empty-ill">
      <svg viewBox="0 0 96 76" aria-hidden="true">
        <rect x="8" y="14" width="80" height="54" rx="9" fill="var(--blue-50)" stroke="var(--blue)" strokeWidth="2" />
        <path d="M8 26h80" stroke="var(--blue)" strokeWidth="2" />
        <circle cx="18" cy="20" r="2" fill="var(--blue)" /><circle cx="25" cy="20" r="2" fill="var(--blue)" />
        <circle cx="46" cy="46" r="10" fill="none" stroke="var(--gold)" strokeWidth="3" />
        <path d="M53 53l8 8" stroke="var(--gold)" strokeWidth="3.5" strokeLinecap="round" />
      </svg>
      <strong>{children}</strong>
      {hint && <span>{hint}</span>}
    </div>
  );
}

export function ApprovalBadge({ finance, manager }) {
  const all = finance === "APPROVED" && manager === "APPROVED";
  const rejected = finance === "REJECTED" || manager === "REJECTED";
  const cls = all ? "green" : rejected ? "red" : "yellow";
  const mark = (s) => (s === "APPROVED" ? "✓" : s === "REJECTED" ? "✗" : "⏳");
  return (
    <span className={`badge ${cls}`} title={`مالی: ${APPROVAL[finance]} · مدیر: ${APPROVAL[manager]}`}>
      {mark(finance)} مالی · {mark(manager)} مدیر
    </span>
  );
}

export function Modal({ title, onClose, children, actions, wide = false }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    ref.current?.querySelector("input, select, textarea, button")?.focus();
    const onKey = (e) => e.key === "Escape" && onClose();
    const el = ref.current;
    el?.addEventListener("keydown", onKey);
    return () => {
      el?.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? " modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <h2>{title}</h2>
        {children}
        {actions && <div className="modal-actions">{actions}</div>}
      </div>
    </div>
  );
}

// group: برای چند کنترل (مثل دکمه‌های رادیویی) به‌جای <label> یک گروه می‌سازد تا کلیک روی یکی، اولی را انتخاب نکند
export function Field({ label, hint, error, children, group }) {
  const Tag = group ? "div" : "label";
  return (
    <Tag className="field" {...(group ? { role: "group", "aria-label": label } : {})}>
      {label}
      {children}
      {hint && <span className="hint">{hint}</span>}
      {error && <span className="err">{error}</span>}
    </Tag>
  );
}
