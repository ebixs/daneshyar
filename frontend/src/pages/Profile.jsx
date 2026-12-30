import { STATUS_BADGE } from "../lib/format.js";
import { Progress, Stages } from "../components/Stages.jsx";
import { CaseDebt } from "../components/DebtBoard.jsx";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import DeleteButton from "../components/DeleteButton.jsx";
import StatusLink from "../components/StatusLink.jsx";
import NoteCloud from "../components/NoteCloud.jsx";
import LetterClip from "../components/LetterClip.jsx";
import { CertUpload, UngraduateModal } from "../components/GraduateActions.jsx";
import { ApprovalBadge, Empty, ErrorBox, Field, Loading, Modal } from "../components/ui.jsx";
import { FinanceForm, PlanPreview, PlanTable, emptyFinance, financeToRequest } from "../components/Finance.jsx";
import PurgeModal from "../components/PurgeModal.jsx";
import DatePicker, { YearSelect } from "../components/DatePicker.jsx";
import WithdrawModal from "../components/WithdrawModal.jsx";
import { AddToExams } from "./Exams.jsx";
import UniversitySelect from "../components/UniversitySelect.jsx";
import CloseReason, { CLOSE_REASONS, closeReasonMissing } from "../components/CloseReason.jsx";
import { ContractNo, EducationFields, PersonInput, cleanEducation, idSeriesError, normIdSeries } from "../components/PersonFields.jsx";
import { stageLevel } from "../lib/education.js";
import { api, tokenStore } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { matchPeriod } from "../lib/sanjeshMatch.js";
import { can, canEditCase, hasRole, isAdmin, useSession } from "../lib/session.jsx";
import {
  APPROVAL, CASE_STATUS, CONTRACT_TYPE_FOR_LEVEL, DIRECT_LEVELS, DOC_STATUS, LEVELS, TERM_LABEL, caseCode, faDateTime, faDigits, faNum, levelLabel, rial, toman,
  studentIdLabel,
} from "../lib/format.js";

const jalaliYear = () => Number(new Intl.DateTimeFormat("en-u-ca-persian", { year: "numeric" }).format(new Date()).replace(/\D/g, ""));
const DOC_DOT = { MISSING: "var(--red)", UPLOADED: "var(--blue)", VERIFIED: "var(--green)", REJECTED: "var(--yellow)" };

// D-80: مقطع 05 = یک قرارداد از کاردانی تا کارشناسی. مرحله از روی دوره‌های خدمت معلوم می‌شود.
const BACHELOR = ["03", "06"];
function stage05(c, periods) {
  if (c.level !== "05") return null;
  const bachelor = periods.some((p) => BACHELOR.includes(p.level));
  const active = periods.find((p) => p.status === "خدمات");
  const kardaniDone = periods.some((p) => !BACHELOR.includes(p.level) && p.status === "فارغ‌التحصیل");
  if (bachelor) return { key: "bachelor", label: "مرحله‌ی کارشناسی" };
  if (kardaniDone && !active) return { key: "await", label: "کاردانی تمام شد — منتظر سنجش کارشناسی" };
  return { key: "kardani", label: "مرحله‌ی کاردانی" };
}

function useAction(reload) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await reload();
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, run, setError };
}

// ---------------------------------------------------------------- مودال‌ها

function AllocateModal({ c, onClose, onDone }) {
  const [year, setYear] = useState(jalaliYear());
  const [entry, setEntry] = useState("01");
  const [error, setError] = useState(null);
  const save = async () => {
    try {
      await api.post(`/cases/${c.id}/allocate-code`, { year: Number(year), entry: c.agency_id ? null : entry });
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title="صدور کد موسسه" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save}>صدور کد موسسه</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>کد بعد از صدور هرگز عوض نمی‌شود (D-12). شمارنده خودکار، بعد از بزرگ‌ترین شماره‌ی همان سال و مقطع.</p>
      <ErrorBox error={error} />
      <div className="form-grid">
        <Field label="سال"><input className="input num" type="number" value={year} onChange={(e) => setYear(e.target.value)} /></Field>
        {!c.agency_id && (
          <Field label="ورودی">
            <select className="select" value={entry} onChange={(e) => setEntry(e.target.value)}><option value="01">مهر</option><option value="02">بهمن</option></select>
          </Field>
        )}
      </div>
    </Modal>
  );
}

// D-117: ورود دستی کد موسسه‌ای که فرد از قبل دارد (فقط دسترسی کل)؛ کد تکراری پذیرفته نمی‌شود
// D-148: سابقه‌ی پرونده‌های دیگرِ همین شخص (قبلاً کجا بوده و چه شده) زیر دوره‌های خدمت
function OtherCases({ caseId }) {
  const res = useApi(() => api.get(`/cases/${caseId}/other-cases`), [caseId]);
  const rows = res.data || [];
  if (!rows.length) return null;
  return (
    <div style={{ marginTop: 14, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
      <h3 style={{ margin: "0 0 8px", fontSize: 14 }}>سابقه: پرونده‌های دیگر همین شخص</h3>
      <div className="table-wrap"><table className="data">
        <thead><tr><th>پرونده</th><th>مقطع دوره</th><th>ورودی</th><th>دانشگاه / مدرسه</th><th>رشته</th><th>وضعیت دوره</th></tr></thead>
        <tbody>{rows.flatMap((k) => {
          const head = (
            <td rowSpan={Math.max(1, k.periods.length)} style={{ verticalAlign: "top" }}>
              <Link to={`/cases/${k.case_id}`} className="ltr" style={{ fontWeight: 700 }}>{k.code ? faDigits(k.code) : "بدون کد"}</Link>
              <div style={{ fontSize: 12 }}>{levelLabel(k.level)} · <span className="muted">{CASE_STATUS[k.status] || k.status}</span></div>
              {k.contract_no && <div className="muted" style={{ fontSize: 12 }}>قرارداد <ContractNo value={k.contract_no} /></div>}
              {k.graduate_date && <div className="muted" style={{ fontSize: 12 }}>فارغ‌التحصیل {faDigits(k.graduate_date)}</div>}
            </td>
          );
          if (!k.periods.length) return [<tr key={k.case_id}>{head}<td colSpan={5} className="muted">دوره‌ی خدمت ندارد</td></tr>];
          return k.periods.map((p, i) => (
            <tr key={`${k.case_id}-${i}`}>{i === 0 && head}
              <td>{levelLabel(p.level)}</td><td>{p.entry_term} {faDigits(p.entry_year)}</td><td>{p.accepted_university || "—"}</td>
              <td>{p.major || "—"}</td><td><span className={`badge ${p.status === "خدمات" ? "blue" : p.status === "انصراف" ? "red" : "yellow"}`}>{p.status}</span></td></tr>
          ));
        })}</tbody>
      </table></div>
    </div>
  );
}

// D-147: اصلاح کد موسسه‌ای که اشتباه ثبت شده — فقط دسترسی کل، با دلیل؛ کد قبلی در تاریخچه می‌ماند
function FixCodeModal({ c, onClose, onDone }) {
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");
  const [owner, setOwner] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const old = c.institute_code || c.agency_code;
  const clean = code.replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/\D/g, "");
  useEffect(() => {
    setOwner(null);
    if (clean.length < 10) return undefined;
    const t = setTimeout(() => api.get("/cases/code-owner", { code: clean }).then(setOwner).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [clean]);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/cases/${c.id}/fix-code`, { code: clean, reason: reason.trim() });
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  const ok = [10, 11].includes(clean.length) && clean !== old && !owner?.taken;
  return (
    <Modal title="اصلاح کد موسسه‌ی اشتباه" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy || !ok} onClick={save}>{busy ? "در حال ثبت…" : "ثبت کد درست"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>
        فقط برای وقتی که کد اشتباه ثبت شده است. کد فعلی <strong className="ltr">{faDigits(old)}</strong> با دلیلی که می‌نویسید در تاریخچه‌ی پرونده می‌ماند،
        و پوشه‌ی پرونده به نام کد درست منتقل می‌شود. اگر مقطع داخل کد درست با {levelLabel(c.level)} فرق کند، مقطع پرونده هم عوض می‌شود.
        اگر قرارداد با کد اشتباه چاپ شده، دوباره چاپش کنید.
      </p>
      <ErrorBox error={error} />
      <Field label="کد درست"><input className="input num ltr" autoFocus inputMode="numeric" maxLength={14} value={code} onChange={(e) => setCode(e.target.value)} placeholder="14050103001" /></Field>
      {owner?.taken && <div className="alarm red" style={{ margin: 0 }}><Icon name="warn" />این کد مال «{owner.full_name}» (کد ملی {faDigits(owner.national_id)}، {owner.level}) است.</div>}
      {owner && !owner.taken && clean.length >= 10 && <div className="alarm" style={{ margin: 0 }}><Icon name="checkCircle" />این کد آزاد است.</div>}
      <Field label="دلیل اصلاح (اختیاری)" hint="مثلاً: غلط تایپی هنگام ورود، کد شخص دیگری ثبت شده بود"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </Modal>
  );
}

function ManualCodeModal({ c, onClose, onDone }) {
  const [code, setCode] = useState("");
  const [owner, setOwner] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const clean = code.replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/\D/g, "");
  useEffect(() => {
    setOwner(null);
    if (clean.length < 10) return undefined;
    const t = setTimeout(() => api.get("/cases/code-owner", { code: clean }).then(setOwner).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [clean]);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/cases/${c.id}/set-code`, { code: clean });
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal title="ورود کد موسسه برای دانشجو / دانش‌آموز" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy || ![10, 11].includes(clean.length) || owner?.taken} onClick={save}>{busy ? "در حال ثبت…" : "ثبت این کد"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>اگر فرد از قبل کد موسسه دارد همان را وارد کنید (۱۱ رقم موسسه، ۱۰ رقم نمایندگی). مقطع داخل کد باید با مقطع پرونده ({levelLabel(c.level)}) یکی باشد. بعد از ثبت، کد عوض نمی‌شود.</p>
      <ErrorBox error={error} />
      <Field label="کد موسسه"><input className="input num ltr" autoFocus inputMode="numeric" maxLength={14} value={code} onChange={(e) => setCode(e.target.value)} placeholder="14050103001" /></Field>
      {owner?.taken && <div className="alarm red"><span><strong>این کد تکراری است.</strong> مال «<a href={`/cases/${owner.case_id}`}>{owner.full_name}</a>» (کد ملی {owner.national_id}، {owner.level}) است.</span></div>}
      {owner && !owner.taken && <div className="alarm green"><span>این کد آزاد است.</span></div>}
    </Modal>
  );
}

function ContractModal({ c, hasContract, onClose, onDone }) {
  const [f, setF] = useState(emptyFinance());
  const [error, setError] = useState(null);
  const type = CONTRACT_TYPE_FOR_LEVEL(c.level);
  const save = async () => {
    try {
      await api.post(`/cases/${c.id}/contracts`, financeToRequest(f, type));
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title={`قرارداد جدید (${type.replace(/_/g, " ")})`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save}>ذخیره‌ی قرارداد</button>
    </>}>
      {c.level === "05" && hasContract && (
        <div className="alarm yellow">این پرونده ۰۵ است و قراردادش از کاردانی تا کارشناسی را پوشش می‌دهد؛ برای مرحله‌ی کارشناسی قرارداد جدید لازم نیست. فقط اگر واقعاً قرارداد دیگری لازم است ادامه دهید.</div>
      )}
      <ErrorBox error={error} />
      <FinanceForm value={f} onChange={setF} contractType={type} />
      <PlanPreview value={f} contractType={type} />
    </Modal>
  );
}

function GraduateModal({ c, periods, onClose, onDone }) {
  const active = periods.filter((p) => p.status === "خدمات");
  const [spId, setSpId] = useState(active.length ? active[active.length - 1].id : "");
  const isKardaniOf05 = (id) => c.level === "05" && !BACHELOR.includes(active.find((p) => p.id === Number(id))?.level);
  const [final, setFinal] = useState(!isKardaniOf05(active.length ? active[active.length - 1].id : ""));
  const [error, setError] = useState(null);
  const save = async () => {
    try {
      await api.post(`/cases/${c.id}/graduate`, { service_period_id: spId ? Number(spId) : null, final });
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title="ثبت فارغ‌التحصیلی" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn success" onClick={save}>ثبت فارغ‌التحصیلی</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>یک کپی کامل از پوشه در «فارغ التحصیل ها»ی سال جاری ساخته می‌شود؛ پوشه‌ی اصلی سر جایش می‌ماند (D-33، D-76).</p>
      <ErrorBox error={error} />
      <Field label="دوره‌ی خدمت">
        <select className="select" value={spId} onChange={(e) => { setSpId(e.target.value); setFinal(!isKardaniOf05(e.target.value)); }}>
          {active.length === 0 && <option value="">دوره‌ی فعالی نیست</option>}
          {active.map((p) => <option key={p.id} value={p.id}>{levelLabel(p.level)} · {p.entry_term} {faDigits(p.entry_year)}</option>)}
        </select>
      </Field>
      {isKardaniOf05(spId) ? (
        <div className="alarm blue" style={{ flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
          <strong>پایان مرحله‌ی کاردانیِ پرونده‌ی ۰۵</strong>
          <span>پرونده فعال می‌ماند. دانشجو باید دوباره در سنجش (برای کارشناسی) ثبت شود و بعد از قبولی، خدمات کارشناسی بدون قرارداد جدید ادامه پیدا می‌کند.</span>
        </div>
      ) : (
        <div className="alarm" style={{ flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
          <strong>پایان قرارداد: کل پرونده به لیست فارغ‌التحصیل‌ها می‌رود (D-148)</strong>
          <span>اگر با ما ادامه‌ی تحصیل می‌دهد، از «ثبت‌نام» با همین کد ملی پرونده‌ی جدید (قرارداد و کد جدید) بسازید؛ مدارکش کپی می‌شود و سابقه‌ی این پرونده در پرونده‌ی جدید دیده می‌شود.</span>
        </div>
      )}
    </Modal>
  );
}

function PeriodModal({ c, periods, edit, onClose, onDone }) {
  const code = c.institute_code || c.agency_code;
  const st = stage05(c, periods);
  const defaultLevel = st ? (st.key === "kardani" ? "02" : "03") : c.level;
  // D-114: edit = ویرایش همان دوره‌ی خدمت (همه‌ی خانه‌ها با مقدار فعلی)
  const [f, setF] = useState(edit
    ? { entry_year: edit.entry_year, entry_term: edit.entry_term, level: edit.level, education_system: edit.education_system || "ندارد",
        accepted_university: edit.accepted_university || "", major: edit.major || "", university_student_id: edit.university_student_id || "",
        general_courses_responsible: edit.general_courses_responsible || "", skill_responsible: edit.skill_responsible || "",
        status: edit.status, status_reason: "" }
    : { entry_year: jalaliYear(), entry_term: "مهر", level: defaultLevel, education_system: c.education_system, accepted_university: "", major: "", university_student_id: "",
        general_courses_responsible: "", skill_responsible: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const { user } = useSession();
  const full = user?.role === "دسترسی_کل";
  // D-161: دوره‌ی تازه وقتی دوره‌ی قبلی باز است → دلیل بستن قبلی
  const openP = !edit && periods.find((p) => p.status === "خدمات");
  const openLabel = openP ? `${levelLabel(openP.level)}، ورودی ${openP.entry_term} ${faDigits(openP.entry_year)}${openP.accepted_university ? `، ${openP.accepted_university}` : ""}` : null;
  const [cr, setCr] = useState({ reason: "", note: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const remove = async () => {
    if (!window.confirm(`دوره‌ی ${levelLabel(edit.level)} (ورودی ${edit.entry_term} ${faDigits(edit.entry_year)}) کامل حذف شود؟ این کار برنمی‌گردد (در تاریخچه ثبت می‌شود).`)) return;
    setBusy(true);
    try { await api.del(`/cases/${c.id}/service-periods/${edit.id}`); onDone(); } catch (e) { setError(e); setBusy(false); }
  };
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { ...f, entry_year: Number(f.entry_year), accepted_university: f.accepted_university || null, major: f.major || null, university_student_id: f.university_student_id || null,
        general_courses_responsible: f.general_courses_responsible || null, skill_responsible: f.skill_responsible || null };
      if (!edit || body.status === edit.status) { delete body.status; delete body.status_reason; }
      if (edit) body.row_version = edit.row_version;
      if (openP) { body.close_previous_reason = cr.reason; body.close_previous_note = cr.note || null; }
      if (edit) await api.patch(`/cases/${c.id}/service-periods/${edit.id}`, body);
      else await api.post(`/cases/${c.id}/service-periods`, body);
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal title={edit ? `ویرایش دوره‌ی خدمت (${levelLabel(edit.level)}، ورودی ${edit.entry_term} ${faDigits(edit.entry_year)})` : "دوره‌ی خدمت جدید"} onClose={onClose} actions={<>
      {edit && full && <button className="btn danger" style={{ marginInlineEnd: "auto" }} disabled={busy} onClick={remove}>حذف این دوره</button>}
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy || closeReasonMissing(openLabel, cr.reason, cr.note)} onClick={save}>{busy ? "در حال ذخیره…" : "ذخیره"}</button>
    </>}>
      <ErrorBox error={error} />
      <CloseReason openPeriod={openLabel} value={cr.reason} note={cr.note} onChange={(reason, note) => setCr({ reason, note })} />
      <div className="form-grid">
        <Field label="سال ورودی"><YearSelect value={f.entry_year} onChange={(v) => set("entry_year")({ target: { value: v } })} /></Field>
        <Field label="نیم‌سال"><select className="select" value={f.entry_term} onChange={set("entry_term")}><option>مهر</option><option>بهمن</option></select></Field>
        <Field label="مقطع" hint={st ? "پرونده‌ی ۰۵: مرحله‌ی کاردانی = ۰۲، مرحله‌ی کارشناسی = ۰۳ یا ۰۶ (بدون قرارداد جدید)" : undefined}><select className="select" value={f.level} onChange={set("level")}>{Object.entries(LEVELS).filter(([k]) => !st || ["02", "03", "06"].includes(k)).map(([k, v]) => <option key={k} value={k}>{faDigits(k)} {v}</option>)}</select></Field>
        <Field label="نظام"><select className="select" value={f.education_system} onChange={set("education_system")}>{["ندارد", "علمی‌کاربردی", "غیرانتفاعی", "هردو"].map((s) => <option key={s}>{s}</option>)}</select></Field>
        {/* D-141: دیپلم و مهارت در مدرسه است؛ نام مدرسه آزاد تایپ می‌شود */}
        {DIRECT_LEVELS.includes(f.level)
          ? <Field label="مدرسه"><input className="input" value={f.accepted_university} onChange={set("accepted_university")} placeholder="نام مدرسه" /></Field>
          : <Field label="دانشگاه / واحد" group><UniversitySelect system={f.education_system} value={f.accepted_university} onChange={(v) => setF({ ...f, accepted_university: v })} /></Field>}
        <Field label="رشته"><input className="input" value={f.major} onChange={set("major")} /></Field>
        <Field label={studentIdLabel(f.level)}><input className="input num" value={f.university_student_id} onChange={set("university_student_id")} /></Field>
        {/* D-139: دیپلم (۰۱) هر دو؛ مهارت (۰۷) فقط مسئول مهارت */}
        {f.level === "01" && <Field label="مسئول دروس عمومی" hint="دروس عمومی این دانش‌آموز را به چه کسی داده‌ایم"><input className="input" value={f.general_courses_responsible} onChange={set("general_courses_responsible")} /></Field>}
        {DIRECT_LEVELS.includes(f.level) && <Field label="مسئول مهارت" hint="مهارت این دانش‌آموز را به چه کسی داده‌ایم"><input className="input" value={f.skill_responsible} onChange={set("skill_responsible")} /></Field>}
        {edit && <Field label="وضعیت" hint="فقط مدیر و دسترسی کل"><select className="select" value={f.status} onChange={set("status")}>
          {["خدمات", "فارغ‌التحصیل", "بسته‌شده", "انصراف"].map((x) => <option key={x}>{x}</option>)}</select></Field>}
      </div>
      {edit && !full && f.level !== edit.level && !(["05", "06"].includes(c.level) ? ["02", "03", "06"] : [c.level]).includes(f.level) && (
        <div className="alarm blue" style={{ fontSize: 13 }}><span>
          {code ? `این پرونده کد موسسه دارد (${faDigits(code)})؛ مقطع داخل کد عوض نمی‌شود، پس فقط مقطع‌های همان قرارداد قابل انتخاب است.`
            : f.level === "05" ? "مقطع پرونده «کاردانی، کارشناسی (۰۵)» می‌شود و این دوره‌ی خدمت مرحله‌ی کاردانی (۰۲) آن است."
            : `مقطع خود پرونده هم «${levelLabel(f.level)}» می‌شود (هنوز کد موسسه صادر نشده).`}</span></div>
      )}
      {edit && f.status !== edit.status && (
        <div className="alarm yellow" style={{ flexDirection: "column", alignItems: "flex-start", gap: 6 }}>
          {f.status === "فارغ‌التحصیل" && c.status === "ACTIVE" && edit.status === "خدمات" && <span>با ذخیره، پرونده فارغ‌التحصیل می‌شود (مثل دکمه‌ی «فارغ‌التحصیلی»: یک کپی از پوشه به «فارغ التحصیل ها» می‌رود و پرونده به صفحه‌ی فارغ‌التحصیل‌ها می‌رود).</span>}
          {f.status === "خدمات" && c.status === "GRADUATED" && <>
            <span>با ذخیره، پرونده از فارغ‌التحصیل‌ها به لیست خدمات برمی‌گردد.</span>
            <input className="input" placeholder="دلیل (در تاریخچه می‌ماند)" value={f.status_reason} onChange={set("status_reason")} />
          </>}
          {f.status === "انصراف" && <span>{full ? "فقط وضعیت همین دوره «انصراف» می‌شود؛ برای کنسلی خود پرونده (پوشه و لیست‌ها) از دکمه‌ی «کنسلی / انصراف» بالای پرونده استفاده کنید." : "انصراف از این‌جا ثبت نمی‌شود؛ از دکمه‌ی «کنسلی / انصراف» بالای پرونده استفاده کنید تا پوشه و لیست‌ها هم درست جابه‌جا شوند."}</span>}
          {f.status === "بسته‌شده" && <span>دوره بسته می‌شود (مثلاً تغییر رشته یا دانشگاه) و دوره‌ی تازه را می‌توانید باز کنید. برای ثبت دلیل، دکمه‌ی «بستن» در جدول دوره‌ها بهتر است.</span>}
          {!(f.status === "انصراف" || f.status === "بسته‌شده" || (f.status === "فارغ‌التحصیل" && c.status === "ACTIVE" && edit.status === "خدمات") || (f.status === "خدمات" && c.status === "GRADUATED")) && <span>فقط وضعیت همین دوره اصلاح می‌شود.</span>}
        </div>
      )}
    </Modal>
  );
}

// D-161: بستن دوره‌ی خدمتِ باز با دلیل (تغییر رشته، تغییر دانشگاه، فارغ‌التحصیل…) بدون باز کردن دوره‌ی تازه
function ClosePeriodModal({ c, period, onClose, onDone }) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.post(`/cases/${c.id}/service-periods/${period.id}/close`, { reason, note: note.trim() || null }); onDone(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Modal title={`بستن دوره‌ی ${levelLabel(period.level)} (ورودی ${period.entry_term} ${faDigits(period.entry_year)})`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy || closeReasonMissing(true, reason, note)} onClick={save}>{busy ? "در حال ثبت…" : "بستن دوره"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>دوره بسته می‌شود و دلیلش در «سیر زمانی» و تاریخچه می‌ماند. «فارغ‌التحصیل» برای مرحله‌ی کاردانیِ پرونده‌ی ۰۵ هم درست است؛ برای فارغ‌التحصیلی کل پرونده از دکمه‌ی «ثبت فارغ‌التحصیلی» استفاده کنید.</p>
      <ErrorBox error={error} />
      <div className="form-grid">
        <Field label="دلیل *"><select className="select" autoFocus value={reason} onChange={(e) => setReason(e.target.value)}>
          <option value="">— انتخاب کنید —</option>{CLOSE_REASONS.map((r) => <option key={r}>{r}</option>)}</select></Field>
        <Field label={reason === "سایر" ? "توضیح *" : "توضیح (اختیاری)"}><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}

// D-163: معلوم شد نوع قرارداد چیز دیگری بوده (مثلاً ۰۵ نه ۰۲) — کد تازه با همان سال و ورودی، کد قبلی می‌ماند
// D-175/D-187: تنفس — بعد از جواب سنجش، تاریخ ادامه‌ی اقساط عوض می‌شود (اقساط پیش از تنفس دست نمی‌خورد)
function ResumeModal({ c, contract, onClose, onDone }) {
  const [date, setDate] = useState(contract.resume_date || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const submit = async () => {
    setBusy(true); setError(null);
    try { await api.post(`/cases/${c.id}/contracts/${contract.id}/resume`, { resume_date: date }); onDone(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Modal title="تغییر تاریخ ادامه‌ی اقساط (بعد از تنفس)" onClose={onClose} actions={<>
      <button className="btn primary" disabled={busy || !date} onClick={submit}>{busy ? "…" : "ثبت"}</button>
      <button className="btn outline" onClick={onClose}>انصراف</button></>}>
      <p style={{ marginTop: 0 }}>قرارداد <strong><ContractNo value={contract.contract_no} /></strong>: اقساط پیش از تنفس همان می‌ماند؛ اقساط بعد از تنفس از اولین «روز پرداخت اقساط» بعد از این تاریخ دوباره چیده می‌شود.</p>
      <Field label="ادامه‌ی اقساط از تاریخ"><DatePicker value={date} onChange={setDate} ariaLabel="تاریخ ادامه‌ی اقساط" /></Field>
      <p className="muted" style={{ fontSize: 13, margin: 0 }}>بعد از تغییر، قرارداد Word و فیش اقساط را دوباره بسازید.</p>
      <ErrorBox error={error} />
    </Modal>
  );
}

// D-173: پرونده‌ی اضافه/تکراریِ یک نفر حذف می‌شود؛ مدرک، ردیف سنجش و دوره‌اش به پرونده‌ی دیگر همان نفر می‌رود
const STATUS_FA = { ACTIVE: "فعال", SANJESH: "در سنجش", GRADUATED: "فارغ‌التحصیل", CANCELLED: "کنسلی", DORMANT: "راکد" };
function DeleteCaseModal({ c, onClose, onDone }) {
  const plan = useApi(() => api.get(`/cases/${c.id}/delete-preview`), [c.id]);
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const d = plan.data;
  useEffect(() => { if (d?.targets?.length && !target) setTarget(String(d.targets[0].case_id)); }, [d]);
  const m = d?.move || {};
  const blocked = d && d.blockers.length > 0;
  const submit = async () => {
    setBusy(true); setError(null);
    try {
      await api.del(`/cases/${c.id}`, { reason: reason.trim(), ...(target ? { target_case_id: target } : {}) });
      onDone(target || d.targets[0]?.case_id);
    } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Modal title="حذف این پرونده" onClose={onClose} actions={<>
      <button className="btn danger" disabled={busy || !d || blocked || reason.trim().length < 3 || (d.needs_target && !target)} onClick={submit}>{busy ? "…" : "حذف پرونده"}</button>
      <button className="btn outline" onClick={onClose}>انصراف</button></>}>
      {!d ? (plan.error ? <ErrorBox error={plan.error} /> : <Loading />) : <>
        <p style={{ marginTop: 0 }}>پرونده‌ی <strong className="ltr">{c.institute_code || c.agency_code || "بدون کد"}</strong> ({levelLabel(c.level)} · {STATUS_FA[c.status] || c.status}) حذف می‌شود. خود این نفر و پرونده‌های دیگرش می‌مانند.</p>
        {blocked ? <div className="alarm red"><Icon name="warn" /><div className="txt"><strong>این پرونده حذف نمی‌شود</strong>{d.blockers.map((b) => <span key={b}>{b}</span>)}</div></div> : <>
          {d.needs_target ? <>
            <p className="muted" style={{ fontSize: 13, margin: 0 }}>این‌ها به پرونده‌ی مقصد منتقل می‌شوند و از بین نمی‌روند:
              {m.documents?.length > 0 && ` ${faDigits(m.documents.length)} مدرک بارگذاری‌شده (${m.documents.join("، ")})؛`}
              {m.sanjesh_entries > 0 && ` ${faDigits(m.sanjesh_entries)} ردیف سنجش؛`}
              {m.withdrawals > 0 && ` ${faDigits(m.withdrawals)} ردیف کنسلی/راکد؛`}
              {m.service_periods?.length > 0 && ` ${faDigits(m.service_periods.length)} دوره‌ی خدمت؛`}</p>
          </> : <p className="muted" style={{ fontSize: 13, margin: 0 }}>این پرونده مدرک بارگذاری‌شده، قرارداد، ردیف سنجش یا دوره‌ی خدمت ندارد.</p>}
          {d.needs_target && <Field label="انتقال به پرونده‌ی" group>
            <select className="select" value={target} onChange={(e) => setTarget(e.target.value)}>
              {d.targets.map((t) => <option key={t.case_id} value={t.case_id}>{t.code || "بدون کد"} · {levelLabel(t.level)} · {STATUS_FA[t.status] || t.status}</option>)}
            </select></Field>}
          <Field label="دلیل حذف (لازم)"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="مثلاً: پرونده‌ی تکراری؛ پرونده‌ی اصلی 14050104026 است" autoFocus /></Field>
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>سابقه‌ی حذف با دلیل در «سیر زمانی» این نفر می‌ماند. فقط مدیر و دسترسی کل.</p>
        </>}
        <ErrorBox error={error} />
      </>}
    </Modal>
  );
}

// D-169: قرارداد اشتباه با همه‌ی اقساطش پاک می‌شود (فقط مدیر و دسترسی کل)؛ جزئیاتش در تاریخچه می‌ماند
function DeleteContractModal({ c, contract, onClose, onDone }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const n = contract.payment_plan_rows?.length || 0;
  const submit = async () => {
    setBusy(true); setError(null);
    try { await api.del(`/cases/${c.id}/contracts/${contract.id}`, { reason: reason.trim() }); onDone(); } catch (e) { setError(e); setBusy(false); }
  };
  return (
    <Modal title="حذف قرارداد و اقساط" onClose={onClose} actions={<>
      <button className="btn danger" disabled={busy || reason.trim().length < 3} onClick={submit}>{busy ? "…" : "حذف قطعی"}</button>
      <button className="btn outline" onClick={onClose}>انصراف</button></>}>
      <p style={{ marginTop: 0 }}>قرارداد <strong><ContractNo value={contract.contract_no} /></strong> به تاریخ <span className="ltr">{contract.contract_date}</span>،
        مبلغ کل <span className="ltr">{rial(contract.total_amount)}</span> ریال، با <strong>{faDigits(n)}</strong> ردیف پیش‌پرداخت و قسط پاک می‌شود.</p>
      <p className="muted" style={{ fontSize: 13 }}>بعد از حذف می‌توانید قرارداد درست را با «+ قرارداد» از نو ثبت کنید. مبالغ و اقساط این قرارداد در «تاریخچه»ی پرونده می‌ماند. فایل‌های Word ساخته‌شده در پوشه دست نمی‌خورند.</p>
      <Field label="دلیل حذف (لازم)"><input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="مثلاً: مبلغ اشتباه ثبت شده بود" autoFocus /></Field>
      <ErrorBox error={error} />
    </Modal>
  );
}

function ChangeContractModal({ c, onClose, onDone }) {
  const code = c.institute_code || c.agency_code;
  const [level, setLevel] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.post(`/cases/${c.id}/change-contract`, { level, reason: reason.trim() }); onDone(); } catch (e) { setError(e); setBusy(false); }
  };
  const preview = code && level ? `${code.slice(0, 5)}${level}…` : null;
  return (
    <Modal title="تغییر نوع قرارداد" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={busy || !level} onClick={save}>{busy ? "در حال ثبت…" : "ثبت نوع تازه"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>
        نوع فعلی: <strong>{levelLabel(c.level)} ({faDigits(c.level)})</strong>.
        {code ? <> کد تازه با همان سال و ورودی صادر می‌شود (مثلاً <span className="ltr">{faDigits(preview || `${code.slice(0, 5)}??…`)}</span>)، کد فعلی <span className="ltr">{faDigits(code)}</span> در «کدهای قبلی» می‌ماند و جستجو با آن هم پرونده را پیدا می‌کند، پوشه هم به نام کد تازه منتقل می‌شود.</> : " این پرونده هنوز کد ندارد؛ فقط نوع قرارداد عوض می‌شود."}
        {" "}دوره‌های خدمت دست نمی‌خورند. اگر قرارداد Word با کد قبلی چاپ شده، دوباره چاپش کنید.
      </p>
      <ErrorBox error={error} />
      <div className="form-grid">
        <Field label="نوع درست قرارداد *"><select className="select" autoFocus value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">— انتخاب کنید —</option>
          {Object.entries(LEVELS).filter(([k]) => k !== c.level).map(([k, v]) => <option key={k} value={k}>{faDigits(k)} {v}</option>)}</select></Field>
        <Field label="توضیح (اختیاری)"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="مثلاً: قرارداد کاغذی پیدا شد" /></Field>
      </div>
    </Modal>
  );
}

// D-165: «تأییدشده از روی مدرک اصلی» — همگام‌سازی و اصلاح خودکار به آن دست نمی‌زند
function VerifyChip({ label, by, canToggle, onToggle, busy }) {
  return (
    <span className={`badge ${by ? "green" : "gray"}`} title={by ? `تأیید: ${by}` : "هنوز از روی مدرک اصلی تأیید نشده"} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
      {by ? <Icon name="checkCircle" size={14} /> : null}{label} {by ? "تأییدشده" : "تأییدنشده"}
      {canToggle && <button className="btn sm outline no-print" style={{ padding: "0 6px", minHeight: 0, fontSize: 11 }} disabled={busy} onClick={onToggle}>{by ? "لغو" : "تأیید"}</button>}
    </span>
  );
}

// D-164: سیر زمانی یک نفر (همه‌ی پرونده‌ها، دوره‌ها، سنجش‌ها، قراردادها، کدهای قبلی)
const TL_DOT = { case: "var(--blue)", period: "var(--green)", period_end: "var(--yellow)", contract: "var(--blue)", sanjesh: "var(--muted, #888)", withdraw: "var(--red)", audit: "var(--line, #ccc)" };
function TimelineTab({ personId, caseId }) {
  const t = useApi(() => api.get(`/people/${personId}/timeline`), [personId]);
  const rows = t.data?.events || [];
  return (
    <section className="card">
      <h2>سیر زمانی</h2>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>همه‌ی پرونده‌ها و دوره‌ها و سنجش‌های این شخص. برای داده‌ای که از اکسل آمده، تاریخ همان روز ورود اکسل است نه تاریخ واقعی.</p>
      <ErrorBox error={t.error} />
      {t.loading && !t.data ? <Loading /> : !rows.length ? <Empty>چیزی ثبت نشده.</Empty> : (
        <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 10 }}>
          {rows.map((e, i) => (
            <li key={i} style={{ display: "grid", gridTemplateColumns: "12px 110px 1fr", gap: 10, alignItems: "baseline", opacity: e.case_id && e.case_id !== caseId ? 0.75 : 1 }}>
              <span style={{ width: 10, height: 10, borderRadius: 5, background: TL_DOT[e.kind] || "var(--blue)", display: "inline-block" }} />
              <span className="muted" style={{ fontSize: 12 }}>{e.date ? faDigits(e.date) : "—"}</span>
              <span><strong>{e.title}</strong>{e.detail && <span className="muted" style={{ fontSize: 13 }}> — {faDigits(e.detail)}</span>}
                {e.case_id && e.case_id !== caseId && <Link to={`/cases/${e.case_id}`} style={{ fontSize: 12, marginInlineStart: 6 }}>پرونده‌ی دیگر</Link>}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

// D-140: کارشناس ستادیِ مدارس فقط «مسئول دروس عمومی» و «مسئول مهارت» را تعیین می‌کند
function ResponsiblesModal({ c, period, onClose, onDone }) {
  const [f, setF] = useState({ general_courses_responsible: period.general_courses_responsible || "", skill_responsible: period.skill_responsible || "" });
  const [error, setError] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    try {
      await api.put(`/cases/${c.id}/service-periods/${period.id}/responsibles`, {
        general_courses_responsible: f.general_courses_responsible || null, skill_responsible: f.skill_responsible || null });
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title={`مسئول‌های ${levelLabel(period.level)} (ورودی ${period.entry_term} ${faDigits(period.entry_year)})`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save}>ذخیره</button>
    </>}>
      <ErrorBox error={error} />
      <div className="form-grid">
        {period.level === "01" && <Field label="مسئول دروس عمومی" hint="دروس عمومی این دانش‌آموز را به چه کسی داده‌ایم"><input className="input" value={f.general_courses_responsible} onChange={set("general_courses_responsible")} /></Field>}
        <Field label="مسئول مهارت" hint="مهارت این دانش‌آموز را به چه کسی داده‌ایم"><input className="input" value={f.skill_responsible} onChange={set("skill_responsible")} /></Field>
      </div>
    </Modal>
  );
}

// ثبت دوباره‌ی پرونده‌ی ۰۵ در سنجش، برای مرحله‌ی کارشناسی (D-80)
function SanjeshAgainModal({ c, person, onClose, onDone }) {
  const periods = useApi(() => api.get("/sanjesh/periods"), []);
  const arshad = c.level === "04";  // D-148: ارشد فقط در لیست‌های سالانه‌ی ارشد
  const list = [...(periods.data || [])].filter((p) => (p.season === "سالانه_ارشد") === arshad).sort((a, b) => b.id - a.id);
  const [periodId, setPeriodId] = useState("");
  const first = c.status === "SANJESH";
  const [f, setF] = useState({ level: first ? c.level : "03", education_system: c.education_system !== "ندارد" ? c.education_system : "علمی‌کاربردی", majors: "" });
  const [error, setError] = useState(null);
  // D-148: لیست از روی سال/ورودی کد (فقط اولین ثبت؛ برای مرحله‌ی کارشناسیِ ۰۵ سال دیگری است)
  const { ce, match, want } = first ? matchPeriod(list, c, c.level) : { ce: null, match: null, want: "" };
  const pid = periodId || "";  // D-149: کاربر خودش انتخاب می‌کند
  const save = async () => {
    try {
      await api.post(`/sanjesh/periods/${pid}/entries`, {
        full_name: `${person.first_name} ${person.last_name}`.trim(), national_id: person.national_id, phone: person.phone_mobile || "",
        person_id: person.id, case_id: c.id, level: arshad ? null : f.level, education_system: arshad ? "ندارد" : f.education_system,
        majors: f.majors.split(/[،,]/).map((m) => m.trim()).filter(Boolean), advisor_id: c.advisor_id,
      });
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title={first ? "ثبت در لیست سنجش" : "ثبت در سنجش برای کارشناسی"} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={!pid}>ثبت در لیست سنجش</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>همین پرونده و همین کد می‌ماند؛ بعد از اعلام نتیجه‌ی مجاز، در صفحه‌ی سنجش «انتقال به لیست خدمات» را بزنید{first ? "" : " (مرحله‌ی کارشناسی بدون قرارداد جدید)"}.</p>
      <ErrorBox error={error || periods.error} />
      {!periods.loading && list.length === 0 && <div className="alarm yellow">هنوز دوره‌ی سنجش{arshad ? " ارشد" : ""}ی ساخته نشده؛ اول در صفحه‌ی سنجش یک دوره بسازید.</div>}
      {ce && !match && list.length > 0 && <div className="alarm yellow"><Icon name="warn" />لیست سنجش {faDigits(want)} هنوز ساخته نشده (ساخت لیست با مدیر یا دسترسی کل)؛ یا اگر عمداً لیست دیگری است از فهرست انتخاب کنید.</div>}
      <div className="form-grid">
        <Field label="دوره‌ی سنجش *" hint={match ? `پیشنهاد از روی کد: ${faDigits(match.title)}` : undefined}>
          <select className="select" value={pid} onChange={(e) => setPeriodId(e.target.value)}>
            <option value="">— لیست سنجش را انتخاب کنید —</option>
            {list.map((p) => <option key={p.id} value={p.id}>{faDigits(p.title)}{match?.id === p.id ? " (پیشنهاد از روی کد)" : ""}</option>)}
          </select>
        </Field>
        {!arshad && <>
        <Field label="مقطع"><select className="select" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>
          {(first ? [c.level] : ["03", "06"]).map((k) => <option key={k} value={k}>{faDigits(k)} {LEVELS[k]}</option>)}</select></Field>
        <Field label="نظام"><select className="select" value={f.education_system} onChange={(e) => setF({ ...f, education_system: e.target.value })}>{["علمی‌کاربردی", "غیرانتفاعی", "هردو"].map((s) => <option key={s}>{s}</option>)}</select></Field>
        </>}
        <Field label="رشته(ها)" hint="با ویرگول جدا کنید"><input className="input" value={f.majors} onChange={(e) => setF({ ...f, majors: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- صفحه

// D-101: عکس پروفایل = همان «عکس پرسنلی» بارگذاری‌شده (از هر پرونده‌ی همین شخص یا پوشه‌اش)
function Avatar({ personId, name, version }) {
  const [failed, setFailed] = useState(null);
  const src = `/api/people/${personId}/photo?token=${encodeURIComponent(tokenStore.get())}&v=${encodeURIComponent(version)}`;
  const ring = { width: 104, height: 104, borderRadius: "50%", boxShadow: "0 0 0 2px var(--blue)", flexShrink: 0 };
  if (failed === src) return (
    <div role="img" aria-label="عکس پرسنلی هنوز بارگذاری نشده" title="از تب «مدارک» عکس پرسنلی را بارگذاری کنید؛ خودکار همین‌جا می‌نشیند"
      style={{ ...ring, background: "var(--blue-50)", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--blue)" }}>
      <Icon name="user" size={44} stroke={1.6} />
    </div>
  );
  return <img key={src} src={src} alt={`عکس ${name}`} onError={() => setFailed(src)} style={{ ...ring, objectFit: "cover", background: "var(--blue-50)" }} />;
}

export default function Profile() {
  const { id } = useParams();
  const { users, user } = useSession();
  const navigate = useNavigate();
  const [tab, setTab] = useState("summary");
  const [modal, setModal] = useState(null);

  const data = useApi(async () => {
    const [summary, kase] = await Promise.all([api.get(`/cases/${id}/summary`), api.get(`/cases/${id}`)]);
    const [person, docs, contracts, periods] = await Promise.all([
      api.get(`/people/${kase.person_id}`),
      api.get(`/cases/${id}/documents`),
      api.get(`/cases/${id}/contracts`),
      api.get(`/cases/${id}/service-periods`),
    ]);
    const current = periods.length ? periods[periods.length - 1] : null;
    const terms = current ? await api.get(`/service-periods/${current.id}/terms`) : [];
    // D-149: مدارک سنجش (کارت، برگه ثبت‌نام، برگه نتایج) در «پوشه و اسناد» جدا نشان داده می‌شوند، نه در چک‌لیست مدارک
    const SJ = ["کارت سنجش — ", "برگه ثبت‌نام سنجش — ", "برگه اعلام نتایج سنجش — "];
    return { summary, kase, person, docs: docs.filter((d) => !SJ.some((k) => d.doc_type.startsWith(k))), contracts, periods, current, terms };
  }, [id]);
  const act = useAction(data.reload);

  if (data.loading && !data.data) return <Loading />;
  if (data.error && !data.data) return <><Link to="/cases">← بازگشت به پرونده‌ها</Link><ErrorBox error={data.error} /></>;
  const { summary: s, kase: c, person, docs, contracts, periods, current, terms } = data.data;
  const sj = s.sanjesh && (c.status === "SANJESH" || !current) ? s.sanjesh : null;  // D-170: هنوز در سنجش
  const notListed = c.status === "SANJESH" && !s.sanjesh;  // D-188: در هیچ لیست سنجشی ردیف ندارد
  const code = caseCode(c);
  const missing = docs.filter((d) => d.status === "MISSING").length;
  const st05 = stage05(c, periods);
  const done = () => { setModal(null); data.reload(); };
  const verify = (field, verified) => act.run(() => api.post(`/cases/${c.id}/verify`, { field, verified }));

  const approve = (kind, decision) => {
    act.run(async () => {
      await api.post(`/cases/${c.id}/approve-${kind}`, undefined, { decision });
      window.dispatchEvent(new Event("approvals-changed"));
    });
  };
  const canEdit = canEditCase(user, c);
  const canFinance = canEditCase(user, c, "finance");
  const photo = docs.find((d) => d.doc_type === "عکس پرسنلی" && d.file_path);

  const tabs = [
    ["summary", "خلاصه"], ["person", "اطلاعات فردی"], ["periods", "دوره‌های خدمت"],
    ["contracts", "قرارداد و اقساط"], ["docs", "مدارک"], ["files", "پوشه و اسناد"], ["timeline", "سیر زمانی"], ["history", "تاریخچه"],
  ];

  return (
    <>
      <Link to="/cases" className="no-print" style={{ fontWeight: 600, textDecoration: "none", alignSelf: "flex-start" }}>← بازگشت به پرونده‌ها</Link>

      <section className="card" aria-label="مشخصات پرونده" style={{ flexDirection: "row", flexWrap: "wrap", gap: 24, alignItems: "center", padding: 24 }}>
        <Avatar personId={c.person_id} name={s.full_name} version={photo ? `${photo.id}-${photo.uploaded_at || ""}` : "none"} />
        <div style={{ display: "flex", flexDirection: "column", gap: 8, flex: "1 1 300px" }}>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
            <h1 style={{ margin: 0, fontSize: 26, fontWeight: 800 }}>{s.full_name}</h1>
            <StatusLink caseId={c.id} status={c.status} className={`badge ${STATUS_BADGE[c.status]}`}
              tip={c.status === "ACTIVE" && s.entry_year ? `در خدمت از ${s.entry_term || ""} ${faDigits(s.entry_year)}، ${levelLabel(c.level)}${current?.accepted_university ? ` · ${current.accepted_university}` : ""}`
                : c.status === "SANJESH" ? `در سنجش برای ${levelLabel(c.level)}: منتظر قبولی و انتقال به خدمات` : undefined} />
            <NoteCloud entry={{ ...c, full_name: s.full_name, can_edit: canEdit }} url={`/cases/${c.id}/note`} placeholder="مثلاً: سرباز است، یا به شرط …" onSaved={data.reload} />
            <LetterClip caseId={c.id} name={s.full_name} count={docs.filter((d) => d.doc_type === "نامه" && d.file_path).length} canEdit={canEdit} onChanged={data.reload} />
          </div>
          {/* D-199 ۹-۵ و ۹-۷: مرحله‌ی پرونده و کامل‌بودن مدارک */}
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16 }}>
            <Stages status={c.status} />
            {(() => { const req = docs.filter((d) => d.doc_type !== "نامه"); const ok = req.filter((d) => d.status !== "MISSING").length;
              return req.length ? <Progress done={ok} total={req.length} label="مدارک" /> : null; })()}
            <CaseDebt caseId={c.id} />{/* D-213: بدهی کل از «انتشار بدهی کل» */}
          </div>
          {code ? <div style={{ display: "flex", alignItems: "center", gap: 10, alignSelf: "flex-start" }}>
              <span className="ltr" style={{ fontSize: 22, fontWeight: 700, letterSpacing: 1, color: "var(--blue)" }}>{code}</span>
              {/* D-147 */}
              {user?.role === "دسترسی_کل" && <button className="btn sm outline no-print" title="کد اشتباه ثبت شده؟" onClick={() => setModal("fixCode")}>اصلاح کد</button>}
            </div>
            : <div style={{ display: "flex", alignItems: "center", gap: 10 }}><span className="badge yellow">هنوز کد موسسه صادر نشده</span>
              {isAdmin(user) && <button className="btn sm outline" onClick={() => setModal("allocate")}>صدور کد موسسه (خودکار)</button>}
              {!isAdmin(user) && <span className="muted" style={{ fontSize: 12 }}>(صدور کد با مدیر یا دسترسی کل)</span>}
              {user?.role === "دسترسی_کل" && <button className="btn sm outline" onClick={() => setModal("manualCode")}>ورود کد موسسه برای دانشجو / دانش‌آموز</button>}</div>}
          {c.previous_codes?.length > 0 && <div className="muted" style={{ fontSize: 12, display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>کدهای قبلی: {c.previous_codes.map((x) => (
            <span key={x} style={{ display: "inline-flex", alignItems: "center", gap: 2 }}>
              <span className="badge gray ltr">{faDigits(x)}</span>
              {/* D-205: حذف کد قبلی فقط با دسترسی کل */}
              {user?.role === "دسترسی_کل" && <span className="no-print"><DeleteButton label={`حذف کد قبلی ${x}`} iconOnly title="این کد از «کدهای قبلی» حذف شود"
                onConfirm={() => api.del(`/cases/${c.id}/previous-codes`, { code: x }).then(data.reload).catch((e) => alert(e.message || e))} /></span>}
            </span>))}</div>}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, fontSize: 12 }}>
            {code && <VerifyChip label="کد موسسه" by={c.code_verified_by} canToggle={isAdmin(user)} busy={act.busy} onToggle={() => verify("code", !c.code_verified_by)} />}
            <VerifyChip label="نوع قرارداد" by={c.contract_verified_by} canToggle={isAdmin(user)} busy={act.busy} onToggle={() => verify("contract", !c.contract_verified_by)} />
            {!(person.national_id || "").startsWith("TMP") && <VerifyChip label="کد ملی" by={person.nid_verified_by} canToggle={isAdmin(user)} busy={act.busy} onToggle={() => verify("nid", !person.nid_verified_by)} />}
            {isAdmin(user) && c.status !== "CANCELLED" && <button className="btn sm outline no-print" onClick={() => setModal("changeContract")}>تغییر نوع قرارداد</button>}
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, fontSize: 13 }}>
            <span className="badge gray">{levelLabel(c.level)} {faDigits(c.level)}</span>
            {c.education_system !== "ندارد" && <span className="badge gray">{c.education_system}</span>}
            {s.entry_year && <span className="badge gray">ورودی {s.entry_term || ""} {faDigits(s.entry_year)}</span>}
            <span className="badge gray">{s.agency_name ? `نمایندگی ${s.agency_name}` : "موسسه"}</span>
            {st05 && <span className={`badge ${st05.key === "await" ? "yellow" : "blue"}`}>{st05.label}</span>}
            {c.same_time_peyvaste && <span className="badge blue">هم‌زمان پیوسته</span>}
            {contracts[0] && <span className="badge gray">قرارداد <ContractNo value={contracts[0].contract_no} /></span>}
          </div>
          {/* D-206 */}
          {c.status !== "CANCELLED" && (canEdit || isAdmin(user)) && <AddToExams caseId={c.id} />}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 10, flex: "0 1 320px" }}>
          <ApprovalBadge finance={c.finance_approval} manager={c.manager_approval} />
          {c.finance_approval === "PENDING" && can(user, "finance") && (
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn success sm" style={{ flex: 1 }} disabled={act.busy} onClick={() => approve("finance", "APPROVED")}>تأیید مالی</button>
              <button className="btn danger sm" style={{ flex: 1 }} disabled={act.busy} onClick={() => approve("finance", "REJECTED")}>رد مالی</button>
            </div>
          )}
          {c.manager_approval === "PENDING" && can(user, "approve_manager") && (
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn success sm" style={{ flex: 1 }} disabled={act.busy} onClick={() => approve("manager", "APPROVED")}>تأیید مدیر</button>
              <button className="btn danger sm" style={{ flex: 1 }} disabled={act.busy} onClick={() => approve("manager", "REJECTED")}>رد مدیر</button>
            </div>
          )}
        </div>
      </section>

      <ErrorBox error={act.error} />
      {!canEdit && (
        <div className="alarm blue no-print"><Icon name="user" /><span>این پرونده را فقط می‌بینید؛ تغییرش با کارشناس جذب/ستادی آن یا مدیر است{canFinance ? " (قرارداد و تأیید مالی برای شما باز است)" : ""}.</span></div>
      )}

      {c.status === "SANJESH" && notListed && (
        <div className="alarm red no-print">
          <Icon name="warn" />
          <span style={{ flex: 1 }}><strong>این پرونده در هیچ لیست سنجشی ثبت نشده</strong> و برای همین در صفحه‌ی سنجش دیده نمی‌شود (مرحله‌ی آخر ثبت‌نام زده نشده). «ثبت در یک دوره‌ی سنجش» را بزنید.</span>
          {canEdit && <button className="btn sm primary" onClick={() => setModal("sanjesh")}>ثبت در یک دوره‌ی سنجش</button>}
        </div>
      )}
      {c.status === "SANJESH" && !notListed && (
        <div className="alarm yellow no-print">
          <Icon name="clock" />
          <span style={{ flex: 1 }}><strong>این پرونده «در سنجش» است</strong> و هنوز در لیست خدمات فعال نیست. بعد از اعلام نتیجه‌ی «مجاز»، در صفحه‌ی سنجش دکمه‌ی «انتقال به لیست خدمات» را بزنید.</span>
          <Link className="btn sm" to="/sanjesh">رفتن به سنجش</Link>
          {canEdit && <button className="btn sm primary" onClick={() => setModal("sanjesh")}>ثبت در یک دوره‌ی سنجش</button>}
        </div>
      )}

      {canEdit && st05?.key === "await" && c.status === "ACTIVE" && (
        <div className="alarm yellow no-print">
          <span style={{ flex: 1 }}><strong>کاردانی این پرونده‌ی ۰۵ تمام شده.</strong> برای ادامه، دانشجو را دوباره در سنجش (کارشناسی) ثبت کنید؛ بعد از قبولی، خدمات کارشناسی بدون قرارداد جدید ادامه پیدا می‌کند.</span>
          <button className="btn sm primary" onClick={() => setModal("sanjesh")}>ثبت در سنجش کارشناسی</button>
        </div>
      )}

      <div className="no-print" style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
        <button className="btn primary" onClick={() => window.print()}>چاپ خلاصه‌ی پرونده</button>
        {canEdit && code && !c.folder_path && <button className="btn" disabled={act.busy} onClick={() => act.run(() => api.post(`/cases/${c.id}/create-folder`))}>ساخت پوشه</button>}
        {canFinance && code && <button className="btn" onClick={() => setModal("contract")}>+ قرارداد</button>}
        {canEdit && <button className="btn" onClick={() => setModal({ type: "form" })}>ساخت فرم ثبت‌نام (Word)</button>}
        {canEdit && <button className="btn" onClick={() => setModal({ type: "commitment" })}>ساخت تعهدنامه مدارک (Word)</button>}
        {canEdit && c.status === "ACTIVE" && current && !periods.some((p) => p.status === "خدمات") && <button className="btn outline" onClick={() => setModal("period")}>+ دوره‌ی خدمت</button>}
        {canEdit && c.status === "ACTIVE" && c.folder_path && <button className="btn" onClick={() => setModal("graduate")}>ثبت فارغ‌التحصیلی</button>}
        {canEdit && c.status === "GRADUATED" && <CertUpload caseId={c.id} onDone={data.reload} />}
        {c.status === "GRADUATED" && can(user, "withdraw_decide") && <button className="btn outline" onClick={() => setModal("ungraduate")}><Icon name="undo" size={16} />برگشت به لیست خدمات</button>}
        {c.status === "DORMANT" && <Link className="btn outline" style={{ marginInlineStart: "auto" }} to="/dormant"><Icon name="pause" size={16} />راکد است — برگشت از صفحه‌ی «راکد»</Link>}
        {c.status !== "CANCELLED" && c.status !== "DORMANT" && <>
          <button className="btn outline" style={{ marginInlineStart: "auto" }} title="فریز موقت، مثلاً مشمول سربازی" onClick={() => setModal("dormant")}><Icon name="pause" size={16} />ارسال به راکد</button>
          <button className="btn danger" onClick={() => setModal("cancel")}><Icon name="userX" size={16} />کنسلی / انصراف</button>
        </>}
        {isAdmin(user) && <button className="btn outline danger" title="پرونده‌ی تکراری یا اشتباهِ همین نفر (خود نفر و پرونده‌های دیگرش می‌مانند)" onClick={() => setModal("delCase")}>حذف این پرونده</button>}
        {user?.is_owner && <button className="btn danger" style={c.status === "CANCELLED" ? { marginInlineStart: "auto" } : {}} onClick={() => setModal("purge")}>حذف کامل</button>}
      </div>

      <div className="tabs no-print" role="tablist" aria-label="بخش‌های پرونده">
        {tabs.map(([k, l]) => (
          <button key={k} role="tab" className="tab" aria-selected={tab === k} onClick={() => setTab(k)}>
            {l}{k === "docs" && missing > 0 && <span className="nav-count" style={{ marginInlineStart: 6 }}>{faDigits(missing)}</span>}
          </button>
        ))}
      </div>

      {tab === "summary" && (
        <div className="grid-2">
          <section className="card" aria-labelledby="who-h">
            <h2 id="who-h">مسئولیت و دانشگاه</h2>
            <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: "14px 16px" }}>
              {/* D-127: کارشناس ستادی (یا مدیر) کارشناس جذب را عوض می‌کند؛ خود کارشناس جذب نه */}
              <div><dt className="muted" style={{ fontSize: 12, marginBottom: 4 }}><label htmlFor="advisor">کارشناس جذب</label></dt>
                <dd style={{ margin: 0, fontWeight: 600 }}>
                  {canEdit && (user.id !== c.advisor_id || can(user, "edit_all_cases")) ? (
                    <select id="advisor" className="select" value={c.advisor_id || ""} disabled={act.busy}
                      onChange={(e) => e.target.value && act.run(() => api.patch(`/cases/${c.id}`, { advisor_id: Number(e.target.value) }))}>
                      {!users.some((u) => u.id === c.advisor_id) && <option value={c.advisor_id || ""}>{s.advisor_name || "—"}</option>}
                      {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                    </select>
                  ) : (s.advisor_name || "—")}
                </dd></div>
              <div><dt className="muted" style={{ fontSize: 12, marginBottom: 4 }}><label htmlFor="staff">کارشناس ستادی</label></dt>
                <dd style={{ margin: 0 }}>
                  <select id="staff" className="select" value={c.staff_officer_id || ""} disabled={act.busy || !canEdit}
                    onChange={(e) => act.run(() => api.patch(`/cases/${c.id}`, { staff_officer_id: Number(e.target.value) || null }))}>
                    <option value="">تعیین نشده</option>
                    {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                  </select>
                  {/* D-138: کارشناس‌های ستادیِ دیگرِ همین دانشگاه */}
                  {(c.university_staff_ids || []).filter((id) => id !== c.staff_officer_id).length > 0 && (
                    <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                      کارشناس‌های ستادی دیگرِ این دانشگاه: {(c.university_staff_ids || []).filter((id) => id !== c.staff_officer_id)
                        .map((id) => users.find((u) => u.id === id)?.full_name).filter(Boolean).join("، ")}
                    </div>
                  )}
                </dd></div>
              <div><dt className="muted" style={{ fontSize: 12, marginBottom: 4 }}>{DIRECT_LEVELS.includes(current?.level || c.level) ? "مدرسه" : "دانشگاه / واحد"}</dt><dd style={{ margin: 0, fontWeight: 600 }}>{sj ? <>{sj.university || "—"}<div className="muted" style={{ fontSize: 12, fontWeight: 400 }}>{sj.accepted ? "قبولی" : "انتخابی"} در {sj.period}{sj.system ? ` · ${sj.system}` : ""}</div></> : current?.accepted_university || "—"}</dd></div>
              <div><dt className="muted" style={{ fontSize: 12, marginBottom: 4 }}>رشته</dt><dd style={{ margin: 0, fontWeight: 600 }}>{sj ? (sj.majors.length ? sj.majors.join("، ") : "—") : current?.major || "—"}</dd></div>
              <div><dt className="muted" style={{ fontSize: 12, marginBottom: 4 }}>{studentIdLabel(current?.level || c.level)}</dt><dd style={{ margin: 0 }} className={current?.university_student_id ? "ltr" : "muted"}>{current?.university_student_id || "هنوز اعلام نشده"}</dd></div>
              <div><dt className="muted" style={{ fontSize: 12, marginBottom: 4 }}>تماس</dt><dd style={{ margin: 0 }} className="ltr">{person.phone_mobile || "—"}</dd></div>
            </dl>
            {c.folder_path && <div className="muted ltr" style={{ fontSize: 12, background: "var(--ground)", borderRadius: 8, padding: "10px 12px", direction: "rtl", wordBreak: "break-all" }}>{c.folder_path}</div>}
          </section>

          <section className="card" aria-labelledby="terms-h">
            <h2 id="terms-h">پیگیری ترم‌به‌ترم · انتخاب واحد</h2>
            {!current ? <Empty>هنوز دوره‌ی خدمتی باز نشده. {canEdit && <button className="btn sm" onClick={() => setModal("period")}>+ دوره‌ی خدمت</button>}</Empty> : (
              <div className="term-grid">
                {terms.map((t) => (
                  <div key={t.term_label} className={"term" + (t.unit_selection_status === "انجام‌شد" ? " done" : t.unit_selection_status === "تأخیر" ? " late" : "")}>
                    <strong>{TERM_LABEL(t.term_label)}</strong>
                    <label className="sr-only" htmlFor={`t-${t.term_label}`}>وضعیت {TERM_LABEL(t.term_label)}</label>
                    <select id={`t-${t.term_label}`} value={t.unit_selection_status} disabled={act.busy || !canEdit}
                      onChange={(e) => act.run(() => api.put(`/service-periods/${current.id}/terms/${t.term_label}`, { unit_selection_status: e.target.value, exam_type: t.exam_type, note: t.note }))}>
                      <option>ثبت‌نشده</option><option>انجام‌شد</option><option>تأخیر</option>
                    </select>
                  </div>
                ))}
              </div>
            )}
            {/* D-139: آخرین گام پیگیری: پایان خدمت ← فارغ‌التحصیل‌ها */}
            {current && canEdit && c.status === "ACTIVE" && (
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", borderTop: "1px solid var(--line)", paddingTop: 12, marginTop: 4 }}>
                <button className="btn primary" onClick={() => setModal("graduate")}><Icon name="checkCircle" size={16} />انتقال به فارغ‌التحصیل</button>
                <span className="muted" style={{ fontSize: 12 }}>وقتی خدمت ما به این دانشجو تمام شد، پرونده به فهرست فارغ‌التحصیل‌ها می‌رود.{!c.folder_path && " (پوشه‌ی پرونده خودکار پیدا یا ساخته می‌شود.)"}</span>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="docs-h">
            <div className="card-head"><h2 id="docs-h">مدارک</h2><button className="btn sm" onClick={() => setTab("docs")}>مدیریت مدارک</button></div>
            {docs.length === 0 ? <Empty>چک‌لیستی ندارد.</Empty> : docs.map((d) => (
              <div key={d.id} className={"doc-row" + (d.status === "MISSING" ? " missing" : "")}>
                <span className="doc-dot" style={{ background: DOC_DOT[d.status] }} aria-hidden="true" />
                <span style={{ marginInlineEnd: "auto", fontWeight: d.status === "MISSING" ? 600 : 400 }}>{d.doc_type}</span>
                <span style={{ fontSize: 12, fontWeight: 700, color: DOC_DOT[d.status] }}>{DOC_STATUS[d.status]}</span>
              </div>
            ))}
          </section>

          <section className="card" aria-labelledby="pay-h">
            <div className="card-head"><h2 id="pay-h">برنامه‌ی اقساط</h2>
              {contracts.length > 0 && <span className="muted" style={{ fontSize: 13 }}>کل {toman(contracts[contracts.length - 1].total_amount)}</span>}
              {isAdmin(user) && contracts.length > 0 && <button className="btn sm ghost-danger no-print" onClick={() => setModal({ type: "delContract", contract: contracts[contracts.length - 1] })}><Icon name="trash" size={14} />حذف قرارداد</button>}</div>
            {contracts.length === 0 ? <Empty>هنوز قراردادی ثبت نشده.{code ? "" : " اول کد موسسه صادر کنید."}</Empty> : <PlanTable rows={contracts[contracts.length - 1].payment_plan_rows} fees={contracts[contracts.length - 1].extra_payments} />}
          </section>
        </div>
      )}

      {tab === "person" && <PersonTab person={person} onSaved={data.reload} readOnly={!canEdit} stage={stageLevel(c.level, periods)} />}
      {tab === "files" && <FilesTab c={c} canEdit={canEdit} onChanged={data.reload} />}
      {tab === "timeline" && <TimelineTab personId={person.id} caseId={c.id} />}
      {tab === "history" && <HistoryTab caseId={c.id} />}

      {tab === "periods" && (
        <section className="card">
          <div className="card-head"><h2>دوره‌های خدمت</h2>{canEdit && <button className="btn sm outline" onClick={() => setModal("period")}>+ دوره‌ی خدمت</button>}</div>
          {!isAdmin(user) && periods.length > 0 && <p className="muted" style={{ margin: "0 0 8px", fontSize: 13 }}>اصلاح دوره‌ی خدمت (مقطع، ورودی، نظام، {DIRECT_LEVELS.includes(c.level) ? "مدرسه" : "دانشگاه"}، رشته، {DIRECT_LEVELS.includes(c.level) ? "ش. دانش‌آموزی" : "ش. دانشجویی"}، وضعیت) با مدیر یا دسترسی کل است.{DIRECT_LEVELS.includes(c.level) && " مسئول دروس عمومی و مهارت را کارشناس ستادیِ مدارس هم تعیین می‌کند."}</p>}
          {periods.length === 0 ? <Empty>هنوز دوره‌ای ثبت نشده.</Empty> : (
            <div className="table-wrap"><table className="data">
              <thead><tr><th>مقطع</th><th>ورودی</th><th>نظام</th><th>{DIRECT_LEVELS.includes(c.level) ? "مدرسه" : "دانشگاه"}</th><th>رشته</th><th>{DIRECT_LEVELS.includes(c.level) ? "ش. دانش‌آموزی" : "ش. دانشجویی"}</th>
                {c.level === "01" && <th>مسئول دروس عمومی</th>}{DIRECT_LEVELS.includes(c.level) && <th>مسئول مهارت</th>}<th>وضعیت</th><th className="no-print"></th></tr></thead>
              <tbody>{periods.map((p) => (
                <tr key={p.id}><td>{levelLabel(p.level)}</td><td>{p.entry_term} {faDigits(p.entry_year)}</td><td>{p.education_system}</td>
                  <td>{p.accepted_university || "—"}</td><td>{p.major || "—"}</td><td className="ltr">{p.university_student_id || "—"}</td>
                  {c.level === "01" && <td>{p.general_courses_responsible || <span className="muted">—</span>}</td>}
                  {DIRECT_LEVELS.includes(c.level) && <td>{p.skill_responsible || <span className="muted">—</span>}</td>}
                  <td><span className={`badge ${p.status === "خدمات" ? "blue" : p.status === "انصراف" ? "red" : p.status === "بسته‌شده" ? "gray" : "yellow"}`}>{p.status}</span>
                    {p.close_reason && <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>دلیل: {p.close_reason}{p.closed_at ? ` · ${faDateTime(p.closed_at)}` : ""}</div>}</td>
                  <td className="no-print">{isAdmin(user) ? <span style={{ display: "inline-flex", gap: 6 }}>
                    <button className="btn sm" onClick={() => setModal({ type: "editPeriod", period: p })}>ویرایش</button>
                    {p.status === "خدمات" && <button className="btn sm outline" onClick={() => setModal({ type: "closePeriod", period: p })}>بستن</button>}</span>
                    : DIRECT_LEVELS.includes(p.level) && [c.staff_officer_id, ...(c.university_staff_ids || [])].includes(user?.id)
                      && <button className="btn sm" onClick={() => setModal({ type: "responsibles", period: p })}>تعیین مسئول</button>}</td></tr>
              ))}</tbody>
            </table></div>
          )}
          <OtherCases caseId={c.id} />
        </section>
      )}

      {tab === "contracts" && (
        <section className="card">
          <div className="card-head"><h2>قراردادها</h2>{canFinance && code && <button className="btn sm outline" onClick={() => setModal("contract")}>+ قرارداد</button>}</div>
          {!code && <div className="alarm yellow"><Icon name="warn" /><div className="txt"><strong>بدون کد موسسه قرارداد نوشته نمی‌شود</strong><span>اول کد موسسه صادر شود ({isAdmin(user) ? "دکمه‌ی «صدور کد موسسه» بالای صفحه" : "با مدیر یا دسترسی کل"})، بعد قرارداد ثبت می‌شود.</span></div></div>}
          {contracts.length === 0 ? <Empty>هنوز قراردادی ثبت نشده.</Empty> : contracts.map((k) => (
            <div key={k.id} style={{ display: "flex", flexDirection: "column", gap: 10, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 12, fontSize: 13 }}>
                <strong>شماره <ContractNo value={k.contract_no} /></strong>
                <span>تاریخ <span className="ltr">{k.contract_date}</span></span>
                <span>کل <span className="ltr">{rial(k.total_amount)}</span> ریال</span>
                {k.discount > 0 && <span>تخفیف <span className="ltr">{rial(k.discount)}</span></span>}
                {k.payment_ref && <span>شناسه <span className="ltr">{k.payment_ref}</span></span>}
                {k.interval_months > 1 && <span className="badge blue">{k.interval_months === 2 ? "یک ماه در میان" : "دو ماه در میان"}</span>}
                {k.freeze_amount > 0 && <span className="badge yellow">تنفس بعد از {toman(k.freeze_amount)} · ادامه از {faDigits(k.resume_date || "—")}</span>}
                {k.freeze_amount > 0 && (canFinance || isAdmin(user)) && <button className="btn sm outline no-print" onClick={() => setModal({ type: "resume", contract: k })}>تغییر تاریخ ادامه‌ی اقساط</button>}
                <span style={{ marginInlineStart: "auto", display: "inline-flex", gap: 6 }}>
                  {canEdit && <button className="btn sm outline" onClick={() => setModal({ type: "gen", contract: k })}><Icon name="file" size={16} />ساخت قرارداد Word + فیش اقساط</button>}
                  {isAdmin(user) && <button className="btn sm ghost-danger no-print" onClick={() => setModal({ type: "delContract", contract: k })}><Icon name="trash" size={14} />حذف قرارداد</button>}</span>
              </div>
              <PlanTable rows={k.payment_plan_rows} fees={k.extra_payments} />
            </div>
          ))}
        </section>
      )}

      {tab === "docs" && <DocsTab caseId={c.id} docs={docs} onChanged={data.reload} canEdit={canEdit} hasFolder={!!c.folder_path} level={c.level} />}
      {modal?.type === "form" && <FormModal c={c} onClose={done} onDone={() => { done(); setTab("files"); }} />}
      {modal?.type === "commitment" && <CommitmentModal c={c} current={current} onClose={done} onDone={() => { done(); setTab("files"); }} />}
      {modal?.type === "gen" && <GenerateModal c={c} person={person} contract={modal.contract} current={current} onClose={done} onDone={() => { done(); setTab("files"); }} />}

      {modal === "allocate" && <AllocateModal c={c} onClose={() => setModal(null)} onDone={done} />}
      {modal === "manualCode" && <ManualCodeModal c={c} onClose={() => setModal(null)} onDone={done} />}
      {modal === "fixCode" && <FixCodeModal c={c} onClose={() => setModal(null)} onDone={done} />}
      {modal === "contract" && <ContractModal c={c} hasContract={contracts.length > 0} onClose={() => setModal(null)} onDone={done} />}
      {modal === "graduate" && <GraduateModal c={c} periods={periods} onClose={() => setModal(null)} onDone={done} />}
      {modal === "cancel" && <WithdrawModal name={s.full_name} caseId={c.id} onClose={() => setModal(null)} onDone={done} />}
      {modal === "dormant" && <WithdrawModal name={s.full_name} caseId={c.id} space="dormant" onClose={() => setModal(null)} onDone={done} />}
      {modal === "sanjesh" && <SanjeshAgainModal c={c} person={person} onClose={() => setModal(null)} onDone={done} />}
      {modal === "period" && <PeriodModal c={c} periods={periods} onClose={() => setModal(null)} onDone={done} />}
      {modal?.type === "editPeriod" && <PeriodModal c={c} periods={periods} edit={modal.period} onClose={() => setModal(null)} onDone={done} />}
      {modal?.type === "closePeriod" && <ClosePeriodModal c={c} period={modal.period} onClose={() => setModal(null)} onDone={done} />}
      {modal?.type === "resume" && <ResumeModal c={c} contract={modal.contract} onClose={() => setModal(null)} onDone={done} />}
      {modal?.type === "delContract" && <DeleteContractModal c={c} contract={modal.contract} onClose={() => setModal(null)} onDone={done} />}
      {modal === "changeContract" && <ChangeContractModal c={c} onClose={() => setModal(null)} onDone={done} />}
      {modal?.type === "responsibles" && <ResponsiblesModal c={c} period={modal.period} onClose={() => setModal(null)} onDone={done} />}
      {modal === "ungraduate" && <UngraduateModal caseId={c.id} name={s.full_name} onClose={() => setModal(null)} onDone={done} />}
      {modal === "delCase" && <DeleteCaseModal c={c} onClose={() => setModal(null)} onDone={(to) => navigate(to ? `/cases/${to}` : "/cases", { replace: true })} />}
      {modal === "purge" && <PurgeModal base={`/people/${person.id}`} title={`حذف کامل ${person.first_name} ${person.last_name}`} onClose={() => setModal(null)} onDone={() => navigate("/cases", { replace: true })} />}
    </>
  );
}

const PERSON_FIELDS = [
  ["first_name", "نام"], ["last_name", "نام خانوادگی"], ["father_name", "نام پدر"], ["national_id", "کد ملی", true],
  ["id_number", "شماره شناسنامه"], ["id_series", "سری و سریال شناسنامه"], ["birth_date", "تاریخ تولد"],
  ["phone_mobile", "تلفن همراه"], ["phone_landline", "تلفن دیگر (ثابت یا همراه دوم)"], ["province", "استان"], ["city", "شهر"],
  ["postal_code", "کد پستی"], ["address", "آدرس"], ["email", "ایمیل"], ["religion", "دین"], ["quota", "سهمیه"],
  ["military_service_code", "کد نظام وظیفه"], ["issued_from", "صادره از (برای قرارداد)"],
];

// D-136: کد ملی موقت (دیپلم/مهارتی که از اکسل بایگانی بدون کد ملی آمده) فقط با کد ملی واقعی عوض می‌شود
function TempNationalId({ person, onSaved }) {
  const [nid, setNid] = useState("");
  const [error, setError] = useState(null);
  const save = async () => {
    setError(null);
    try {
      await api.post(`/people/${person.id}/national-id`, { national_id: nid.trim() });
      setNid("");
      onSaved();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <div className="alarm yellow" style={{ marginBottom: 12 }}>
      <div style={{ flex: 1 }}>
        <strong>کد ملی موقت است.</strong> کد ملی واقعی را وارد کنید تا اطلاعات و مدارک کامل شوند. اگر ۹ رقم است، صفر اول خودکار اضافه می‌شود.
        <ErrorBox error={error} />
        <div style={{ display: "flex", gap: 8, marginTop: 8, alignItems: "center" }}>
          <input className="input ltr" style={{ maxWidth: 200 }} inputMode="numeric" placeholder="کد ملی" value={nid}
            onChange={(e) => setNid(e.target.value.replace(/\D/g, "").slice(0, 10))} />
          <button className="btn primary sm" disabled={nid.length < 8} onClick={save}>ثبت کد ملی</button>
        </div>
      </div>
    </div>
  );
}

// D-200: اصلاح کد ملیِ قطعیِ اشتباه — فقط «دسترسی کل»؛ کد تازه باید رقم کنترل درست داشته باشد
function FixNationalId({ person, onSaved }) {
  const [open, setOpen] = useState(false);
  const [nid, setNid] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!window.confirm(`کد ملی از ${person.national_id} به ${nid.padStart(10, "0")} عوض شود؟`)) return;
    setError(null);
    setBusy(true);
    try {
      await api.post(`/people/${person.id}/national-id`, { national_id: nid.trim() });
      setNid("");
      setOpen(false);
      onSaved();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (!open) return <button className="btn sm outline" style={{ marginBottom: 8 }} onClick={() => setOpen(true)}>اصلاح کد ملی</button>;
  return (
    <div className="alarm yellow" style={{ marginBottom: 12 }}>
      <div style={{ flex: 1 }}>
        <strong>اصلاح کد ملی (فقط دسترسی کل).</strong> کد ملی فعلی: <span className="ltr">{person.national_id}</span>. تأیید کد ملی بعد از اصلاح برداشته می‌شود.
        <ErrorBox error={error} />
        <div style={{ display: "flex", gap: 8, marginTop: 8, alignItems: "center" }}>
          <input className="input ltr" style={{ maxWidth: 200 }} inputMode="numeric" placeholder="کد ملی درست" value={nid}
            onChange={(e) => setNid(e.target.value.replace(/\D/g, "").slice(0, 10))} />
          <button className="btn primary sm" disabled={busy || nid.length < 8} onClick={save}>ثبت اصلاح</button>
          <button className="btn sm outline" onClick={() => { setOpen(false); setError(null); }}>انصراف</button>
        </div>
      </div>
    </div>
  );
}

function PersonTab({ person, onSaved, readOnly, stage }) {
  const { user } = useSession();
  const [f, setF] = useState(person);
  const tempNid = (person.national_id || "").startsWith("TMP");
  const [error, setError] = useState(null);
  const [ok, setOk] = useState(false);
  const save = async () => {
    setError(null);
    setOk(false);
    try {
      const body = {};
      PERSON_FIELDS.forEach(([k, , ro]) => { if (!ro) body[k] = f[k] || null; });
      body.gender = f.gender || null;
      body.education_info = cleanEducation(f.education_info);
      if (body.id_series) body.id_series = normIdSeries(body.id_series);
      body.row_version = person.row_version;
      await api.patch(`/people/${person.id}`, body);
      setOk(true);
      onSaved();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <section className="card">
      <div className="card-head"><h2>اطلاعات فردی</h2>{!readOnly && <button className="btn primary sm" onClick={save} disabled={!!idSeriesError(f.id_series, person.id_series)}>ذخیره</button>}</div>
      <ErrorBox error={error} />
      {ok && <div className="ok-box">ذخیره شد.</div>}
      {!readOnly && tempNid && <TempNationalId person={person} onSaved={onSaved} />}
      {!readOnly && !tempNid && user?.role === "دسترسی_کل" && <FixNationalId person={person} onSaved={onSaved} />}
      <div className="form-grid">
        {PERSON_FIELDS.map(([k, l, ro]) => (
          <Field key={k} label={l} error={k === "id_series" ? idSeriesError(f[k], person.id_series) : null}>
            <PersonInput k={k} value={f[k]} disabled={ro || readOnly} onChange={(v) => setF({ ...f, [k]: v })} />
          </Field>
        ))}
        <Field label="جنسیت">
          <select className="select" value={f.gender || ""} disabled={readOnly} onChange={(e) => setF({ ...f, gender: e.target.value })}><option value="">—</option><option>مرد</option><option>زن</option></select>
        </Field>
      </div>
      <h3 style={{ margin: "8px 0 0", fontSize: 15 }}>سوابق تحصیلی و انتخاب رشته</h3>
      <EducationFields value={f.education_info} disabled={readOnly} stage={stage} onChange={(v) => setF({ ...f, education_info: v })} />
    </section>
  );
}

// D-97: قرارداد امضاشده، فرم ثبت‌نام یا هر فایل دیگر → زیرپوشه‌ی درست همین پرونده
function OtherUpload({ caseId, level, onDone }) {
  const docsDir = ["01", "07"].includes(level) ? "مدارک دانش آموز" : "مدارک دانشجو";
  const [sub, setSub] = useState("قرارداد");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [error, setError] = useState(null);
  const send = async (files) => {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      const saved = [];
      for (const f of files) {
        const fd = new FormData();
        // D-201: تعهدنامه‌ی امضاشده با نام ثابت در «فرم ثبت نام» تا خودش شناخته شود
        const commit = sub === "تعهدنامه";
        const ext = f.name.includes(".") ? f.name.slice(f.name.lastIndexOf(".")) : "";
        fd.append("subdir", commit ? "فرم ثبت نام" : sub);
        fd.append("file", commit ? new File([f], `تعهدنامه امضا شده${ext}`, { type: f.type }) : f);
        saved.push((await api.upload(`/cases/${caseId}/files/upload`, fd)).path);
      }
      setMsg(`ذخیره شد: ${saved.join("، ")}`);
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div style={{ borderTop: "1px solid var(--line)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
      <strong>بارگذاری قرارداد، فرم، تعهدنامه یا فایل دیگر</strong>
      <ErrorBox error={error} />
      {msg && <div className="alarm green">{msg}</div>}
      <div style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
        <Field label="کجای پوشه">
          <select className="select" value={sub} onChange={(e) => setSub(e.target.value)}>
            <option value="قرارداد">قرارداد (امضاشده / قدیمی)</option>
            <option value="فرم ثبت نام">فرم ثبت نام</option>
            <option value="تعهدنامه">تعهدنامه مدارک (امضاشده)</option>
            <option value={docsDir}>{docsDir} (سایر مدارک)</option>
          </select>
        </Field>
        <label className="btn outline" style={{ cursor: "pointer" }}><Icon name="upload" size={16} />{busy ? "در حال بارگذاری…" : "انتخاب فایل (یک یا چند)"}
          <input type="file" multiple className="sr-only" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.heic,.webp,.doc,.docx,.xls,.xlsx,.zip" onChange={(e) => { send([...e.target.files]); e.target.value = ""; }} />
        </label>
      </div>
      <span className="muted" style={{ fontSize: 12 }}>نام فایل همان نام انتخابی شما می‌ماند؛ همه‌ی فایل‌ها در تب «پوشه و اسناد» دیده می‌شوند.</span>
    </div>
  );
}

function DocsTab({ caseId, docs, onChanged, canEdit, hasFolder, level }) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const change = async (d, status) => {
    try {
      await api.patch(`/cases/${caseId}/documents/${d.id}`, { status });
      onChanged();
    } catch (e) {
      setError(e);
    }
  };
  const sync = async () => {
    try {
      await api.post(`/cases/${caseId}/documents/sync-checklist`);
      onChanged();
    } catch (e) {
      setError(e);
    }
  };
  const upload = async (d, file, page = 1) => {
    if (!file) return;
    setBusy(`${d.id}-${page}`);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api.upload(`/cases/${caseId}/documents/${d.id}/upload${page > 1 || d.page_count > 1 ? `?page=${page}` : ""}`, fd);
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };
  const removeFile = async (d, page = 1) => {  // D-130: فایل اشتباه
    setError(null);
    try {
      await api.del(`/cases/${caseId}/documents/${d.id}/file`, page > 1 ? { page } : undefined);
      onChanged();
    } catch (e) {
      setError(e);
    }
  };
  const q = (page) => (page > 1 ? `?page=${page}` : "");
  const view = (d, page = 1) => api.openFile(`/cases/${caseId}/documents/${d.id}/open${q(page)}`, `/cases/${caseId}/documents/${d.id}/file${q(page)}`).catch(setError);
  const show = (d, page = 1) => api.view(`/cases/${caseId}/documents/${d.id}/file${q(page)}`).catch(setError);
  const ACCEPT = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.heic,.webp";
  return (
    <section className="card">
      <div className="card-head"><h2>مدارک</h2>{canEdit && <button className="btn sm" onClick={sync} title="مدارک تازه‌تعریف‌شده و فایل‌هایی که دستی در پوشه‌ی مدارک گذاشته شده">به‌روزرسانی از پوشه</button>}</div>
      <p className="muted" style={{ margin: 0 }}>اسکن هر مدرک مستقیم در پوشه‌ی «مدارک» پرونده ذخیره می‌شود. وضعیت هر مدرک هر وقت لازم شد قابل تغییر است (D-75). نبودن مدرک مانع ثبت‌نام نیست (D-17).</p>
      {!hasFolder && canEdit && <div className="alarm blue">این پرونده هنوز پوشه ندارد؛ با اولین بارگذاری، پوشه‌اش در بایگانی خودکار ساخته می‌شود.</div>}
      <ErrorBox error={error} />
      {docs.length === 0 ? <Empty>چک‌لیستی ندارد.</Empty> : docs.map((d) => {
        const multi = (d.page_count || 1) > 1;
        const done = d.uploaded_pages || (d.file_path ? [1] : []);
        return (
        <div key={d.id} className={"doc-row" + (d.status === "MISSING" ? " missing" : "")} style={multi ? { flexWrap: "wrap" } : undefined}>
          <span className="doc-dot" style={{ background: DOC_DOT[d.status] }} aria-hidden="true" />
          <span style={{ marginInlineEnd: "auto", fontWeight: 600 }}>{d.doc_type}
            {multi && <span className="muted" style={{ fontWeight: 400 }}> · {faDigits(done.length)} از {faDigits(d.page_count)} صفحه</span>}
            {d.note ? <span className="muted" style={{ fontWeight: 400 }}> · {d.note}</span> : ""}
            {d.shared_from && <span className="muted" style={{ fontWeight: 400 }}> · از پرونده‌ی {d.shared_from}</span>}</span>
          {!multi && d.file_path && <button className="btn sm primary" onClick={() => show(d)}><Icon name="eye" size={15} />مشاهده</button>}
          {!multi && d.file_path && <button className="btn sm" onClick={() => view(d)} title="روی کامپیوتر سرور با برنامه‌ی خود فایل باز می‌شود"><Icon name="external" size={15} />باز کردن</button>}
          {!multi && canEdit && (
            <label className="btn sm outline" style={{ cursor: "pointer" }}>
              <Icon name="upload" size={15} />{busy === `${d.id}-1` ? "در حال بارگذاری…" : d.file_path ? "بارگذاری دوباره" : "بارگذاری اسکن"}
              <input type="file" className="sr-only" accept={ACCEPT} onChange={(e) => { upload(d, e.target.files[0]); e.target.value = ""; }} />
            </label>
          )}
          {!multi && canEdit && d.file_path && <DeleteButton label={`حذف فایل ${d.doc_type}`} title="فایل اشتباه برداشته می‌شود و مدرک دوباره «ناقص» می‌شود" iconOnly onConfirm={() => removeFile(d)} />}
          <label className="sr-only" htmlFor={`d-${d.id}`}>وضعیت {d.doc_type}</label>
          <select id={`d-${d.id}`} className="select" style={{ width: "auto", minHeight: 38 }} value={d.status} disabled={!canEdit} onChange={(e) => change(d, e.target.value)}>
            {Object.entries(DOC_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          {multi && (
            <div className="doc-pages" style={{ flexBasis: "100%", display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: 6, paddingInlineStart: 18 }}>
              {Array.from({ length: d.page_count }, (_, i) => i + 1).map((p) => {
                const has = done.includes(p);
                return (
                  <div key={p} style={{ display: "flex", alignItems: "center", gap: 4, border: "1px solid var(--line, #e3e6ea)", borderRadius: 8, padding: "4px 8px", background: has ? "var(--green-soft, #eaf7ef)" : undefined }}>
                    <span style={{ fontSize: 13, fontWeight: 600, marginInlineEnd: "auto" }}>صفحه {faDigits(p)}</span>
                    {has && <button className="btn sm primary" style={{ padding: "2px 6px" }} onClick={() => show(d, p)} title={`مشاهده‌ی صفحه ${faDigits(p)}`} aria-label={`مشاهده‌ی صفحه ${faDigits(p)}`}><Icon name="eye" size={14} /></button>}
                    {has && <button className="btn sm" style={{ padding: "2px 6px" }} onClick={() => view(d, p)} title="باز کردن روی کامپیوتر سرور" aria-label={`باز کردن صفحه ${faDigits(p)}`}><Icon name="external" size={14} /></button>}
                    {canEdit && (
                      <label className="btn sm outline" style={{ cursor: "pointer", padding: "2px 6px" }} title={has ? "بارگذاری دوباره" : "بارگذاری"}>
                        <Icon name="upload" size={14} />{busy === `${d.id}-${p}` ? "…" : has ? "" : "بارگذاری"}
                        <input type="file" className="sr-only" accept={ACCEPT} aria-label={`بارگذاری صفحه ${faDigits(p)} ${d.doc_type}`} onChange={(e) => { upload(d, e.target.files[0], p); e.target.value = ""; }} />
                      </label>
                    )}
                    {canEdit && has && <DeleteButton label={`حذف صفحه ${faDigits(p)} ${d.doc_type}`} iconOnly onConfirm={() => removeFile(d, p)} />}
                  </div>
                );
              })}
            </div>
          )}
        </div>
        );
      })}
      {canEdit && <OtherUpload caseId={caseId} level={level} onDone={onChanged} />}
    </section>
  );
}

const SUBDIRS = ["قرارداد", "فرم ثبت نام", "مدارک دانشجو", "مدارک دانش آموز"];
const kb = (n) => (n < 1024 * 1024 ? `${faDigits(Math.max(1, Math.round(n / 1024)))} کیلوبایت` : `${faDigits((n / 1048576).toFixed(1))} مگابایت`);

// D-149: مدارک سنجش هر مرحله (کاردانی، کارشناسی، پیوسته، ارشد) جدا: کارت سنجش، برگه ثبت‌نام، برگه نتایج.
// مال همین پرونده‌اند و به پرونده‌ی ادامه‌ی تحصیل منتقل نمی‌شوند.
function SanjeshDocs({ c, canEdit, onChanged }) {
  const res = useApi(() => api.get(`/cases/${c.id}/sanjesh-docs`), [c.id]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState("");
  const stages = res.data || [];
  if (!stages.length) return null;
  const upload = async (stage, kind, file) => {
    if (!file) return;
    setBusy(stage + kind);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("stage", stage);
      fd.append("kind", kind);
      fd.append("file", file);
      await api.upload(`/cases/${c.id}/sanjesh-docs/upload`, fd);
      res.reload();
      onChanged?.();
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };
  const view = (id) => api.view(`/cases/${c.id}/documents/${id}/file`).catch(setError);
  return (
    <div style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, display: "grid", gap: 10 }}>
      <strong style={{ fontSize: 14 }}>مدارک سنجش</strong>
      <ErrorBox error={error} />
      <div style={{ display: "grid", gap: 12, gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
        {stages.map((st) => (
          <div key={st.stage} style={{ background: "var(--ground)", borderRadius: 10, padding: 10, display: "grid", gap: 6 }}>
            <span style={{ fontWeight: 700, fontSize: 13 }}>سنجش {st.label}</span>
            {st.items.map((it) => (
              <div key={it.kind} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                <span style={{ width: 8, height: 8, borderRadius: 4, background: it.document_id ? "var(--green)" : "var(--line-2)" }} aria-hidden="true" />
                <span style={{ flex: 1 }}>{it.kind}</span>
                {it.document_id && <button className="btn sm" onClick={() => view(it.document_id)}>مشاهده</button>}
                {canEdit && (
                  <label className="btn sm outline" style={{ cursor: "pointer" }} aria-busy={busy === st.stage + it.kind}>
                    {busy === st.stage + it.kind ? "…" : it.document_id ? "جایگزین" : "بارگذاری"}
                    <input type="file" hidden accept=".pdf,image/*" onChange={(e) => { upload(st.stage, it.kind, e.target.files?.[0]); e.target.value = ""; }} />
                  </label>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function FilesTab({ c, canEdit, onChanged }) {
  const files = useApi(() => api.get(`/cases/${c.id}/files`), [c.id, c.folder_path]);
  const [error, setError] = useState(null);
  const [sub, setSub] = useState(["01", "07"].includes(c.level) ? "مدارک دانش آموز" : "قرارداد");
  const open = (f, dl) => (dl ? api.download(`/cases/${c.id}/files/download`, { path: f.path })
    : api.openFile(`/cases/${c.id}/files/open`, `/cases/${c.id}/files/download`, { path: f.path })).catch(setError);
  const upload = async (file) => {
    if (!file) return;
    try {
      const fd = new FormData();
      fd.append("subdir", sub);
      fd.append("file", file);
      await api.upload(`/cases/${c.id}/files/upload`, fd);
      files.reload();
    } catch (e) {
      setError(e);
    }
  };
  const groups = {};
  (files.data?.files || []).forEach((f) => { (groups[f.folder] ||= []).push(f); });
  return (
    <section className="card">
      <div className="card-head"><h2>پوشه و اسناد پرونده</h2><button className="btn sm" onClick={files.reload}><Icon name="refresh" size={15} />به‌روزرسانی</button></div>
      {files.data?.folder && <div className="muted ltr" style={{ fontSize: 12, background: "var(--ground)", borderRadius: 8, padding: "10px 12px", direction: "rtl", wordBreak: "break-all" }}>{files.data.folder}</div>}
      <ErrorBox error={error || files.error} />
      <SanjeshDocs c={c} canEdit={canEdit} onChanged={() => { files.reload(); onChanged?.(); }} />
      {canEdit && files.data && (
        <div style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
          <Field label="بارگذاری در زیرپوشه">
            <select className="select" value={sub} onChange={(e) => setSub(e.target.value)}>{SUBDIRS.map((x) => <option key={x}>{x}</option>)}</select>
          </Field>
          <label className="btn outline" style={{ cursor: "pointer" }}><Icon name="upload" size={16} />انتخاب فایل (مثلاً «قرارداد امضا شده.jpg»)
            <input type="file" className="sr-only" onChange={(e) => { upload(e.target.files[0]); e.target.value = ""; }} />
          </label>
        </div>
      )}
      {files.loading && !files.data ? <Loading /> : !files.data?.exists ? <Empty>این پرونده هنوز پوشه ندارد؛ با اولین بارگذاری خودکار ساخته می‌شود.</Empty> : !files.data.files.length ? <Empty>پوشه خالی است.</Empty> : (
        Object.entries(groups).map(([folder, list]) => (
          <div key={folder} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <strong style={{ fontSize: 13 }}><Icon name="folder" size={15} /> {folder === "." ? "ریشه‌ی پوشه" : folder}</strong>
            {list.map((f) => (
              <div key={f.path} className="doc-row">
                <Icon name="file" size={18} />
                <span style={{ marginInlineEnd: "auto" }}>{f.name}<span className="muted" style={{ fontSize: 12 }}> · {kb(f.size)}</span>
                  {f.kind && <span className={`badge ${f.kind.includes("امضاشده") ? "green" : "gray"}`} style={{ marginInlineStart: 6, fontSize: 11 }}>{f.kind}</span>}</span>
                <button className="btn sm primary" onClick={() => api.view(`/cases/${c.id}/files/download`, { path: f.path }).catch(setError)}><Icon name="eye" size={15} />مشاهده</button>
                <button className="btn sm" onClick={() => open(f)} title="روی کامپیوتر سرور با برنامه‌ی خود فایل باز می‌شود">باز کردن</button>
                <button className="btn sm" onClick={() => open(f, true)}><Icon name="download" size={15} />دانلود</button>
                {canEdit && <DeleteButton label={`حذف ${f.name}`} iconOnly title="فایل اشتباه حذف می‌شود (اگر مدرکی به آن وصل است، آن مدرک «ناقص» می‌شود)"
                  onConfirm={() => api.del(`/cases/${c.id}/files`, { path: f.path }).then(() => { files.reload(); onChanged?.(); }).catch(setError)} />}
              </div>
            ))}
          </div>
        ))
      )}
    </section>
  );
}

function HistoryTab({ caseId }) {
  const h = useApi(() => api.get(`/cases/${caseId}/history`), [caseId]);
  return (
    <section className="card">
      <h2>تاریخچه‌ی پرونده</h2>
      <ErrorBox error={h.error} />
      {h.loading && !h.data ? <Loading /> : !h.data?.length ? <Empty>هنوز کاری ثبت نشده.</Empty> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>زمان</th><th>کاربر</th><th>کار</th><th>جزئیات</th></tr></thead>
          <tbody>{h.data.map((r) => (
            <tr key={r.id}><td>{faDateTime(r.created_at)}</td><td>{r.user_name}</td><td>{r.action_label}</td>
              <td className="muted" style={{ fontSize: 12 }}>{r.detail ? Object.entries(r.detail).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ") : ""}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </section>
  );
}

// D-117: بعد از ساخت سند، همان‌جا «مشاهده» (داخل سامانه) یا «دانلود»
function MadeDoc({ c, res, onDone, title }) {
  const [error, setError] = useState(null);
  const path = res.pdf || res.docx;
  return (
    <Modal title={title} onClose={onDone} actions={<button className="btn primary" onClick={onDone}>بستن</button>}>
      <div className="alarm green"><span><strong>ساخته شد</strong> و در پوشه‌ی پرونده ذخیره شد: <span className="ltr">{res.docx}</span></span></div>
      <ErrorBox error={error} />
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn primary" onClick={() => api.view(`/cases/${c.id}/files/download`, { path }).catch(setError)}><Icon name="eye" size={16} />مشاهده</button>
        <button className="btn" onClick={() => api.download(`/cases/${c.id}/files/download`, { path: res.docx }).catch(setError)}><Icon name="download" size={16} />دانلود Word</button>
        {res.pdf && <button className="btn" onClick={() => api.download(`/cases/${c.id}/files/download`, { path: res.pdf }).catch(setError)}><Icon name="download" size={16} />دانلود PDF</button>}
      </div>
    </Modal>
  );
}

function GenerateModal({ c, person, contract, current, onClose, onDone }) {
  const [f, setF] = useState({ major: current?.major || "", issued_from: person.issued_from || "", with_stamp: false });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const save = async () => {
    setBusy(true);
    try {
      setRes(await api.post(`/cases/${c.id}/generate/contract/${contract.id}`, { major: f.major || null, issued_from: f.issued_from || null, with_stamp: f.with_stamp }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (res) return <MadeDoc c={c} res={res} onDone={onDone} title="قرارداد ساخته شد" />;
  return (
    <Modal title={`ساخت قرارداد ${contract.contract_no.split("/").reverse().join("/")}`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy}>{busy ? "در حال ساخت…" : "ساخت و ذخیره در پوشه"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>قرارداد Word با متن قرارداد خود موسسه (دانشگاهی، دیپلم و مهارت یا ارشد) ساخته می‌شود: همه با قلم B Nazanin، لوگو وسط سربرگ و زیرش نام کارشناس، تاریخ و کد موسسه، اطلاعات هویتی پررنگ، جای امضای دو طرف پایین همه‌ی صفحه‌ها و فیش اقساط در صفحه‌ی آخر؛ در زیرپوشه‌ی «قرارداد» ذخیره می‌شود. با تیک مهر، مهر و امضای موسسه روی «مهر و امضا موسسه» همه‌ی صفحه‌ها می‌نشیند.</p>
      <ErrorBox error={error} />
      {!["01", "07"].includes(c.level) && <Field label="رشته (در متن قرارداد)"><input className="input" value={f.major} onChange={(e) => setF({ ...f, major: e.target.value })} /></Field>}
      <Field label="صادره از" hint="روی اطلاعات فرد هم ذخیره می‌شود"><input className="input" value={f.issued_from} onChange={(e) => setF({ ...f, issued_from: e.target.value })} /></Field>
      <StampCheck c={c} value={f.with_stamp} onChange={(v) => setF({ ...f, with_stamp: v })} />
    </Modal>
  );
}

// D-89: درج خودکار مهر و امضای موسسه — فقط بعد از تأیید مالی و مدیر، و اگر تصویر مهر در تنظیمات باشد
function StampCheck({ c, value, onChange }) {
  const { user } = useSession();
  const stamp = useApi(() => api.get("/settings/stamp"), []);
  // D-121: تأیید از همین‌جا (اگر کاربر اجازه دارد) تا تیک مهر بی‌دلیل خاموش نماند
  const [appr, setAppr] = useState({ finance: c.finance_approval, manager: c.manager_approval });
  const [tried, setTried] = useState(false);
  const [error, setError] = useState(null);
  const approved = appr.finance === "APPROVED" && appr.manager === "APPROVED";
  const has = !!stamp.data?.exists;
  const ready = approved && has;
  const approve = async (kind) => {
    setError(null);
    try {
      const r = await api.post(`/cases/${c.id}/approve-${kind}`, undefined, { decision: "APPROVED" });
      const next = { finance: r.finance_approval, manager: r.manager_approval };
      setAppr(next);
      if (next.finance === "APPROVED" && next.manager === "APPROVED" && has) onChange(true);
    } catch (e) {
      setError(e);
    }
  };
  const toggle = (checked) => {
    setTried(true);
    onChange(checked && ready);
  };
  const missing = [appr.finance !== "APPROVED" && "تأیید مالی", appr.manager !== "APPROVED" && "تأیید مدیر"].filter(Boolean);
  const show = tried || value;
  return (
    <div style={{ border: `1px solid ${tried && !ready ? "var(--red)" : "var(--line)"}`, borderRadius: 10, padding: 12, display: "flex", flexDirection: "column", gap: 6, background: ready ? "var(--green-50, #EEF8F1)" : "var(--ground)" }}>
      <label className="check" style={{ margin: 0 }}>
        <input type="checkbox" checked={!!value && ready} onChange={(e) => toggle(e.target.checked)} />
        <strong>درج خودکار مهر و امضای موسسه (قرارداد غیرحضوری / امضای دیجیتال)</strong>
      </label>
      {ready ? <span className="muted" style={{ fontSize: 12 }}>مهر و امضای موسسه در همه‌ی جاهای امضای موسسه می‌نشیند؛ آماده‌ی چاپ</span> : (
        <div style={{ display: "flex", flexDirection: "column", gap: 6, fontSize: 13, color: show ? "var(--red)" : undefined }}>
          {missing.length > 0 && (
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <span>مهر فقط بعد از {missing.join(" و ")} این پرونده زده می‌شود.</span>
              {appr.finance !== "APPROVED" && can(user, "finance") && <button type="button" className="btn sm" onClick={() => approve("finance")}>تأیید مالی</button>}
              {appr.manager !== "APPROVED" && can(user, "approve_manager") && <button type="button" className="btn sm" onClick={() => approve("manager")}>تأیید مدیر</button>}
              {missing.some((m) => (m === "تأیید مالی" && !can(user, "finance")) || (m === "تأیید مدیر" && !can(user, "approve_manager"))) &&
                <span className="muted">(از مالی / مدیر بخواهید از صفحه‌ی «تأییدها» تأیید کنند)</span>}
            </div>
          )}
          {stamp.data && !has && <span>تصویر مهر و امضای موسسه هنوز در «تنظیمات ← مهر و امضا» بارگذاری نشده{isAdmin(user) ? "" : " (دسترسی کل باید بارگذاری کند)"}.</span>}
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

// D-201: تعهدنامه‌ی مدارک — پرشده از پرونده با تاریخ همان روز
function CommitmentModal({ c, current, onClose, onDone }) {
  const [major, setMajor] = useState(current?.major || "");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      setRes(await api.post(`/cases/${c.id}/generate/commitment`, { major: major || null }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (res) return <MadeDoc c={c} res={res} onDone={onDone} title="تعهدنامه ساخته شد" />;
  return (
    <Modal title="ساخت تعهدنامه مدارک" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy}>{busy ? "در حال ساخت…" : "ساخت و ذخیره در پوشه"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>نام، کد ملی، شماره شناسنامه، نام پدر، محل صدور، تاریخ تولد و رشته از پرونده و تاریخ امروز خودکار پر می‌شود و در زیرپوشه‌ی «فرم ثبت نام» ذخیره می‌شود. خانه‌ای که در پرونده خالی است نقطه‌چین می‌ماند. نسخه‌ی امضاشده را از «بارگذاری … ← تعهدنامه مدارک (امضاشده)» بگذارید.</p>
      <ErrorBox error={error} />
      <Field label="رشته (روی تعهدنامه)"><input className="input" value={major} onChange={(e) => setMajor(e.target.value)} /></Field>
    </Modal>
  );
}

function FormModal({ c, onClose, onDone }) {
  const [withStamp, setWithStamp] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      setRes(await api.post(`/cases/${c.id}/generate/registration-form`, { with_stamp: withStamp }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (res) return <MadeDoc c={c} res={res} onDone={onDone} title="فرم ثبت‌نام ساخته شد" />;
  return (
    <Modal title="ساخت فرم ثبت‌نام" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy}>{busy ? "در حال ساخت…" : "ساخت و ذخیره در پوشه"}</button>
    </>}>
      <p className="muted" style={{ margin: 0 }}>فرم با سربرگ موسسه (لوگو و نام)، عکس پرسنلی و همه‌ی بخش‌های تقاضانامه ساخته و در زیرپوشه‌ی «فرم ثبت نام» ذخیره می‌شود. بخش‌های خالی روی فرم خالی می‌مانند تا با دست پر شوند.</p>
      <ErrorBox error={error} />
      <StampCheck c={c} value={withStamp} onChange={setWithStamp} />
    </Modal>
  );
}
