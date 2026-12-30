import { useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { Empty, ErrorBox, Loading, Modal } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { isAdmin, useSession } from "../lib/session.jsx";
import { faDigits, faNum } from "../lib/format.js";

// D-165: صفحه‌ی «اصلاح داده» — هر کمبود یا ناهمخوانی یک بار و در یک جا؛ هدف: رساندن شمارنده‌ها به صفر
const SECTIONS = [
  { key: "duplicates", title: "یک نفر با دو ثبت (احتمالی)", hint: "هم‌نام‌هایی که احتمالاً یک نفرند. اگر یک نفرند «ادغام» بزنید؛ اگر دو نفرند کاری لازم نیست." },
  { key: "temp_nid", title: "کد ملی موقت", hint: "کد ملی واقعی را از مدرک بگیرید و در «اطلاعات فردی» ثبت کنید." },
  { key: "no_contract", title: "منتظر تعیین قرارداد و کد", hint: "بیشتر ورودی‌های ۱۴۰۲ و ۱۴۰۳. نوع قرارداد را از روی قرارداد کاغذی تعیین کنید، بعد «صدور کد موسسه»." },
  { key: "code_level", title: "مقطع داخل کد با پرونده نمی‌خواند", hint: "یا کد اشتباه است («اصلاح کد») یا نوع قرارداد («تغییر نوع قرارداد»)." },
  { key: "invalid_nid", title: "کد ملی نامعتبر", hint: "رقم کنترل کد ملی جور نیست؛ احتمالاً غلط تایپی است." },
  { key: "no_advisor", title: "بدون کارشناس جذب", hint: "در خلاصه‌ی پرونده کارشناس جذب را تعیین کنید." },
  { key: "edu_missing", title: "سوابق تحصیلی ناقص", hint: "مدرک قبلیِ لازم برای مرحله‌ی فعلی (سیکل، دیپلم، کاردانی یا کارشناسی) کامل نیست؛ در «اطلاعات فردی ← سوابق تحصیلی» پر کنید." },
  { key: "no_phone", title: "بدون شماره‌ی همراه", hint: "شماره را در «اطلاعات فردی» ثبت کنید." },
];
const VERIFIED = [["code", "کد موسسه"], ["contract", "نوع قرارداد"], ["nid", "کد ملی"]];
const STATUS = { SANJESH: "در سنجش", ACTIVE: "خدمات", GRADUATED: "فارغ‌التحصیل", CANCELLED: "کنسل", DORMANT: "راکد" };

function MergeModal({ pair, onClose, onDone }) {
  const temp = (n) => (n || "").startsWith("TMP");
  const [keep, setKeep] = useState(temp(pair.a.national_id) && !temp(pair.b.national_id) ? pair.b.national_id : pair.a.national_id);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.post("/people/merge", { nids: [pair.a.national_id, pair.b.national_id], keep_nid: keep }); onDone(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Modal title="ادغام دو ثبت یک نفر" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy} onClick={save}>{busy ? "در حال ادغام…" : "ادغام"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>پرونده‌ها، سنجش‌ها و مدارک هر دو ثبت زیر یک نفر جمع می‌شوند و خانه‌های خالی از ثبت دیگر پر می‌شوند. کدام کد ملی بماند؟</p>
      <ErrorBox error={error} />
      {[pair.a, pair.b].map((p) => (
        <label key={p.person_id} className="card" style={{ flexDirection: "row", alignItems: "center", gap: 10, padding: 12, cursor: "pointer" }}>
          <input type="radio" name="keep" checked={keep === p.national_id} onChange={() => setKeep(p.national_id)} />
          <span style={{ flex: 1 }}><strong>{p.name}</strong> <span className="ltr muted">{faDigits(p.national_id)}</span> {temp(p.national_id) && <span className="badge yellow">موقت</span>}</span>
        </label>
      ))}
    </Modal>
  );
}

export default function DataQuality() {
  const { user, users } = useSession();
  const [pick, setPick] = useState(new Set());
  const [adv, setAdv] = useState("");
  const [bulk, setBulk] = useState(null);
  const q = useApi(() => api.get("/data-quality"), []);
  const [open, setOpen] = useState(null);
  const [year, setYear] = useState("");
  const [merge, setMerge] = useState(null);
  const [distErr, setDistErr] = useState(null);
  // D-202: «دو نفر جدا هستند» — این جفت از فهرست تکراری‌ها بیرون می‌رود
  const markDistinct = async (r) => {
    if (!window.confirm(`«${r.a.name}» (${faDigits(r.a.national_id)}) و «${r.b.name}» (${faDigits(r.b.national_id)}) دو نفر جدا هستند؟`)) return;
    setDistErr(null);
    try { await api.post("/people/distinct", { nids: [r.a.national_id, r.b.national_id] }); q.reload(); } catch (e) { setDistErr(e); }
  };
  // پرونده‌هایی که از اکسل با «کارشناس نامعلوم» آمده‌اند: تعیین کارشناس جذب برای چند پرونده با هم
  const assign = async () => {
    const ids = [...pick];
    setBulk({ done: 0, total: ids.length, errors: [] });
    const errors = [];
    for (let i = 0; i < ids.length; i++) {
      try { await api.patch(`/cases/${ids[i]}`, { advisor_id: Number(adv) }); } catch (e) { errors.push(`${ids[i]}: ${e.message}`); }
      setBulk({ done: i + 1, total: ids.length, errors });
    }
    setPick(new Set());
    q.reload();
  };
  if (q.loading && !q.data) return <Loading />;
  const d = q.data;
  const admin = isAdmin(user);
  const section = SECTIONS.find((s) => s.key === open);
  let rows = d && open ? d.sections[open] || [] : [];
  const years = open === "no_contract" ? [...new Set(rows.map((r) => r.year).filter(Boolean))].sort() : [];
  if (open === "no_contract" && year) rows = rows.filter((r) => String(r.year) === year);

  return (
    <>
      <div style={{ display: "flex", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
        <h1 style={{ margin: 0 }}>اصلاح داده</h1>
        {d && <span className="muted">{d.total ? `${faNum(d.total)} مورد مانده` : "همه‌چیز درست است"}</span>}
        <button className="btn sm outline" style={{ marginInlineStart: "auto" }} onClick={q.reload} disabled={q.loading}>به‌روزرسانی</button>
      </div>
      <ErrorBox error={q.error} />
      {d && <>
        <section className="card" aria-label="درصد تأییدشده">
          <h2 style={{ margin: 0, fontSize: 16 }}>تأییدشده از روی مدرک اصلی</h2>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>چیزی که مدیر یا دسترسی کل از روی مدرک «تأیید» کرده، دیگر با همگام‌سازی اکسل یا فایل حسابداری عوض نمی‌شود. دکمه‌ی «تأیید» بالای هر پرونده است.</p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            {VERIFIED.map(([k, l]) => {
              const [n, t] = d.verified[k] || [0, 0];
              const pct = t ? Math.round((n * 100) / t) : 0;
              return (
                <div key={k}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}><span>{l}</span><span className="muted">{faNum(n)} از {faNum(t)} ({faDigits(pct)}٪)</span></div>
                  <div style={{ height: 8, background: "var(--line)", borderRadius: 4, marginTop: 4 }} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={l}>
                    <div style={{ width: `${pct}%`, height: "100%", background: "var(--green)", borderRadius: 4 }} />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 12 }}>
          {SECTIONS.map((s) => {
            const n = d.counts[s.key] || 0;
            return (
              <button key={s.key} className="card" aria-pressed={open === s.key} onClick={() => { setOpen(open === s.key ? null : s.key); setYear(""); setPick(new Set()); setBulk(null); }}
                style={{ textAlign: "start", cursor: "pointer", padding: 16, gap: 4, outline: open === s.key ? "2px solid var(--blue)" : "none" }}>
                <span style={{ fontSize: 28, fontWeight: 800, color: n ? "var(--ink)" : "var(--green)" }}>{n ? faNum(n) : <Icon name="checkCircle" />}</span>
                <span style={{ fontWeight: 600 }}>{s.title}</span>
              </button>
            );
          })}
        </div>

        {section && (
          <section className="card">
            <div className="card-head"><h2>{section.title}</h2>
              {years.length > 1 && <select className="select" style={{ width: "auto" }} value={year} onChange={(e) => setYear(e.target.value)} aria-label="سال ورودی">
                <option value="">همه‌ی سال‌ها</option>{years.map((y) => <option key={y} value={y}>ورودی {faDigits(y)}</option>)}</select>}</div>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>{section.hint}</p>
            {open === "no_advisor" && admin && rows.length > 0 && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <span style={{ fontSize: 13 }}>{faNum(pick.size)} پرونده انتخاب شده</span>
                <button className="btn sm outline" onClick={() => setPick(new Set(rows.map((r) => r.case_id)))}>انتخاب همه‌ی این صفحه</button>
                <select className="select" style={{ width: "auto" }} value={adv} onChange={(e) => setAdv(e.target.value)} aria-label="کارشناس جذب">
                  <option value="">— کارشناس جذب —</option>{(users || []).filter((u) => u.active !== false && !(u.full_name || "").startsWith("ثبت از اکسل")).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                </select>
                <button className="btn sm primary" disabled={!adv || !pick.size || (bulk && bulk.done < bulk.total)} onClick={assign}>تعیین برای انتخاب‌شده‌ها</button>
                {bulk && <span className="muted" style={{ fontSize: 12 }}>{faNum(bulk.done)} از {faNum(bulk.total)}{bulk.errors.length ? ` · ${faNum(bulk.errors.length)} خطا: ${bulk.errors[0]}` : ""}</span>}
              </div>
            )}
            {d.counts[open] > rows.length && !year && <p className="muted" style={{ margin: 0, fontSize: 12 }}>{faNum(rows.length)} مورد اول از {faNum(d.counts[open])} نشان داده شده؛ با درست کردن این‌ها بقیه می‌آیند.</p>}
            {open === "duplicates" && <ErrorBox error={distErr} />}
            {!rows.length ? <Empty>موردی نیست.</Empty> : open === "duplicates" ? (
              <div className="table-wrap"><table className="data">
                <thead><tr><th>ثبت اول</th><th>ثبت دوم</th><th>احتمال</th><th></th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={`${r.a.person_id}-${r.b.person_id}`}>
                    <td>{r.a.name} <span className="ltr muted" style={{ fontSize: 12 }}>{faDigits(r.a.national_id)}</span></td>
                    <td>{r.b.name} <span className="ltr muted" style={{ fontSize: 12 }}>{faDigits(r.b.national_id)}</span></td>
                    <td>{r.likely ? <span className="badge yellow">احتمالاً یک نفر</span> : <span className="badge gray">دو کد ملی واقعی — احتمالاً دو نفر</span>}</td>
                    <td>{admin ? <span style={{ display: "inline-flex", gap: 6 }}><button className="btn sm" onClick={() => setMerge(r)}>ادغام…</button>
                      <button className="btn sm outline" onClick={() => markDistinct(r)} title="بررسی کردم؛ دو نفر جدا هستند">جدا هستند</button></span>
                      : <span className="muted" style={{ fontSize: 12 }}>ادغام با مدیر</span>}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            ) : (
              <div className="table-wrap"><table className="data">
                <thead><tr>{open === "no_advisor" && admin && <th aria-label="انتخاب"></th>}<th>نام</th><th>کد ملی</th><th>کد موسسه</th><th>قرارداد</th><th>ورودی</th><th>وضعیت</th>{rows.some((r) => r.detail) && <th>توضیح</th>}<th></th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={`${r.case_id}-${open}`}>
                    {open === "no_advisor" && admin && <td><input type="checkbox" aria-label={`انتخاب ${r.name}`} checked={pick.has(r.case_id)} onChange={(e) => { const n = new Set(pick); if (e.target.checked) n.add(r.case_id); else n.delete(r.case_id); setPick(n); }} /></td>}
                    <td>{r.name}</td><td className="ltr">{faDigits(r.national_id)}</td><td className="ltr">{r.code ? faDigits(r.code) : "—"}</td>
                    <td>{r.level}</td><td>{r.entry ? faDigits(r.entry) : "—"}</td><td>{STATUS[r.status] || r.status}</td>
                    {rows.some((x) => x.detail) && <td className="muted" style={{ fontSize: 12 }}>{r.detail}</td>}
                    <td><Link className="btn sm" to={`/cases/${r.case_id}`}>باز کردن</Link></td>
                  </tr>
                ))}</tbody>
              </table></div>
            )}
          </section>
        )}
      </>}
      {merge && <MergeModal pair={merge} onClose={() => setMerge(null)} onDone={() => { setMerge(null); q.reload(); }} />}
    </>
  );
}
