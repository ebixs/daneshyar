// D-199 ۹-۵: مرحله‌های پرونده (ثبت‌نام ← سنجش ← خدمات ← فارغ‌التحصیل) و ۹-۷: نوار کامل‌بودن
import { faNum } from "../lib/format.js";

const STEPS = ["ثبت‌نام", "سنجش", "خدمات", "فارغ‌التحصیل"];
const AT = { SANJESH: 1, ACTIVE: 2, GRADUATED: 3 };
const OFF = { CANCELLED: "کنسلی / انصراف", DORMANT: "راکد" };

export function Stages({ status, compact = false }) {
  const at = AT[status] ?? (status in OFF ? -1 : 0);
  if (compact) {
    return (
      <span className="stage-dots" data-st={status} title={OFF[status] || STEPS[Math.max(at, 0)]} aria-label={`مرحله: ${OFF[status] || STEPS[Math.max(at, 0)]}`}>
        {STEPS.map((s, i) => <i key={s} className={at >= i ? "on" : ""} />)}
      </span>
    );
  }
  return (
    <span className="stages" data-st={status} aria-label="مرحله‌های پرونده">
      {STEPS.map((s, i) => (
        <span key={s} style={{ display: "contents" }}>
          {i > 0 && <span className="arr" aria-hidden="true">←</span>}
          <span className={"sg" + (at > i ? " done" : at === i ? " now" : "")}>{s}</span>
        </span>
      ))}
      {OFF[status] && <><span className="arr" aria-hidden="true">·</span><span className="sg off">{OFF[status]}</span></>}
    </span>
  );
}

export function Progress({ done, total, label }) {
  if (!total) return <span className="muted">—</span>;
  const pct = Math.round((done * 100) / total);
  return (
    <span className={"progress" + (pct < 50 ? " low" : pct < 100 ? " mid" : "")} title={`${label || ""} ${faNum(done)} از ${faNum(total)}`}>
      <span>{label ? `${label}: ` : ""}{faNum(done)} از {faNum(total)}</span>
      <span className="bar"><i style={{ width: `${pct}%` }} /></span>
    </span>
  );
}
