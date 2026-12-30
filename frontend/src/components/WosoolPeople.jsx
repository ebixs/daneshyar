import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "./Icon.jsx";
import { Empty, ErrorBox, Field, Loading, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { faDigits, faNum } from "../lib/format.js";

// D-171: افراد در وصول مطالبات — جست‌وجو، بدهی، کارشناس، قرمز/نمایندگی، توضیح. هر تغییر چند ثانیه بعد در آخرین اکسل
// نوشته می‌شود و در پردازش بعدی هم می‌ماند.

const RED = "قرمز";
const NEW = "__new__";
const tm = (n) => `${faNum(Math.round((n || 0) / 10))} تومان`;

export function StatusBadge({ status }) {
  if (status === RED) return <span className="badge red">قرمز</span>;
  if (status) return <span className="badge blue">{status}</span>;
  return <span className="badge gray">عادی</span>;
}

function SyncBar({ sync, onRetry }) {
  if (!sync) return null;
  if (sync.state === "waiting" || sync.state === "running") {
    return <div className="alarm yellow"><Icon name="clock" /><div className="txt"><strong>در حال نوشتن تغییرها در آخرین اکسل وصول…</strong><span>چند ثانیه طول می‌کشد؛ شیت کارشناس‌ها، قرمزها و نمایندگی‌ها هم به‌روز می‌شوند.</span></div></div>;
  }
  if (sync.state === "error") {
    return <div className="alarm red"><Icon name="warn" /><div className="txt"><strong>تغییرها در اکسل نوشته نشد</strong><span>{sync.error}</span></div>
      <button className="btn sm" onClick={onRetry}>دوباره</button></div>;
  }
  return sync.at ? <p className="muted" style={{ margin: 0, fontSize: 12 }}>آخرین اکسل ساعت {faDigits(sync.at)} به‌روز شد.</p> : null;
}

function useSync() {
  const [sync, setSync] = useState(null);
  const refresh = () => api.get("/wosool/people/sync").then(setSync).catch(() => {});
  useEffect(() => { refresh(); }, []);
  useEffect(() => {
    if (!sync || !["waiting", "running"].includes(sync.state)) return undefined;
    const t = setTimeout(refresh, 2500);
    return () => clearTimeout(t);
  }, [sync]);
  return [sync, setSync, refresh];
}

function NameSelect({ value, onChange, options, admin, placeholder, newLabel }) {
  const known = !value || options.includes(value);
  const [typing, setTyping] = useState(!known);
  if (typing) {
    return (
      <span style={{ display: "flex", gap: 6 }}>
        <input className="input" autoFocus value={value} onChange={(e) => onChange(e.target.value)} placeholder={newLabel} />
        <button type="button" className="btn sm outline" onClick={() => { setTyping(false); onChange(""); }}>فهرست</button>
      </span>
    );
  }
  return (
    <select className="select" value={value} onChange={(e) => (e.target.value === NEW ? (setTyping(true), onChange("")) : onChange(e.target.value))}>
      <option value="">{placeholder}</option>
      {options.map((o) => <option key={o} value={o}>{o}</option>)}
      {admin && <option value={NEW}>+ {newLabel}</option>}
    </select>
  );
}

// D-212: تاریخچه‌ی توضیح‌ها — هر توضیح با زمان و نویسنده؛ ثبت‌شده‌ها فقط با «دسترسی کل» اصلاح/حذف می‌شوند.
const PROMISE = "قول پرداخت داد";
const TAG_COLOR = { "تماس گرفته شد": "blue", "قول پرداخت داد": "green", "جواب نداد": "gray", "شماره اشتباهه": "red", "سایر": "gray" };

function NoteForm({ tags, init, busy, onSubmit, onCancel, submitLabel }) {
  const [v, setV] = useState(init || { text: "", tag: "", promise_date: "" });
  const empty = !v.text.trim() && !v.tag;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <select className="select" style={{ maxWidth: 200 }} value={v.tag} onChange={(e) => setV({ ...v, tag: e.target.value })}>
          <option value="">بدون برچسب</option>
          {tags.map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
        {v.tag === PROMISE && <input className="input ltr" style={{ maxWidth: 160 }} value={v.promise_date}
          onChange={(e) => setV({ ...v, promise_date: e.target.value })} placeholder="تا تاریخ ۱۴۰۵/۱۰/۰۵" />}
      </div>
      <textarea className="input" rows={2} value={v.text} onChange={(e) => setV({ ...v, text: e.target.value })} placeholder="متن توضیح…" />
      <span style={{ display: "flex", gap: 6 }}>
        <button type="button" className="btn sm primary" disabled={busy || empty} onClick={() => onSubmit(v, () => setV({ text: "", tag: "", promise_date: "" }))}>{busy ? "…" : submitLabel}</button>
        {onCancel && <button type="button" className="btn sm outline" onClick={onCancel}>انصراف</button>}
      </span>
    </div>
  );
}

function NotesBox({ d, pkey, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(null);
  const run = async (fn) => {
    setBusy(true); setError(null);
    try { const x = await fn(); onChanged(x); return true; } catch (e) { setError(e); return false; } finally { setBusy(false); }
  };
  const base = `/wosool/people/${encodeURIComponent(pkey)}/notes`;
  const notes = d.notes || [];
  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <h3 style={{ margin: "8px 0 0", fontSize: 14 }}>توضیح‌ها ({faNum(notes.filter((n) => !n.deleted).length)})</h3>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>هر توضیح با تاریخ و ساعت ثبت می‌شود و دیگر تغییر نمی‌کند؛ فقط آخرین توضیح در ستون «توضیحات» اکسل می‌رود.</p>
      <NoteForm tags={d.note_tags || []} busy={busy} submitLabel="ثبت توضیح تازه"
        onSubmit={async (v, reset) => { if (await run(() => api.post(base, v))) reset(); }} />
      <ErrorBox error={error} />
      {notes.length ? (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 6, maxHeight: 320, overflowY: "auto" }}>
          {notes.map((n) => (
            <li key={n.id} className="card" style={{ padding: 8, opacity: n.deleted ? 0.6 : 1 }}>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", fontSize: 12 }}>
                <span className="ltr muted">{faDigits(n.at)}</span>
                {n.by && <span className="muted">— {n.by}</span>}
                {n.source_label && <span className="badge gray">{n.source_label}</span>}
                {n.tag && <span className={`badge ${TAG_COLOR[n.tag] || "gray"}`}>{n.tag}{n.promise_date ? ` تا ${faDigits(n.promise_date)}` : ""}</span>}
                {d.notes_admin && !n.deleted && editing !== n.id && (
                  <span style={{ marginInlineStart: "auto", display: "flex", gap: 4 }}>
                    <button type="button" className="btn sm outline" disabled={busy} onClick={() => setEditing(n.id)}>اصلاح</button>
                    <button type="button" className="btn sm danger outline" disabled={busy}
                      onClick={() => window.confirm("این توضیح حذف شود؟ (ردش در تاریخچه می‌ماند)") && run(() => api.del(`${base}/${n.id}`))}>حذف</button>
                  </span>)}
              </div>
              {n.deleted ? <div className="muted" style={{ fontSize: 12 }}>حذف شد توسط {n.deleted_by} در <span className="ltr">{faDigits(n.deleted_at)}</span></div>
                : editing === n.id ? (
                  <NoteForm tags={d.note_tags || []} busy={busy} submitLabel="ثبت اصلاح" init={{ text: n.text, tag: n.tag, promise_date: n.promise_date }}
                    onCancel={() => setEditing(null)}
                    onSubmit={async (v) => { if (await run(() => api.patch(`${base}/${n.id}`, v))) setEditing(null); }} />
                ) : <div style={{ whiteSpace: "pre-wrap", fontSize: 13 }}>{n.text}</div>}
              {n.edited && !n.deleted && <div className="muted" style={{ fontSize: 11 }}>اصلاح شد توسط {n.edited_by} در <span className="ltr">{faDigits(n.edited_at)}</span>
                {n.original_text && <> — متن اصلی: «{n.original_text}»</>}</div>}
            </li>))}
        </ul>) : <span className="muted">هنوز توضیحی ثبت نشده.</span>}
    </section>
  );
}

export function PersonModal({ pkey, admin, onClose, onSaved }) {
  const [d, setD] = useState(null);
  const [f, setF] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [showPaid, setShowPaid] = useState(false);
  const notesTouched = useRef(null);
  const close = () => { if (notesTouched.current) onSaved(notesTouched.current); onClose(); };
  useEffect(() => {
    api.get(`/wosool/people/${encodeURIComponent(pkey)}`).then((x) => {
      setD(x);
      setF({ status: x.status, coach: x.status ? x.normal_coach : x.coach, phone: x.phone || "" });
    }).catch(setError);
  }, [pkey]);
  if (!d || !f) return <Modal title="وصول" onClose={onClose}>{error ? <ErrorBox error={error} /> : <Loading />}</Modal>;
  const normal = !f.status;
  const coaches = d.coaches.filter((c) => c !== "مدیر");
  const save = async () => {
    setBusy(true); setError(null);
    try {
      const body = { status: f.status };
      if ((f.phone || "") !== (d.phone || "")) body.phone = f.phone;
      if (normal) body.coach = f.coach;
      const x = await api.patch(`/wosool/people/${encodeURIComponent(pkey)}`, body);
      onSaved(x.sync); onClose();
    } catch (e) { setError(e); setBusy(false); }
  };
  const statusSel = f.status === RED ? RED : f.status ? "rep" : "";
  const phoneDigits = (f.phone || "").replace(/[۰-۹]/g, (x) => "۰۱۲۳۴۵۶۷۸۹".indexOf(x)).replace(/\D/g, "");
  const phoneBad = phoneDigits !== "" && !/^0?9\d{9}$/.test(phoneDigits);
  return (
    <Modal wide title={d.name} onClose={close} actions={<>
      <button className="btn primary" disabled={busy || (normal && !f.coach) || phoneBad} onClick={save}>{busy ? "…" : "ثبت"}</button>
      <button className="btn outline" onClick={close}>بستن</button></>}>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", fontSize: 13 }}>
        <StatusBadge status={d.status} />
        {d.level && <span className="badge gray">{d.level}</span>}
        {d.phone && <span className="ltr">{faDigits(d.phone)}</span>}{d.phone_fixed && <span className="badge green">شماره اصلاح‌شده</span>}
        {d.case_id && <Link className="btn sm outline" to={`/cases/${d.case_id}`}>پرونده در سامانه</Link>}
        {d.pending && <span className="muted">(تغییر سامانه؛ در پردازش بعدی هم اعمال می‌شود)</span>}
      </div>
      <div className="grid-kpi">
        <div className="card kpi" style={{ padding: 10 }}><span className="label">بدهی کل (اقساط مانده)</span><span className="value" style={{ fontSize: 18 }}>{tm(d.unpaid_sum)}</span><span className="muted" style={{ fontSize: 12 }}>{faNum(d.unpaid_count)} قسط</span></div>
        <div className="card kpi" style={{ padding: 10 }}><span className="label">سررسید گذشته</span><span className="value" style={{ fontSize: 18, color: d.overdue_count ? "var(--red)" : undefined }}>{tm(d.overdue_sum)}</span><span className="muted" style={{ fontSize: 12 }}>{faNum(d.overdue_count)} قسط</span></div>
        <div className="card kpi" style={{ padding: 10 }}><span className="label">پرداخت‌شده</span><span className="value" style={{ fontSize: 18, color: "var(--green)" }}>{tm(d.paid_sum)}</span><span className="muted" style={{ fontSize: 12 }}>{faNum(d.paid_count)} قسط</span></div>
      </div>

      <Field label="وضعیت" group>
        <select className="select" value={statusSel} onChange={(e) => {
          const v = e.target.value;
          if (v === "") setF({ ...f, status: "", coach: f.coach || d.normal_coach || "" });
          else if (v === RED) setF({ ...f, status: RED });
          else setF({ ...f, status: d.agencies[0] || "" });
        }}>
          <option value="">عادی (با کارشناس)</option>
          <option value={RED}>قرمز (بی‌کارشناس)</option>
          <option value="rep">نمایندگی (کارشناس: مدیر)</option>
        </select>
      </Field>
      {statusSel === "rep" && (
        <Field label="نمایندگی" group>
          <NameSelect value={f.status} onChange={(v) => setF({ ...f, status: v })} options={d.agencies} admin={admin} placeholder="انتخاب نمایندگی" newLabel="نمایندگی تازه" />
        </Field>
      )}
      {normal && (
        <Field label="کارشناس" group hint={d.status && d.normal_coach ? `پیشنهاد از سابقه: ${d.normal_coach}` : !admin ? "نام کارشناس تازه را مدیر یا دسترسی کل اضافه می‌کند." : undefined}>
          <NameSelect value={f.coach} onChange={(v) => setF({ ...f, coach: v })} options={coaches} admin={admin} placeholder="انتخاب کارشناس" newLabel="کارشناس تازه" />
        </Field>
      )}
      <Field label="شماره تماس" error={phoneBad ? "شماره‌ی همراه ۱۱ رقمی با ۰۹" : undefined}
        hint={d.phone_fixed ? "این شماره در سامانه اصلاح شده؛ در همه‌ی قسط‌های این نفر در اکسل نوشته می‌شود." : "اصلاح شماره در همه‌ی قسط‌های این نفر در اکسل نوشته می‌شود و در پردازش‌های بعدی هم می‌ماند."}>
        <input className="input ltr" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} placeholder="09xxxxxxxxx" style={{ maxWidth: 240 }} />
      </Field>
      <ErrorBox error={error} />
      <NotesBox d={d} pkey={pkey} onChanged={(x) => { setD((o) => ({ ...o, notes: x.notes, note: x.note, pending: x.pending })); notesTouched.current = x.sync; }} />

      <h3 style={{ margin: "8px 0 0", fontSize: 14 }}>اقساط مانده ({faNum(d.unpaid?.length || 0)})</h3>
      {d.unpaid?.length ? (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>سررسید</th><th>مبلغ</th><th>وضعیت</th><th>کارشناس</th></tr></thead>
          <tbody>{d.unpaid.map((r) => <tr key={r.term}><td className="ltr">{faDigits(r.date)}</td><td>{tm(r.amount)}</td><td><StatusBadge status={r.status} /></td><td>{r.coach || <span style={{ color: "var(--red)" }}>بدون کارشناس</span>}</td></tr>)}</tbody>
        </table></div>) : <span className="muted">قسط مانده‌ای ندارد.</span>}
      <button type="button" className="btn sm outline" style={{ alignSelf: "flex-start" }} onClick={() => setShowPaid(!showPaid)}>{showPaid ? "بستن" : "دیدن"} اقساط پرداخت‌شده ({faNum(d.paid?.length || 0)})</button>
      {showPaid && (d.paid?.length ? (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>سررسید</th><th>مبلغ</th><th>ثبت پرداخت</th></tr></thead>
          <tbody>{d.paid.map((r) => <tr key={r.term}><td className="ltr">{faDigits(r.date)}</td><td>{tm(r.amount)}</td><td className="ltr">{faDigits(r.registered)}</td></tr>)}</tbody>
        </table></div>) : <span className="muted">پرداختی ثبت نشده.</span>)}
    </Modal>
  );
}

function NoCoach({ admin, onSaved, reloadKey }) {
  const [data, setData] = useState(null);
  const [pick, setPick] = useState({});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get("/wosool/people/no-coach").then(setData).catch(setError); }, [reloadKey]);
  if (!data || !data.items.length) return error ? <ErrorBox error={error} /> : null;
  const coaches = data.coaches.filter((c) => c !== "مدیر");
  const chosen = Object.entries(pick).filter(([, v]) => v);
  const save = async () => {
    setBusy(true); setError(null);
    try {
      const r = await api.post("/wosool/people/assign", { items: chosen.map(([key, coach]) => ({ key, coach })) });
      setPick({}); onSaved(r.sync);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  return (
    <section className="card" aria-labelledby="nc-h" style={{ borderColor: "var(--red)" }}>
      <div className="card-head"><h2 id="nc-h" style={{ margin: 0 }}>بدون کارشناس ({faNum(data.items.length)} نفر)</h2>
        <button className="btn primary sm" disabled={busy || !chosen.length} onClick={save}>{busy ? "…" : `ثبت ${faNum(chosen.length)} کارشناس`}</button></div>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>این افراد در آخرین اکسل قسط دارند ولی هیچ سابقه‌ای ندارند. یک بار کارشناس را تعیین کنید؛ قسط‌های بعدی‌شان خودکار همین کارشناس را می‌گیرند.</p>
      <ErrorBox error={error} />
      <div className="table-wrap"><table className="data">
        <thead><tr><th>نام</th><th>اقساط</th><th>بدهی</th><th>کارشناس</th></tr></thead>
        <tbody>{data.items.map((x) => (
          <tr key={x.key}><td>{x.name}</td><td>{faNum(x.unpaid_count)}</td><td>{tm(x.unpaid_sum)}</td>
            <td style={{ minWidth: 200 }}><NameSelect value={pick[x.key] || ""} onChange={(v) => setPick({ ...pick, [x.key]: v })} options={coaches} admin={admin} placeholder="انتخاب کارشناس" newLabel="کارشناس تازه" /></td></tr>
        ))}</tbody>
      </table></div>
    </section>
  );
}

export default function WosoolPeople({ admin }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null);
  const [tick, setTick] = useState(0);
  const [sync, setSync, refreshSync] = useSync();
  useEffect(() => {
    const t = setTimeout(() => {
      api.get("/wosool/people", { q }).then((x) => { setRes(x); setError(null); }).catch(setError);
    }, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [q, tick]);
  const saved = (s) => { if (s) setSync({ ...s }); setTick((t) => t + 1); };
  return (
    <>
      <SyncBar sync={sync} onRetry={() => api.post("/wosool/people/sync").then(setSync).catch(setError)} />
      <NoCoach admin={admin} onSaved={saved} reloadKey={tick} />
      <section className="card" aria-labelledby="wp-h">
        <div className="card-head"><h2 id="wp-h" style={{ margin: 0 }}>افراد</h2></div>
        <label className="field" style={{ maxWidth: 480 }}>
          <span style={{ display: "flex", gap: 6, alignItems: "center" }}><Icon name="search" size={16} />جست‌وجوی نام یا کد موسسه</span>
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="مثلاً: نمونه‌ای‌ان یا 14040203073" autoFocus />
        </label>
        <ErrorBox error={error} />
        {!res ? <Loading /> : !res.items.length ? <Empty>کسی با این نام در وصول پیدا نشد.</Empty> : (
          <div className="table-wrap"><table className="data">
            <thead><tr><th>نام</th><th>وضعیت</th><th>کارشناس</th><th>بدهی کل</th><th>اقساط مانده</th><th>سررسید گذشته</th><th>پرداخت‌شده</th><th>توضیح</th><th></th></tr></thead>
            <tbody>{res.items.map((x) => (
              <tr key={x.key}>
                <td>{x.name}</td><td><StatusBadge status={x.status} /></td>
                <td>{x.coach || (x.status === RED ? "—" : <span style={{ color: "var(--red)", fontWeight: 600 }}>بدون کارشناس</span>)}</td>
                <td>{tm(x.unpaid_sum)}</td><td>{faNum(x.unpaid_count)}</td>
                <td style={{ color: x.overdue_count ? "var(--red)" : undefined }}>{faNum(x.overdue_count)}</td><td>{faNum(x.paid_count)}</td>
                <td style={{ maxWidth: 220, fontSize: 12 }} className="muted">{x.note}</td>
                <td><button className="btn sm" onClick={() => setOpen(x.key)}>جزئیات و تغییر</button></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {res && res.items.length >= 50 && <span className="muted" style={{ fontSize: 12 }}>۵۰ نفر اول؛ برای پیدا کردن بقیه نام را دقیق‌تر بنویسید.</span>}
      </section>
      {open && <PersonModal pkey={open} admin={admin} onClose={() => setOpen(null)} onSaved={(s) => { saved(s); refreshSync(); }} />}
    </>
  );
}
