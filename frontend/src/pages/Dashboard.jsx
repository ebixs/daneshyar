import PageIcon from "../components/PageIcon.jsx";
import { Link, useNavigate } from "react-router-dom";
import { useState } from "react";
import Icon from "../components/Icon.jsx";
import { ApprovalBadge, ErrorBox, Loading, Empty } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { useSession } from "../lib/session.jsx";
import { caseCode, faDateTime, faDigits, faNum, levelLabel, todayFa } from "../lib/format.js";
import { DueBadge } from "./News.jsx";
import { AdvisorBars, MyTasks, StatusDonut, TrendCards, YearsLine } from "../components/DashCharts.jsx";

function MonthlyChart({ data }) {
  const max = Math.max(1, ...data.map((d) => d.count));
  const W = 520, H = 240, base = 200, top = 24, bw = 40;
  const step = W / data.length;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" style={{ width: "100%", height: "auto" }}
      aria-label={"نمودار ستونی پرونده‌های جدید شش ماه اخیر: " + data.map((d) => `${d.label} ${d.count}`).join("، ")}>
      {[0, 1, 2, 3].map((i) => (
        <line key={i} x1="0" x2={W} y1={base - i * ((base - top) / 3)} y2={base - i * ((base - top) / 3)} stroke="#E6E8EB" />
      ))}
      {data.map((d, i) => {
        // راست‌به‌چپ: قدیمی‌ترین ماه سمت راست
        const x = W - (i + 1) * step + (step - bw) / 2;
        const h = (d.count / max) * (base - top);
        const isMax = d.count === max && d.count > 0;
        return (
          <g key={`${d.year}-${d.month}`}>
            <rect x={x} y={base - h} width={bw} height={Math.max(h, 0)} rx="5" fill={isMax ? "#F0B400" : "#00679C"} />
            <text x={x + bw / 2} y={base - h - 8} textAnchor="middle" fontSize="13" fontWeight="700" fill="#1E2A33">{faDigits(d.count)}</text>
            <text x={x + bw / 2} y={base + 22} textAnchor="middle" fontSize="13" fill="#5F6B76">{d.label}</text>
          </g>
        );
      })}
    </svg>
  );
}

export default function Dashboard() {
  const { user } = useSession();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const { data, error, loading } = useApi(() => api.get("/dashboard/summary"), []);
  const news = useApi(() => api.get("/news/summary"), []);
  const ns = news.data;

  const search = (e) => {
    e.preventDefault();
    navigate(`/cases?q=${encodeURIComponent(q)}`);
  };

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow">
          <h1>داشبورد</h1>
          <span className="muted">{todayFa()}{user ? ` · سلام، ${user.full_name}` : ""}</span>
        </div>
        <form className="search" style={{ flex: "0 1 380px", minWidth: 220 }} onSubmit={search} role="search">
          <Icon name="search" size={18} />
          <label className="sr-only" htmlFor="gsearch">جستجوی سراسری</label>
          <input id="gsearch" type="search" placeholder="جستجو با نام، کد ملی یا کد موسسه…" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
        <Link className="btn primary" to="/register"><Icon name="plus" size={18} />ثبت‌نام جدید</Link>
      </header>

      <ErrorBox error={error} />
      {loading && !data && <Loading />}
      {data && (
        <>
          {/* D-199: ۵-۱ کارهای امروز من و ۵-۴ وضعیت دانشجویان */}
          <div className="grid-2">
            {data.tasks && (
              <section className="card" aria-labelledby="tasks-h">
                <div className="card-head"><h2 id="tasks-h">کارهای امروز من</h2><span className="muted" style={{ fontSize: 12 }}>روی هر مورد بزنید تا همان فهرست باز شود</span></div>
                <MyTasks tasks={data.tasks} />
              </section>
            )}
            <section className="card" aria-labelledby="donut-h">
              <div className="card-head"><h2 id="donut-h">دانشجویان بر اساس وضعیت</h2></div>
              <StatusDonut cases={data.cases} />
            </section>
          </div>

          <section className="grid-kpi" aria-label="شاخص‌های کلیدی">
            <div className="card kpi">
              <span className="label">دانشجویان در حال خدمات</span>
              <span className="value">{faNum(data.cases.active)}</span>
              <span className="sub" style={{ color: "var(--green)" }}>{faNum(data.cases.new_this_year)} پرونده‌ی ورودی {faDigits(data.this_year)}</span>
              {data.cases.in_sanjesh > 0 && <Link className="sub" to="/cases?status=SANJESH">{faNum(data.cases.in_sanjesh)} پرونده‌ی «در سنجش» (منتظر قبولی)</Link>}
              <span className="sub" style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
                <Link to="/dormant">{faNum(data.cases.dormant ?? 0)} راکد</Link>
                <Link to="/withdrawals" style={{ color: "var(--red)" }}>{faNum(data.cases.cancelled ?? 0)} کنسلی / انصرافی</Link>
              </span>
            </div>
            <div className="card kpi">
              <span className="label">{data.sanjesh ? faDigits(data.sanjesh.title) : "سنجش"}</span>
              <span className="value">{faNum(data.sanjesh?.total ?? 0)}</span>
              <span className="sub" style={{ color: data.sanjesh?.incomplete ? "var(--red)" : "var(--muted)" }}>
                {data.sanjesh ? `${faNum(data.sanjesh.incomplete)} ردیف اطلاعات ناقص` : "هنوز دوره‌ای ساخته نشده"}
              </span>
            </div>
            <div className="card kpi warn">
              <span className="label">در انتظار تأیید مالی / مدیر</span>
              <span className="value">{faNum(data.approvals.cases + data.approvals.cancellations)}</span>
              <span className="sub">{faNum(data.approvals.cases)} پرونده، {faNum(data.approvals.cancellations)} کنسلی</span>
            </div>
            <div className="card kpi">
              <span className="label">پرونده‌های با کسری مدارک</span>
              <span className="value">{faNum(data.documents.cases_with_missing)}</span>
              <span className="sub muted">{data.documents.top_missing ? `بیشترین: ${data.documents.top_missing}` : "—"}</span>
            </div>
          </section>

          {data.trend && <TrendCards trend={data.trend} months={data.monthly?.map((m) => m.label)} />}

          <div className="grid-2">
            <section className="card" aria-labelledby="alarms-h">
              <div className="card-head"><h2 id="alarms-h">آلارم‌ها</h2></div>
              {ns?.unread_urgent > 0 && (
                <div className="alarm red">
                  <Icon name="bell" />
                  <div className="txt">
                    <strong>{faNum(ns.unread_urgent)} اطلاعیه‌ی فوری سنجش (تمدید / نتایج) خوانده نشده</strong>
                    <span>{ns.important.find((i) => i.urgent)?.title}</span>
                  </div>
                  <Link to="/news?filter=unread">مشاهده</Link>
                </div>
              )}
              {ns?.errors?.length > 0 && (
                <div className="alarm yellow">
                  <Icon name="warn" />
                  <div className="txt"><strong>سایت سنجش در آخرین بررسی باز نشد</strong><span>اینترنت سرور را بررسی کنید؛ تا آن موقع اطلاعیه‌ی تازه دریافت نمی‌شود.</span></div>
                  <Link to="/news">جزئیات</Link>
                </div>
              )}
              {data.sanjesh_alarm_total > 0 && (
                <div className="alarm red">
                  <Icon name="clock" />
                  <div className="txt">
                    <strong>{data.sanjesh?.hours_left != null ? `${faDigits(data.sanjesh.hours_left)} ساعت تا اعلام نتایج` : "نزدیک اعلام نتایج سنجش"}</strong>
                    <span>{faNum(data.sanjesh_alarm_total)} نفر هنوز شماره‌ی پیگیری یا شماره‌ی پرونده‌ی سنجش ندارند.</span>
                  </div>
                  <Link to="/sanjesh?filter=alarm">مشاهده</Link>
                </div>
              )}
              {data.sanjesh?.incomplete > 0 && (
                <div className="alarm yellow">
                  <Icon name="warn" />
                  <div className="txt">
                    <strong>{faNum(data.sanjesh.incomplete)} ردیف سنجش اطلاعات ناقص دارند</strong>
                    <span>رشته، دانشگاه، کارشناس یا شماره‌ها خالی است.</span>
                  </div>
                  <Link to="/sanjesh?filter=incomplete">تکمیل</Link>
                </div>
              )}
              {/* D-128: فقط دسترسی کل — دانشجوهای بدون دانشگاه (و دانشگاه بدون کارشناس ستادی) */}
              {data.no_university?.cases > 0 && (
                <div className="alarm yellow">
                  <Icon name="warn" />
                  <div className="txt">
                    <strong>{faNum(data.no_university.cases)} دانشجو / داوطلب دانشگاهشان تعیین نشده</strong>
                    <span>بدون دانشگاه، کارشناس ستادی‌شان هم خودکار تعیین نمی‌شود؛ دانشگاه را در پرونده ثبت کنید.</span>
                  </div>
                  <Link to="/cases?nouni=1">تعیین دانشگاه</Link>
                </div>
              )}
              {data.no_university?.no_staff > 0 && (
                <div className="alarm yellow">
                  <Icon name="warn" />
                  <div className="txt">
                    <strong>{faNum(data.no_university.no_staff)} دانشجو کارشناس ستادی ندارند</strong>
                    <span>برای دانشگاهشان در «تنظیمات ← دانشگاه‌ها» کارشناس ستادی انتخاب کنید.</span>
                  </div>
                  <Link to="/cases?nostaff=1">مشاهده</Link>
                </div>
              )}
              {/* D-137: پرونده‌های ناقص با دلیلشان */}
              {data.problem_cases?.total > 0 && (
                <div className="alarm yellow" style={{ display: "block" }}>
                  <div style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
                    <Icon name="warn" />
                    <div className="txt">
                      <strong>{faNum(data.problem_cases.total)} پرونده نیاز به تکمیل دارد</strong>
                      <span>کنار هر نام، دلیل ناقص بودن پرونده نوشته شده است.</span>
                    </div>
                  </div>
                  <ul style={{ margin: "8px 0 0", paddingRight: 24, fontSize: 13, lineHeight: 1.9 }}>
                    {data.problem_cases.items.slice(0, 15).map((it) => (
                      <li key={it.case_id}>
                        <Link to={`/cases/${it.case_id}`}>{it.name || "بدون نام"}</Link>
                        <span className="muted"> ({it.level}) — {it.reasons.join("، ")}</span>
                      </li>
                    ))}
                  </ul>
                  {data.problem_cases.total > 15 && <span className="muted" style={{ fontSize: 12 }}>و {faNum(data.problem_cases.total - 15)} پرونده‌ی دیگر</span>}
                </div>
              )}
              {data.approvals.cases + data.approvals.cancellations > 0 && (
                <div className="alarm blue">
                  <Icon name="checkCircle" />
                  <div className="txt">
                    <strong>{faNum(data.approvals.cases + data.approvals.cancellations)} مورد منتظر تأیید مالی و مدیر</strong>
                    <span>ثبت‌نام، تشکیل پرونده یا کنسلی تا هر دو تأیید نهایی نمی‌شود.</span>
                  </div>
                  <Link to="/approvals">بررسی</Link>
                </div>
              )}
              {!data.sanjesh_alarm_total && !data.sanjesh?.incomplete && !(data.approvals.cases + data.approvals.cancellations) && !ns?.unread_urgent && !ns?.errors?.length && !data.no_university?.cases && !data.no_university?.no_staff && !data.problem_cases?.total && (
                <div className="alarm green"><Icon name="check" /><div className="txt"><strong>آلارم فعالی نیست.</strong></div></div>
              )}
            </section>

            <section className="card" aria-labelledby="chart-h">
              <div className="card-head"><h2 id="chart-h">ثبت‌نام ماهانه: امسال در برابر پارسال</h2><span className="muted" style={{ fontSize: 12 }}>پرونده‌های ساخته‌شده در هر ماه</span></div>
              {data.years ? <YearsLine years={data.years} thisYear={data.this_year} /> : <MonthlyChart data={data.monthly} />}
            </section>
          </div>

          <section className="card" aria-labelledby="news-h">
            <div className="card-head">
              <h2 id="news-h">اطلاعیه‌های سنجش</h2>
              <span className="muted" style={{ fontSize: 12 }}>{ns?.last_ok_at ? `به‌روز: ${faDateTime(ns.last_ok_at)}` : "هنوز بررسی نشده"}</span>
              <Link to="/news" style={{ fontWeight: 600 }}>همه‌ی اطلاعیه‌ها</Link>
            </div>
            {!ns ? <Loading /> : (ns.important.length || ns.latest.length) === 0 ? <Empty>هنوز اطلاعیه‌ای دریافت نشده.</Empty> : (
              <ul className="news-list">
                {(ns.important.length ? ns.important : ns.latest).slice(0, 5).map((i) => (
                  <li key={i.id} className={"news-row" + (i.read_at ? "" : " unread") + (i.urgent ? " urgent" : "")} style={{ padding: "10px 0" }}>
                    <span className="news-dot" aria-hidden="true" />
                    <div className="news-body">
                      <a className="news-title" href={i.url} target="_blank" rel="noreferrer">{i.title}</a>
                      <div className="news-tags">{(i.topics || []).slice(0, 3).map((t) => <span key={t} className={`badge ${t === "تمدید" ? "red" : t === "نتایج" ? "yellow" : "gray"}`}>{t}</span>)}<DueBadge item={i} /></div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <div className="grid-2">
            <section className="card" aria-labelledby="bars-h">
              <div className="card-head"><h2 id="bars-h">جذب امسال هر کارشناس</h2></div>
              <AdvisorBars advisors={data.advisors} />
            </section>
            <section className="card" aria-labelledby="team-h">
              <div className="card-head"><h2 id="team-h">عملکرد کارشناس‌ها</h2><span className="muted" style={{ fontSize: 12 }}>جذب و پیگیری جدا (D-64)</span></div>
              {data.advisors.length === 0 ? <Empty>هنوز داده‌ای نیست.</Empty> : (
                <div className="table-wrap">
                  <table className="data">
                    <thead><tr><th scope="col">کارشناس</th><th scope="col">جذب امسال</th><th scope="col">کل جذب</th><th scope="col">پیگیری (ستادی)</th><th scope="col">قبولی سنجش</th></tr></thead>
                    <tbody>
                      {data.advisors.map((a) => (
                        <tr key={a.user_id}>
                          <td style={{ fontWeight: 600 }}>{a.name}</td>
                          <td>{faNum(a.recruited_this_year)}</td>
                          <td>{faNum(a.recruited_total)}</td>
                          <td>{faNum(a.staff_active)}</td>
                          <td>{a.acceptance_rate == null ? <span className="muted">—</span> :
                            <span style={{ color: a.acceptance_rate >= 70 ? "var(--green)" : "var(--yellow-ink)", fontWeight: 700 }}>{faDigits(a.acceptance_rate)}٪</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="card" aria-labelledby="recent-h">
              <div className="card-head"><h2 id="recent-h">آخرین پرونده‌ها</h2><Link to="/cases" style={{ fontSize: 13, fontWeight: 600 }}>همه‌ی پرونده‌ها</Link></div>
              {data.recent_cases.length === 0 ? <Empty>هنوز پرونده‌ای ثبت نشده. <Link to="/register">اولین ثبت‌نام</Link></Empty> : (
                <div className="table-wrap">
                  <table className="data">
                    <thead><tr><th scope="col">نام</th><th scope="col">کد موسسه</th><th scope="col">مقطع</th><th scope="col">تأیید</th></tr></thead>
                    <tbody>
                      {data.recent_cases.map((c) => (
                        <tr key={c.id} data-st={c.status}>
                          <td><Link to={`/cases/${c.id}`} style={{ fontWeight: 600, textDecoration: "none" }}>{c.full_name}</Link></td>
                          <td className="ltr">{caseCode(c) || <span className="muted" style={{ fontFamily: "Vazirmatn" }}>بدون کد</span>}</td>
                          <td>{levelLabel(c.level)}{c.agency_name ? ` · ${c.agency_name}` : ""}</td>
                          <td><ApprovalBadge finance={c.finance_approval} manager={c.manager_approval} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </>
  );
}
