import { faDigits, faNum } from "../lib/format.js";

// نتیجه‌ی خواندن اکسل (پیش‌نمایش یا ورود واقعی) — مشترک بین «گزارش‌ها» و «بایگانی»
function download(name, rows) {
  const blob = new Blob(["\ufeff" + rows.map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
}

export default function ImportReport({ report }) {
  const csv = () => download("کدهای-بدون-تطبیق.csv", [["شیت", "ردیف", "کد", "نام", "علت"], ...report.unmatched_codes.map((u) => [u.sheet, u.row, u.code, u.name, u.reason])]);
  const updates = Object.entries(report.counts).filter(([k]) => k.startsWith("به‌روزرسانی"));
  return (
    <>
      <div className={`alarm ${report.applied ? "green" : "blue"}`}>{report.applied ? "انجام شد." : "پیش‌نمایش — هنوز چیزی ذخیره نشده."}{report.files ? ` · فایل‌ها: ${report.files.join("، ")}` : ""}</div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        {Object.entries(report.counts).filter(([k]) => !k.startsWith("به‌روزرسانی")).map(([k, v]) => <span key={k} className="badge gray" style={{ fontSize: 13, padding: "6px 12px" }}>{k}: {faNum(v)}</span>)}
      </div>
      {updates.length > 0 && (
        <div className="alarm yellow" style={{ flexDirection: "column", alignItems: "flex-start", gap: 6 }}>
          <strong>اصلاحات اکسل روی داده‌های موجود{report.applied ? " (اعمال شد)" : " (با «اعمال» نشانده می‌شود)"}</strong>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>{updates.map(([k, v]) => <span key={k} className="badge yellow">{k.replace("به‌روزرسانی ", "")}: {faNum(v)}</span>)}</div>
        </div>
      )}
      <div className="muted" style={{ fontSize: 13 }}>شیت‌های شناخته‌شده: {report.sheets.map((s) => `${s.sheet} (${s.type})`).join("، ")}{report.skipped_sheets.length ? ` · کنار گذاشته: ${report.skipped_sheets.join("، ")}` : ""}</div>
      {Object.keys(report.advisors).length > 0 && (
        <details open><summary style={{ cursor: "pointer", fontWeight: 700 }}>کارشناس‌ها</summary>
          <ul style={{ margin: "8px 0" }}>{Object.entries(report.advisors).map(([k, v]) => <li key={k}><strong>{k}</strong>: {v}</li>)}</ul>
        </details>
      )}
      {(report.code_diffs || []).length > 0 && (
        <details open>
          <summary style={{ cursor: "pointer", fontWeight: 700, color: "var(--red)" }}>
            اختلاف کدها با فایل حسابداری ({faNum(report.code_diffs.length)}) — ساخته نشدند؛ بگویید کدام درست است
          </summary>
          <p className="muted" style={{ margin: "6px 0" }}>فقط کدهای جاافتاده پرونده ساختند. این ردیف‌ها با سامانه اختلاف دارند و دست نخوردند.{" "}
            <button className="btn sm" onClick={() => download("اختلاف_کدها.csv", [["شیت", "ردیف", "نام", "کد در حسابداری", "نوع اختلاف", "در سامانه / مورد مرتبط"],
              ...report.code_diffs.map((d) => [d.sheet, d.row, d.name, d.code, d.kind, d.other])])}>دانلود فهرست</button></p>
          <div className="table-wrap" style={{ maxHeight: 320, overflow: "auto" }}><table className="data">
            <thead><tr><th>شیت</th><th>ردیف</th><th>نام</th><th>کد در حسابداری</th><th>اختلاف</th><th>در سامانه / مرتبط</th></tr></thead>
            <tbody>{report.code_diffs.map((d, i) => <tr key={i}><td>{d.sheet}</td><td>{faDigits(d.row)}</td><td>{d.name}</td>
              <td className="ltr">{faDigits(d.code)}</td><td>{d.kind}</td><td className="ltr">{faDigits(d.other)}</td></tr>)}</tbody>
          </table></div>
        </details>
      )}
      {(report.missing || []).length > 0 && (() => {
        const lost = report.missing.filter((m) => !m.withdrawn);
        const out = report.missing.filter((m) => m.withdrawn);
        return (
          <details open={lost.length > 0}>
            <summary style={{ cursor: "pointer", fontWeight: 700, color: lost.length ? "var(--red)" : undefined }}>
              ردیف‌های اکسل سنجش که در لیست سامانه دیده نمی‌شوند: {faNum(lost.length)} وارد نشده{out.length ? ` · ${faNum(out.length)} در کنسلی/راکد` : ""}
            </summary>
            <div className="table-wrap" style={{ maxHeight: 320, overflow: "auto" }}><table className="data">
              <thead><tr><th>شیت</th><th>ردیف</th><th>نام</th><th>کد ملی</th><th>علت</th></tr></thead>
              <tbody>{[...lost, ...out].map((m, i) => <tr key={i}><td>{m.sheet}</td><td>{faDigits(m.row)}</td><td>{m.name}</td>
                <td className="ltr">{faDigits(m.national_id)}</td><td>{m.reason}</td></tr>)}</tbody>
            </table></div>
          </details>
        );
      })()}
      {report.warnings.length > 0 && (
        <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>هشدارها ({faNum(report.counts["هشدار"] || report.warnings.length)})</summary>
          <div className="table-wrap" style={{ maxHeight: 320, overflow: "auto" }}><table className="data">
            <thead><tr><th>شیت</th><th>ردیف</th><th>پیام</th></tr></thead>
            <tbody>{report.warnings.map((w, i) => <tr key={i}><td>{w.sheet}</td><td>{faDigits(w.row)}</td><td>{w.message}</td></tr>)}</tbody>
          </table></div>
        </details>
      )}
      {report.unmatched_codes.length > 0 && (
        <details><summary style={{ cursor: "pointer", fontWeight: 700 }}>کدهای بایگانی بدون تطبیق ({faNum(report.counts["کد بدون تطبیق"])})</summary>
          <p className="muted">این کدها به نام کسی در لیست خدمات نخوردند (کد ملی ندارند، پس پرونده ساخته نشد). <button className="btn sm" onClick={csv}>دانلود فهرست</button></p>
        </details>
      )}
    </>
  );
}
