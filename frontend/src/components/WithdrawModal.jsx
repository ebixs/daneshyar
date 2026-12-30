import { useState } from "react";
import Icon from "./Icon.jsx";
import { ErrorBox, Field, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { can, isAdmin, useSession } from "../lib/session.jsx";

export const WITHDRAW_KINDS = ["کنسلی", "انصراف", "فسخ"];
export const DORMANT_KINDS = ["سربازی", "بیماری / درمان", "مالی", "شخصی / خانوادگی", "سایر"];

// D-108: انتقال به «کنسلی / انصرافی» — توضیح اجباری، نامه‌ی فسخ اختیاری؛ اجرا با تأیید مدیر یا دسترسی کل
// D-110: space="dormant" ← «ارسال به راکد» (فریز موقت؛ دلیل + توضیح + تأیید مدیر)
export default function WithdrawModal({ name, caseId, entryId, space = "cancel", onClose, onDone }) {
  const { user } = useSession();
  const admin = can(user, "withdraw_decide");
  const dormant = space === "dormant";
  const kinds = dormant ? DORMANT_KINDS : WITHDRAW_KINDS;
  const [kind, setKind] = useState(dormant ? "سربازی" : "انصراف");
  const [reason, setReason] = useState("");
  const [file, setFile] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("kind", kind);
      fd.append("space", space);
      fd.append("reason", reason.trim());
      if (caseId) fd.append("case_id", caseId);
      if (entryId) fd.append("entry_id", entryId);
      if (file) fd.append("file", file);
      const w = await api.upload("/withdrawals", fd);
      window.dispatchEvent(new Event("approvals-changed"));
      setDone(w);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (done) return (
    <Modal title={dormant ? `راکد: ${name}` : `${kind} ${name}`} onClose={onDone} actions={<button className="btn primary" onClick={onDone}>بستن</button>}>
      {done.status === "APPROVED"
        ? <div className="alarm green"><Icon name="checkCircle" /><span>{name} به «{dormant ? "راکد" : "کنسلی / انصرافی"}» منتقل شد و از لیست‌های سنجش و خدمات برداشته شد.</span></div>
        : <div className="alarm yellow"><Icon name="clock" /><span>درخواست ثبت شد و در «صف تأیید» منتظر تأیید مدیر یا دسترسی کل است. تا تأیید، {name} سر جایش می‌ماند.</span></div>}
    </Modal>
  );
  return (
    <Modal title={dormant ? `ارسال ${name} به راکد` : `انتقال ${name} به کنسلی / انصرافی`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف از این کار</button>
      <button className={`btn ${dormant ? "primary" : "danger"}`} disabled={busy || reason.trim().length < 3} onClick={send}>
        {busy ? "در حال ثبت…" : admin ? "ثبت و تأیید (انتقال)" : "ثبت درخواست"}
      </button>
    </>}>
      <ErrorBox error={error} />
      <Field label={dormant ? "دلیل راکد شدن" : "نوع"} group>
        <div className="chips" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {kinds.map((k) => (
            <label key={k} className="check" style={{ margin: 0 }}><input type="radio" name="wkind" checked={kind === k} onChange={() => setKind(k)} />{k}</label>
          ))}
        </div>
      </Field>
      <Field label={dormant ? "توضیح (اجباری)" : "توضیح / دلیل (اجباری)"} hint={dormant ? "مثلاً: وسط کاردانی مشمول سربازی شد؛ بعد از پایان خدمت برای کارشناسی برمی‌گردد" : "مثلاً: انصراف به دلیل مهاجرت، فسخ به درخواست داوطلب با نامه‌ی امضاشده"}>
        <textarea className="input" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <Field label={dormant ? "مدرک / نامه (اختیاری)" : "نامه‌ی فسخ / انصراف (اختیاری)"} hint={dormant ? "مثلاً برگه‌ی اعزام به خدمت" : "اسکن نامه‌ی امضاشده؛ داخل پوشه‌ی «فصخ نامه» پرونده هم گذاشته می‌شود"}>
        <input className="input" type="file" accept=".pdf,.jpg,.jpeg,.png,.doc,.docx,.heic" onChange={(e) => setFile(e.target.files[0] || null)} />
      </Field>
      <div className="alarm blue" style={{ fontSize: 13 }}>
        <span>{dormant ? (admin
          ? "شما مدیر / دسترسی کل هستید؛ با ثبت، همین حالا تأیید می‌شود: این فرد موقتاً از لیست‌های سنجش و خدمات برداشته و در «راکد» نگه داشته می‌شود. کل پوشه‌اش به «سال/راکد ها» منتقل می‌شود؛ دوره‌ی خدمتش باز می‌ماند."
          : "با تأیید مدیر یا دسترسی کل، این فرد موقتاً از لیست‌های سنجش و خدمات برداشته و در «راکد» نگه داشته می‌شود تا تکلیفش روشن شود. کل پوشه‌اش به «سال/راکد ها» منتقل می‌شود؛ دوره‌ی خدمتش باز می‌ماند.")
          : admin
          ? "شما مدیر / دسترسی کل هستید؛ با ثبت، همین حالا تأیید و انجام می‌شود: پرونده و ردیف‌های سنجش این فرد از همه‌ی لیست‌ها برداشته و پوشه‌اش به «کنسلی ها» منتقل می‌شود."
          : "این کار با تأیید مدیر یا دسترسی کل انجام می‌شود؛ بعد از تأیید، پرونده و ردیف‌های سنجش این فرد از همه‌ی لیست‌ها برداشته و پوشه‌اش به «کنسلی ها» منتقل می‌شود."}</span>
      </div>
    </Modal>
  );
}
