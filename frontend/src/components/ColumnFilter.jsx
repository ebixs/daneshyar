// D-117: فیلتر هر ستون جدول (ردیف دوم سرستون): انتخاب از مقدارهای موجود یا جستجوی متنی
// D-122: ارقام فارسی و عربی، ی/ک عربی، نیم‌فاصله، فاصله و «-» در جستجو و فیلتر فرقی نمی‌کند
export const norm = (s) => String(s ?? "").replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/[٠-٩]/g, (d) => "٠١٢٣٤٥٦٧٨٩".indexOf(d))
  .replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/[\u200c\s\-]/g, "").toLowerCase().trim();

export function matches(text, filter) {
  if (!filter) return true;
  if (filter === "__empty__") return !norm(text) || norm(text) === "—";
  if (filter.startsWith("=")) return norm(text) === norm(filter.slice(1));
  return norm(text).includes(norm(filter));
}

export function distinct(values) {
  return [...new Set(values.map((v) => (v == null ? "" : String(v).trim())).filter(Boolean))].sort((a, b) => a.localeCompare(b, "fa"));
}

export default function ColumnFilter({ label, value, onChange, options }) {
  const st = { width: "100%", minWidth: 60, minHeight: 30, padding: "2px 6px", fontSize: 12, fontWeight: 400 };
  if (options) {
    return (
      <select className="select" style={st} aria-label={`فیلتر ${label}`} value={value || ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">همه</option>
        <option value="__empty__">— خالی —</option>
        {options.map((o) => <option key={o} value={"=" + o}>{o}</option>)}
      </select>
    );
  }
  return <input className="input" style={st} aria-label={`فیلتر ${label}`} placeholder="…" value={value || ""} onChange={(e) => onChange(e.target.value)} />;
}
