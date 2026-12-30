import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";

// D-110: انتخاب دانشگاه فقط از «دانشگاه‌های طرف قرارداد» (تنظیمات ← دانشگاه‌ها)
let cache = null;
const load = () => (cache ||= api.get("/universities").catch((e) => { cache = null; throw e; }));
export const resetUniversities = () => { cache = null; };

export default function UniversitySelect({ value, onChange, disabled, system }) {
  const list = useApi(load, []);
  const all = (list.data || []).filter((u) => u.active && !u.is_schools); // D-139: «مدارس» دانشگاه نیست
  const opts = system ? [...all.filter((u) => !u.education_system || u.education_system === system), ...all.filter((u) => u.education_system && u.education_system !== system)] : all;
  if (list.data && !all.length) {
    return (
      <>
        <input className="input" value={value || ""} disabled={disabled} onChange={(e) => onChange(e.target.value)} />
        <span className="hint">فهرست دانشگاه‌های طرف قرارداد هنوز خالی است؛ مدیر از «تنظیمات ← دانشگاه‌ها» تعریف کند.</span>
      </>
    );
  }
  const inList = !value || opts.some((u) => u.name === value);
  return (
    <select className="select" value={value || ""} disabled={disabled || !list.data} onChange={(e) => onChange(e.target.value)}>
      <option value="">— انتخاب دانشگاه —</option>
      {opts.map((u) => <option key={u.id} value={u.name}>{u.name}{u.education_system ? ` (${u.education_system})` : ""}</option>)}
      {!inList && <option value={value}>{value} (خارج از فهرست)</option>}
    </select>
  );
}
