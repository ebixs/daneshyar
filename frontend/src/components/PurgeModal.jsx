import { useState } from "react";
import Icon from "./Icon.jsx";
import { ErrorBox, Loading, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { faDigits, levelLabel } from "../lib/format.js";

// D-94، D-101، D-103 (بدون تأیید کد ملی): حذف کامل یک دانشجو/دانش‌آموز/داوطلب با همه‌چیزش — فقط مالک سامانه.
// base: «/people/{id}» (از پروفایل) یا «/sanjesh/entries/{id}» (از صفحه‌ی سنجش)
export default function PurgeModal({ base, title, onClose, onDone }) {
  const pv = useApi(() => api.get(`${base}/purge-preview`), [base]);
  const [removeFolder, setRemoveFolder] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.del(`${base}/purge?${new URLSearchParams({ remove_folder: removeFolder })}`);
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  const x = pv.data;
  const ok = !!x;
  return (
    <Modal title={title || (x ? `حذف کامل ${x.full_name}` : "حذف کامل")} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn danger" disabled={!ok || busy} onClick={run}>{busy ? "در حال حذف…" : "حذف کامل و همیشگی"}</button>
    </>}>
      <ErrorBox error={error || pv.error} />
      {!x ? (!pv.error && <Loading />) : (
        <>
          <div className="alarm red"><Icon name="warn" /><div className="txt"><strong>این کار برگشت ندارد.</strong>
            <span>{x.entry_only
              ? "این داوطلب در سامانه پرونده ندارد؛ فقط همین ردیف سنجش پاک می‌شود."
              : "همه‌ی اطلاعات این شخص از سامانه پاک می‌شود؛ فقط یک خط «حذف کامل» (بدون کد ملی) در گزارش فعالیت می‌ماند."}</span></div></div>
          {!x.entry_only && (
            <ul style={{ margin: 0, paddingInlineStart: 20, lineHeight: 2 }}>
              <li>{faDigits(x.cases.length)} پرونده: {x.cases.map((k) => `${levelLabel(k.level)}${k.code ? ` (${k.code})` : ""}`).join("، ") || "—"}</li>
              <li>{faDigits(x.contracts)} قرارداد با همه‌ی اقساط، دوره‌های خدمت و ترم‌ها</li>
              <li>{faDigits(x.documents)} ردیف مدرک و {faDigits(x.sanjesh_entries)} ردیف سنجش</li>
            </ul>
          )}
          {x.folders.length > 0 && (
            <label className="check" style={{ alignItems: "flex-start" }}>
              <input type="checkbox" checked={removeFolder} onChange={(e) => setRemoveFolder(e.target.checked)} />
              <span>پوشه‌ی بایگانی هم برداشته شود ({x.folders.join(" · ")})<br />
                <span className="muted" style={{ fontSize: 12 }}>پوشه به «_حذف‌شده‌ها» در Mossese می‌رود؛ اگر مطمئن بودید آن را خودتان خالی کنید.</span></span>
            </label>
          )}
        </>
      )}
    </Modal>
  );
}
