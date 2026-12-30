import { useState } from "react";
import { ErrorBox, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { faDigits, faNum } from "../lib/format.js";

// D-158: فایل کدهای حسابداری مبناست — پیش‌نمایش همه‌ی اصلاح‌ها، بعد اعمال (با پشتیبان)
const tableWrap = { maxHeight: 340, overflow: "auto" };

export default function AccountingCodes() {
  const [files, setFiles] = useState([]);
  const [res, setRes] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const send = async (apply) => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("apply", apply ? "true" : "false");
      files.forEach((f) => fd.append("files", f));
      setRes(await api.upload("/reports/accounting-codes", fd));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };
  const changes = res?.changes || [];
  return (
    <section className="card">
      <h2>اصلاح کدها با فایل حسابداری (مبنا)</h2>
      <p className="muted" style={{ margin: 0 }}>
        فایل کامل کدهای حسابداری (شیت‌های ۱۴۰۳/۱۴۰۴/۱۴۰۵) را انتخاب کنید. کد هر پرونده با آن مقایسه می‌شود و فایل حسابداری <strong>درست</strong> حساب
        می‌شود. اول <strong>پیش‌نمایش</strong> همه‌ی تغییرها را نشان می‌دهد و چیزی عوض نمی‌شود. کدهای نامعتبر یا تکراریِ خود فایل حسابداری مبنا نیستند و فقط فهرست می‌شوند.
      </p>
      <ErrorBox error={error} />
      <input className="input" type="file" accept=".xlsx,.xlsm" onChange={(e) => { setFiles([...e.target.files]); setRes(null); }} />
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn" disabled={!files.length || busy} onClick={() => send(false)}>{busy ? "در حال بررسی…" : "پیش‌نمایش اصلاح‌ها"}</button>
        {res && !res.applied && changes.length > 0 && (
          <button className="btn primary" disabled={busy} onClick={() => setConfirm(true)}>اعمال {faNum(changes.length)} اصلاح</button>
        )}
      </div>
      {res && (
        <div style={{ display: "grid", gap: 10 }}>
          {res.applied ? (
            <div className="alarm" style={{ background: "var(--green-50)", color: "var(--green)" }}>
              {faNum(res.changed)} کد اصلاح شد · {faNum(res.created)} پرونده‌ی جاافتاده ساخته شد{res.attached ? ` · ${faNum(res.attached)} کد روی پرونده‌ی بی‌کد نشست` : ""}
              {res.backup ? ` · پشتیبان پیش از تغییر: ${res.backup}` : ""}
            </div>
          ) : (
            <div className="muted">{faNum(res.accounting_codes)} کد معتبر در حسابداری · {faNum(changes.length)} اصلاح پیشنهادی · {faNum(res.notes.length)} مورد دست‌نخورده برای بررسی · {faNum(res.problems.length)} ایراد در خود فایل حسابداری</div>
          )}
          {changes.length > 0 && (
            <details open={!res.applied}>
              <summary style={{ cursor: "pointer", fontWeight: 700 }}>اصلاح‌ها ({faNum(changes.length)})</summary>
              <div className="table-wrap" style={tableWrap}><table className="data">
                <thead><tr><th>نام</th><th>کد فعلی</th><th>کد درست</th><th>کار</th><th>علت</th></tr></thead>
                <tbody>{changes.map((c) => (
                  <tr key={c.case_id} style={c.new ? undefined : { background: "var(--red-50)" }}>
                    <td>{c.name}</td><td className="ltr">{c.old ? faDigits(c.old) : "—"}</td><td className="ltr"><strong>{c.new ? faDigits(c.new) : "بدون کد"}</strong></td>
                    <td>{c.action}{c.new_level && c.new_level !== c.level ? <div className="badge blue" style={{ marginTop: 4 }}>قرارداد: {faDigits(c.level)} ← {faDigits(c.new_level)}</div> : null}</td><td style={{ fontSize: 12 }}>{faDigits(c.reason)}</td>
                  </tr>))}</tbody>
              </table></div>
            </details>
          )}
          {res.notes.length > 0 && (
            <details>
              <summary style={{ cursor: "pointer", fontWeight: 700 }}>دست‌نخورده، برای بررسی شما ({faNum(res.notes.length)})</summary>
              <div className="table-wrap" style={tableWrap}><table className="data">
                <thead><tr><th>نام</th><th>کد در سامانه</th><th>توضیح</th></tr></thead>
                <tbody>{res.notes.map((n, i) => <tr key={i}><td>{n.name}</td><td className="ltr">{n.code ? faDigits(n.code) : "—"}</td><td style={{ fontSize: 12 }}>{faDigits(n.note)}</td></tr>)}</tbody>
              </table></div>
            </details>
          )}
          {res.problems.length > 0 && (
            <details>
              <summary style={{ cursor: "pointer", fontWeight: 700 }}>ایراد در خود فایل حسابداری ({faNum(res.problems.length)})</summary>
              <div className="table-wrap" style={tableWrap}><table className="data">
                <thead><tr><th>شیت</th><th>ردیف</th><th>نام</th><th>کد</th><th>ایراد</th></tr></thead>
                <tbody>{res.problems.map((p, i) => <tr key={i}><td>{p.sheet}</td><td>{faDigits(p.row)}</td><td>{p.name}</td><td className="ltr">{faDigits(p.code)}</td><td style={{ fontSize: 12 }}>{p.problem}{p.other ? ` (${p.other})` : ""}</td></tr>)}</tbody>
              </table></div>
            </details>
          )}
        </div>
      )}
      {confirm && (
        <Modal title="اعمال اصلاح کدها" onClose={() => setConfirm(false)} actions={<>
          <button className="btn" onClick={() => setConfirm(false)}>انصراف</button>
          <button className="btn primary" disabled={busy} onClick={() => send(true)}>{busy ? "در حال اعمال…" : "اعمال"}</button>
        </>}>
          <p style={{ margin: 0 }}>{faNum(changes.length)} کد مطابق فایل حسابداری اصلاح می‌شود و پوشه‌ی پرونده‌ها به نام کد درست منتقل می‌شود.
            {changes.some((c) => !c.new) ? ` ${faNum(changes.filter((c) => !c.new).length)} پرونده کدش برداشته می‌شود (کدش در حسابداری مال شخص دیگری است).` : ""}
            {" "}بعد کدهای جاافتاده‌ی حسابداری پرونده می‌گیرند.</p>
          <p className="muted" style={{ margin: 0 }}>پیش از تغییر از دیتابیس و پوشه‌ها پشتیبان گرفته می‌شود و هر اصلاح با کد قبلی در سابقه می‌ماند.</p>
        </Modal>
      )}
    </section>
  );
}
