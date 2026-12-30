import { Field } from "./ui.jsx";

// D-161: وقتی دوره‌ی خدمت تازه باز می‌شود و دوره‌ی قبلی هنوز باز است: دوره‌ی قبلی به چه دلیلی بسته شود
export const CLOSE_REASONS = ["فارغ‌التحصیل", "تغییر رشته", "تغییر دانشگاه", "تغییر قرارداد", "انصراف", "سایر"];

export default function CloseReason({ openPeriod, value, note, onChange }) {
  if (!openPeriod) return null;
  return (
    <div className="alarm yellow" style={{ display: "grid", gap: 8 }}>
      <span>دوره‌ی خدمتِ قبلی هنوز باز است: <strong>{openPeriod}</strong>. بگویید به چه دلیلی بسته شود.</span>
      <div className="form-grid">
        <Field label="دلیل بستن دوره‌ی قبلی *">
          <select className="select" value={value} onChange={(e) => onChange(e.target.value, note)}>
            <option value="">— انتخاب کنید —</option>
            {CLOSE_REASONS.map((r) => <option key={r}>{r}</option>)}
          </select>
        </Field>
        <Field label={value === "سایر" ? "توضیح *" : "توضیح (اختیاری)"}>
          <input className="input" value={note} onChange={(e) => onChange(value, e.target.value)} />
        </Field>
      </div>
    </div>
  );
}

export const closeReasonMissing = (openPeriod, value, note) =>
  openPeriod && (!value || (value === "سایر" && !String(note || "").trim()));
