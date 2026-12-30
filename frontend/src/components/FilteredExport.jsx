import { useEffect, useMemo, useState } from "react";
import Icon from "./Icon.jsx";
import { ErrorBox, Field } from "./ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { faDigits } from "../lib/format.js";

// D-150: خروجی اکسل فیلترشده‌ی «سنجش» و «در حال خدمت» — هفت ستون، تیتر ادغام‌شده، جمع دانشجویان در انتها
const GROUPS = [
  ["levels", "مقطع"],
  ["systems", "نظام آموزشی"],
  ["universities", "دانشگاه"],
  ["majors", "رشته"],
  ["terms", "ورودی"],
  ["years", "سال"],
  ["results", "قبولی / مردودی"],
];
const EMPTY = Object.fromEntries(GROUPS.map(([k]) => [k, []]));

function autoTitle(source, periodTitle, f) {
  const base = source === "sanjesh" ? `لیست ${periodTitle || "سنجش"}` : "لیست دانشجویان در حال خدمت";
  const parts = [];
  if (f.results.length === 1) parts.push(f.results[0] === "قبول" ? "قبول‌شدگان" : f.results[0] === "مردود" ? "مردودی‌ها" : "بدون نتیجه");
  ["levels", "systems", "universities", "majors"].forEach((k) => { if (f[k].length && f[k].length <= 2) parts.push(f[k].join(" و ")); });
  if (f.terms.length === 1 || f.years.length === 1) parts.push(`ورودی ${f.terms.length === 1 ? f.terms[0] : ""} ${f.years.length === 1 ? f.years[0] : ""}`.replace(/\s+/g, " ").trim());
  return faDigits(parts.length ? `${base} — ${parts.join("، ")}` : base);
}

export default function FilteredExport({ periods }) {
  const [source, setSource] = useState("services");
  const [pid, setPid] = useState("");
  const [f, setF] = useState(EMPTY);
  const [title, setTitle] = useState("");
  const [titleEdited, setTitleEdited] = useState(false);
  const [sjIds, setSjIds] = useState(false); // D-180: شماره پرونده و پیگیری سنجش (فقط لیست سنجش)
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const periodId = pid || periods[0]?.id || "";
  const params = useMemo(() => {
    const p = { source, ...Object.fromEntries(GROUPS.map(([k]) => [k, f[k].join("|")])) };
    if (source === "sanjesh") p.period_id = periodId;
    return p;
  }, [source, periodId, f]);
  const ready = source === "services" || !!periodId;
  const opts = useApi(() => (ready ? api.get("/reports/filtered/options", params) : Promise.resolve(null)), [JSON.stringify(params), ready]);
  // گزینه‌ها با تعدادِ کل منبع؛ آخرین گزینه‌های رسیده را نگه می‌داریم تا هنگام بارگذاری چیپ‌ها نپرند
  const [options, setOptions] = useState(null);
  useEffect(() => { if (opts.data) setOptions(opts.data.options); }, [opts.data]);
  const periodTitle = periods.find((p) => String(p.id) === String(periodId))?.title;
  const suggested = autoTitle(source, periodTitle, f);
  useEffect(() => { if (!titleEdited) setTitle(suggested); }, [suggested, titleEdited]);

  const reset = (src) => { setF(EMPTY); setOptions(null); setTitleEdited(false); if (src) setSource(src); };
  const toggle = (k, v) => setF((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }));
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.download("/reports/filtered.xlsx", { ...params, title, ...(source === "sanjesh" && sjIds ? { sanjesh_ids: "true" } : {}) });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const count = opts.data?.count;
  const groups = GROUPS.filter(([k]) => (source === "sanjesh" || k !== "results") && (options?.[k] || []).length);

  return (
    <section className="card">
      <h2>خروجی فیلترشده (سنجش و در حال خدمت)</h2>
      <p className="muted" style={{ margin: 0 }}>
        فیلترها را انتخاب کنید و اکسل بگیرید. ستون‌ها: نام و نام خانوادگی، شماره ملی، شماره دانشجویی، شماره تماس، دانشگاه (در سنجش: دانشگاه قبولی)، رشته، مقطع، سال و نیم‌سال ورود؛
        تیتر بالای جدول و جمع دانشجویان در انتها. در هر گروه چند گزینه = «یا»؛ گروه انتخاب‌نشده = همه.
      </p>
      <ErrorBox error={error || opts.error} />
      <div className="form-grid">
        <Field label="منبع" group>
          <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
            <label className="check" style={{ margin: 0 }}><input type="radio" name="fsrc" checked={source === "services"} onChange={() => reset("services")} />پرونده‌های در حال خدمت</label>
            <label className="check" style={{ margin: 0 }}><input type="radio" name="fsrc" checked={source === "sanjesh"} onChange={() => reset("sanjesh")} />لیست سنجش</label>
          </div>
        </Field>
        {source === "sanjesh" && (
          <Field label="دوره‌ی سنجش">
            <select className="select" value={periodId} onChange={(e) => { reset(); setPid(e.target.value); }}>
              {periods.map((p) => <option key={p.id} value={p.id}>{faDigits(p.title)}</option>)}
            </select>
          </Field>
        )}
      </div>
      {source === "sanjesh" && !periods.length ? <p className="muted">هنوز دوره‌ی سنجشی نیست.</p> : (
        <div style={{ display: "grid", gap: 10 }}>
          {groups.map(([k, label]) => (
            <div key={k} style={{ display: "grid", gridTemplateColumns: "120px 1fr", gap: 8, alignItems: "start" }}>
              <strong style={{ fontSize: 13, paddingTop: 8 }}>{label}{f[k].length ? <button type="button" style={{ marginInlineStart: 6, fontSize: 12, border: 0, background: "none", color: "var(--blue)", cursor: "pointer", padding: 0 }} onClick={() => setF({ ...f, [k]: [] })}>(همه)</button> : null}</strong>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", maxHeight: 132, overflowY: "auto" }}>
                {options[k].map((o) => (
                  <button key={o.value} type="button" className={`chip${k === "results" && o.value === "مردود" ? " red" : ""}`} style={{ minHeight: 32, padding: "0 10px" }}
                    aria-pressed={f[k].includes(o.value)} onClick={() => toggle(k, o.value)}>
                    {faDigits(o.value)}<span className="chip-n">{faDigits(o.count)}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
      <Field label="تیتر بالای جدول" hint="خودکار از فیلترها ساخته می‌شود؛ می‌توانید تغییرش دهید">
        <div style={{ display: "flex", gap: 8 }}>
          <input className="input" style={{ flex: 1 }} value={title} onChange={(e) => { setTitle(e.target.value); setTitleEdited(true); }} />
          {titleEdited && <button className="btn outline" type="button" onClick={() => setTitleEdited(false)}>تیتر خودکار</button>}
        </div>
      </Field>
      {source === "sanjesh" && (
        <label className="check" style={{ margin: 0 }}>
          <input type="checkbox" checked={sjIds} onChange={(e) => setSjIds(e.target.checked)} />
          شماره پرونده و شماره پیگیری سنجش هم در خروجی بیاید (دو ستون آخر)
        </label>
      )}
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <button className="btn primary" onClick={run} disabled={busy || !ready || !count}>
          <Icon name="download" size={16} />{busy ? "در حال ساخت…" : "دانلود اکسل"}
        </button>
        {count != null && <span className={count ? "badge blue" : "badge gray"}>{faDigits(count)} نفر از {faDigits(opts.data.total)} در خروجی</span>}
      </div>
    </section>
  );
}
