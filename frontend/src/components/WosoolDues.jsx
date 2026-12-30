import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";
import DatePicker from "./DatePicker.jsx";
import { Empty, ErrorBox, Field, Loading } from "./ui.jsx";
import { PersonModal, StatusBadge } from "./WosoolPeople.jsx";
import { api, saveBlob, tokenStore } from "../lib/api.js";
import { faDigits, faNum, jalaliPlusDays, todayJalali } from "../lib/format.js";

// D-177: سررسیدهای یک تاریخ یا یک بازه از آخرین اکسل وصول، داخل سامانه (با جمع‌ها و کارشناس‌ها)

const tm = (n) => `${faNum(Math.round((n || 0) / 10))} تومان`;
const monthRange = (offset) => {
  const t = todayJalali();
  let y = Number(t.slice(0, 4));
  let m = Number(t.slice(5, 7)) + offset;
  while (m > 12) { m -= 12; y += 1; }
  while (m < 1) { m += 12; y -= 1; }
  const mm = String(m).padStart(2, "0");
  return { date_from: `${y}/${mm}/01`, date_to: `${y}/${mm}/31` };
};
const QUICK = [
  ["امروز", () => ({ date_from: todayJalali(), date_to: todayJalali() })],
  ["فردا", () => ({ date_from: jalaliPlusDays(1), date_to: jalaliPlusDays(1) })],
  ["۷ روز آینده", () => ({ date_from: todayJalali(), date_to: jalaliPlusDays(6) })],
  ["این ماه", () => monthRange(0)],
  ["ماه بعد", () => monthRange(1)],
  ["سررسید گذشته (تا دیروز)", () => ({ date_from: "", date_to: jalaliPlusDays(-1) })],
];

export default function WosoolDues({ admin }) {
  const [f, setF] = useState({ date_from: todayJalali(), date_to: todayJalali(), status: "all", coach: "", q: "", include_paid: false });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const t = setTimeout(() => {
      setBusy(true);
      api.get("/wosool/dues", { ...f, include_paid: f.include_paid ? "true" : "false" })
        .then((x) => { setData(x); setError(null); }).catch(setError).finally(() => setBusy(false));
    }, f.q ? 300 : 0);
    return () => clearTimeout(t);
  }, [f, tick]);
  const excel = async () => {
    const fd = new FormData();
    fd.append("date_from", f.date_from || "");
    fd.append("date_to", f.date_to || "");
    const res = await fetch("/api/wosool/dues.xlsx", { method: "POST", headers: { Authorization: `Bearer ${tokenStore.get()}` }, body: fd });
    if (!res.ok) {
      let msg = `خطا ${res.status}`;
      try { msg = (await res.json()).detail || msg; } catch { /* */ }
      setError(new Error(msg));
      return;
    }
    const cd = res.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
    saveBlob(await res.blob(), m ? decodeURIComponent(m[1]) : "سررسید.xlsx");
  };
  const t = data?.totals;
  const one = f.date_from && f.date_from === f.date_to;
  return (
    <>
      <section className="card" aria-labelledby="dues-h">
        <div className="card-head"><h2 id="dues-h" style={{ margin: 0 }}>سررسیدها</h2>
          <button className="btn sm outline" onClick={() => excel().catch(setError)}><Icon name="download" size={14} />دانلود اکسل این بازه</button></div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {QUICK.map(([l, fn]) => <button key={l} type="button" className="btn sm" onClick={() => setF({ ...f, ...fn() })}>{l}</button>)}
        </div>
        <div className="form-grid">
          <Field label="از تاریخ"><DatePicker value={f.date_from} onChange={(v) => setF({ ...f, date_from: v })} ariaLabel="از تاریخ" /></Field>
          <Field label="تا تاریخ"><DatePicker value={f.date_to} onChange={(v) => setF({ ...f, date_to: v })} ariaLabel="تا تاریخ" /></Field>
          <Field label="وضعیت"><select className="select" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="all">همه</option><option value="normal">عادی (با کارشناس)</option><option value="red">قرمز</option><option value="agency">نمایندگی</option></select></Field>
          <Field label="کارشناس"><select className="select" value={f.coach} onChange={(e) => setF({ ...f, coach: e.target.value })}>
            <option value="">همه</option>{(data?.coaches || []).map((c) => <option key={c} value={c}>{c}</option>)}</select></Field>
          <Field label="جست‌وجوی نام یا کد"><input className="input" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} placeholder="اختیاری" /></Field>
        </div>
        <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}>
          <input type="checkbox" checked={f.include_paid} onChange={(e) => setF({ ...f, include_paid: e.target.checked })} />
          اقساطِ پرداخت‌شده با سررسیدِ همین بازه هم نشان داده شود
        </label>
        <ErrorBox error={error} />
        {t && (
          <div className="grid-kpi">
            <div className="card kpi" style={{ padding: 10 }}><span className="label">{one ? `سررسید ${faDigits(f.date_from)}` : "اقساط مانده در بازه"}</span><span className="value" style={{ fontSize: 18 }}>{tm(t.amount)}</span><span className="muted" style={{ fontSize: 12 }}>{faNum(t.count)} قسط · {faNum(t.people)} نفر</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">بدون قرمز</span><span className="value" style={{ fontSize: 18 }}>{tm(t.normal)}</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">قرمز</span><span className="value" style={{ fontSize: 18, color: t.red ? "var(--red)" : undefined }}>{tm(t.red)}</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">گذشته از سررسید</span><span className="value" style={{ fontSize: 18, color: t.overdue_count ? "var(--red)" : undefined }}>{faNum(t.overdue_count)} قسط</span></div>
            {f.include_paid && <div className="card kpi" style={{ padding: 10 }}><span className="label">پرداخت‌شده در بازه</span><span className="value" style={{ fontSize: 18, color: "var(--green)" }}>{tm(t.paid_amount)}</span><span className="muted" style={{ fontSize: 12 }}>{faNum(t.paid_count)} قسط</span></div>}
          </div>
        )}
        {data?.by_coach?.length > 0 && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", fontSize: 13 }}>
            {data.by_coach.map((c) => (
              <button key={c.coach} type="button" className="badge gray" style={{ border: 0, cursor: "pointer" }} title="فقط همین کارشناس"
                onClick={() => setF({ ...f, coach: c.coach.startsWith("قرمز") || c.coach === "بدون کارشناس" ? "" : c.coach, status: c.coach.startsWith("قرمز") ? "red" : f.status })}>
                {c.coach}: {faNum(c.count)} قسط · {tm(c.amount)}</button>
            ))}
          </div>
        )}
      </section>
      <section className="card">
        {!data ? (error ? null : <Loading />) : !data.items.length ? <Empty>در این بازه سررسیدی نیست.</Empty> : (
          <div className="table-wrap"><table className="data">
            <thead><tr><th>#</th><th>سررسید</th><th>نام</th><th>تلفن</th><th>مبلغ</th><th>مقطع</th><th>وضعیت</th><th>کارشناس</th><th>توضیح</th><th></th></tr></thead>
            <tbody>{data.items.map((x, i) => {
              const overdue = !x.paid && x.date < data.today;
              return (
                <tr key={`${x.term}-${x.paid}`} style={x.paid ? { opacity: 0.65 } : undefined}>
                  <td>{faNum(i + 1)}</td>
                  <td className="ltr" style={{ color: overdue ? "var(--red)" : undefined, fontWeight: overdue ? 700 : undefined }}>{faDigits(x.date)}</td>
                  <td>{x.name}</td><td className="ltr">{faDigits(x.phone)}</td><td>{tm(x.amount)}</td><td>{x.level}</td>
                  <td>{x.paid ? <span className="badge green">پرداخت‌شده</span> : <StatusBadge status={x.status} />}</td>
                  <td>{x.coach || (x.status === "قرمز" || x.paid ? "—" : <span style={{ color: "var(--red)" }}>بدون کارشناس</span>)}</td>
                  <td className="muted" style={{ maxWidth: 220, fontSize: 12 }}>{x.note}</td>
                  <td><button className="btn sm" onClick={() => setOpen(x.key)}>جزئیات</button></td>
                </tr>
              );
            })}</tbody>
          </table></div>
        )}
        {busy && data && <span className="muted" style={{ fontSize: 12 }}>در حال به‌روزرسانی…</span>}
      </section>
      {open && <PersonModal pkey={open} admin={admin} onClose={() => setOpen(null)} onSaved={() => setTick((n) => n + 1)} />}
    </>
  );
}
