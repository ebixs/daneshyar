import PageIcon from "../components/PageIcon.jsx";
import { useState } from "react";
import Icon from "../components/Icon.jsx";
import { Empty, ErrorBox, Field } from "../components/ui.jsx";
import DatePicker from "../components/DatePicker.jsx";
import FilteredExport from "../components/FilteredExport.jsx";
import AccountingCodes from "../components/AccountingCodes.jsx";
import { api, saveBlob, tokenStore } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { can, hasRole, useSession } from "../lib/session.jsx";
import { CASE_STATUS, LEVELS, faDigits, todayJalali } from "../lib/format.js";

// گزارش و خروجی اکسل (D-51) + ورود اکسل‌های فعلی موسسه (D-02)
function ExportCard({ title, children, onRun, note }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await onRun();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card">
      <h2>{title}</h2>
      {note && <p className="muted" style={{ margin: 0 }}>{note}</p>}
      <ErrorBox error={error} />
      {children}
      <button className="btn primary" style={{ alignSelf: "flex-start" }} onClick={run} disabled={busy}><Icon name="download" size={16} />{busy ? "در حال ساخت…" : "دانلود اکسل"}</button>
    </section>
  );
}

// D-114: سررسید اقساط — یا از قراردادهای سامانه، یا از main_sheet_ebi فایل وصول مطالبات
function DuesCard({ range, setRange, finance }) {
  const [src, setSrc] = useState("contracts");
  const [runId, setRunId] = useState("");
  const [file, setFile] = useState(null);
  const runs = useApi(() => (finance ? api.get("/wosool/runs") : Promise.resolve([])), [finance]);
  const ok = (runs.data || []).filter((r) => r.has_output);
  const run = async () => {
    if (src === "contracts") return api.download("/reports/installments.xlsx", range);
    const fd = new FormData();
    fd.append("date_from", range.date_from || "");
    fd.append("date_to", range.date_to || "");
    if (file) fd.append("file", file);
    else if (runId) fd.append("run_id", runId);
    const res = await fetch("/api/wosool/dues.xlsx", { method: "POST", headers: { Authorization: `Bearer ${tokenStore.get()}` }, body: fd });
    if (!res.ok) {
      let msg = `خطا ${res.status}`;
      try { msg = (await res.json()).detail || msg; } catch { /* متن خطا نیست */ }
      throw new Error(msg);
    }
    const cd = res.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
    saveBlob(await res.blob(), m ? decodeURIComponent(m[1]) : "سررسید.xlsx");
  };
  return (
    <ExportCard title="سررسید اقساط" onRun={run}
      note={src === "contracts" ? "اقساط قراردادهای فعال سامانه در بازه، برای پیگیری وصول (کنسلی و راکد نمی‌آیند)"
        : "سررسیدهای شیت main_sheet_ebi فایل وصول مطالبات در بازه، با جمع کل، جمع بدون قرمز و جمع قرمز — اکسل جداگانه"}>
      {finance && (
        <Field label="منبع گزارش" group>
          <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
            <label className="check" style={{ margin: 0 }}><input type="radio" name="dsrc" checked={src === "contracts"} onChange={() => setSrc("contracts")} />بر اساس قراردادها</label>
            <label className="check" style={{ margin: 0 }}><input type="radio" name="dsrc" checked={src === "wosool"} onChange={() => setSrc("wosool")} />فایل وصول مطالبات (main_sheet_ebi)</label>
          </div>
        </Field>
      )}
      {src === "wosool" && (
        <div className="form-grid">
          <Field label="کدام فایل" hint="یا یک فایل اکسل دیگر انتخاب کنید (اولویت با فایل انتخابی است)">
            <select className="select" value={runId} onChange={(e) => setRunId(e.target.value)}>
              <option value="">آخرین خروجی پردازش‌شده{ok[0] ? ` (${ok[0].output_name})` : ""}</option>
              {ok.map((r) => <option key={r.id} value={r.id}>{r.output_name}</option>)}
            </select>
          </Field>
          <Field label="یا فایل از کامپیوتر">
            <input className="input" type="file" accept=".xlsx,.xlsm" onChange={(e) => setFile(e.target.files[0] || null)} />
          </Field>
        </div>
      )}
      <div className="form-grid">
        <Field label="از تاریخ"><DatePicker value={range.date_from} clearable={false} onChange={(v) => setRange({ ...range, date_from: v })} /></Field>
        <Field label="تا تاریخ"><DatePicker value={range.date_to} clearable={false} onChange={(v) => setRange({ ...range, date_to: v })} /></Field>
      </div>
    </ExportCard>
  );
}


export default function Reports() {
  const { user } = useSession();
  const periods = useApi(() => api.get("/sanjesh/periods"), []);
  const [cf, setCf] = useState({ status: "", level: "", year: "" });
  const [pid, setPid] = useState("");
  const [sjCode, setSjCode] = useState("all"); // D-176: همه / بدون کد موسسه / با کد موسسه
  const today = todayJalali();
  const [range, setRange] = useState({ date_from: today, date_to: `${Number(today.slice(0, 4))}/12/29` });
  const sorted = [...(periods.data || [])].sort((a, b) => b.id - a.id);
  return (
    <>
      <header className="page-head"><PageIcon /><div className="grow"><h1>گزارش و خروجی</h1><span className="muted">همه‌ی خروجی‌ها اکسل راست‌به‌چپ با فیلتر روی سرستون‌اند</span></div></header>
      <FilteredExport periods={sorted} />
      <div className="grid-2">
        <ExportCard title="لیست خدمات (همه‌ی پرونده‌ها)" note="هر سه وضعیت با هم (D-57)، یا فیلترشده" onRun={() => api.download("/reports/cases.xlsx", cf)}>
          <div className="form-grid">
            <Field label="وضعیت"><select className="select" value={cf.status} onChange={(e) => setCf({ ...cf, status: e.target.value })}><option value="">همه</option>{Object.entries(CASE_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="مقطع"><select className="select" value={cf.level} onChange={(e) => setCf({ ...cf, level: e.target.value })}><option value="">همه</option>{Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="سال ورودی"><input className="input num" value={cf.year} onChange={(e) => setCf({ ...cf, year: e.target.value })} placeholder="همه" /></Field>
          </div>
        </ExportCard>
        <ExportCard title="لیست سنجش" note="«بدون کد موسسه» = هنوز قرارداد نبسته‌اند. «همه‌ی لیست‌ها»: هر نفر یک بار (از تازه‌ترین لیستش) با ستون «لیست سنجش»."
          onRun={() => api.download(`/reports/sanjesh/${pid === "" ? sorted[0]?.id : pid}.xlsx`, { code: sjCode })}>
          {sorted.length ? (
            <div className="form-grid">
              <Field label="دوره"><select className="select" value={pid === "" ? sorted[0]?.id : pid} onChange={(e) => setPid(e.target.value)}>
                <option value="0">همه‌ی لیست‌های سنجش</option>
                {sorted.map((p) => <option key={p.id} value={p.id}>{faDigits(p.title)}</option>)}</select></Field>
              <Field label="کد موسسه"><select className="select" value={sjCode} onChange={(e) => setSjCode(e.target.value)}>
                <option value="all">همه</option>
                <option value="without">فقط بدون کد موسسه (قرارداد نبسته)</option>
                <option value="with">فقط با کد موسسه</option></select></Field>
            </div>
          ) : <Empty>هنوز دوره‌ی سنجشی نیست.</Empty>}
        </ExportCard>
        <DuesCard range={range} setRange={setRange} finance={can(user, "wosool")} />
        <ExportCard title="کنسلی / انصرافی" note="همه با نوع، توضیح، تاریخ، ثبت‌کننده، تأییدکننده و برگشت‌ها" onRun={() => api.download("/reports/withdrawals.xlsx", { space: "cancel" })} />
        <ExportCard title="راکدها" note="همه با دلیل راکد، توضیح، تاریخ، ثبت‌کننده، تأییدکننده و برگشت‌ها" onRun={() => api.download("/reports/withdrawals.xlsx", { space: "dormant" })} />
        <ExportCard title="کسری مدارک" note="مدارک ناقص یا ردشده‌ی پرونده‌های فعال (D-17)" onRun={() => api.download("/reports/missing-docs.xlsx")} />
      </div>
      {/* D-197: «ورود اکسل‌های فعلی موسسه» برداشته شد — اکسل فقط خروجی سامانه است («بایگانی ← اکسل سامانه دانشیار») */}
      {hasRole(user, "دسترسی_کل") && <AccountingCodes />}
    </>
  );
}
