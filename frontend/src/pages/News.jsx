import PageIcon from "../components/PageIcon.jsx";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { Empty, ErrorBox, Field, Loading } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { isAdmin, useSession } from "../lib/session.jsx";
import { daysLeftFa, faDateTime, faDigits, faNum } from "../lib/format.js";

// D-82: اطلاعیه‌های آنلاین سازمان سنجش، تا از تمدیدها و زمان‌های جدید جا نمانیم
const FILTERS = [
  { key: "relevant", label: "مرتبط با موسسه" },
  { key: "important", label: "مهم", red: true },
  { key: "unread", label: "خوانده‌نشده" },
  { key: "upcoming", label: "مهلت / تاریخ پیشِ رو" },
  { key: "hidden", label: "کنار گذاشته‌شده (غیرضروری)", admin: true },  // D-195: فقط مدیر، برای اطمینان از فیلتر
];
const LEVEL_FILTERS = [["", "همه‌ی آزمون‌ها"], ["02", "کاردانی"], ["03", "کارشناسی ناپیوسته"], ["06", "سراسری / پیوسته"], ["04", "کارشناسی ارشد"]];
const TOPIC_CLASS = { "تمدید": "red", "نتایج": "yellow", "ثبت‌نام": "blue", "انتخاب رشته": "blue", "ظرفیت تکمیلی": "blue" };

export function DueBadge({ item }) {
  if (!item.key_date) return null;
  const n = item.days_left;
  const cls = n != null && n <= 3 ? "red" : n != null && n <= 10 ? "yellow" : "gray";
  return <span className={`badge ${cls}`}><Icon name="clock" size={14} /><span className="ltr">{faDigits(item.key_date)}</span><span>({daysLeftFa(n)})</span></span>;
}

function NewsRow({ item, onRead }) {
  const unread = !item.read_at;
  return (
    <li className={"news-row" + (unread ? " unread" : "") + (item.urgent ? " urgent" : "")}>
      <span className="news-dot" aria-label={unread ? "خوانده‌نشده" : "خوانده‌شده"} />
      <div className="news-body">
        <a href={item.url} target="_blank" rel="noreferrer" className="news-title" onClick={() => unread && onRead(item, true)}>
          {item.title} <Icon name="external" size={14} />
        </a>
        <div className="news-tags">
          {(item.topics || []).map((t) => <span key={t} className={`badge ${TOPIC_CLASS[t] || "gray"}`}>{t}</span>)}
          {(item.exams || []).map((e) => <span key={e} className="badge gray">{e}</span>)}
          <DueBadge item={item} />
        </div>
        {item.summary && <p className="news-summary">{item.summary}</p>}
        <span className="muted" style={{ fontSize: 12 }}>
          {item.source_name} · {item.published_date ? `تاریخ خبر ${faDigits(item.published_date)} · ` : ""}دیده‌شده {faDateTime(item.first_seen_at)}
        </span>
      </div>
      <button className="btn sm" onClick={() => onRead(item, unread)}>{unread ? "خوانده شد" : "خوانده‌نشده"}</button>
    </li>
  );
}

function Sources({ onChanged }) {
  const sources = useApi(() => api.get("/news/sources"), []);
  const [f, setF] = useState({ name: "", url: "", item_pattern: "" });
  const [error, setError] = useState(null);
  const add = async () => {
    try {
      await api.post("/news/sources", { ...f, item_pattern: f.item_pattern || null });
      setF({ name: "", url: "", item_pattern: "" });
      sources.reload();
      onChanged();
    } catch (e) {
      setError(e);
    }
  };
  const toggle = async (s) => {
    await api.patch(`/news/sources/${s.id}`, { enabled: !s.enabled });
    sources.reload();
  };
  return (
    <details className="card">
      <summary style={{ cursor: "pointer", fontWeight: 800 }}>منبع‌های پایش ({faNum(sources.data?.length || 0)})</summary>
      <ErrorBox error={error || sources.error} />
      <div className="table-wrap">
        <table className="data">
          <thead><tr><th>نام</th><th>آدرس</th><th>آخرین بررسی موفق</th><th>خبرهای صفحه</th><th>وضعیت</th><th></th></tr></thead>
          <tbody>
            {(sources.data || []).map((s) => (
              <tr key={s.id}>
                <td>{s.name}</td>
                <td className="ltr" style={{ fontSize: 12 }}>{s.url}</td>
                <td>{faDateTime(s.last_ok_at)}</td>
                <td>{s.last_found == null ? "—" : faNum(s.last_found)}</td>
                <td>{s.last_error ? <span className="badge red" title={s.last_error}>خطا در آخرین تلاش</span> : s.enabled ? <span className="badge green">فعال</span> : <span className="badge gray">خاموش</span>}</td>
                <td><button className="btn sm" onClick={() => toggle(s)}>{s.enabled ? "خاموش کن" : "روشن کن"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="form-grid">
        <Field label="نام منبع"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="مثلاً سایت پذیرش سنجش" /></Field>
        <Field label="آدرس صفحه‌ی اطلاعیه‌ها"><input className="input ltr" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="https://www.sanjesh.org/..." /></Field>
        <Field label="الگوی آدرس خبر (اختیاری)" hint="خالی = الگوی پیش‌فرض؛ برای سایت‌های دیگر لازم می‌شود"><input className="input ltr" value={f.item_pattern} onChange={(e) => setF({ ...f, item_pattern: e.target.value })} /></Field>
      </div>
      <button className="btn outline" style={{ alignSelf: "flex-start" }} disabled={f.name.length < 2 || !/^https?:\/\//.test(f.url)} onClick={add}>+ افزودن منبع</button>
    </details>
  );
}

export default function News() {
  const [params, setParams] = useSearchParams();
  const filter = params.get("filter") || "relevant";
  const admin = isAdmin(useSession().user);
  const level = params.get("level") || "";
  const [q, setQ] = useState("");
  const [qApplied, setQApplied] = useState("");
  const [checking, setChecking] = useState(false);
  const [checkMsg, setCheckMsg] = useState(null);
  const [error, setError] = useState(null);
  const summary = useApi(() => api.get("/news/summary"), []);
  const list = useApi(() => api.get("/news", { filter, level, q: qApplied, page_size: 100 }), [filter, level, qApplied]);

  const setParam = (k, v) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    setParams(next, { replace: true });
  };
  const reloadAll = () => { summary.reload(); list.reload(); window.dispatchEvent(new Event("news-changed")); };

  const checkNow = async () => {
    setChecking(true);
    setError(null);
    try {
      const r = await api.post("/news/refresh");
      const failed = r.results.filter((x) => !x.ok);
      setCheckMsg(failed.length ? null : r.new ? `${faNum(r.new)} اطلاعیه‌ی تازه پیدا شد.` : "اطلاعیه‌ی تازه‌ای نبود.");
      reloadAll();
    } catch (e) {
      setError(e);
    } finally {
      setChecking(false);
    }
  };
  const markRead = async (item, read) => {
    await api.post(`/news/${item.id}/read`, undefined, { read: read ? "true" : "false" });
    reloadAll();
  };
  const readAll = async () => {
    await api.post("/news/read-all");
    reloadAll();
  };

  const s = summary.data;
  const counts = list.data?.counts || {};
  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow">
          <h1>اطلاعیه‌های سنجش</h1>
          <span className="muted">
            {s?.last_ok_at ? `آخرین بررسی موفق: ${faDateTime(s.last_ok_at)}` : "هنوز بررسی موفقی انجام نشده"} · بررسی خودکار هر ۳۰ دقیقه
          </span>
        </div>
        <button className="btn" onClick={readAll} disabled={!counts.unread}>همه خوانده شد</button>
        <button className="btn primary" onClick={checkNow} disabled={checking}><Icon name="refresh" size={18} />{checking ? "در حال بررسی سایت…" : "بررسی همین حالا"}</button>
      </header>

      <ErrorBox error={error || summary.error} />
      {checkMsg && <div className="alarm green" role="status"><Icon name="check" />{checkMsg}</div>}
      {s?.errors?.map((e) => (
        <div key={e.name} className="alarm red" role="alert">
          <Icon name="warn" />
          <div className="txt"><strong>سایت «{e.name}» در آخرین تلاش باز نشد</strong><span className="ltr" style={{ fontSize: 12 }}>{e.error}</span>
            <span>اینترنت یا فیلترشکن کامپیوتر سرور را بررسی کنید؛ سامانه خودش دوباره امتحان می‌کند.</span></div>
        </div>
      ))}

      {s?.upcoming?.length > 0 && (
        <section className="card" aria-labelledby="due-h">
          <div className="card-head"><h2 id="due-h">مهلت‌ها و تاریخ‌های پیشِ رو</h2><span className="muted" style={{ fontSize: 12 }}>از متن اطلاعیه‌ها؛ قبل از اقدام، متن اصلی را ببینید</span></div>
          <ul className="due-list">
            {s.upcoming.map((u) => (
              <li key={u.id}><DueBadge item={u} /><a href={u.url} target="_blank" rel="noreferrer">{u.title}</a></li>
            ))}
          </ul>
        </section>
      )}

      <section className="card" aria-label="فهرست اطلاعیه‌ها">
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          {FILTERS.filter((fl) => !fl.admin || admin).map((fl) => (
            <button key={fl.key} className={"chip" + (fl.red ? " red" : "")} aria-pressed={filter === fl.key} onClick={() => setParam("filter", fl.key === "relevant" ? "" : fl.key)}>
              {fl.label}<span className="chip-n">{faNum(counts[fl.key] ?? 0)}</span>
            </button>
          ))}
          <select className="select" style={{ width: 190 }} aria-label="آزمون" value={level} onChange={(e) => setParam("level", e.target.value)}>
            {LEVEL_FILTERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <form className="search" style={{ marginInlineStart: "auto", minWidth: 240 }} onSubmit={(e) => { e.preventDefault(); setQApplied(q.trim()); }} role="search">
            <Icon name="search" size={16} />
            <label className="sr-only" htmlFor="nq">جستجو در اطلاعیه‌ها</label>
            <input id="nq" type="search" placeholder="جستجو در عنوان و متن…" value={q} onChange={(e) => setQ(e.target.value)} />
          </form>
        </div>
        <ErrorBox error={list.error} />
        {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? (
          <Empty>{counts.all ? "اطلاعیه‌ای با این فیلتر نیست." : "هنوز اطلاعیه‌ای دریافت نشده. «بررسی همین حالا» را بزنید."}</Empty>
        ) : (
          <ul className="news-list">{list.data.items.map((it) => <NewsRow key={it.id} item={it} onRead={markRead} />)}</ul>
        )}
      </section>

      <Sources onChanged={reloadAll} />
    </>
  );
}
