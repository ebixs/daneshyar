import PageIcon from "../components/PageIcon.jsx";
import { Link } from "react-router-dom";
import { useState } from "react";
import Icon from "../components/Icon.jsx";
import { ApprovalBadge, Empty, ErrorBox, Loading } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { can, hasRole, useSession } from "../lib/session.jsx";
import { caseCode, faDateTime, faDigits, faNum, levelLabel } from "../lib/format.js";
import { DecideModal } from "./Withdrawals.jsx";

// صف تأیید (D-72): ثبت‌نام/پرونده و کنسلی تا تأیید «مالی» و «مدیر» نهایی نیست
function Buttons({ kind, row, base, onDone, setError }) {
  const { user } = useSession();
  const role = kind === "finance" ? "مالی" : "مدیر";
  const allowed = can(user, kind === "finance" ? "finance" : "approve_manager");
  const field = kind === "finance" ? "finance_approval" : "manager_approval";
  if (row[field] !== "PENDING") return null;
  if (!allowed) return <span className="muted" style={{ fontSize: 12 }}>منتظر {role}</span>;
  const go = async (decision) => {
    try {
      await api.post(`${base}/approve-${kind}`, undefined, { decision });
      window.dispatchEvent(new Event("approvals-changed"));
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <span style={{ display: "inline-flex", gap: 6 }}>
      <button className="btn sm success" onClick={() => go("APPROVED")}>تأیید {role === "مالی" ? "مالی" : "مدیر"}</button>
      <button className="btn sm danger" onClick={() => go("REJECTED")}>رد</button>
    </span>
  );
}

export default function Approvals() {
  const [error, setError] = useState(null);
  const cases = useApi(() => api.get("/cases", { pending_approval: true, page_size: 500 }), []);
  const cancels = useApi(async () => {
    const list = await api.get("/cancellations/pending-approval");
    const withNames = await Promise.all(list.map(async (x) => ({ ...x, summary: await api.get(`/cases/${x.case_id}/summary`).catch(() => null) })));
    return withNames;
  }, []);
  const wds = useApi(async () => (await api.get("/withdrawals", { space: "all" })).filter((w) => w.status === "PENDING"), []);
  const [decide, setDecide] = useState(null);
  const { user } = useSession();
  const reload = () => { cases.reload(); cancels.reload(); wds.reload(); };
  const items = cases.data?.items || [];
  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>صف تأیید</h1><span className="muted">ثبت‌نام، تشکیل پرونده و کنسلی تا تأیید مالی و مدیر نهایی نمی‌شود (D-72)</span></div>
      </header>
      <ErrorBox error={error || cases.error || cancels.error || wds.error} />

      <section className="card" aria-labelledby="ap-cases">
        <div className="card-head"><h2 id="ap-cases">پرونده‌ها</h2><span className="badge yellow">{faNum(items.length)} مورد</span></div>
        {cases.loading && !cases.data ? <Loading /> : !items.length ? <Empty>پرونده‌ای منتظر تأیید نیست.</Empty> : (
          <div className="table-wrap"><table className="data">
            <thead><tr><th>دانشجو</th><th>کد موسسه</th><th>مقطع</th><th>کارشناس</th><th>وضعیت فعلی</th><th>مالی</th><th>مدیر</th></tr></thead>
            <tbody>{items.map((c) => (
              <tr key={c.id}>
                <td><Link to={`/cases/${c.id}`}>{c.full_name}</Link></td>
                <td className="ltr">{caseCode(c) || "—"}</td><td>{levelLabel(c.level)}</td><td>{c.advisor_name}</td>
                <td><ApprovalBadge finance={c.finance_approval} manager={c.manager_approval} /></td>
                <td><Buttons kind="finance" row={c} base={`/cases/${c.id}`} onDone={reload} setError={setError} /></td>
                <td><Buttons kind="manager" row={c} base={`/cases/${c.id}`} onDone={reload} setError={setError} /></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </section>

      <section className="card" aria-labelledby="ap-wd">
        <div className="card-head"><h2 id="ap-wd">انتقال به کنسلی / انصرافی / راکد</h2><span className="badge red">{faNum(wds.data?.length || 0)} مورد</span></div>
        {wds.loading && !wds.data ? <Loading /> : !wds.data?.length ? <Empty>درخواستی منتظر تأیید نیست.</Empty> : (
          <div className="table-wrap"><table className="data">
            <thead><tr><th>نام</th><th>کد ملی</th><th>به</th><th>نوع / دلیل</th><th>از لیست</th><th>توضیح</th><th>درخواست‌دهنده</th><th>تأیید مدیر / دسترسی کل</th></tr></thead>
            <tbody>{wds.data.map((w) => (
              <tr key={w.id}>
                <td>{w.case_id ? <Link to={`/cases/${w.case_id}`}>{w.full_name}</Link> : w.full_name}</td>
                <td className="ltr">{w.national_id}</td><td><span className={`badge ${w.space === "dormant" ? "blue" : "red"}`}>{w.space === "dormant" ? "راکد" : "کنسلی"}</span></td><td>{w.kind}</td><td>{w.source === "sanjesh" ? "سنجش" : "خدمات"}</td>
                <td style={{ maxWidth: 280, whiteSpace: "normal" }}>{w.reason}</td>
                <td style={{ fontSize: 12 }}>{w.requested_by}<div className="muted">{faDateTime(w.requested_at)}</div></td>
                <td>{can(user, "withdraw_decide") ? <button className="btn sm primary" onClick={() => setDecide(w)}>بررسی و تأیید</button> : <span className="muted" style={{ fontSize: 12 }}>منتظر مدیر</span>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </section>
      {decide && <DecideModal w={decide} onClose={() => setDecide(null)} onDone={() => { setDecide(null); reload(); }} />}

      <section className="card" aria-labelledby="ap-cancel">
        <div className="card-head"><h2 id="ap-cancel">کنسلی / انصراف</h2><span className="badge red">{faNum(cancels.data?.length || 0)} مورد</span></div>
        {cancels.loading && !cancels.data ? <Loading /> : !cancels.data?.length ? <Empty>کنسلی منتظر تأیید نیست.</Empty> : (
          <div className="table-wrap"><table className="data">
            <thead><tr><th>دانشجو</th><th>تاریخ کنسلی</th><th>دلیل</th><th>مالی</th><th>مدیر</th></tr></thead>
            <tbody>{cancels.data.map((x) => (
              <tr key={x.id}>
                <td><Link to={`/cases/${x.case_id}`}>{x.summary?.full_name || `پرونده ${faDigits(x.case_id)}`}</Link></td>
                <td className="ltr">{x.cancel_date}</td><td>{x.cancel_reason}</td>
                <td><Buttons kind="finance" row={x} base={`/cancellations/${x.id}`} onDone={reload} setError={setError} /></td>
                <td><Buttons kind="manager" row={x} base={`/cancellations/${x.id}`} onDone={reload} setError={setError} /></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </section>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}><Icon name="checkCircle" size={14} /> دکمه‌ی تأیید فقط برای نقش مربوط («مالی» یا «مدیر») و «دسترسی کل» دیده می‌شود.</p>
    </>
  );
}
