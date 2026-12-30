import { useEffect, useRef, useState } from "react";
import { Empty, ErrorBox, Loading, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { faDigits, faNum } from "../lib/format.js";

// D-213: «انتشار بدهی کل» — اکسل کلی حسابداری، جدا از روند وصول. هر آپلود مرجع قبلی را کامل جایگزین می‌کند.
// بدهی هر پرونده (قرمز، کنار مدارک) و اقساطش برای همه‌ی کارکنان از همین مرجع.

export const toman = (rial) => `${faNum(Math.round((rial || 0) / 10))} تومان`;

export default function DebtBoard() {
  const [st, setSt] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [q, setQ] = useState("");
  const fileRef = useRef(null);
  const load = () => api.get("/debt/status").then(setSt).catch(setError);
  useEffect(() => { load(); }, []);

  const upload = async (file) => {
    if (!file) return;
    if (st?.upload && !window.confirm(`مرجع فعلی («${st.upload.file_name}») کامل پاک و این فایل جایگزین شود؟`)) return;
    setBusy(true); setError(null); setMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await api.upload("/debt/upload", fd);
      setSt(r);
      setMsg(`${faNum(r.upload.rows)} قسط خوانده شد${r.bad_rows ? `؛ ${faNum(r.bad_rows)} ردیف ناقص (بی‌تاریخ/بی‌مبلغ) کنار گذاشته شد` : ""}.`);
    } catch (e) { setError(e); } finally { setBusy(false); if (fileRef.current) fileRef.current.value = ""; }
  };

  if (!st) return error ? <ErrorBox error={error} /> : <Loading />;
  const up = st.upload;
  const list = st.unmatched.filter((x) => !q || x.name.includes(q) || (x.code || "").includes(q));
  return (
    <>
      <section className="card" aria-labelledby="db-h">
        <div className="card-head"><h2 id="db-h" style={{ margin: 0 }}>انتشار بدهی کل</h2></div>
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>
          اکسل کلی حسابداری (ردیف، بانک و شعبه، تاریخ سررسید، مبلغ، معین، تفصیلی) را بدهید. فقط برای نمایش بدهی بروز هر پرونده با اقساطش به کارکنان است و
          با «پردازش اکسل» و روند وصول کاری ندارد. هر آپلود، مرجع قبلی را کامل پاک و جایگزین می‌کند.
        </p>
        <label className="btn primary" style={{ alignSelf: "flex-start", cursor: busy ? "wait" : "pointer" }}>
          {busy ? "در حال خواندن…" : up ? "آپلود اکسل تازه (جایگزین)" : "آپلود اکسل بدهی کل"}
          <input ref={fileRef} type="file" accept=".xlsx,.xlsm" hidden disabled={busy} onChange={(e) => upload(e.target.files?.[0])} />
        </label>
        {msg && <div className="ok-box">{msg}</div>}
        <ErrorBox error={error} />
        {!up ? <Empty>هنوز اکسلی آپلود نشده.</Empty> : (
          <div className="grid-kpi">
            <div className="card kpi" style={{ padding: 10 }}><span className="label">مرجع فعلی</span>
              <span style={{ fontWeight: 700, overflowWrap: "anywhere" }}>{up.file_name}</span>
              <span className="muted ltr" style={{ fontSize: 12 }}>{faDigits(up.at)}{up.by ? ` — ${up.by}` : ""}</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">جمع بدهی کل</span>
              <span className="value" style={{ fontSize: 18, color: "var(--red)" }}>{toman(up.total)}</span>
              <span className="muted" style={{ fontSize: 12 }}>{faNum(up.rows)} قسط · {faNum(st.people)} نفر</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">وصل به پرونده</span>
              <span className="value" style={{ fontSize: 18 }}>{faNum(st.matched_people)} نفر</span>
              <span className="muted" style={{ fontSize: 12 }}>{faNum(up.matched_rows)} قسط · {toman(st.matched_total)}</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">وصل‌نشده</span>
              <span className="value" style={{ fontSize: 18, color: st.unmatched.length ? "var(--red)" : undefined }}>{faNum(st.unmatched.length)} نفر</span>
              <span className="muted" style={{ fontSize: 12 }}>{faNum(up.rows - up.matched_rows)} قسط</span></div>
          </div>
        )}
      </section>
      {up && st.unmatched.length > 0 && (
        <section className="card" aria-labelledby="dbu-h">
          <div className="card-head"><h2 id="dbu-h" style={{ margin: 0 }}>وصل‌نشده به پرونده ({faNum(st.unmatched.length)} نفر)</h2></div>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>
            کد موسسه در «تفصیلی» نبود یا با هیچ پرونده‌ای (کد فعلی یا کدهای قبلی) یکی نبود و نام هم دقیقاً با یک پرونده جور نشد.
            برای وصل شدن، کد درست را در اکسل حسابداری اصلاح و دوباره آپلود کنید.
          </p>
          <input className="input" style={{ maxWidth: 360 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="جست‌وجوی نام یا کد…" />
          <div className="table-wrap"><table className="data">
            <thead><tr><th>تفصیلی (همان‌طور که در اکسل است)</th><th>معین</th><th>کد پیداشده</th><th>اقساط</th><th>بدهی</th></tr></thead>
            <tbody>{list.map((x) => (
              <tr key={x.name}><td>{x.name}</td><td>{x.level}</td><td className="ltr">{x.code ? faDigits(x.code) : <span className="muted">—</span>}</td>
                <td>{faNum(x.count)}</td><td style={{ color: "var(--red)" }}>{toman(x.total)}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
      )}
    </>
  );
}

// کنار «مدارک» در سربرگ پرونده: بدهی کل قرمز؛ با کلیک، اقساط با تاریخ سررسید.
export function CaseDebt({ caseId }) {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { api.get(`/debt/cases/${caseId}`).then(setD).catch(() => setD(null)); }, [caseId]);
  if (!d?.available || !d.count) return null;
  return (
    <>
      <button type="button" className="btn sm outline" onClick={() => setOpen(true)} title="جزئیات اقساط (از آخرین اکسل انتشار بدهی کل)"
        style={{ color: "var(--red)", borderColor: "var(--red)", fontWeight: 800 }}>
        بدهی کل: {toman(d.total)}
      </button>
      {open && (
        <Modal wide title="بدهی بروز و اقساط" onClose={() => setOpen(false)} actions={<button className="btn outline" onClick={() => setOpen(false)}>بستن</button>}>
          <div className="grid-kpi">
            <div className="card kpi" style={{ padding: 10 }}><span className="label">بدهی کل</span>
              <span className="value" style={{ fontSize: 18, color: "var(--red)" }}>{toman(d.total)}</span>
              <span className="muted" style={{ fontSize: 12 }}>{faNum(d.count)} قسط</span></div>
            <div className="card kpi" style={{ padding: 10 }}><span className="label">سررسید گذشته</span>
              <span className="value" style={{ fontSize: 18, color: d.overdue_count ? "var(--red)" : undefined }}>{toman(d.overdue_total)}</span>
              <span className="muted" style={{ fontSize: 12 }}>{faNum(d.overdue_count)} قسط</span></div>
          </div>
          <div className="table-wrap"><table className="data">
            <thead><tr><th>#</th><th>تاریخ سررسید</th><th>مبلغ</th><th>وضعیت</th></tr></thead>
            <tbody>{d.items.map((x, i) => (
              <tr key={i}><td>{faNum(i + 1)}</td><td className="ltr">{faDigits(x.due_date)}</td><td>{toman(x.amount)}</td>
                <td>{x.overdue ? <span className="badge red">سررسید گذشته</span> : <span className="badge gray">آینده</span>}</td></tr>
            ))}</tbody>
          </table></div>
          <span className="muted" style={{ fontSize: 12 }}>مرجع: «{d.upload.file_name}» — بروز شده {faDigits(d.upload.at)}</span>
        </Modal>
      )}
    </>
  );
}
