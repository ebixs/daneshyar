import { useEffect, useRef, useState } from "react";
import { MONTHS, lastPickYear, yearRange, fmtJ, monthLength, pad2, parseJ, todayJ, weekdaySat0, gregorianToJalali, jalaliToGregorian } from "../lib/jalali.js";
import { faDigits } from "../lib/format.js";

// انتخاب تاریخ شمسی با تقویم (کاربر روز/ماه/سال را انتخاب می‌کند، نه تایپ با «/»)
// value و onChange به شکل «1405/07/21»؛ خالی = "".
export default function DatePicker({ value, onChange, id, disabled, minYear = 1300, maxYear, placeholder = "انتخاب تاریخ", clearable = true, ariaLabel }) {
  const today = todayJ();
  const parsed = parseJ(value);
  const [open, setOpen] = useState(false);
  const [view, setView] = useState(() => (parsed ? [parsed[0], parsed[1]] : [today[0], today[1]]));
  const ref = useRef(null);
  const top = maxYear || lastPickYear();
  useEffect(() => {
    if (!open) return undefined;
    const p = parseJ(value);
    setView(p ? [p[0], p[1]] : [today[0], today[1]]);
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const [vy, vm] = view;
  const first = weekdaySat0(vy, vm, 1);
  const len = monthLength(vy, vm);
  const cells = [...Array(first).fill(null), ...Array.from({ length: len }, (_, i) => i + 1)];
  const pick = (d) => { onChange(fmtJ([vy, vm, d])); setOpen(false); };
  const shift = (n) => { let m = vm + n, y = vy; if (m < 1) { m = 12; y--; } if (m > 12) { m = 1; y++; } setView([y, m]); };
  const years = [];
  for (let y = top; y >= minYear; y--) years.push(y);
  return (
    // کلیک داخل تقویم نباید «label» دور فیلد را فعال کند (که تقویم را دوباره باز می‌کرد)
    <div className="dp" ref={ref} onClick={(e) => { if (e.target.closest(".dp-pop") && e.target.tagName !== "SELECT") e.preventDefault(); }}>
      <button type="button" id={id} className="input dp-input" disabled={disabled} aria-haspopup="dialog" aria-expanded={open} aria-label={ariaLabel}
        onClick={() => setOpen((o) => !o)}>
        <span className={parsed ? "" : "muted"}>{parsed ? `${faDigits(parsed[2])} ${MONTHS[parsed[1] - 1]} ${faDigits(parsed[0])}` : placeholder}</span>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 10h18M8 3v4M16 3v4" /></svg>
      </button>
      {open && (
        <div className="dp-pop" role="dialog" aria-label="تقویم">
          <div className="dp-head">
            <button type="button" className="btn sm" onClick={() => shift(-1)} aria-label="ماه قبل">›</button>
            <select className="select" value={vm} onChange={(e) => setView([vy, Number(e.target.value)])} aria-label="ماه">
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
            <select className="select" value={vy} onChange={(e) => setView([Number(e.target.value), vm])} aria-label="سال">
              {years.map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
            </select>
            <button type="button" className="btn sm" onClick={() => shift(1)} aria-label="ماه بعد">‹</button>
          </div>
          <div className="dp-grid">
            {["ش", "ی", "د", "س", "چ", "پ", "ج"].map((d) => <span key={d} className="dp-dow">{d}</span>)}
            {cells.map((d, i) => d === null ? <span key={`e${i}`} /> : (
              <button type="button" key={d} onClick={() => pick(d)}
                className={"dp-day" + (parsed && parsed[0] === vy && parsed[1] === vm && parsed[2] === d ? " sel" : "") + (today[0] === vy && today[1] === vm && today[2] === d ? " today" : "") + (i % 7 === 6 ? " fri" : "")}>
                {faDigits(d)}
              </button>
            ))}
          </div>
          <div className="dp-foot">
            <button type="button" className="btn sm" onClick={() => { onChange(fmtJ(today)); setOpen(false); }}>امروز</button>
            {clearable && value && <button type="button" className="btn sm" onClick={() => { onChange(""); setOpen(false); }}>پاک کردن</button>}
          </div>
        </div>
      )}
    </div>
  );
}

// تاریخ + ساعت شمسی برای «زمان اعلام نتایج» → خروجی ISO محلی (YYYY-MM-DDTHH:MM)
export function DateTimePicker({ value, onChange, id }) {
  const [date, setDate] = useState("");
  const [hour, setHour] = useState("10");
  const [minute, setMinute] = useState("00");
  useEffect(() => {
    if (!value) return;
    const [d, t = "10:00"] = value.split("T");
    const [y, m, dd] = d.split("-").map(Number);
    setDate(fmtJ(gregorianToJalali(y, m, dd)));
    setHour(t.slice(0, 2));
    setMinute(t.slice(3, 5));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const emit = (dj, h, mi) => {
    const p = parseJ(dj);
    if (!p) return onChange("");
    const [y, m, d] = jalaliToGregorian(...p);
    onChange(`${y}-${pad2(m)}-${pad2(d)}T${h}:${mi}`);
  };
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      <div style={{ flex: "1 1 180px" }}><DatePicker id={id} value={date} onChange={(v) => { setDate(v); emit(v, hour, minute); }} /></div>
      <span className="muted">ساعت</span>
      <select className="select" style={{ width: 80 }} value={minute} aria-label="دقیقه" onChange={(e) => { setMinute(e.target.value); emit(date, hour, e.target.value); }}>
        {["00", "15", "30", "45"].map((m) => <option key={m} value={m}>{faDigits(m)}</option>)}
      </select>
      <span>:</span>
      <select className="select" style={{ width: 80 }} value={hour} aria-label="ساعت" onChange={(e) => { setHour(e.target.value); emit(date, e.target.value, minute); }}>
        {Array.from({ length: 24 }, (_, i) => pad2(i)).map((h) => <option key={h} value={h}>{faDigits(h)}</option>)}
      </select>
    </div>
  );
}

// D-208: انتخاب سال (به‌جای تایپ)؛ مقدار قدیمیِ بیرون از محدوده هم در فهرست می‌ماند
export function YearSelect({ value, onChange, min = 1390, ...rest }) {
  const v = Number(value) || "";
  const years = yearRange(min);
  if (v && !years.includes(v)) years.push(v);
  return (
    <select className="select" value={v} onChange={(e) => onChange(e.target.value)} {...rest}>
      {!v && <option value="">— سال —</option>}
      {years.map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
    </select>
  );
}

// D-208: یک ستون چرخان؛ با چرخ ماوس، کشیدن، کلیک یا کلیدهای بالا/پایین
const WHEEL_H = 38;
function Wheel({ values, value, onChange, label }) {
  const ref = useRef(null);
  const idx = Math.max(0, values.indexOf(value));
  const st = useRef({});
  st.current = { idx, values, onChange };
  const timer = useRef(0);
  const go = (i) => { const s = st.current; const n = Math.min(s.values.length - 1, Math.max(0, i)); if (n !== s.idx) s.onChange(s.values[n]); };
  useEffect(() => { const el = ref.current; if (el && Math.round(el.scrollTop / WHEEL_H) !== idx) el.scrollTop = idx * WHEEL_H; }, [idx]);
  useEffect(() => {
    const el = ref.current;
    const onWheel = (e) => { e.preventDefault(); go(st.current.idx + Math.sign(e.deltaY)); }; // هر دندانه = یک خانه
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => { el.removeEventListener("wheel", onWheel); clearTimeout(timer.current); };
  }, []);
  return (
    <div ref={ref} className="tw-col" role="spinbutton" tabIndex={0} aria-label={label} aria-valuenow={Number(value)} aria-valuetext={faDigits(value)}
      aria-valuemin={Number(values[0])} aria-valuemax={Number(values[values.length - 1])}
      onScroll={(e) => { const el = e.currentTarget; clearTimeout(timer.current); timer.current = setTimeout(() => go(Math.round(el.scrollTop / WHEEL_H)), 90); }}
      onKeyDown={(e) => { const d = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (d) { e.preventDefault(); go(idx + d); } }}>
      {values.map((v) => <div key={v} className={"tw-item" + (v === value ? " sel" : "")} onClick={() => go(values.indexOf(v))}>{faDigits(v)}</div>)}
    </div>
  );
}

const HOURS = Array.from({ length: 24 }, (_, i) => pad2(i));
const MINUTES = Array.from({ length: 12 }, (_, i) => pad2(i * 5));
// D-208: انتخاب ساعت با چرخ‌دنده ← «10:30»؛ خالی = ""
export function TimePicker({ value, onChange, ariaLabel = "انتخاب ساعت" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const [h, m] = (value || "08:00").split(":");
  const minutes = MINUTES.includes(m) ? MINUTES : [...MINUTES, m].sort();
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc, true);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc, true); };
  }, [open]);
  return (
    <div ref={ref} style={{ position: "relative" }} onClick={(e) => { if (!e.target.closest(".dp-input")) e.preventDefault(); }}>
      <button type="button" className="input dp-input" aria-label={ariaLabel} aria-expanded={open} onClick={() => { if (!open && !value) onChange("08:00"); setOpen(!open); }}>
        <span className={value ? "" : "muted"}>{value ? faDigits(value) : "انتخاب ساعت"}</span><span aria-hidden="true">🕒</span>
      </button>
      {open && (
        <div className="dp-pop tw-pop">
          <div className="tw-heads"><span>ساعت</span><span>دقیقه</span></div>
          <div className="tw-cols">
            <Wheel label="ساعت" values={HOURS} value={h} onChange={(v) => onChange(`${v}:${m}`)} />
            <span className="tw-colon">:</span>
            <Wheel label="دقیقه" values={minutes} value={m} onChange={(v) => onChange(`${h}:${v}`)} />
          </div>
          <div className="dp-foot">
            <button type="button" className="btn sm primary" onClick={() => setOpen(false)}>تأیید</button>
            <button type="button" className="btn sm" onClick={() => { onChange(""); setOpen(false); }}>بدون ساعت</button>
          </div>
        </div>
      )}
    </div>
  );
}

// «ماه و سال» (مثلاً تاریخ اخذ دیپلم) → «1399/04»
export function MonthYearPicker({ value, onChange, minYear = 1350 }) {
  const [y, m] = String(value || "").split("/");
  const top = todayJ()[0]; // پیش‌فرض وقتی فقط ماه انتخاب شود
  const years = yearRange(minYear);
  return (
    <div style={{ display: "flex", gap: 8 }}>
      <select className="select" value={m || ""} aria-label="ماه" onChange={(e) => onChange(e.target.value ? `${y || top}/${e.target.value}` : "")}>
        <option value="">ماه</option>{MONTHS.map((mm, i) => <option key={mm} value={pad2(i + 1)}>{mm}</option>)}
      </select>
      <select className="select" value={y || ""} aria-label="سال" onChange={(e) => onChange(e.target.value ? `${e.target.value}/${m || "01"}` : "")}>
        <option value="">سال</option>{years.map((k) => <option key={k} value={k}>{faDigits(k)}</option>)}
      </select>
    </div>
  );
}
