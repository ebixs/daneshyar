import PageIcon from "../components/PageIcon.jsx";
import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import WosoolPeople from "../components/WosoolPeople.jsx";
import WosoolDues from "../components/WosoolDues.jsx";
import DebtBoard from "../components/DebtBoard.jsx";
import { Empty, ErrorBox, Loading } from "../components/ui.jsx";
import { api, tokenStore } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { can, hasRole, isAdmin, useSession } from "../lib/session.jsx";
import { faDateTime, faDigits, faNum } from "../lib/format.js";

// D-113: «ماشین وصول مطالبات» داخل سامانه — فقط مالی (حسابداری)، مدیر و دسترسی کل

const STATS = [
  ["new_count", "رکورد جدید"], ["duplicate_count", "term تکراری"], ["mismatch_count", "مغایرت (بررسی دستی)"],
  ["red_count", "قرمز جدید"], ["representation_count", "نمایندگی جدید"], ["coach_count", "کارشناس تخصیص‌یافته"],
  ["paid_new_count", "تسویه‌شده‌ی جدید"], ["no_coach", "نفر بدون کارشناس"],
];

// D-194: فقط اکسل حسابداری — سامانه خودش جدول main_sheet_ahmadi آخرین خروجی را خالی و با این فایل پر می‌کند
function AccountingUpload({ runs, busy, setBusy, setError, onDone }) {
  const input = useRef(null);
  const [drag, setDrag] = useState(false);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const okRuns = (runs || []).filter((r) => r.status === "OK" && r.has_output);
  const [baseId, setBaseId] = useState("");
  const base = baseId || okRuns[0]?.id || "";

  const reset = () => { setFile(null); setPreview(null); if (input.current) input.current.value = ""; };
  const pick = async (f, b = base) => {
    if (!f) return;
    setError(null); setBusy(true); setPreview(null); setFile(f);
    try {
      const fd = new FormData(); fd.append("file", f); if (b) fd.append("base_run_id", b);
      setPreview(await api.upload("/wosool/accounting/preview", fd));
    } catch (e) { setError(e); reset(); } finally { setBusy(false); }
  };
  const run = async () => {
    setError(null); setBusy(true);
    try {
      const fd = new FormData(); fd.append("file", file); if (base) fd.append("base_run_id", base);
      onDone(await api.upload("/wosool/runs/from-accounting", fd));
      reset();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };

  if (!okRuns.length) {
    return <section className="card"><Empty>هنوز پردازش موفقی نیست؛ بار اول «فایل کامل وصول» (پایین) را پردازش کنید.</Empty></section>;
  }
  return (
    <section className="card" aria-label="اکسل حسابداری"
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); if (!busy) pick(e.dataTransfer.files[0]); }}
      style={{ alignItems: "center", textAlign: "center", padding: 28, border: `2px dashed ${drag ? "var(--blue)" : "var(--line, #dfe3e8)"}` }}>
      <Icon name="wallet" size={36} />
      <strong>اکسل حسابداری را این‌جا رها کنید یا انتخاب کنید</strong>
      <span className="muted" style={{ fontSize: 13, maxWidth: 680 }}>
        همان فایلی که حسابداری می‌دهد (ستون‌های ردیف، بانک و شعبه، تاریخ سررسید، مبلغ، معین، تفصیلی). سامانه خودش جدول <b>main_sheet_ahmadi</b> در
        خروجی آخرین پردازش را خالی می‌کند، این فایل را جایش می‌گذارد و پردازش می‌کند — دیگر لازم نیست اکسل را دستی باز و کپی کنید.
      </span>
      <label className="muted" style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", justifyContent: "center" }}>
        فایل پایه (لیست فعلی):
        <select className="select" style={{ width: "auto" }} value={base} disabled={busy}
          onChange={(e) => { setBaseId(e.target.value); if (file) pick(file, e.target.value); }}>
          {okRuns.map((r, i) => <option key={r.id} value={r.id}>{i === 0 ? "آخرین پردازش — " : ""}{faDateTime(r.created_at)}</option>)}
        </select>
      </label>
      <input ref={input} type="file" accept=".xlsx,.xlsm" hidden onChange={(e) => pick(e.target.files[0])} />
      {!preview && <button className="btn primary" disabled={busy} onClick={() => input.current?.click()}>{busy ? "در حال خواندن فایل…" : "انتخاب اکسل حسابداری"}</button>}
      {preview && (
        <div style={{ width: "100%", maxWidth: 720, textAlign: "start", display: "flex", flexDirection: "column", gap: 10 }}>
          <strong>پیش از پردازش، بررسی کنید: «{preview.accounting_file}»</strong>
          <div className="grid-kpi">
            {[["ردیف در اکسل حسابداری", preview.rows], ["قسط جدید (به لیست اضافه می‌شود)", preview.new_terms],
              ["قسط مشترک با لیست فعلی", preview.kept_terms], ["حذف از لیست فعلی به‌عنوان پاس‌شده", preview.removed_as_paid]].map(([l, v]) => (
              <div key={l} className="card kpi" style={{ padding: 12 }}><span className="label">{l}</span><span className="value" style={{ fontSize: 22 }}>{faNum(v)}</span></div>
            ))}
          </div>
          <span className="muted" style={{ fontSize: 13 }}>
            جمع مبلغ: {faNum(preview.total_amount)} ریال
            {preview.date_from && <> · سررسیدها از {faDigits(preview.date_from)} تا {faDigits(preview.date_to)}</>}
            {" "}· لیست فعلی: {faNum(preview.current_terms)} قسط (پردازش {faDateTime(preview.base.created_at)})
          </span>
          {preview.no_term > 0 && <div className="alarm yellow"><Icon name="warn" /><span>{faNum(preview.no_term)} ردیف «ردیف» (شماره قسط) ندارند و در تطبیق حساب نمی‌شوند.</span></div>}
          {preview.duplicate_terms > 0 && <div className="alarm yellow"><Icon name="warn" /><span>{faNum(preview.duplicate_terms)} شماره «ردیف» در اکسل حسابداری تکراری است.</span></div>}
          {preview.warn && (
            <div className="alarm red"><Icon name="warn" /><span><strong>دقت کنید:</strong> {faNum(preview.removed_as_paid)} قسط ({faDigits(Math.round(preview.removed_share * 100))}٪ لیست فعلی) در این فایل نیست و
              «پاس‌شده» حذف می‌شود. اگر فایل حسابداری ناقص یا اشتباه است، پردازش نکنید.</span></div>
          )}
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className={`btn ${preview.warn ? "danger" : "primary"}`} disabled={busy} onClick={run}>{busy ? "در حال پردازش… (چند ثانیه)" : "درست است، پردازش کن"}</button>
            <button className="btn" disabled={busy} onClick={reset}>انصراف</button>
          </div>
        </div>
      )}
    </section>
  );
}

function Result({ run, admin, onDash, onDelete, setError, onPeople }) {
  const [showLog, setShowLog] = useState(false);
  const ok = run.status === "OK";
  return (
    <section className="card" aria-label="نتیجه‌ی پردازش">
      <div className="card-head">
        <h2 style={{ margin: 0 }}>{run.stats?.accounting ? `اکسل حسابداری: ${run.stats.accounting.file}` : run.input_name}</h2>
        <span className={`badge ${ok ? "green" : "red"}`}>{ok ? "انجام شد" : "خطا"}</span>
      </div>
      <span className="muted" style={{ fontSize: 13 }}>{faDateTime(run.created_at)} · {run.created_by}</span>
      {!ok && <div className="alarm red"><span>{run.error}<br />فایل باید شیت‌های <b>main_sheet_ebi</b> و <b>main_sheet_ahmadi</b> با ستون‌های term، telephone، date، price_of_mounth، state، name_family، status، coach، counter را داشته باشد.</span></div>}
      {ok && (
        <>
          <div className="grid-kpi">
            {STATS.filter(([k]) => run.stats?.[k] !== undefined).map(([k, l]) => (
              <div key={k} className="card kpi" style={{ padding: 12 }}>
                <span className="label">{l}</span>
                <span className="value" style={{ fontSize: 24, color: (k === "red_count" || k === "no_coach") && run.stats[k] ? "var(--red)" : undefined }}>{faNum(run.stats[k])}</span>
              </div>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn primary" onClick={() => api.download(`/wosool/runs/${run.id}/output`).catch(setError)}><Icon name="download" size={16} />دانلود خروجی اکسل</button>
            <button className="btn" onClick={() => api.openFile(`/wosool/runs/${run.id}/output/open`, `/wosool/runs/${run.id}/output`).catch(setError)}>باز کردن با Excel</button>
            <button className="btn" onClick={() => onDash(run.id)}><Icon name="chart" size={16} />دیدن در داشبورد مدیریتی</button>
            <button className="btn outline" onClick={() => setShowLog(!showLog)}>{showLog ? "بستن گزارش" : "گزارش کامل پردازش"}</button>
            {admin && <button className="btn sm danger outline" style={{ marginInlineStart: "auto" }} onClick={() => onDelete(run)}>حذف این پردازش</button>}
          </div>
          {run.stats?.no_coach > 0 && <div className="alarm red"><Icon name="warn" /><div className="txt"><strong>{faNum(run.stats.no_coach)} نفر قسط بدون کارشناس دارند</strong><span>افراد تازه‌ای که هیچ سابقه‌ای ندارند. در تب «افراد و کارشناس‌ها» یک بار کارشناسشان را تعیین کنید؛ قسط‌های بعدی خودکار همان کارشناس را می‌گیرند.</span></div>
            <button className="btn sm" onClick={onPeople}>تعیین کارشناس</button></div>}
          {run.stats?.memory_error && <div className="alarm yellow"><span>اعمال حافظه‌ی کارشناس‌ها و توضیح‌ها انجام نشد (خروجی موتور سالم است): {run.stats.memory_error}</span></div>}
          {showLog && <pre className="ltr" style={{ maxHeight: 360, overflow: "auto", fontSize: 12, background: "var(--surface-2, #f4f5f7)", padding: 12, borderRadius: 8, whiteSpace: "pre-wrap", direction: "rtl", textAlign: "right" }}>{run.log || "—"}</pre>}
        </>
      )}
    </section>
  );
}

export default function Wosool() {
  const { user } = useSession();
  const admin = isAdmin(user);
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "process";
  const dashRun = params.get("run") || "";
  const allowed = can(user, "wosool");
  const runs = useApi(() => (allowed ? api.get("/wosool/runs") : Promise.resolve([])), [allowed]);
  const [current, setCurrent] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [drag, setDrag] = useState(false);
  const [fullMode, setFullMode] = useState(false);  // D-194: روش قبلی (فایل کامل وصول)
  const input = useRef(null);

  const process = async (file) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await api.upload("/wosool/runs", fd);
      setCurrent(r);
      runs.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  const showRun = async (id) => {
    setError(null);
    try { setCurrent(await api.get(`/wosool/runs/${id}`)); } catch (e) { setError(e); }
  };
  const openDash = (id) => setParams(id ? { tab: "dashboard", run: String(id) } : { tab: "dashboard" });
  const del = async (run) => {
    if (!window.confirm(`پردازش «${run.input_name}» و فایل‌های ورودی و خروجی‌اش از سرور پاک شود؟`)) return;
    try {
      await api.del(`/wosool/runs/${run.id}`);
      setCurrent(null);
      runs.reload();
    } catch (e) { setError(e); }
  };
  const latest = (runs.data || []).find((r) => r.status === "OK");
  if (!allowed) {
    return <section className="card"><Empty>وصول مطالبات فقط برای مالی (حسابداری)، مدیر و دسترسی کل است.</Empty></section>;
  }
  const dashSrc = `/api/wosool/dashboard?token=${encodeURIComponent(tokenStore.get() || "")}${dashRun ? `&run=${dashRun}` : ""}`;

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>وصول مطالبات</h1>
          <span className="muted">همان «ماشین وصول مطالبات»، داخل سامانه: فایل اکسل را بدهید، تطبیق انجام و خروجی اکسل ساخته می‌شود؛ همه‌ی فایل‌ها روی سرور ذخیره می‌شوند. فقط مالی، مدیر و دسترسی کل.</span></div>
      </header>
      <div className="tabs" role="tablist">
        <button role="tab" className="tab" aria-selected={tab === "process"} onClick={() => setParams({ tab: "process" })}>پردازش اکسل</button>
        <button role="tab" className="tab" aria-selected={tab === "people"} onClick={() => setParams({ tab: "people" })}>افراد و کارشناس‌ها</button>
        <button role="tab" className="tab" aria-selected={tab === "dues"} onClick={() => setParams({ tab: "dues" })}>سررسیدها</button>
        <button role="tab" className="tab" aria-selected={tab === "debt"} onClick={() => setParams({ tab: "debt" })}>انتشار بدهی کل</button>
        <button role="tab" className="tab" aria-selected={tab === "dashboard"} onClick={() => openDash(dashRun || latest?.id)}>داشبورد مدیریتی</button>
      </div>
      <ErrorBox error={error || runs.error} />

      {tab === "process" && (
        <>
          <AccountingUpload runs={runs.data} busy={busy} setBusy={setBusy} setError={setError} onDone={(r) => { setCurrent(r); runs.reload(); }} />
          <button className="btn outline sm" style={{ alignSelf: "flex-start" }} onClick={() => setFullMode(!fullMode)}>
            {fullMode ? "بستن روش قبلی" : "روش قبلی: فایل کامل وصول (با شیت‌های main_sheet_ebi و main_sheet_ahmadi)"}</button>
          {fullMode && <section className="card" aria-label="بارگذاری فایل"
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); process(e.dataTransfer.files[0]); }}
            style={{ alignItems: "center", textAlign: "center", padding: 28, border: `2px dashed ${drag ? "var(--blue)" : "var(--line, #dfe3e8)"}` }}>
            <Icon name="wallet" size={36} />
            <strong>فایل اکسل وصول را این‌جا رها کنید یا انتخاب کنید</strong>
            <span className="muted" style={{ fontSize: 13 }}>شامل شیت‌های main_sheet_ebi (لیست فعلی) و main_sheet_ahmadi (لیست جدید)؛ main_sheet_ahmadi دست نمی‌خورد.</span>
            <input ref={input} type="file" accept=".xlsx,.xlsm" hidden onChange={(e) => process(e.target.files[0])} />
            <button className="btn primary" disabled={busy} onClick={() => input.current?.click()}>{busy ? "در حال پردازش… (چند ثانیه)" : "انتخاب فایل و پردازش"}</button>
          </section>}

          {current && <Result run={current} admin={admin} onDash={openDash} onDelete={del} setError={setError} onPeople={() => setParams({ tab: "people" })} />}

          <section className="card" aria-labelledby="wo-h">
            <h2 id="wo-h" style={{ margin: 0 }}>پردازش‌های قبلی</h2>
            {runs.loading && !runs.data ? <Loading /> : !runs.data?.length ? <Empty>هنوز پردازشی انجام نشده.</Empty> : (
              <div className="table-wrap"><table className="data">
                <thead><tr><th>تاریخ</th><th>فایل</th><th>انجام‌دهنده</th><th>جدید</th><th>مغایرت</th><th>قرمز جدید</th><th>بدون کارشناس</th><th>وضعیت</th><th></th></tr></thead>
                <tbody>{runs.data.map((r) => (
                  <tr key={r.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{faDateTime(r.created_at)}</td><td>{r.stats?.accounting ? <>اکسل حسابداری: {r.stats.accounting.file}</> : r.input_name}</td><td>{r.created_by}</td>
                    <td>{faNum(r.stats?.new_count ?? 0)}</td><td>{faNum(r.stats?.mismatch_count ?? 0)}</td><td>{faNum(r.stats?.red_count ?? 0)}</td>
                    <td style={{ color: r.stats?.no_coach ? "var(--red)" : undefined }}>{r.stats?.no_coach === undefined ? "—" : faNum(r.stats.no_coach)}</td>
                    <td><span className={`badge ${r.status === "OK" ? "green" : "red"}`}>{r.status === "OK" ? "انجام شد" : "خطا"}</span></td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <button className="btn sm" onClick={() => showRun(r.id)}>جزئیات</button>{" "}
                      {r.has_output && <button className="btn sm" onClick={() => api.download(`/wosool/runs/${r.id}/output`).catch(setError)}><Icon name="download" size={14} />خروجی</button>}{" "}
                      {r.has_output && <button className="btn sm outline" onClick={() => openDash(r.id)}>داشبورد</button>}
                    </td>
                  </tr>
                ))}</tbody>
              </table></div>
            )}
          </section>
        </>
      )}

      {tab === "people" && <WosoolPeople admin={admin} />}
      {tab === "dues" && <WosoolDues admin={admin} />}
      {tab === "debt" && <DebtBoard />}

      {tab === "dashboard" && (
        <section className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="no-print" style={{ display: "flex", gap: 8, alignItems: "center", padding: "10px 14px", borderBottom: "1px solid var(--line, #e3e6ea)", flexWrap: "wrap" }}>
            <span className="muted" style={{ fontSize: 13 }}>
              {dashRun ? "داشبورد با خروجی همین پردازش باز شده. " : ""}تاریخچه‌ی داشبورد روی سرور است و همه‌ی کامپیوترها همان را می‌بینند.</span>
            <a className="btn sm" style={{ marginInlineStart: "auto" }} href={dashSrc} target="_blank" rel="noreferrer">باز کردن در پنجره‌ی جدا</a>
          </div>
          <iframe key={dashSrc} title="داشبورد مدیریتی وصول مطالبات" src={dashSrc} style={{ width: "100%", height: "calc(100vh / var(--zoom, 1) - 210px)", minHeight: 640, border: 0, display: "block" }} />
        </section>
      )}
    </>
  );
}
