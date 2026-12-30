import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useMemo, useState } from "react";
import Icon from "../components/Icon.jsx";
import { norm } from "../components/ColumnFilter.jsx";
import { Empty, ErrorBox, Loading } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { isReadOnly, useSession } from "../lib/session.jsx";
import { faDigits, faNum } from "../lib/format.js";

// D-192: گزارش کار روزانه — صفحه‌ی سفید برای نوشتن دلخواه؛ تاریخ و ساعت را سامانه خودش ثبت می‌کند.
// مدیر، دسترسی کل و مهندس ناظر گزارش همه را می‌بینند؛ بقیه فقط گزارش‌های خودشان را.
const DRAFT_KEY = "daily-report-draft";
const readDraft = () => { try { return localStorage.getItem(DRAFT_KEY) || ""; } catch { return ""; } };
const writeDraft = (v) => { try { if (v) localStorage.setItem(DRAFT_KEY, v); else localStorage.removeItem(DRAFT_KEY); } catch { /* بدون حافظه‌ی مرورگر هم کار می‌کند */ } };

const toDate = (iso) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "+03:30");
const dayKey = (iso) => toDate(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Tehran" });
const dayLabel = (iso) => toDate(iso).toLocaleDateString("fa-IR-u-ca-persian", { timeZone: "Asia/Tehran", weekday: "long", year: "numeric", month: "long", day: "numeric" });
const timeLabel = (iso) => toDate(iso).toLocaleTimeString("fa-IR", { timeZone: "Asia/Tehran", hour: "2-digit", minute: "2-digit" });

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 15000); return () => clearInterval(t); }, []);
  return (
    <span className="muted" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <Icon name="clock" size={16} />
      {now.toLocaleDateString("fa-IR-u-ca-persian", { timeZone: "Asia/Tehran", weekday: "long", year: "numeric", month: "long", day: "numeric" })}
      {" · ساعت "}{now.toLocaleTimeString("fa-IR", { timeZone: "Asia/Tehran", hour: "2-digit", minute: "2-digit" })}
    </span>
  );
}

const paper = { minHeight: 260, resize: "vertical", background: "#fff", color: "#1a1a1a", lineHeight: 2, fontSize: 15, padding: 16 };

function ReportCard({ r, showUser, onChanged, onError }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(r.text);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.put(`/daily-reports/${r.id}`, { text }); setEditing(false); onChanged(); } catch (e) { onError(e); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!window.confirm("این گزارش حذف شود؟")) return;
    try { await api.del(`/daily-reports/${r.id}`); onChanged(); } catch (e) { onError(e); }
  };
  return (
    <article style={{ border: "1px solid var(--line)", borderRadius: 10, padding: "12px 14px", background: "var(--panel)", display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        {showUser && <strong>{r.user || "—"}</strong>}
        <span className="muted" style={{ fontSize: 13 }}>ساعت {timeLabel(r.created_at)}{r.updated_at ? ` · ویرایش ساعت ${timeLabel(r.updated_at)}` : ""}</span>
        {r.editable && !editing && (
          <span style={{ marginInlineStart: "auto", display: "flex", gap: 6 }} className="no-print">
            <button className="btn sm" onClick={() => { setText(r.text); setEditing(true); }}>ویرایش</button>
            <button className="btn sm ghost-danger" onClick={remove} aria-label="حذف گزارش"><Icon name="trash" size={16} /></button>
          </span>
        )}
      </div>
      {editing ? (
        <>
          <textarea className="input" style={{ ...paper, minHeight: 160 }} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn primary sm" disabled={busy || !text.trim()} onClick={save}>ذخیره</button>
            <button className="btn sm" onClick={() => setEditing(false)}>انصراف</button>
          </div>
        </>
      ) : (
        <div style={{ whiteSpace: "pre-wrap", lineHeight: 2, overflowWrap: "anywhere" }}>{r.text}</div>
      )}
    </article>
  );
}

export default function DailyReports() {
  const { user, users } = useSession();
  const readOnly = isReadOnly(user);
  const [days, setDays] = useState(30);
  const [who, setWho] = useState("");
  const [q, setQ] = useState("");
  const [draft, setDraft] = useState(readDraft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(false);
  const list = useApi(() => api.get("/daily-reports", { days, ...(who ? { user_id: who } : {}) }), [days, who]);
  const seeAll = !!list.data?.see_all;

  useEffect(() => { writeDraft(draft); }, [draft]);

  const submit = async () => {
    if (!draft.trim()) return;
    setBusy(true); setError(null);
    try { await api.post("/daily-reports", { text: draft }); setDraft(""); setSaved(true); setTimeout(() => setSaved(false), 3000); list.reload(); }
    catch (e) { setError(e); } finally { setBusy(false); }
  };

  const items = (list.data?.items || []).filter((r) => !q || norm(`${r.text} ${r.user || ""}`).includes(norm(q)));
  const groups = useMemo(() => {
    const m = new Map();
    for (const r of items) { const k = dayKey(r.created_at); if (!m.has(k)) m.set(k, []); m.get(k).push(r); }
    return [...m.values()];
  }, [items]);
  const staff = (users || []).filter((u) => u.active !== false);

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>گزارش کار روزانه</h1>
          <span className="muted">{seeAll ? "گزارش کار همه‌ی کاربران را این‌جا می‌بینید." : "گزارش کارتان را بنویسید؛ فقط خودتان و مدیران آن را می‌بینند."} تاریخ و ساعت را سامانه خودش ثبت می‌کند.</span></div>
        <Clock />
      </header>
      <ErrorBox error={error || list.error} />

      {!readOnly && (
        <section className="card no-print">
          <label htmlFor="daily-report-text" style={{ fontWeight: 800 }}>گزارش امروز</label>
          <textarea id="daily-report-text" className="input" style={paper} value={draft} placeholder="کارهایی که امروز انجام دادید را بنویسید…"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(); }} />
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <button className="btn primary" disabled={busy || !draft.trim()} onClick={submit}><Icon name="check" size={16} /> ثبت گزارش</button>
            <span className="muted" style={{ fontSize: 13 }}>{saved ? "ثبت شد ✔" : "نوشته‌ی ثبت‌نشده تا ثبت، روی همین کامپیوتر نگه داشته می‌شود. (Ctrl+Enter = ثبت)"}</span>
          </div>
        </section>
      )}

      <section className="card">
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ marginInlineEnd: "auto" }}>{seeAll ? "گزارش‌ها" : "گزارش‌های من"}</h2>
          {seeAll && (
            <select className="select" value={who} onChange={(e) => setWho(e.target.value)} aria-label="کاربر">
              <option value="">همه‌ی کاربران</option>
              {staff.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </select>
          )}
          <select className="select" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="بازه">
            <option value={1}>امروز</option>
            <option value={7}>۷ روز اخیر</option>
            <option value={30}>۳۰ روز اخیر</option>
            <option value={90}>۹۰ روز اخیر</option>
            <option value={0}>همه</option>
          </select>
          <div className="search" style={{ flex: "0 1 260px" }}><Icon name="search" size={16} />
            <input className="input" placeholder="جستجو در متن…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        </div>
        {list.loading && !list.data ? <Loading /> : !groups.length ? <Empty>{q ? "چیزی با این جستجو پیدا نشد." : "در این بازه گزارشی ثبت نشده."}</Empty> : (
          groups.map((g) => (
            <div key={dayKey(g[0].created_at)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ fontWeight: 800, borderBottom: "1px solid var(--line)", paddingBottom: 4, marginTop: 6 }}>
                {dayLabel(g[0].created_at)} <span className="muted" style={{ fontWeight: 400, fontSize: 13 }}>· {faNum(g.length)} گزارش</span>
              </div>
              {g.map((r) => <ReportCard key={r.id} r={r} showUser={seeAll} onChanged={list.reload} onError={setError} />)}
            </div>
          ))
        )}
        {!!items.length && <span className="muted" style={{ fontSize: 12 }}>{faDigits(items.length)} گزارش</span>}
      </section>
    </>
  );
}
