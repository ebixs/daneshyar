import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import DatePicker, { TimePicker } from "../components/DatePicker.jsx";
import Icon from "../components/Icon.jsx";
import { Empty, ErrorBox, Field, Loading, Modal } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { isReadOnly, useSession } from "../lib/session.jsx";
import { faDigits, faNum, toEnDigits } from "../lib/format.js";

// D-206: سیستم امتحانات — سال (از ۱۴۰۵) ← ترم مهر/بهمن ← کلید آنلاین/حضوری. هر حالت داده‌ی جدای خودش را دارد.
const TERMS = ["مهر", "بهمن"];
const STATE = {
  done: { color: "var(--green)", label: "انجام شد" },
  overdue: { color: "var(--red)", label: "تاریخ گذشته، انجام نشده" },
  pending: { color: "var(--ink-2)", label: "در انتظار" },
};
const LS_KEY = "exams-pick";

// کلید «برق» عمودی: بالا = آنلاین، پایین = حضوری
function Lever({ mode, disabled, onChange }) {
  const up = mode === "online";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
      <button type="button" role="switch" aria-checked={up} aria-label={`حالت امتحانات: ${up ? "آنلاین" : "حضوری"}`} disabled={disabled}
        title={disabled ? "عوض کردن حالت فقط با مدیر و دسترسی کل" : "بالا: آنلاین · پایین: حضوری"}
        onClick={() => onChange(up ? "inperson" : "online")}
        style={{ width: 38, height: 70, borderRadius: 19, border: "2px solid var(--line)", position: "relative", cursor: disabled ? "not-allowed" : "pointer",
          background: up ? "var(--blue)" : "#8a6d3b", transition: "background .2s", padding: 0, opacity: disabled ? .8 : 1 }}>
        <span style={{ position: "absolute", insetInline: 3, width: 28, height: 28, borderRadius: "50%", background: "#fff",
          boxShadow: "0 1px 4px rgba(0,0,0,.35)", top: up ? 3 : 35, transition: "top .2s" }} />
      </button>
      <div style={{ display: "flex", flexDirection: "column", gap: 18, fontSize: 13 }}>
        <span style={{ fontWeight: up ? 800 : 400, color: up ? "var(--blue)" : "var(--ink-2)" }}>آنلاین</span>
        <span style={{ fontWeight: !up ? 800 : 400, color: !up ? "#8a6d3b" : "var(--ink-2)" }}>حضوری</span>
      </div>
    </div>
  );
}

// D-208/D-209: تداخل = دو امتحانِ هنوز انجام‌نشده‌ی یک روز با فاصله‌ی شروع کمتر از یک ساعت، برای یک مسئول یا برای خود دانشجو
const CLASH_MINUTES = 60; // D-209: فاصله‌ی شروع کمتر از این = تداخل
const minutes = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
function findClashes(all, today) {
  const days = new Map(); // «مسئول یا دانشجو» + روز
  for (const r of all) for (const it of r.items) {
    if (it.state === "done" || !it.time || it.date < today) continue;
    const put = (k, who) => { if (!days.has(k)) days.set(k, { who, list: [] }); days.get(k).list.push({ it, row: r }); };
    if (r.responsible_id) put(`r${r.responsible_id}|${it.date}`, `مسئول: ${r.responsible}`);
    put(`s${r.id}|${it.date}`, `دانشجو: ${r.full_name}`);
  }
  const groups = [];
  for (const [key, { who, list }] of days) {
    list.sort((a, b) => a.it.time.localeCompare(b.it.time));
    let run = [];
    const close = () => { if (run.length > 1) groups.push({ key: `${key}|${run[0].it.id}`, who, list: run, date: run[0].it.date, time: run[0].it.time, weekday: run[0].it.weekday }); };
    for (const x of list) {
      if (run.length && minutes(x.it.time) - minutes(run[run.length - 1].it.time) >= CLASH_MINUTES) { close(); run = []; }
      run.push(x);
    }
    close();
  }
  groups.sort((a, b) => `${a.date}${a.time}`.localeCompare(`${b.date}${b.time}`));
  return { groups, ids: new Set(groups.flatMap((g) => g.list.map((x) => x.it.id))) };
}

// D-208: فیلتر وضعیت؛ سومی = فقط در این حالت
const STATUS_FILTERS = [
  ["red", "انجام‌نشده (قرمز)", (r, online) => (online ? r.items.some((i) => i.state === "overdue") : r.done === false)],
  ["pay", "پرداخت منتظر تأیید", (r) => !!r.paid_amount && !r.payment_status],
  ["nopay", "بدون مبلغ پرداختی", (r) => !r.paid_amount],
  ["nosched", "بدون برگه ریلاین", (r) => !r.schedule],
  ["nocard", "بدون کارت ورود به جلسه", (r) => !r.entry_card],
  ["noitems", "بدون برنامه امتحانی", (r) => !r.items.length, "online"],
  ["clash", "تداخل", (r, _, ids) => r.items.some((i) => ids.has(i.id)), "online"],
];

// D-208: امتحان‌های امروز و فردا — با فیلتر مسئول؛ در «همه» زیر نام هر مسئول جدا
function DayBox({ title, date, rows, clashIds, isFull, onToggle }) {
  const list = rows.flatMap((row) => row.items.filter((it) => it.date === date).map((it) => ({ it, row })))
    .sort((a, b) => (a.it.time || "99").localeCompare(b.it.time || "99"));
  const by = new Map();
  for (const x of list) { const k = x.row.responsible || "بدون مسئول"; if (!by.has(k)) by.set(k, []); by.get(k).push(x); }
  return (
    <div className="exam-day">
      <h3>{title} <span className="muted" style={{ fontWeight: 400 }}>{faDigits(date)}</span><span className={`badge${list.length ? " blue" : ""}`}>{faDigits(list.length)} امتحان</span></h3>
      {!list.length && <span className="muted">امتحانی نیست.</span>}
      {[...by].sort((a, b) => a[0].localeCompare(b[0], "fa")).map(([name, xs]) => (
        <div key={name}>
          <div className="exam-day-resp">{name} ({faDigits(xs.length)})</div>
          {xs.map(({ it, row }) => {
            const locked = !row.can.work || (it.date < row._today && !isFull);
            return (
              <div key={it.id} className={`exam-day-row ${it.state}`}>
                <bdi className="t">{it.time ? faDigits(it.time) : "—"}</bdi>
                <span className="n"><strong>{it.title}</strong> · <Link to={`/cases/${row.case_id}`}>{row.full_name}</Link>{clashIds.has(it.id) && <span className="badge red" style={{ marginInlineStart: 6 }}>تداخل</span>}</span>
                <button type="button" className="btn sm" disabled={locked} aria-pressed={it.state === "done"} onClick={() => onToggle(it)}>{it.state === "done" ? "✔ انجام شد" : "انجام شد؟"}</button>
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function SecretCell({ row, field, label, onSave }) {
  const [v, setV] = useState(row[field] || "");
  useEffect(() => setV(row[field] || ""), [row, field]);
  if (!row.can.secret) return <span className="muted" style={{ fontSize: 12 }}>{row[field === "relyn_user" || field === "relyn_pass" ? "has_relyn" : "has_hamava"] ? "ثبت شده" : "—"}</span>;
  return (
    <input className="input ltr" aria-label={label} placeholder={label} value={v} style={{ minWidth: 110, padding: "4px 8px", fontSize: 13 }}
      onChange={(e) => setV(e.target.value)} onBlur={() => v !== (row[field] || "") && onSave({ [field]: v })} />
  );
}

function PayCell({ row, onPatch, onDecide }) {
  const [v, setV] = useState(row.paid_amount ? String(row.paid_amount) : "");
  useEffect(() => setV(row.paid_amount ? String(row.paid_amount) : ""), [row.paid_amount]);
  const st = row.payment_status;
  const save = () => {
    const n = Number(toEnDigits(v).replace(/[^\d]/g, "")) || null;
    if (n !== (row.paid_amount || null)) onPatch({ paid_amount: n });
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 150 }}>
      {row.can.work
        ? <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
            <input className="input num" aria-label="مبلغ پرداختی (تومان)" value={v ? faNum(Number(toEnDigits(v).replace(/[^\d]/g, ""))) : ""} placeholder="مبلغ"
              style={{ width: 110, padding: "4px 8px", fontSize: 13 }} onChange={(e) => setV(toEnDigits(e.target.value).replace(/[^\d]/g, ""))} onBlur={save} />
            <span className="muted" style={{ fontSize: 12 }}>تومان</span>
          </span>
        : <span>{row.paid_amount ? `${faNum(row.paid_amount)} تومان` : "—"}</span>}
      <span style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 12 }}>
        {row.can.pay_decide && row.paid_amount ? <>
          <button className="btn sm" title="تأیید پرداخت" aria-label="تأیید پرداخت" style={{ padding: "2px 6px", ...(st === "APPROVED" ? { background: "var(--green-50)", borderColor: "var(--green)" } : {}) }}
            onClick={() => onDecide(st === "APPROVED" ? null : "APPROVED")}>✅</button>
          <button className="btn sm" title="رد پرداخت" aria-label="رد پرداخت" style={{ padding: "2px 6px", ...(st === "REJECTED" ? { background: "var(--red-50)", borderColor: "var(--red)" } : {}) }}
            onClick={() => onDecide(st === "REJECTED" ? null : "REJECTED")}>❌</button>
        </> : null}
        {st === "APPROVED" && <span style={{ color: "var(--green)" }}>تأیید شد{row.payment_by ? ` (${row.payment_by})` : ""}</span>}
        {st === "REJECTED" && <span style={{ color: "var(--red)" }}>رد شد{row.payment_by ? ` (${row.payment_by})` : ""}</span>}
        {!st && row.paid_amount ? <span className="muted">منتظر تأیید</span> : null}
      </span>
    </div>
  );
}

function FileButtons({ row, onError, onDone }) {
  const ref = { entry_card: useRef(null), schedule: useRef(null) };
  const kinds = [["entry_card", "ورود به جلسه"], ["schedule", "برگه ریلاین"]];
  const up = async (kind, f) => {
    if (!f) return;
    const fd = new FormData();
    fd.append("file", f);
    try { await api.upload(`/exams/${row.id}/files/${kind}`, fd); onDone(); } catch (e) { onError(e); }
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      {kinds.map(([k, label]) => (
        <span key={k} style={{ display: "flex", gap: 4, alignItems: "center", whiteSpace: "nowrap" }}>
          {row[k]
            ? <button className="btn sm" onClick={() => api.view(`/exams/${row.id}/files/${k}`).catch(onError)} title={`مشاهده‌ی ${label}`}><Icon name="eye" size={14} /> {label}</button>
            : <span className="muted" style={{ fontSize: 12 }}>{label}: —</span>}
          {row.can.work && <>
            <button className="btn sm" title={`بارگذاری ${label}`} aria-label={`بارگذاری ${label}`} onClick={() => ref[k].current?.click()}><Icon name="upload" size={14} /></button>
            <input ref={ref[k]} type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.webp,.heic" onChange={(e) => { up(k, e.target.files[0]); e.target.value = ""; }} />
          </>}
        </span>
      ))}
    </div>
  );
}

function ExamCell({ it, row, isFull, clash, onToggle }) {
  const s = STATE[it.state];
  const locked = !row.can.work || (it.date < (row._today || "") && !isFull);
  return (
    <button type="button" className={`exam-cell ${it.state}`} disabled={locked} onClick={() => onToggle(it)}
      title={`${s.label}${it.done_by ? " (" + it.done_by + ")" : ""}${locked && row.can.work ? " — تاریخ گذشته؛ فقط دسترسی کل" : ""}`}>
      <strong className="exam-title">{it.title}</strong>
      {clash && <span className="badge red" style={{ alignSelf: "flex-start" }}>تداخل ساعت</span>}
      <span className="exam-when">{it.weekday} <bdi>{faDigits(it.date)}</bdi></span>
      <span className="exam-when">ساعت <bdi>{it.time ? faDigits(it.time) : "ثبت نشده"}</bdi></span>
      <span className="exam-state">{it.state === "done" ? "✔ انجام شد" : it.state === "overdue" ? "✘ انجام نشد" : "در انتظار"}</span>
    </button>
  );
}

// D-207: خروجی اکسل — همه یک‌جا (با شیت جدای هر مسئول) یا فایل جدا برای یک مسئول
function ExportModal({ year, term, online, groups, total, canSecret, onClose }) {
  const [secrets, setSecrets] = useState(false);
  const [busy, setBusy] = useState(null);
  const [err, setErr] = useState(null);
  const get = async (key, calendar) => {
    setBusy(`${calendar ? "c" : "x"}${key}`); setErr(null);
    try { await api.download(calendar ? "/exams/calendar.xlsx" : "/exams/export.xlsx", { year, term, responsible: key, ...(secrets && !calendar ? { secrets: "true" } : {}) }); }
    catch (e) { setErr(e); } finally { setBusy(null); }
  };
  const row = (key, name, n, primary) => (
    <div key={key} className="exam-export-row">
      <span><strong>{name}</strong> <span className="muted">({faDigits(n)} دانشجو)</span></span>
      <span style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
        {online && <button className={`btn${primary ? " primary" : ""}`} disabled={!!busy} aria-label={`دانلود تقویم امتحانی ${name}`} onClick={() => get(key, true)}>
          <Icon name="download" size={16} />{busy === `c${key}` ? "در حال ساخت…" : "تقویم امتحانی (چاپی)"}</button>}
        <button className={`btn${primary && !online ? " primary" : ""}`} disabled={!!busy} aria-label={`دانلود اکسل ${name}`} onClick={() => get(key)}>
          <Icon name="download" size={16} />{busy === `x${key}` ? "در حال ساخت…" : "اکسل کامل"}</button>
      </span>
    </div>
  );
  return (
    <Modal title={`خروجی اکسل امتحانات ترم ${term} ${faDigits(year)}`} onClose={onClose} actions={<button className="btn" onClick={onClose}>بستن</button>}>
      {err && <ErrorBox error={err} />}
      {row("all", "همه یک‌جا", total, true)}
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>در فایل «همه» برای هر مسئول هم یک شیت جدا هست. برای فایل جدا، از لیست زیر بگیرید:</p>
      {groups.map((g) => row(g.key, g.name, g.count))}
      {online && <p className="muted" style={{ margin: 0, fontSize: 13 }}>«تقویم امتحانی» برای چاپ و تحویل به مسئول است: دانشجوها، دانشگاه، رشته، <strong>نام کاربری و رمز ریلاین</strong> و روز و ساعت امتحان‌ها.</p>}
      {canSecret && <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14 }}>
        <input type="checkbox" checked={secrets} onChange={(e) => setSecrets(e.target.checked)} /> نام کاربری و رمز ریلاین و هم‌آوا هم در «اکسل کامل» بیاید</label>}
    </Modal>
  );
}

function ItemsModal({ row, clashIds, onClose, onChanged }) {
  const [f, setF] = useState({ title: "", date: "", time: "" });
  const [edit, setEdit] = useState(null);
  const [err, setErr] = useState(null);
  const save = async () => {
    setErr(null);
    try {
      if (edit) await api.put(`/exams/items/${edit}`, f); else await api.post(`/exams/${row.id}/items`, f);
      setF({ title: "", date: "", time: "" }); setEdit(null); onChanged();
    } catch (e) { setErr(e); }
  };
  const del = async (id) => { if (window.confirm("این امتحان حذف شود؟")) { try { await api.del(`/exams/items/${id}`); onChanged(); } catch (e) { setErr(e); } } };
  return (
    <Modal title={`امتحان‌های ${row.full_name}`} onClose={onClose} wide actions={<button className="btn" onClick={onClose}>بستن</button>}>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>از روی برگه‌ی ریلاین (چارت امتحانات) دانشجو؛ ستون‌ها خودکار به ترتیب تاریخ و ساعت چیده می‌شوند.</p>
      {err && <ErrorBox error={err} />}
      <div style={{ display: "grid", gridTemplateColumns: "minmax(220px, 2fr) minmax(130px, 1fr) minmax(100px, .7fr) auto", gap: 8, alignItems: "end" }}>
        <Field label="نام درس"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="تاریخ" group><DatePicker value={f.date} minYear={1405} ariaLabel="تاریخ امتحان" onChange={(v) => setF((p) => ({ ...p, date: v }))} /></Field>
        <Field label="ساعت" group><TimePicker value={f.time} ariaLabel="ساعت امتحان" onChange={(v) => setF((p) => ({ ...p, time: v }))} /></Field>
        <span style={{ display: "flex", gap: 6, paddingBottom: 4 }}>
          <button className="btn primary" disabled={!f.title.trim() || !f.date.trim()} onClick={save}>{edit ? "ذخیره" : "افزودن"}</button>
          {edit && <button className="btn" onClick={() => { setEdit(null); setF({ title: "", date: "", time: "" }); }}>انصراف</button>}
        </span>
      </div>
      <div style={{ minHeight: 330 }}>{/* جا برای باز شدن تقویم و ساعت */}
      <table className="data exam-items">
        <thead><tr><th>درس</th><th>تاریخ</th><th>ساعت</th><th>وضعیت</th><th /></tr></thead>
        <tbody>
          {row.items.map((it) => (
            <tr key={it.id}>
              <td><strong>{it.title}</strong>{clashIds.has(it.id) && <span className="badge red" style={{ marginInlineStart: 6 }}>تداخل</span>}</td><td style={{ whiteSpace: "nowrap" }}>{it.weekday} <bdi>{faDigits(it.date)}</bdi></td><td className="num">{faDigits(it.time || "—")}</td><td style={{ color: STATE[it.state].color }}>{STATE[it.state].label}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                <button className="btn sm" onClick={() => { setEdit(it.id); setF({ title: it.title, date: it.date, time: it.time || "" }); }}>ویرایش</button>{" "}
                <button className="btn sm ghost-danger" aria-label="حذف امتحان" onClick={() => del(it.id)}><Icon name="trash" size={14} /></button>
              </td>
            </tr>
          ))}
          {!row.items.length && <tr><td colSpan={5} className="muted">هنوز امتحانی ثبت نشده.</td></tr>}
        </tbody>
      </table>
      </div>
    </Modal>
  );
}

export default function Exams() {
  const { user, users } = useSession();
  const readOnly = isReadOnly(user);
  const isFull = user?.role === "دسترسی_کل";
  const meta = useApi(() => api.get("/exams/terms"), []);
  const saved = (() => { try { return JSON.parse(localStorage.getItem(LS_KEY) || "null"); } catch { return null; } })();
  const [year, setYear] = useState(saved?.year || 1405);
  const [term, setTerm] = useState(saved?.term || "مهر");
  const [q, setQ] = useState("");
  const [err, setErr] = useState(null);
  const [itemsFor, setItemsFor] = useState(null);
  const [resp, setResp] = useState("all"); // all | none | شناسه‌ی مسئول
  const [status, setStatus] = useState("");
  const [exporting, setExporting] = useState(false);
  useEffect(() => { try { localStorage.setItem(LS_KEY, JSON.stringify({ year, term })); } catch { /* */ } }, [year, term]);
  const list = useApi(() => api.get("/exams", { year, term }), [year, term]);
  const data = list.data;
  const groups = useMemo(() => {
    const m = new Map();
    for (const r of data?.items || []) {
      const key = r.responsible_id ? String(r.responsible_id) : "none";
      const g = m.get(key) || { key, name: r.responsible || "بدون مسئول", count: 0 };
      g.count += 1; m.set(key, g);
    }
    return [...m.values()].sort((x, y) => (x.key === "none") - (y.key === "none") || x.name.localeCompare(y.name, "fa"));
  }, [data]);
  const pick = groups.some((g) => g.key === resp) ? resp : "all"; // مسئولی که در این ترم/حالت دانشجو ندارد ← همه
  const all = useMemo(() => (data?.items || []).map((r) => ({ ...r, _today: data.today })), [data]);
  const online = data?.mode !== "inperson";
  const clashes = useMemo(() => findClashes(all, data?.today || ""), [all, data]);
  const mine = useMemo(() => all.filter((r) => pick === "all" || String(r.responsible_id || "none") === pick), [all, pick]);
  const statuses = STATUS_FILTERS.filter((s) => !s[3] || online);
  const st = statuses.find((s) => s[0] === status);
  const myClashes = clashes.groups.filter((g) => g.list.some((x) => mine.includes(x.row)));
  const rows = useMemo(() => mine.filter((r) => (!st || st[2](r, online, clashes.ids))
    && (!q || `${r.full_name} ${r.code || ""} ${r.national_id || ""} ${r.university || ""} ${r.responsible || ""}`.includes(q.trim()))), [mine, q, st, online, clashes]);
  const maxItems = Math.max(0, ...rows.map((r) => r.items.length));
  const assignable = (users || []).filter((u) => u.role !== "مهندس_ناظر");

  const run = async (p) => { setErr(null); try { await p; await list.reload(); } catch (e) { setErr(e); } };
  const patch = (r, body) => run(api.patch(`/exams/${r.id}`, body));
  const setMode = (m) => run(api.put("/exams/mode", { year, term, mode: m }));
  const toggle = (it) => run(api.put(`/exams/items/${it.id}/done`, { done: it.state !== "done" }));

  if (meta.loading && !meta.data) return <Loading />;
  if (meta.error) return <ErrorBox error={meta.error} />;
  const years = meta.data.years;

  return (
    <>
      <section className="card">
        <div className="card-head" style={{ alignItems: "center", gap: 16 }}>
          <h2 style={{ fontSize: 22 }}>سیستم امتحانات</h2>
          <Field label="سال">
            <select className="select" value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {years.map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
            </select>
          </Field>
          <div role="tablist" aria-label="ترم" style={{ display: "flex", gap: 6 }}>
            {TERMS.map((t) => (
              <button key={t} role="tab" aria-selected={term === t} className={`btn${term === t ? " primary" : ""}`} onClick={() => setTerm(t)}>ترم {t}</button>
            ))}
          </div>
          <Lever mode={data?.mode || "online"} disabled={!data?.can_toggle || readOnly} onChange={setMode} />
        </div>
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>
          {online
            ? "آنلاین: مسئول امتحان را مدیر/دسترسی کل تعیین می‌کند. هر امتحان را مسئول، مدیر یا دسترسی کل با کلیک سبز می‌کنند؛ اگر تاریخش بگذرد و سبز نشود قرمز می‌شود و فقط دسترسی کل سبزش می‌کند."
            : "حضوری: مسئول هر دانشجو خودکار کارشناس ستادی اوست؛ فقط ✅ (کلاً انجام شد) یا ❌ (انجام نشد). داده‌ی بخش آنلاین سر جایش می‌ماند."}
          {" "}دانشجو از صفحه‌ی پرونده‌اش («افزودن به امتحانات») به این لیست اضافه می‌شود.
        </p>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <input className="input" placeholder="جستجو: نام، کد، کد ملی، دانشگاه، مسئول" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: "1 1 260px", maxWidth: 360 }} />
          <button className="btn outline" style={{ marginInlineStart: "auto" }} disabled={!all.length} onClick={() => setExporting(true)}><Icon name="download" size={16} />خروجی اکسل</button>
        </div>
        {groups.length > 0 && (
          <div role="group" aria-label="فیلتر مسئول امتحان" style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 13, fontWeight: 700 }}>دانشجویان:</span>
            {[{ key: "all", name: "همه", count: all.length }, ...groups].map((g) => (
              <button key={g.key} type="button" className={`btn sm${pick === g.key ? " primary" : ""}`} aria-pressed={pick === g.key} onClick={() => setResp(g.key)}>
                {g.name} ({faDigits(g.count)})</button>
            ))}
          </div>
        )}
        {all.length > 0 && (
          <div role="group" aria-label="فیلتر وضعیت" style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 13, fontWeight: 700 }}>وضعیت:</span>
            {[["", "همه", () => true], ...statuses].map(([k, label, fn]) => {
              const n = mine.filter((r) => fn(r, online, clashes.ids)).length;
              return <button key={k} type="button" className={`btn sm${(st ? status : "") === k ? " primary" : ""}`} aria-pressed={(st ? status : "") === k} disabled={!n && status !== k} onClick={() => setStatus(k)}>{label} ({faDigits(n)})</button>;
            })}
          </div>
        )}
        {online && all.length > 0 && (
          <div className="exam-days">
            <DayBox title="امروز" date={data.today} rows={mine} clashIds={clashes.ids} isFull={isFull} onToggle={toggle} />
            <DayBox title="فردا" date={data.tomorrow} rows={mine} clashIds={clashes.ids} isFull={isFull} onToggle={toggle} />
          </div>
        )}
        {online && myClashes.length > 0 && (
          <div className="alarm red" style={{ alignItems: "flex-start" }}>
            <Icon name="warn" />
            <div className="txt"><strong>تداخل ساعت امتحان (فاصله‌ی کمتر از یک ساعت): {faDigits(myClashes.length)} مورد</strong>
              {myClashes.map((g) => <span key={g.key}>{g.who} — {g.weekday} <bdi>{faDigits(g.date)}</bdi>: {g.list.map((x) => `ساعت ${faDigits(x.it.time)} ${x.it.title} (${x.row.full_name})`).join("، ")}</span>)}
            </div>
          </div>
        )}
        {err && <ErrorBox error={err} />}
        {list.error && <ErrorBox error={list.error} />}
        {list.loading && !data ? <Loading /> : !rows.length ? <Empty>{q || st ? "موردی پیدا نشد." : `هنوز دانشجویی در امتحانات ترم ${term} ${faDigits(year)} نیست.`}</Empty> : (
          <div className="table-wrap">
            <table className="data exam-table">
              <thead>
                <tr>
                  <th>#</th><th>دانشجو</th><th>مسئول امتحان</th><th>پرداخت هزینه‌ی امتحان</th><th>فایل‌ها</th>
                  <th>ریلاین (نام کاربری / رمز)</th><th>هم‌آوا (نام کاربری / رمز)</th><th>دانشگاه فعلی</th>
                  {online ? <>{Array.from({ length: maxItems }, (_, i) => <th key={i}>امتحان {faDigits(i + 1)}</th>)}<th /></> : <th>نتیجه</th>}
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((r, idx) => (
                  <tr key={r.id}>
                    <td className="num">{faDigits(idx + 1)}</td>
                    <td style={{ whiteSpace: "nowrap" }}><Link to={`/cases/${r.case_id}`}><strong>{r.full_name}</strong></Link>
                      {r.code && <div className="muted ltr num" style={{ fontSize: 12 }}>{faDigits(r.code)}</div>}</td>
                    <td>
                      {r.can.assign
                        ? <select className="select" aria-label="مسئول امتحان" value={r.responsible_id || ""} style={{ minWidth: 130 }}
                            onChange={(e) => patch(r, { responsible_id: e.target.value ? Number(e.target.value) : null })}>
                            <option value="">— انتخاب —</option>
                            {assignable.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                          </select>
                        : (r.responsible || <span className="muted">—</span>)}
                    </td>
                    <td><PayCell row={r} onPatch={(b) => patch(r, b)} onDecide={(s) => run(api.put(`/exams/${r.id}/payment`, { status: s }))} /></td>
                    <td><FileButtons row={r} onError={setErr} onDone={list.reload} /></td>
                    <td><div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                      <SecretCell row={r} field="relyn_user" label="نام کاربری ریلاین" onSave={(b) => patch(r, b)} />
                      {r.can.secret && <SecretCell row={r} field="relyn_pass" label="رمز ریلاین" onSave={(b) => patch(r, b)} />}</div></td>
                    <td><div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                      <SecretCell row={r} field="hamava_user" label="نام کاربری هم‌آوا" onSave={(b) => patch(r, b)} />
                      {r.can.secret && <SecretCell row={r} field="hamava_pass" label="رمز هم‌آوا" onSave={(b) => patch(r, b)} />}</div></td>
                    <td>{r.university || <span className="muted">—</span>}</td>
                    {online ? <>
                      {Array.from({ length: maxItems }, (_, i) => <td key={i}>{r.items[i] ? <ExamCell it={r.items[i]} row={r} isFull={isFull} clash={clashes.ids.has(r.items[i].id)} onToggle={toggle} /> : null}</td>)}
                      <td>{r.can.work && <button className="btn sm" onClick={() => setItemsFor(r.id)}><Icon name="plus" size={14} /> امتحان‌ها</button>}</td>
                    </> : (
                      <td style={{ whiteSpace: "nowrap" }}>
                        {[[true, "✅", "کلاً انجام شد", "green"], [false, "❌", "انجام نشد", "red"]].map(([val, ic, label, c]) => (
                          <button key={label} className="btn" disabled={!r.can.work} title={label} aria-label={label} aria-pressed={r.done === val}
                            onClick={() => run(api.put(`/exams/${r.id}/done`, { done: r.done === val ? null : val }))}
                            style={{ fontSize: 22, padding: "2px 10px", marginInlineEnd: 4, opacity: r.done === val || r.done == null ? 1 : .35,
                              ...(r.done === val ? { background: `var(--${c}-50)`, borderColor: `var(--${c})` } : {}) }}>{ic}</button>
                        ))}
                        {r.done_by && r.done != null && <div className="muted" style={{ fontSize: 11 }}>{r.done_by}</div>}
                      </td>
                    )}
                    <td>{r.can.remove && <button className="btn sm ghost-danger" title="حذف از امتحانات این ترم" aria-label="حذف از امتحانات این ترم"
                      onClick={() => window.confirm(`«${r.full_name}» از امتحانات ترم ${term} ${faDigits(year)} (آنلاین و حضوری) حذف شود؟`) && run(api.del(`/exams/${r.id}`))}><Icon name="trash" size={14} /></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {itemsFor && all.find((r) => r.id === itemsFor) && (
        <ItemsModal row={all.find((r) => r.id === itemsFor)} clashIds={clashes.ids} onClose={() => setItemsFor(null)} onChanged={list.reload} />
      )}
      {exporting && <ExportModal year={year} term={term} online={online} groups={groups} total={all.length} canSecret={all.some((r) => r.can.secret)} onClose={() => setExporting(false)} />}
    </>
  );
}

// دکمه‌ی صفحه‌ی پرونده: افزودن این دانشجو به امتحانات یک سال/ترم
export function AddToExams({ caseId }) {
  const [open, setOpen] = useState(false);
  const [year, setYear] = useState(1405);
  const [term, setTerm] = useState("مهر");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const terms = useApi(() => api.get(`/exams/case/${caseId}`), [caseId]);
  const meta = useApi(() => api.get("/exams/terms"), []);
  const add = async () => {
    setBusy(true); setErr(null);
    try { await api.post("/exams", { case_id: caseId, year, term }); setOpen(false); terms.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <>
      <span style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
        <button className="btn sm outline no-print" onClick={() => setOpen(true)}><Icon name="plus" size={14} /> افزودن به امتحانات</button>
        {(terms.data || []).map((t) => <Link key={`${t.year}-${t.term}`} to="/exams" className="badge blue"
          onClick={() => { try { localStorage.setItem(LS_KEY, JSON.stringify(t)); } catch { /* */ } }}>امتحانات {t.term} {faDigits(t.year)}</Link>)}
      </span>
      {open && (
        <Modal title="افزودن به سیستم امتحانات" onClose={() => setOpen(false)}
          actions={<><button className="btn primary" disabled={busy} onClick={add}>افزودن</button><button className="btn" onClick={() => setOpen(false)}>انصراف</button></>}>
          {err && <ErrorBox error={err} />}
          <Field label="سال"><select className="select" value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {(meta.data?.years || [1405]).map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}</select></Field>
          <Field label="ترم" group><span style={{ display: "flex", gap: 6 }}>{TERMS.map((t) => (
            <button key={t} type="button" className={`btn${term === t ? " primary" : ""}`} onClick={() => setTerm(t)}>ترم {t}</button>))}</span></Field>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>دانشجو در هر دو بخش آنلاین و حضوریِ این ترم قرار می‌گیرد (داده‌ی هر بخش جداست).</p>
        </Modal>
      )}
    </>
  );
}
