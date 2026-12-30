import PageIcon from "../components/PageIcon.jsx";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { Empty, ErrorBox, Field, Loading, Modal } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { hasRole, useSession } from "../lib/session.jsx";
import { faDateTime, faDigits, faNum } from "../lib/format.js";

// بایگانی و داده‌های قبلی (D-91): مرور پوشه‌ی Mossese، گذاشتن مدارک/قراردادهای قدیمی در پوشه‌ی درست،
// اتصال پوشه‌های قدیمی به پرونده‌ها، و همگام‌سازی اکسل‌های اصلاح‌شده‌ی موسسه.
const size = (n) => (n == null ? "" : n < 1024 * 1024 ? `${faDigits(Math.max(1, Math.round(n / 1024)))} کیلوبایت` : `${faDigits((n / 1048576).toFixed(1))} مگابایت`);

function Browser({ admin }) {
  const [params, setParams] = useSearchParams();
  const path = params.get("path") || "";
  const list = useApi(() => api.get("/archive", { path }), [path]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [newFolder, setNewFolder] = useState(null);
  const go = (p) => { const n = new URLSearchParams(params); if (p) n.set("path", p); else n.delete("path"); setParams(n, { replace: false }); };
  const crumbs = path ? path.split("/") : [];
  const upload = async (files) => {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("path", path);
      [...files].forEach((f) => fd.append("files", f));
      await api.upload("/archive/upload", fd);
      list.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const open = (it, dl) => (dl ? api.download("/archive/file", { path: it.path }) : api.openFile("/archive/open", "/archive/file", { path: it.path })).catch(setError);
  const items = list.data?.items || [];
  return (
    <section className="card">
      <div className="card-head">
        <h2>پوشه‌ی بایگانی</h2>
        <button className="btn sm" onClick={list.reload}><Icon name="refresh" size={15} />به‌روزرسانی</button>
      </div>
      <p className="muted" style={{ margin: 0 }}>همین پوشه‌ی «Mossese» روی کامپیوتر موسسه است. مدارک، قراردادها و اسکن‌های قدیمی را در پوشه‌ی هر نفر بگذارید؛ پوشه‌هایی که به یک پرونده وصل‌اند با برچسب آبی دیده می‌شوند.</p>
      <nav aria-label="مسیر" style={{ display: "flex", flexWrap: "wrap", gap: 4, alignItems: "center", fontSize: 14 }}>
        <button className="btn sm" onClick={() => go("")}><Icon name="home" size={15} />بایگانی</button>
        {crumbs.map((c, i) => (
          <span key={i} style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
            <span className="muted">‹</span>
            <button className="btn sm" aria-current={i === crumbs.length - 1 ? "page" : undefined} onClick={() => go(crumbs.slice(0, i + 1).join("/"))}>{c}</button>
          </span>
        ))}
      </nav>
      <ErrorBox error={error || list.error} />
      {admin && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn outline" onClick={() => setNewFolder("")}><Icon name="plus" size={16} />پوشه‌ی جدید</button>
          <label className="btn primary" style={{ cursor: "pointer" }}><Icon name="upload" size={16} />{busy ? "در حال بارگذاری…" : "بارگذاری فایل (چندتایی)"}
            <input type="file" multiple className="sr-only" onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
          </label>
        </div>
      )}
      {list.loading && !list.data ? <Loading /> : items.length === 0 ? <Empty>این پوشه خالی است.</Empty> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>نام</th><th>حجم</th><th>آخرین تغییر</th><th></th></tr></thead>
          <tbody>{items.map((it) => (
            <tr key={it.path} className={it.is_dir ? "clickable" : ""} onClick={it.is_dir ? () => go(it.path) : undefined}>
              <td style={{ fontWeight: it.is_dir ? 600 : 400 }}>
                <span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
                  <Icon name={it.is_dir ? "folder" : "file"} size={18} />{it.name}
                  {it.case_id && <Link className="badge blue" to={`/cases/${it.case_id}`} onClick={(e) => e.stopPropagation()}>پرونده</Link>}
                </span>
              </td>
              <td className="muted">{it.is_dir ? "پوشه" : size(it.size)}</td>
              <td className="muted">{faDateTime(it.modified)}</td>
              <td onClick={(e) => e.stopPropagation()}>{!it.is_dir && (
                <span style={{ display: "inline-flex", gap: 6 }}>
                  <button className="btn sm primary" onClick={() => api.view("/archive/file", { path: it.path }).catch(setError)}><Icon name="eye" size={15} />مشاهده</button>
                  <button className="btn sm" onClick={() => open(it)}>باز کردن</button>
                  <button className="btn sm" onClick={() => open(it, true)}><Icon name="download" size={15} />دانلود</button>
                </span>
              )}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {newFolder !== null && (
        <Modal title="پوشه‌ی جدید" onClose={() => setNewFolder(null)} actions={<>
          <button className="btn" onClick={() => setNewFolder(null)}>انصراف</button>
          <button className="btn primary" disabled={!newFolder.trim()} onClick={async () => {
            try {
              const fd = new FormData();
              fd.append("path", path);
              fd.append("name", newFolder.trim());
              await api.upload("/archive/folder", fd);
              setNewFolder(null);
              list.reload();
            } catch (e) { setError(e); setNewFolder(null); }
          }}>ساخت</button>
        </>}>
          <Field label="نام پوشه" hint="مثلاً «علی رضایی 14040301015»؛ اگر کد موسسه در نام باشد، با «اتصال پوشه‌ها» به پرونده وصل می‌شود">
            <input className="input" value={newFolder} onChange={(e) => setNewFolder(e.target.value)} />
          </Field>
        </Modal>
      )}
    </section>
  );
}

// D-92: پوشه برای همه‌ی پرونده‌ها (با کد و بدون کد) و کدهای اکسل بایگانی؛ هیچ پوشه‌ی موجودی عوض نمی‌شود
function CreateFolders() {
  const [rep, setRep] = useState(null);
  const [archiveCodes, setArchiveCodes] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (apply) => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("apply", apply ? "true" : "false");
      fd.append("archive_codes", archiveCodes ? "true" : "false");
      setRep(await api.upload("/archive/create-folders", fd));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const total = rep ? rep.linked_existing + rep.created_with_code + rep.created_without_code + rep.archive_only : 0;
  return (
    <section className="card">
      <h2>ساخت پوشه برای همه‌ی دانشجوها و دانش‌آموزها</h2>
      <p className="muted" style={{ margin: 0 }}>
        برای هر پرونده‌ای که پوشه ندارد پوشه ساخته می‌شود: با کد در «سال/مقطع/نام کد»، بدون کد (ورودی‌های قدیمی) در «سال ورود/مقطع/نام (کد ملی …)»، کنسلی‌ها در «کنسلی ها».
        اگر پوشه‌ای با همان کد از قبل روی دیسک باشد، فقط وصل می‌شود. هیچ پوشه یا فایل موجودی جابه‌جا یا پاک نمی‌شود. اول پیش‌نمایش بگیرید.
      </p>
      <ErrorBox error={error} />
      <label className="check"><input type="checkbox" checked={archiveCodes} onChange={(e) => { setArchiveCodes(e.target.checked); setRep(null); }} />
        برای کدهای اکسل «بایگانی و اختصاص کد» که هنوز در سامانه پرونده ندارند هم پوشه ساخته شود</label>
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn outline" disabled={busy} onClick={() => run(false)}>{busy ? "در حال بررسی…" : "پیش‌نمایش"}</button>
        <button className="btn primary" disabled={busy || !rep || rep.applied || !total} onClick={() => run(true)}>ساخت پوشه‌ها</button>
      </div>
      {rep && (
        <>
          <div className={`alarm ${rep.applied ? "green" : "blue"}`}>{rep.applied ? "انجام شد." : "پیش‌نمایش — هنوز چیزی ساخته نشده."}</div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {[["با کد", rep.created_with_code], ["بدون کد (با کد ملی)", rep.created_without_code], ["از اکسل بایگانی", rep.archive_only],
              ["وصل به پوشه‌ی موجود", rep.linked_existing], ["از قبل پوشه داشت", rep.already_ok]].map(([l, n]) => (
              <span key={l} className="badge gray" style={{ fontSize: 13, padding: "6px 12px" }}>{l}: {faNum(n)}</span>
            ))}
          </div>
          {rep.samples.length > 0 && (
            <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>نمونه‌ی مسیرها</summary>
              <div className="table-wrap" style={{ maxHeight: 300, overflow: "auto" }}><table className="data">
                <thead><tr><th>نام</th><th>کار</th><th>پوشه</th></tr></thead>
                <tbody>{rep.samples.map((x, i) => <tr key={i}><td>{x.name}</td><td>{x.kind}</td><td className="muted" style={{ fontSize: 12 }}>{x.folder}</td></tr>)}</tbody>
              </table></div>
            </details>
          )}
          {rep.skipped.length > 0 && (
            <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>ساخته نشد ({faNum(rep.skipped.length)})</summary>
              <ul>{rep.skipped.map((x, i) => <li key={i}>{x.name}: {x.reason}</li>)}</ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}

// D-92: مدارکی که دستی (با نام درست) در پوشه‌ها گذاشته شده روی چک‌لیست مدارک می‌نشیند
function ScanDocuments() {
  const [rep, setRep] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (apply) => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("apply", apply ? "true" : "false");
      setRep(await api.upload("/archive/scan-documents", fd));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card">
      <h2>شناسایی مدارک داخل پوشه‌ها</h2>
      <p className="muted" style={{ margin: 0 }}>بعد از گذاشتن عکس‌ها و PDFها در پوشه‌ها این را بزنید: همه‌ی زیرپوشه‌ها گشته می‌شوند؛ هر فایلی که نام مدرک در نامش (یا نام زیرپوشه‌اش) باشد، مدرک همان نفر را از «ناقص» به «بارگذاری‌شده» می‌برد. «پیش‌نمایش» چیزی ذخیره نمی‌کند و فایل‌های شناخته‌نشده را با دلیلش نشان می‌دهد.</p>
      <ErrorBox error={error} />
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn outline" disabled={busy} onClick={() => run(false)}>پیش‌نمایش</button>
        <button className="btn primary" disabled={busy || !rep || rep.applied || !rep.found} onClick={() => run(true)}>ثبت روی پرونده‌ها</button>
      </div>
      {rep && (
        <>
          <div className={`alarm ${rep.applied ? "green" : "blue"}`}>
            <span>{rep.applied ? "ثبت شد: " : "پیش‌نمایش: "}{faNum(rep.found)} مدرک در {faNum(rep.cases)} پرونده
              {" "}· {faNum(rep.scanned_cases ?? 0)} پوشه گشته شد{rep.linked_count ? ` · ${faNum(rep.linked_count)} پرونده به پوشه‌اش وصل ${rep.applied ? "شد" : "می‌شود"}` : ""}
              {rep.without_folder ? ` · ${faNum(rep.without_folder)} پرونده پوشه‌ای روی دیسک ندارد` : ""}</span>
          </div>
          {rep.other_counts && Object.keys(rep.other_counts).length > 0 && (
            <div className="muted" style={{ fontSize: 13 }}>شناخته‌شده در پوشه‌ها: {Object.entries(rep.other_counts).map(([k, n]) => `${k}: ${faNum(n)}`).join(" · ")}</div>
          )}
          {rep.items.length > 0 && (
            <details open={!rep.applied}><summary style={{ cursor: "pointer", fontWeight: 700 }}>مدارک پیدا‌شده ({faNum(rep.found)})</summary>
              <div className="table-wrap" style={{ maxHeight: 320, overflow: "auto" }}><table className="data">
                <thead><tr><th>نام</th><th>مدرک</th><th>فایل</th><th /></tr></thead>
                <tbody>{rep.items.map((x, i) => (
                  <tr key={i}><td><Link to={`/cases/${x.case_id}`}>{x.name}</Link></td>
                    <td>{x.doc_type}{x.page > 1 || x.doc_type === "شناسنامه" ? ` · صفحه ${faNum(x.page)}` : ""}</td>
                    <td className="muted" style={{ fontSize: 12 }}>{x.file}</td>
                    <td><button className="btn sm" onClick={() => api.view(`/cases/${x.case_id}/files/download`, { path: x.file }).catch(setError)}><Icon name="eye" size={14} />مشاهده</button></td></tr>
                ))}</tbody>
              </table></div>
            </details>
          )}
          {rep.other?.length > 0 && (
            <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>قرارداد و فرم ثبت‌نام ({faNum(rep.other.length)})</summary>
              <div className="table-wrap" style={{ maxHeight: 300, overflow: "auto" }}><table className="data">
                <thead><tr><th>نام</th><th>نوع</th><th>فایل</th><th /></tr></thead>
                <tbody>{rep.other.map((x, i) => (
                  <tr key={i}><td><Link to={`/cases/${x.case_id}`}>{x.name}</Link></td>
                    <td><span className={`badge ${x.kind.includes("امضاشده") ? "green" : "gray"}`}>{x.kind}</span></td>
                    <td className="muted" style={{ fontSize: 12 }}>{x.file}</td>
                    <td><button className="btn sm" onClick={() => api.view(`/cases/${x.case_id}/files/download`, { path: x.file }).catch(setError)}><Icon name="eye" size={14} />مشاهده</button></td></tr>
                ))}</tbody>
              </table></div>
            </details>
          )}
          {rep.unknown?.length > 0 && (
            <details open={!rep.found}><summary style={{ cursor: "pointer", fontWeight: 700, color: "var(--red)" }}>فایل‌هایی که شناخته نشدند ({faNum(rep.unknown_count)}) — نامشان را طبق راهنمای پایین درست کنید</summary>
              <div className="table-wrap" style={{ maxHeight: 300, overflow: "auto" }}><table className="data">
                <thead><tr><th>نام</th><th>فایل</th><th>چرا</th><th /></tr></thead>
                <tbody>{rep.unknown.map((x, i) => (
                  <tr key={i}><td><Link to={`/cases/${x.case_id}`}>{x.name}</Link></td>
                    <td className="muted" style={{ fontSize: 12 }}>{x.file}</td><td style={{ fontSize: 12 }}>{x.why}</td>
                    <td><button className="btn sm" onClick={() => api.view(`/cases/${x.case_id}/files/download`, { path: x.file }).catch(setError)}><Icon name="eye" size={14} />مشاهده</button></td></tr>
                ))}</tbody>
              </table></div>
            </details>
          )}
          {!rep.found && !rep.unknown?.length && !rep.other?.length && (
            <div className="alarm yellow"><span>در پوشه‌های وصل‌شده فایلی پیدا نشد. پوشه‌ی هر نفر باید کد موسسه یا کد ملی را در نامش داشته باشد (مثل «علی رضایی 14050103001»)؛ اگر پوشه‌ها جای دیگری‌اند، اول «اتصال پوشه‌های قدیمی» را بزنید.</span></div>
          )}
        </>
      )}
    </section>
  );
}

function NamingGuide() {
  const rows = [
    ["مدارک دانشجو / مدارک دانش آموز", "عکس پرسنلی.jpg · کارت ملی.jpg · کارت ملی پشت.jpg · شناسنامه صفحه 1.jpg تا شناسنامه صفحه 5.jpg (یا «صفحه اول/دوم/…/پنجم»، «صفحه توضیحات» = صفحه ۵) · مدرک تحصیلی.pdf (یا دیپلم.pdf) · ریز نمرات.pdf · پایان خدمت.pdf (یا معافیت.pdf)"],
    ["قرارداد — امضاشده", "قرارداد امضا شده.jpg یا قرارداد امضا شده.pdf (فقط عکس یا PDF؛ چند فایل: «قرارداد امضا شده 2.jpg»)"],
    ["قرارداد — امضانشده", "قرارداد.docx یا قرارداد.pdf (فایل Word یا PDF ساخته‌شده‌ی سامانه؛ نام آزاد بعد از «قرارداد»)"],
    ["فرم ثبت نام", "فرم ثبت نام.docx / .pdf · فرم ثبت نام امضا شده.jpg / .pdf"],
  ];
  return (
    <section className="card">
      <h2>قانون نام‌گذاری فایل‌ها</h2>
      <p className="muted" style={{ margin: 0 }}>نام پوشه‌ها را عوض نکنید (کد یا کد ملی داخل نام، پوشه را به پرونده وصل می‌کند). نام هر فایل باید نام مدرک را داشته باشد (بهتر است با آن شروع شود)؛ بقیه‌ی نام آزاد است. می‌شود برای هر مدرک زیرپوشه‌ی هم‌نام هم ساخت (مثلاً «شناسنامه/1.jpg، 2.jpg …»). فرمت‌ها: PDF، JPG، PNG، TIF، HEIC، Word، ZIP.</p>
      <div className="table-wrap"><table className="data">
        <thead><tr><th>زیرپوشه</th><th>نمونه‌ی نام فایل</th></tr></thead>
        <tbody>{rows.map(([a, b]) => <tr key={a}><td style={{ fontWeight: 600, whiteSpace: "nowrap" }}>{a}</td><td>{b}</td></tr>)}</tbody>
      </table></div>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>ی و ک عربی/فارسی، فاصله، نیم‌فاصله و خط زیر (_) فرقی نمی‌کند. فایل‌های دیگر (هر نامی) هم در پوشه می‌مانند و از تب «پوشه و اسناد» پرونده دیده می‌شوند.</p>
    </section>
  );
}

// D-120: کل پوشه‌ی کنسلی‌ها و راکدها به «<سال>/کنسلی ها» و «<سال>/راکد ها»
function SpaceFolders() {
  const [rep, setRep] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (apply) => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("apply", apply ? "true" : "false");
      setRep(await api.upload("/archive/space-folders", fd));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card">
      <h2>انتقال پوشه‌ی کنسلی‌ها و راکدها</h2>
      <p className="muted" style={{ margin: 0 }}>از این به بعد هر کس به کنسلی یا راکد برود، کل پوشه‌اش خودکار به «سال/کنسلی ها» یا «سال/راکد ها» منتقل می‌شود (و با «برگشت» سر جای قبلی برمی‌گردد). این دکمه پوشه‌ی کنسلی‌ها و راکدهای قبلی (و واردشده از اکسل) را که هنوز سر جای اصلی‌اند منتقل می‌کند.</p>
      <ErrorBox error={error} />
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn outline" disabled={busy} onClick={() => run(false)}>پیش‌نمایش</button>
        <button className="btn primary" disabled={busy || !rep || rep.applied || !rep.count} onClick={() => run(true)}>انتقال پوشه‌ها</button>
      </div>
      {rep && (
        <>
          <div className={`alarm ${rep.applied ? "green" : "blue"}`}>{rep.applied ? "انجام شد: " : "پیش‌نمایش: "}{faNum(rep.cancel)} پوشه به «کنسلی ها» و {faNum(rep.dormant)} پوشه به «راکد ها» {rep.applied ? "رفت" : "می‌رود"}</div>
          {rep.errors?.length > 0 && <div className="alarm red"><span>{faNum(rep.errors.length)} پوشه جابه‌جا نشد (شاید فایلی از آن باز است): {rep.errors.map((x) => x.name).join("، ")}</span></div>}
          {rep.items.length > 0 && (
            <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>فهرست</summary>
              <div className="table-wrap" style={{ maxHeight: 320, overflow: "auto" }}><table className="data">
                <thead><tr><th>نام</th><th>به</th><th>از</th></tr></thead>
                <tbody>{rep.items.map((x) => <tr key={x.case_id}><td><Link to={`/cases/${x.case_id}`}>{x.name}</Link></td>
                  <td>{x.space === "dormant" ? "راکد ها" : "کنسلی ها"}</td><td className="muted" style={{ fontSize: 12 }}>{x.from}</td></tr>)}</tbody>
              </table></div>
            </details>
          )}
        </>
      )}
    </section>
  );
}

function LinkFolders() {
  const [rep, setRep] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (apply) => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("apply", apply ? "true" : "false");
      setRep(await api.upload("/archive/link-folders", fd));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card">
      <h2>اتصال پوشه‌های قدیمی به پرونده‌ها</h2>
      <p className="muted" style={{ margin: 0 }}>پوشه‌هایی که کد موسسه (۱۰ یا ۱۱ رقم) در نامشان هست، به پرونده‌ی همان کد وصل می‌شوند تا مدارک و قراردادهای قدیمی از پروفایل هر نفر دیده شوند. اول پیش‌نمایش بگیرید.</p>
      <ErrorBox error={error} />
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn outline" disabled={busy} onClick={() => run(false)}>پیش‌نمایش</button>
        <button className="btn primary" disabled={busy || !rep || rep.applied || !rep.linked.length} onClick={() => run(true)}>اتصال</button>
      </div>
      {rep && (
        <>
          <div className={`alarm ${rep.applied ? "green" : "blue"}`}>
            {rep.applied ? "انجام شد: " : "پیش‌نمایش: "}{faNum(rep.linked.length)} پرونده وصل {rep.applied ? "شد" : "می‌شود"}
            {rep.ambiguous.length ? ` · ${faNum(rep.ambiguous.length)} مورد با چند پوشه (دستی بررسی شود)` : ""} · {faNum(rep.without_folder)} پرونده پوشه‌ای پیدا نکرد
          </div>
          {rep.linked.length > 0 && (
            <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>فهرست اتصال‌ها</summary>
              <div className="table-wrap" style={{ maxHeight: 320, overflow: "auto" }}><table className="data">
                <thead><tr><th>نام</th><th>کد موسسه</th><th>پوشه</th></tr></thead>
                <tbody>{rep.linked.map((l) => <tr key={l.case_id}><td><Link to={`/cases/${l.case_id}`}>{l.name}</Link></td><td className="ltr">{l.code}</td><td className="muted" style={{ fontSize: 12 }}>{l.folder}</td></tr>)}</tbody>
              </table></div>
            </details>
          )}
          {rep.ambiguous.length > 0 && (
            <details open><summary style={{ cursor: "pointer", fontWeight: 700 }}>چند پوشه با یک کد</summary>
              <ul>{rep.ambiguous.map((a) => <li key={a.case_id}><Link to={`/cases/${a.case_id}`}>{a.name}</Link> (<span className="ltr">{a.code}</span>): {a.folders.join(" | ")}</li>)}</ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}

// D-197: اکسل «سامانه دانشیار» — آینه‌ی یک‌طرفه‌ی سامانه (هر تغییر، کل فایل از نو)
function ExcelMirror({ admin }) {
  const st = useApi(() => api.get("/archive/excel/writeback"), []);
  const [rep, setRep] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const now = async () => {
    setBusy(true);
    setError(null);
    try {
      setRep(await api.post("/archive/excel/writeback"));
      st.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const d = st.data;
  const file = d?.files?.[0];
  return (
    <section className="card">
      <div className="card-head"><h2>اکسل «سامانه دانشیار»</h2>
        <button className="btn sm" onClick={st.reload}><Icon name="refresh" size={15} />تازه کردن</button></div>
      <p className="muted" style={{ margin: 0 }}>
        یک فایل اکسل با شیت‌های «خدمات»، «فارغ‌التحصیل‌ها»، هر لیست سنجش، «کد داوطلبان»، «کنسلی و انصراف» و «راکد». این فایل را خود سامانه می‌سازد و
        چند ثانیه بعد از هر تغییر در سامانه از نو می‌نویسد؛ پس همیشه همان سامانه است. <strong>دستی در آن ننویسید</strong> — با بازسازی بعدی پاک می‌شود؛
        اصلاح را در خود سامانه انجام دهید. هر روز یک نسخه‌ی پشتیبان در «_اکسل/_پشتیبان» نگه داشته می‌شود.
      </p>
      <ErrorBox error={error || st.error} />
      {d && (
        <>
          {!d.enabled && <div className="alarm yellow"><span>ساختن خودکار اکسل خاموش است (EXCEL_WRITEBACK=0).</span></div>}
          <div className={`alarm ${d.error ? "red" : d.pending ? "yellow" : "green"}`}>
            <span>{d.error ? d.error : d.pending ? `${faNum(d.pending)} تغییر تازه؛ چند ثانیه‌ی دیگر نوشته می‌شود` : "اکسل با سامانه یکی است"}
              {file ? ` · آخرین ساخت: ${faDateTime(file.modified)}` : " · هنوز ساخته نشده"}</span>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {file && <button className="btn primary" onClick={() => api.download("/archive/excel/mirror").catch(setError)}><Icon name="download" size={16} />دانلود اکسل</button>}
            {admin && <button className="btn" disabled={busy} onClick={now}>{busy ? "در حال ساختن…" : "بازسازی همین حالا"}</button>}
          </div>
          {rep && (
            <div className="muted" style={{ fontSize: 13 }}>
              {rep.error ? <span style={{ color: "var(--red)" }}>{rep.error}</span>
                : rep.sheets ? Object.entries(rep.sheets).map(([k, v]) => `${k}: ${faNum(v)}`).join(" · ") : "تغییری نبود"}
            </div>
          )}
        </>
      )}
    </section>
  );
}

export default function Archive() {
  const { user } = useSession();
  const admin = hasRole(user, "دسترسی_کل");
  return (
    <>
      <header className="page-head"><PageIcon /><div className="grow"><h1>بایگانی و داده‌های قبلی</h1>
        <span className="muted">مدارک، قراردادها و اکسل‌های قدیمی موسسه — دیدن، مرتب کردن و وارد کردن به سامانه</span></div></header>
      {!admin && <div className="alarm blue"><Icon name="user" /><span>شما بایگانی را می‌بینید؛ بارگذاری، ساخت پوشه و همگام‌سازی فقط با نقش «دسترسی کل» است.</span></div>}
      <div className="grid-2">
        <ExcelMirror admin={admin} />
        {admin ? <CreateFolders /> : <NamingGuide />}
      </div>
      {admin && (
        <div className="grid-2">
          <ScanDocuments />
          <NamingGuide />
        </div>
      )}
      <Browser admin={admin} />
      {admin && <LinkFolders />}
      {admin && <SpaceFolders />}
    </>
  );
}
