import { useState } from "react";
import { Field } from "./ui.jsx";
import { DEGREES, DEGREE_ORDER, degKey, degValue, latestDegree, missingFields, requiredDegrees } from "../lib/education.js";
import DatePicker, { MonthYearPicker } from "./DatePicker.jsx";
import { todayJ } from "../lib/jalali.js";
import { DIPLOMA_FIELDS, DIPLOMA_SYSTEMS, EDU_GROUPS, QUOTAS, toEnDigits } from "../lib/format.js";

// ---------------------------------------------------------------- سری و سریال شناسنامه (۳ باکس)
// ذخیره به شکل «32 د 123456»: دو رقم سری، یک حرف، شش رقم سریال
// D-199: شناسنامه‌ی المثنی: سری به حروف (یک، دو، … دوازده…) + شش رقم سریال ← «المثنی دوازده 123456»
const LETTERS = ["الف", "ب", "پ", "ت", "ث", "ج", "چ", "ح", "خ", "د", "ذ", "ر", "ز", "ژ", "س", "ش", "ص", "ض", "ط", "ظ", "ع", "غ", "ف", "ق", "ک", "گ", "ل", "م", "ن", "و", "ه", "ی"];
export const DUP_WORDS = ["یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه", "ده", "یازده", "دوازده", "سیزده", "چهارده",
  "پانزده", "شانزده", "هفده", "هجده", "نوزده", "بیست", "بیست و یک", "بیست و دو", "بیست و سه", "بیست و چهار", "بیست و پنج",
  "بیست و شش", "بیست و هفت", "بیست و هشت", "بیست و نه", "سی"];
const DUP = "المثنی";

const FULL = /^(\d{2})\s*[-/]?\s*([آ-ی]{1,3})\s*[-/]?\s*(\d{6})$/;
const DUP_FULL = /^المثنی\s+([آ-ی][آ-ی ]*?)\s+(\d{6})$/;

export function parseIdSeries(v) {
  const s = toEnDigits(v || "").trim();
  if (!s) return { a: "", l: "", b: "", legacy: "", dup: false, w: "" };
  if (s.startsWith(DUP)) {  // المثنی (کامل یا نیمه‌کاره‌ی همین فرم)
    const m = s.match(DUP_FULL);
    if (m) return { a: "", l: "", b: m[2], legacy: "", dup: true, w: m[1] };
    const rest = s.slice(DUP.length).trim();
    const d = (rest.match(/(\d{0,6})$/) || ["", ""])[1];
    return { a: "", l: "", b: d, legacy: "", dup: true, w: rest.slice(0, rest.length - d.length).trim() };
  }
  const m = s.match(FULL);
  if (m) return { a: m[1], l: m[2], b: m[3], legacy: "", dup: false, w: "" };
  // مقدار نیمه‌کاره‌ی همین فرم (مثل «32 د 123») — بخش‌ها با فاصله جدا شده‌اند
  const parts = String(v).split(" ");
  if (parts.length === 3 && /^\d{0,2}$/.test(toEnDigits(parts[0])) && /^[آ-ی]{0,3}$/.test(parts[1]) && /^\d{0,6}$/.test(toEnDigits(parts[2])))
    return { a: toEnDigits(parts[0]), l: parts[1], b: toEnDigits(parts[2]), legacy: "", dup: false, w: "" };
  return { a: "", l: "", b: "", legacy: s, dup: false, w: "" };
}

export function formatIdSeries({ a, l, b, dup, w }) {
  if (dup) return [DUP, w || "", b || ""].join(" ").replace(/\s+$/, w || b ? "" : " ");
  if (!a && !l && !b) return "";
  return [a || "", l || "", b || ""].join(" ");
}

export function IdSeriesInput({ value, onChange, disabled }) {
  const p = parseIdSeries(value);
  const set = (k, v) => onChange(formatIdSeries({ ...p, legacy: "", [k]: v }));
  const digits = (s, n) => toEnDigits(s).replace(/\D/g, "").slice(0, n);
  const toggleDup = (on) => onChange(on ? `${DUP} ` : "");
  const serial = (
    <input className="input num" style={{ flex: "4 1 0" }} inputMode="numeric" maxLength={6} placeholder="۱۲۳۴۵۶" aria-label="سریال (شش رقم)"
      disabled={disabled} value={p.b} onChange={(e) => set("b", digits(e.target.value, 6))} />
  );
  return (
    <div>
      <div className="idseries" role="group" aria-label="سری و سریال شناسنامه">
        {p.dup ? (
          <select className="select" style={{ flex: "5 1 0" }} aria-label="سری المثنی (به حروف)" disabled={disabled} value={p.w}
            onChange={(e) => set("w", e.target.value)}>
            <option value="">سری (به حروف)</option>
            {DUP_WORDS.map((x) => <option key={x}>{x}</option>)}
            {p.w && !DUP_WORDS.includes(p.w) && <option>{p.w}</option>}
          </select>
        ) : (
          <>
            <input className="input num" style={{ flex: "2 1 0" }} inputMode="numeric" maxLength={2} placeholder="۳۲" aria-label="سری (دو رقم)"
              disabled={disabled} value={p.a} onChange={(e) => set("a", digits(e.target.value, 2))} />
            <select className="select" style={{ flex: "3 1 0" }} aria-label="حرف سری" disabled={disabled} value={p.l} onChange={(e) => set("l", e.target.value)}>
              <option value="">حرف</option>
              {LETTERS.map((x) => <option key={x}>{x}</option>)}
              {p.l && !LETTERS.includes(p.l) && <option>{p.l}</option>}
            </select>
          </>
        )}
        {serial}
      </div>
      <label className="check" style={{ margin: "4px 0 0", fontSize: 13 }}>
        <input type="checkbox" checked={p.dup} disabled={disabled} onChange={(e) => toggleDup(e.target.checked)} />
        شناسنامه‌ی المثنی (سری به حروف، مثل «دوازده»)
      </label>
      {p.legacy && <span className="hint">مقدار قبلی «{p.legacy}» — لطفاً در باکس‌ها دوباره وارد کنید.</span>}
    </div>
  );
}

// original: مقدار ذخیره‌شده‌ی قبلی؛ اگر دست نخورده باشد (حتی با شکل قدیمی) مانع ذخیره نیست
export const idSeriesError = (v, original) => {
  if (!v || v === original) return null;
  const t = toEnDigits(v).trim();
  if (FULL.test(t)) return null;
  if (t.startsWith(DUP)) return DUP_FULL.test(t) ? null : "المثنی: سری به حروف را انتخاب و ۶ رقم سریال را وارد کنید";
  return "سری: ۲ رقم + یک حرف + ۶ رقم (مثل ۳۲ د ۱۲۳۴۵۶)";
};

// ---------------------------------------------------------------- شماره قرارداد
// شماره‌ی قرارداد «شمارنده/مقطع/ورودی/سال» راست‌به‌چپ خوانده می‌شود (مثل Word):
// شمارنده سمت راست، سال سمت چپ.
export function ContractNo({ value }) {
  if (!value) return null;
  return <span className="ltr" style={{ unicodeBidi: "isolate" }}>{String(value).split("/").reverse().join("/")}</span>;
}

// ---------------------------------------------------------------- سوابق تحصیلی (D-90، هم‌شکل تقاضانامه‌ی سنجش)
const Radio = ({ name, options, value, onChange, disabled }) => (
  <div className="chips" role="radiogroup" style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
    {options.map((o) => (
      <label key={o} className="check" style={{ margin: 0 }}>
        <input type="radio" name={name} checked={value === o} disabled={disabled} onChange={() => onChange(o)} />{o}
      </label>
    ))}
  </div>
);

// D-204: سوابق تحصیلی — یک کارت برای هر مدرک؛ مدرکِ لازم برای مرحله‌ی فعلی (stage) باز است و کسری‌اش نشان داده می‌شود
const LEVEL_NAME = { "01": "دیپلم", "07": "مهارت", "02": "کاردانی", "03": "کارشناسی ناپیوسته", "04": "کارشناسی ارشد", "05": "کاردانی", "06": "کارشناسی پیوسته" };
const gpaClean = (x) => toEnDigits(x).replace(/[^\d.]/g, "").slice(0, 5);

function DegreeCard({ deg, v, set, disabled, need, stage, onClose }) {
  const meta = DEGREES[deg];
  const miss = need ? missingFields(v, deg) : [];
  const k = (f) => degKey(deg, f);
  const input = (f, extra = {}) => (
    <input disabled={disabled} value={v[k(f)] || ""} onChange={(e) => set(k(f), extra.gpa ? gpaClean(e.target.value) : e.target.value)}
      {...(extra.gpa ? { inputMode: "decimal", placeholder: "۱۷٫۵۰" } : {})} className={extra.gpa ? "input num" : "input"} />
  );
  return (
    <fieldset className="card" style={{ padding: 12, margin: 0, border: need ? "1px solid var(--blue)" : "1px solid var(--line)" }}>
      <legend style={{ padding: "0 6px", fontWeight: 700 }}>
        {meta.label}
        {need && <span className="badge blue" style={{ marginInlineStart: 6, fontSize: 11 }}>لازم برای {LEVEL_NAME[stage] || ""}</span>}
        {miss.length > 0 && <span className="badge red" style={{ marginInlineStart: 6, fontSize: 11 }}>کسری: {miss.join("، ")}</span>}
        {/* D-205: کارتی که اشتباهی باز شده (و لازم نیست) بسته می‌شود؛ اگر چیزی در آن نوشته شده، اول پرسیده می‌شود */}
        {onClose && !disabled && <button type="button" className="btn sm ghost-danger" style={{ marginInlineStart: 6, padding: "0 6px" }}
          title={`بستن سوابق ${meta.label}`} aria-label={`بستن سوابق ${meta.label}`} onClick={onClose}>✕</button>}
      </legend>
      <div className="form-grid">
        {deg === "bsc" && (
          <Field label="نوع کارشناسی" group>
            <Radio name="bsc_type" options={["پیوسته", "ناپیوسته"]} value={v.bsc_type} disabled={disabled} onChange={(x) => set("bsc_type", x)} />
          </Field>
        )}
        {deg === "diploma" ? (
          <Field label="رشته‌ی دیپلم">
            <select className="select" disabled={disabled} value={v.diploma_field || ""} onChange={(e) => set("diploma_field", e.target.value)}>
              <option value="">—</option>{DIPLOMA_FIELDS.map((x) => <option key={x}>{x}</option>)}
              {v.diploma_field && !DIPLOMA_FIELDS.includes(v.diploma_field) && <option>{v.diploma_field}</option>}
            </select>
          </Field>
        ) : deg !== "sikl" && <Field label={`رشته‌ی ${meta.label}`}>{input("major")}</Field>}
        <Field label={`تاریخ اخذ ${meta.label} (ماه و سال)`}><MonthYearPicker value={v[k("date")] || ""} onChange={(x) => set(k("date"), x)} /></Field>
        <Field label={`معدل کل ${meta.label}`}>{input("gpa", { gpa: true })}</Field>
        <Field label={deg === "sikl" || deg === "diploma" ? "محل اخذ (مدرسه)" : "محل اخذ (دانشگاه)"}>{input("place")}</Field>
        {deg === "kardani" && <Field label="کد و عنوان مدرک کاردانی">{input("code")}</Field>}
        {deg === "diploma" && (
          <>
            <Field label="نظام آموزشی دیپلم">
              <select className="select" disabled={disabled} value={v.diploma_system || ""} onChange={(e) => set("diploma_system", e.target.value)}>
                <option value="">—</option>{DIPLOMA_SYSTEMS.map((x) => <option key={x}>{x}</option>)}
              </select>
            </Field>
            <Field label="کد دیپلم"><input className="input num" disabled={disabled} value={v.diploma_code || ""} onChange={(e) => set("diploma_code", toEnDigits(e.target.value))} /></Field>
          </>
        )}
      </div>
    </fieldset>
  );
}

export function EducationFields({ value, onChange, disabled, stage }) {
  const v = value || {};
  const set = (k, x) => onChange({ ...v, [k]: x });
  const pr = [...(v.priorities || []), "", "", "", ""].slice(0, 4);
  const need = stage ? requiredDegrees(stage, v) : [];
  const [opened, setOpened] = useState([]);
  const filled = (d) => DEGREES[d].fields.some(([f]) => degValue(v, d, f));
  const shown = DEGREE_ORDER.filter((d) => need.includes(d) || filled(d) || opened.includes(d) || (!stage && d === "diploma"));
  const hidden = DEGREE_ORDER.filter((d) => !shown.includes(d));
  const last = latestDegree(v);
  const close = (d) => {
    setOpened(opened.filter((x) => x !== d));
    if (!filled(d)) return;
    if (!window.confirm(`سوابق ${DEGREES[d].label} پاک شود؟ (با «ذخیره» پاک می‌شود)`)) { setOpened([...opened.filter((x) => x !== d), d]); return; }
    const n = { ...v };
    DEGREES[d].fields.forEach(([, key]) => { delete n[key]; });
    if (d === "diploma") { delete n.diploma_system; delete n.diploma_code; }
    onChange(n);
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {shown.map((d) => <DegreeCard key={d} deg={d} v={v} set={set} disabled={disabled} need={need.includes(d)} stage={stage}
        onClose={need.includes(d) || (!stage && d === "diploma") ? null : () => close(d)} />)}
      {!disabled && hidden.length > 0 && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {hidden.map((d) => <button key={d} type="button" className="btn sm outline" onClick={() => setOpened([...opened, d])}>+ سوابق {DEGREES[d].label}</button>)}
        </div>
      )}
      {(v.last_degree || v.last_major || v.last_place || v.last_date) && (
        <div className="muted" style={{ fontSize: 12 }}>
          ثبت قبلی «آخرین مدرک»: {[v.last_degree, v.last_major, v.last_place, v.last_date].filter(Boolean).join(" · ")}
        </div>
      )}
      <div className="form-grid">
        <Field label="آخرین مدرک تحصیلی" hint="خودکار از مدرک‌های بالا"><input className="input" disabled value={last} readOnly /></Field>
        <Field label="گروه آموزشی">
          <select className="select" disabled={disabled} value={v.edu_group || ""} onChange={(e) => set("edu_group", e.target.value)}>
            <option value="">—</option>{EDU_GROUPS.map((x) => <option key={x}>{x}</option>)}
          </select>
        </Field>
        <Field label="وضعیت اشتغال" group>
          <Radio name="employment" options={["آزاد", "شاغل"]} value={v.employment} disabled={disabled} onChange={(x) => set("employment", x)} />
        </Field>
        {v.employment === "شاغل" && (
          <Field label="کد اشتغال"><input className="input num" disabled={disabled} value={v.employment_code || ""} onChange={(e) => set("employment_code", toEnDigits(e.target.value))} /></Field>
        )}
        {pr.map((x, i) => (
          <Field key={i} label={`رشته‌ی انتخابی ${["اول", "دوم", "سوم", "چهارم"][i]}`}>
            <input className="input" disabled={disabled} value={x} onChange={(e) => { const n = [...pr]; n[i] = e.target.value; set("priorities", n); }} />
          </Field>
        ))}
      </div>
    </div>
  );
}

// شکل نهایی برای ذخیره: «32 د 123456»
export const normIdSeries = (v) => {
  const m = toEnDigits(v || "").trim().match(FULL);
  return m ? `${m[1]} ${m[2]} ${m[3]}` : (v || "").trim();
};

// پاک‌سازی education_info قبل از ذخیره (کلیدهای خالی حذف)
export function cleanEducation(v) {
  if (!v) return null;
  const out = {};
  Object.entries(v).forEach(([k, x]) => {
    if (Array.isArray(x)) { const a = x.map((s) => (s || "").trim()).filter(Boolean); if (a.length) out[k] = a; }
    else if (x !== undefined && x !== null && String(x).trim() !== "") out[k] = String(x).trim();
  });
  if (out.employment !== "شاغل") delete out.employment_code;
  return Object.keys(out).length ? out : null;
}

// ورودی هر فیلد شخص: تاریخ با تقویم، سری شناسنامه سه‌باکسی، سهمیه از فهرست سنجش، بقیه متن
export function PersonInput({ k, value, onChange, disabled, ph }) {
  if (k === "birth_date") return <DatePicker value={value || ""} onChange={onChange} disabled={disabled} maxYear={todayJ()[0]} placeholder="انتخاب روز، ماه و سال" />;
  if (k === "id_series") return <IdSeriesInput value={value || ""} onChange={onChange} disabled={disabled} />;
  if (k === "quota") return (
    <select className="select" value={value || ""} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      <option value="">—</option>{QUOTAS.map((q) => <option key={q}>{q}</option>)}
      {value && !QUOTAS.includes(value) && <option>{value}</option>}
    </select>
  );
  return <input className="input" value={value || ""} placeholder={ph} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
}
