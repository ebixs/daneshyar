import { STATUS_COLOR } from "../lib/format.js";
import { Progress, Stages } from "../components/Stages.jsx";
import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { ApprovalBadge, Empty, ErrorBox, Loading } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { yearRange } from "../lib/jalali.js";
import { useApi } from "../lib/useApi.js";
import { useSession } from "../lib/session.jsx";
import WithdrawModal from "../components/WithdrawModal.jsx";
import ColumnFilter from "../components/ColumnFilter.jsx";
import RowMenu from "../components/RowMenu.jsx";
import StatusLink from "../components/StatusLink.jsx";
import NoteCloud from "../components/NoteCloud.jsx";
import LetterClip from "../components/LetterClip.jsx";
import { useScrollToFocus } from "../lib/focusRow.js";
import WhereIs from "../components/WhereIs.jsx";

// D-117: فیلتر هر ستون (کلید = همان کلید سرور در /cases?cf=…؛ true = انتخاب از مقدارهای موجود)
const CCOLS = [["name", "نام و نام خانوادگی"], ["nid", "کد ملی"], ["birth", "سال تولد", true], ["phone", "شماره تماس"], ["code", "کد موسسه"], ["student", "شماره دانشجویی / دانش‌آموزی"],
  ["level", "مقطع", true], ["system", "نظام آموزشی", true], ["uni", "دانشگاه", true], ["entry", "ورودی", true], ["advisor", "کارشناس جذب", true],
  ["staff", "کارشناس ستادی", true], ["docs", "مدارک", true], ["approval", "تأیید مالی / مدیر", true]];
import { CASE_STATUS, DIRECT_LEVELS, LEVELS, caseCode, faDigits, faNum, levelLabel } from "../lib/format.js";

const PAGE = 20;
const STATUS_DOT = STATUS_COLOR;

export default function Cases() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { users } = useSession();
  const agencies = useApi(() => api.get("/agencies"), []);
  const unis = useApi(() => api.get("/universities/in-use"), []);

  const status = params.get("status") || "ACTIVE";
  const filters = {
    q: params.get("q") || "",
    level: params.get("level") || "",
    university: params.get("uni") || "",
    education_system: params.get("system") || "",
    agency: params.get("agency") || "",
    advisor_id: params.get("advisor") || "",
    year: params.get("year") || "",
    missing_docs: params.get("missing") === "1",
    pending_approval: params.get("pending") === "1",
    no_staff: params.get("nostaff") === "1",
    no_university: params.get("nouni") === "1",
  };
  const page = Number(params.get("page") || 1);
  const [qInput, setQInput] = useState(filters.q);
  const [wd, setWd] = useState(null); // D-108: انتقال به کنسلی / انصرافی
  useEffect(() => setQInput(filters.q), [filters.q]);
  // D-122: جستجو هنگام تایپ (بدون نیاز به Enter)
  useEffect(() => {
    const v = qInput.trim();
    if (v === filters.q) return undefined;
    const t = setTimeout(() => update({ q: v }), 400);
    return () => clearTimeout(t);
  }, [qInput]); // eslint-disable-line react-hooks/exhaustive-deps

  // D-117: فیلترهای ستونی در نشانی صفحه (cf) با کمی تأخیر برای تایپ
  const [colF, setColF] = useState(() => { try { return JSON.parse(params.get("cf") || "{}"); } catch { return {}; } });
  useEffect(() => {
    const t = setTimeout(() => {
      const clean = Object.fromEntries(Object.entries(colF).filter(([, v]) => v));
      const val = Object.keys(clean).length ? JSON.stringify(clean) : "";
      if (val !== (params.get("cf") || "")) update({ cf: val });
    }, 350);
    return () => clearTimeout(t);
  }, [colF]); // eslint-disable-line react-hooks/exhaustive-deps
  const key = params.toString();
  // D-122: جستجو در همه‌ی وضعیت‌ها (در سنجش، فعال، فارغ‌التحصیل، کنسلی، راکد) تا کسی «پیدا نشد» نماند
  const searching = !!filters.q;
  const focus = Number(params.get("focus")) || null;  // D-130: از «کلیک روی وضعیت»: صفحه‌ی همان نفر
  const list = useApi(() => api.get("/cases", { ...filters, status: searching ? "" : status, page, page_size: PAGE, cf: params.get("cf") || "", focus: focus && !params.get("page") ? focus : "" }), [key]);
  useEffect(() => {
    if (focus && list.data?.page && !params.get("page") && list.data.page !== 1) {
      const next = new URLSearchParams(params);
      next.set("page", String(list.data.page));
      setParams(next, { replace: true });
    }
  }, [list.data]); // eslint-disable-line react-hooks/exhaustive-deps
  useScrollToFocus(focus, !!list.data?.items?.some((it) => it.id === focus));

  const update = (changes) => {
    const next = new URLSearchParams(params);
    Object.entries(changes).forEach(([k, v]) => {
      if (v === "" || v === false || v === null || v === undefined) next.delete(k); else next.set(k, v === true ? "1" : v);
    });
    if (!("page" in changes)) next.delete("page");
    setParams(next, { replace: true });
  };

  const counts = list.data?.counts || {};
  const total = list.data?.total || 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>پرونده‌ها</h1></div>
        <Link className="btn primary" to="/register"><Icon name="plus" size={18} />ثبت‌نام جدید</Link>
      </header>

      <div className="status-tabs" role="tablist" aria-label="وضعیت پرونده">
        {Object.entries(CASE_STATUS).filter(([k]) => !["CANCELLED", "DORMANT", "GRADUATED"].includes(k)).map(([k, label]) => (
          <button key={k} role="tab" className="status-tab" aria-selected={!searching && status === k} onClick={() => update({ status: k === "ACTIVE" ? "" : k })}>
            <span style={{ width: 10, height: 10, borderRadius: "50%", background: STATUS_DOT[k] }} aria-hidden="true" />
            {label}<span className="n">{faNum(counts[k] ?? 0)}</span>
          </button>
        ))}
        <Link to="/graduates" className="status-tab" style={{ textDecoration: "none" }}>
          <span style={{ width: 10, height: 10, borderRadius: "50%", background: STATUS_DOT.GRADUATED }} aria-hidden="true" />
          فارغ‌التحصیل<span className="n">{faNum(counts.GRADUATED ?? 0)}</span> ←
        </Link>
        <Link to="/withdrawals" className="status-tab" style={{ textDecoration: "none" }}>
          <span style={{ width: 10, height: 10, borderRadius: "50%", background: STATUS_DOT.CANCELLED }} aria-hidden="true" />
          کنسلی / انصرافی ←
        </Link>
        <Link to="/dormant" className="status-tab" style={{ textDecoration: "none" }}>
          <span style={{ width: 10, height: 10, borderRadius: "50%", background: STATUS_DOT.DORMANT }} aria-hidden="true" />
          راکد<span className="n">{faNum(counts.DORMANT ?? 0)}</span> ←
        </Link>
      </div>

      <section className="card" aria-label="فیلترها" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "flex-end" }}>
        <form style={{ flex: "2 1 240px" }} onSubmit={(e) => { e.preventDefault(); update({ q: qInput.trim() }); }} role="search">
          <label className="field">جستجو
            <span className="search"><Icon name="search" size={16} />
              <input type="search" placeholder="نام، کد ملی، تلفن، کد موسسه، دانشگاه یا شماره دانشجویی…" value={qInput} onChange={(e) => setQInput(e.target.value)} />
            </span>
          </label>
        </form>
        <label className="field" style={{ flex: "1 1 120px" }}>سال ورودی
          <select className="select" value={filters.year} onChange={(e) => update({ year: e.target.value })}>
            <option value="">همه</option>
            {yearRange(1400).map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 160px" }}>مقطع
          <select className="select" value={filters.level} onChange={(e) => update({ level: e.target.value })}>
            <option value="">همه‌ی مقاطع</option>
            {Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{faDigits(k)} {v}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 130px" }}>نظام آموزشی
          <select className="select" value={filters.education_system} onChange={(e) => update({ system: e.target.value })}>
            <option value="">همه</option>
            <option value="علمی‌کاربردی">علمی‌کاربردی</option>
            <option value="غیرانتفاعی">غیرانتفاعی</option>
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 180px" }}>دانشگاه
          <select className="select" value={filters.university} onChange={(e) => update({ uni: e.target.value })}>
            <option value="">همه‌ی دانشگاه‌ها</option>
            {(unis.data || []).map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 150px" }}>موسسه / نمایندگی
          <select className="select" value={filters.agency} onChange={(e) => update({ agency: e.target.value })}>
            <option value="">همه</option>
            <option value="institute">موسسه</option>
            {(agencies.data || []).map((a) => <option key={a.id} value={a.id}>{faDigits(a.code)} {a.name}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 150px" }}>کارشناس
          <select className="select" value={filters.advisor_id} onChange={(e) => update({ advisor: e.target.value })}>
            <option value="">همه</option>
            {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </label>
        <label className="check"><input type="checkbox" checked={filters.missing_docs} onChange={(e) => update({ missing: e.target.checked })} />فقط کسری مدارک</label>
        <label className="check"><input type="checkbox" checked={filters.pending_approval} onChange={(e) => update({ pending: e.target.checked })} />منتظر تأیید</label>
        <label className="check"><input type="checkbox" checked={filters.no_staff} onChange={(e) => update({ nostaff: e.target.checked })} />بدون کارشناس ستادی</label>
        <label className="check"><input type="checkbox" checked={filters.no_university} onChange={(e) => update({ nouni: e.target.checked })} />بدون دانشگاه</label>
      </section>

      {/* D-142: جای هر نفر در همه‌ی بخش‌ها (سنجش، خدمات، فارغ‌التحصیل، کنسلی، راکد) */}
      {searching && <WhereIs q={filters.q} />}

      <ErrorBox error={list.error} />
      <section className="card" aria-label="فهرست پرونده‌ها" style={{ padding: 0, overflow: "hidden" }}>
        {Object.values(colF).some(Boolean) && <div style={{ padding: "10px 16px 0" }}><button className="btn sm outline" onClick={() => setColF({})}>پاک کردن فیلتر ستون‌ها</button></div>}
        {list.loading && !list.data ? <Loading /> : !list.data?.items.length && !Object.values(colF).some(Boolean) ? (
          <Empty>پرونده‌ای با این فیلترها پیدا نشد.</Empty>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col" style={{ paddingInlineStart: 16 }}>نام و نام خانوادگی</th><th scope="col">کد ملی</th><th scope="col">سال تولد</th><th scope="col">شماره تماس</th><th scope="col">کد موسسه</th>
                  <th scope="col">شماره دانشجویی / دانش‌آموزی</th><th scope="col">مقطع</th><th scope="col">نظام آموزشی</th><th scope="col">دانشگاه</th>
                  <th scope="col">ورودی</th><th scope="col">کارشناس جذب</th><th scope="col">کارشناس ستادی</th><th scope="col">مدارک</th><th scope="col">تأیید مالی / مدیر</th><th scope="col" className="no-print">توضیح / نامه</th><th scope="col" className="no-print">اقدامات</th>
                </tr>
                <tr className="filter-row no-print">
                  {CCOLS.map(([k, label, sel]) => <th key={k} style={k === "name" ? { paddingInlineStart: 16 } : undefined}>
                    <ColumnFilter label={label} value={colF[k]} onChange={(v) => setColF((c) => ({ ...c, [k]: v }))} options={sel ? (list.data?.col_options?.[k] || []) : null} /></th>)}
                  <th />
                  <th />
                </tr>
              </thead>
              <tbody>
                {searching && <tr><td colSpan={16} className="muted" style={{ fontSize: 12, padding: "6px 16px", background: "var(--ground)" }}>جستجوی «{filters.q}» در همه‌ی وضعیت‌ها: {faNum(total)} پرونده</td></tr>}
                {!list.data.items.length && <tr><td colSpan={16} className="muted" style={{ textAlign: "center", padding: 20 }}>پرونده‌ای با این فیلترها پیدا نشد.</td></tr>}
                {list.data.items.map((c) => (
                  <tr key={c.id} data-st={c.status} className={"clickable" + (c.id === focus ? " row-focus" : "")} onClick={() => navigate(`/cases/${c.id}`)}>
                    <td style={{ paddingInlineStart: 16 }}>
                      <Link to={`/cases/${c.id}`} style={{ display: "flex", alignItems: "center", gap: 10, textDecoration: "none", color: "inherit" }} onClick={(e) => e.stopPropagation()}>
                        <span className="avatar" aria-hidden="true">{c.full_name.trim()[0]}</span>
                        <strong style={{ fontSize: 14 }}>{c.full_name}</strong>
                        <Stages status={c.status} compact />
                      </Link>
                      {searching && <StatusLink caseId={c.id} status={c.status} className="badge" style={{ fontSize: 11, marginTop: 2, display: "inline-flex", gap: 4, alignItems: "center" }}>
                        <span style={{ width: 8, height: 8, borderRadius: "50%", background: STATUS_DOT[c.status] }} aria-hidden="true" />{CASE_STATUS[c.status]}</StatusLink>}
                    </td>
                    <td className="ltr" style={{ whiteSpace: "nowrap" }}>{c.national_id}</td>
                    <td className={c.birth_year ? "" : "muted"}>{c.birth_year ? faDigits(c.birth_year) : "—"}</td>
                    {c.phone ? <td className="ltr" style={{ whiteSpace: "nowrap" }}>{c.phone}</td>
                      : <td className="cell-missing" title="شماره تماس الزامی است؛ از «اطلاعات فردی» پرونده وارد کنید">خالی</td>}
                    <td>
                      {caseCode(c) ? <span className="ltr">{caseCode(c)}</span> : <span className="muted">بدون کد</span>}
                      <div className="muted" style={{ fontSize: 11 }}>{c.agency_name ? `نمایندگی ${c.agency_name}` : "موسسه"}{c.same_time_peyvaste ? " · هم‌زمان پیوسته" : ""}</div>
                    </td>
                    <td>{c.student_id ? <span className="ltr">{c.student_id}</span> : <span className="muted" style={{ fontSize: 12 }}>—</span>}
                      <div className="muted" style={{ fontSize: 11 }}>{DIRECT_LEVELS.includes(c.level) ? "دانش‌آموزی" : "دانشجویی"}</div></td>
                    <td>{levelLabel(c.level)}</td>
                    <td>{c.education_system && c.education_system !== "ندارد" ? c.education_system : <span className="muted">—</span>}</td>
                    <td style={{ maxWidth: 200, whiteSpace: "normal" }}>{c.university || <span className="muted">—</span>}</td>
                    <td>{c.entry_term ? `${c.entry_term} ` : ""}{faDigits(c.entry_year || "—")}</td>
                    <td>{c.advisor_name || "—"}</td>
                    <td>{c.staff_officer_name || <span className="muted">تعیین نشده</span>}</td>
                    <td><Progress done={c.docs_total - c.docs_missing} total={c.docs_total} /></td>
                    <td><ApprovalBadge finance={c.finance_approval} manager={c.manager_approval} /></td>
                    <td className="no-print" onClick={(e) => e.stopPropagation()} style={{ textAlign: "center" }}>
                      <span className="note-pair"><NoteCloud entry={c} url={`/cases/${c.id}/note`} placeholder="مثلاً: سرباز است، یا به شرط …" onSaved={() => list.reload()} />
                        <LetterClip caseId={c.id} name={c.full_name} count={c.letters} canEdit={c.can_edit} onChanged={() => list.reload()} /></span></td>
                    <td className="no-print" onClick={(e) => e.stopPropagation()}>
                      {c.status === "CANCELLED" ? <span className="badge red">کنسل</span> : c.withdraw_pending
                        ? <span className="badge yellow" title="منتظر تأیید مدیر یا دسترسی کل">در انتظار تأیید</span>
                        : c.status === "DORMANT" ? <span className="badge">راکد</span>
                        : <RowMenu name={c.full_name} items={[
                            { label: "انتقال (کنسلی)", icon: "userX", danger: true, title: "کنسلی / انصراف قطعی", onClick: () => setWd({ ...c, space: "cancel" }) },
                            { label: "راکد", icon: "pause", title: "فریز موقت، مثلاً مشمول سربازی", onClick: () => setWd({ ...c, space: "dormant" }) },
                          ]} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {total > 0 && (
          <div className="pager" style={{ padding: "12px 16px", borderTop: "1px solid var(--line)" }}>
            <span className="grow">نمایش {faNum((page - 1) * PAGE + 1)} تا {faNum(Math.min(page * PAGE, total))} از {faNum(total)} پرونده</span>
            <button className="btn sm" disabled={page <= 1} onClick={() => update({ page: page - 1 })} aria-label="صفحه‌ی قبل">›</button>
            <span>صفحه‌ی {faNum(page)} از {faNum(pages)}</span>
            <button className="btn sm" disabled={page >= pages} onClick={() => update({ page: page + 1 })} aria-label="صفحه‌ی بعد">‹</button>
          </div>
        )}
      </section>
      {wd && <WithdrawModal name={wd.full_name} caseId={wd.id} space={wd.space} onClose={() => setWd(null)} onDone={() => { setWd(null); list.reload(); }} />}
    </>
  );
}
