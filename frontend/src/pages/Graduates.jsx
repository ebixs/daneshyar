import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { norm } from "../components/ColumnFilter.jsx";
import { CertUpload, UngraduateModal } from "../components/GraduateActions.jsx";
import { Empty, ErrorBox, Loading } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { useSession } from "../lib/session.jsx";
import { caseCode, faDigits, faNum, levelLabel } from "../lib/format.js";
import { useScrollToFocus } from "../lib/focusRow.js";

// D-130: فضای جدای فارغ‌التحصیل‌ها (مثل کنسلی و راکد) + مدرک فارغ‌التحصیلی + ویترین مدارک
export default function Graduates() {
  const navigate = useNavigate();
  const { users } = useSession();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "showcase" ? "showcase" : "list";
  const list = useApi(() => api.get("/graduates"), []);
  const [q, setQ] = useState("");
  const [modal, setModal] = useState(null);
  const [error, setError] = useState(null);
  const focus = Number(params.get("focus")) || null;

  const userName = useMemo(() => Object.fromEntries((users || []).map((u) => [u.id, u.full_name])), [users]);
  const rows = list.data || [];
  const shown = rows.filter((r) => !q || r.id === focus || norm(`${r.full_name} ${r.national_id} ${caseCode(r) || ""} ${r.university || ""} ${r.major || ""} ${r.phone || ""}`).includes(norm(q)));
  const withCert = rows.filter((r) => r.certificates.length).length;
  useScrollToFocus(focus, view === "list" && rows.some((r) => r.id === focus));
  const setView = (v) => { const n = new URLSearchParams(params); if (v === "list") n.delete("view"); else n.set("view", v); n.delete("focus"); setParams(n, { replace: true }); };
  const showCert = (r, d) => api.view(`/cases/${r.id}/documents/${d.id}/file`).catch(setError);

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>فارغ‌التحصیل‌ها</h1>
          <span className="muted">دانشجوهایی که دوره‌شان تمام شده. اگر کسی اشتباهی این‌جا آمده، با «برگشت به خدمات» به لیست خدمات برمی‌گردد.</span></div>
      </header>
      <ErrorBox error={error || list.error} />
      <div className="status-tabs" role="tablist" aria-label="نمایش">
        <button role="tab" className="status-tab" aria-selected={view === "list"} onClick={() => setView("list")}>
          فهرست<span className="n">{faNum(rows.length)}</span></button>
        <button role="tab" className="status-tab" aria-selected={view === "showcase"} onClick={() => setView("showcase")}>
          ویترین مدارک فارغ‌التحصیلی<span className="n">{faNum(withCert)}</span></button>
      </div>

      {view === "showcase" ? <Showcase onError={setError} /> : (
        <section className="card">
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <div className="search" style={{ flex: "0 1 340px" }}><Icon name="search" size={16} />
              <input className="input" placeholder="نام، کد ملی، کد موسسه، دانشگاه یا رشته…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <span className="muted" style={{ fontSize: 13 }}>{faNum(withCert)} نفر از {faNum(rows.length)} نفر مدرک فارغ‌التحصیلی دارند</span>
          </div>
          {list.loading && !list.data ? <Loading /> : !shown.length ? <Empty>{rows.length ? "کسی با این جستجو پیدا نشد." : "هنوز فارغ‌التحصیلی ثبت نشده."}</Empty> : (
            <div className="table-wrap">
              <table className="data">
                <thead><tr>
                  <th scope="col">نام و نام خانوادگی</th><th scope="col">کد ملی</th><th scope="col">کد موسسه</th><th scope="col">مقطع</th>
                  <th scope="col">دانشگاه</th><th scope="col">رشته</th><th scope="col">تاریخ فارغ‌التحصیلی</th><th scope="col">کارشناس</th>
                  <th scope="col">مدرک فارغ‌التحصیلی</th><th scope="col" title="ورود به پرونده">پرونده</th><th scope="col" className="no-print"><span className="sr-only">کارها</span></th>
                </tr></thead>
                <tbody>{shown.map((r) => (
                  <tr key={r.id} className={r.id === focus ? "row-focus" : undefined}>
                    <td style={{ fontWeight: 600 }}><Link to={`/cases/${r.id}`}>{r.full_name}</Link></td>
                    <td className="ltr">{r.national_id}</td>
                    <td className="ltr">{caseCode(r) || "—"}</td>
                    <td>{levelLabel(r.level)}</td>
                    <td>{r.university || "—"}</td>
                    <td style={{ maxWidth: 160, whiteSpace: "normal" }}>{r.major || "—"}</td>
                    <td className="ltr">{r.graduate_date ? faDigits(r.graduate_date) : "—"}</td>
                    <td>{userName[r.advisor_id] || "—"}</td>
                    <td>
                      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                        {r.certificates.map((d, i) => (
                          <button key={d.id} className="btn sm primary" onClick={() => showCert(r, d)} title={d.name}>
                            <Icon name="eye" size={14} />{r.certificates.length > 1 ? `مدرک ${faDigits(i + 1)}` : "مشاهده"}</button>
                        ))}
                        {r.can_edit && <CertUpload caseId={r.id} small label={r.certificates.length ? "+ مدرک" : "بارگذاری مدرک"} onDone={list.reload} />}
                        {!r.certificates.length && !r.can_edit && <span className="muted">—</span>}
                      </div>
                    </td>
                    <td style={{ textAlign: "center" }}><button className="open-case" title="ورود به پرونده" aria-label={`ورود به پرونده‌ی ${r.full_name}`} onClick={() => navigate(`/cases/${r.id}`)}>🗂️</button></td>
                    <td className="no-print">
                      {r.can_restore && <button className="btn sm" onClick={() => setModal(r)}><Icon name="undo" size={15} />برگشت به خدمات</button>}
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </section>
      )}
      {modal && <UngraduateModal caseId={modal.id} name={modal.full_name} onClose={() => setModal(null)} onDone={() => { setModal(null); list.reload(); }} />}
    </>
  );
}

// ویترین (حالت تبلیغی): آخرین مدرک فارغ‌التحصیلیِ هر نفر به‌صورت کارت
function Showcase({ onError }) {
  const sc = useApi(() => api.get("/graduates/showcase"), []);
  const items = sc.data || [];
  return (
    <section className="card">
      <p className="muted" style={{ margin: 0 }}>آخرین مدرک فارغ‌التحصیلیِ هر دانشجو. برای نمایش یا معرفی موفقیت‌های موسسه (کلیک روی هر کارت، مدرک را بزرگ نشان می‌دهد).</p>
      {sc.loading && !sc.data ? <Loading /> : !items.length ? <Empty>هنوز مدرک فارغ‌التحصیلی‌ای بارگذاری نشده. از فهرست، کنار هر نفر «بارگذاری مدرک» را بزنید.</Empty> : (
        <div className="grad-grid">
          {items.map((it) => <ShowcaseCard key={it.document_id} it={it} onError={onError} />)}
        </div>
      )}
    </section>
  );
}

function ShowcaseCard({ it, onError }) {
  const [src, setSrc] = useState(null);
  useEffect(() => {
    if (!it.is_image) return undefined;
    let url;
    let live = true;
    api.fetchBlob(`/cases/${it.case_id}/documents/${it.document_id}/file`).then(({ blob }) => {
      url = URL.createObjectURL(blob);
      if (live) setSrc(url);
    }).catch(() => {});
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [it.case_id, it.document_id, it.is_image]);
  const open = () => api.view(`/cases/${it.case_id}/documents/${it.document_id}/file`).catch(onError);
  return (
    <button type="button" className="grad-card" onClick={open} aria-label={`مدرک فارغ‌التحصیلی ${it.full_name}`}>
      <div className="grad-thumb">{src ? <img src={src} alt="" /> : <Icon name="file" size={42} />}</div>
      <div className="grad-meta">
        <strong>{it.full_name}</strong>
        <span className="muted">{levelLabel(it.level)}{it.university ? ` · ${it.university}` : ""}</span>
      </div>
    </button>
  );
}
