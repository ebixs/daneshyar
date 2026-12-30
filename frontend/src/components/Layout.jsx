import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import Icon from "./Icon.jsx";
import { ROLE_LABEL, can, hasRole, isReadOnly, useSession } from "../lib/session.jsx";
import { api } from "../lib/api.js";
import { faDigits } from "../lib/format.js";
import { APP_VERSION } from "../lib/version.js";
import { Modal, Field, ErrorBox } from "./ui.jsx";
import FileViewer from "./FileViewer.jsx";
import UserAvatar from "./UserAvatar.jsx";
import PermissionsTable from "./PermissionsTable.jsx";
import FeedbackModal from "./Feedback.jsx";
import QuickSearch from "./QuickSearch.jsx";
import TipLayer from "./TipLayer.jsx";
import { SKINS, applySkin, getSkin } from "../lib/skin.js";

const NAV = [
  { to: "/", label: "داشبورد", icon: "home", end: true },
  { to: "/sanjesh", label: "سنجش", icon: "clipboard", countKey: "sanjesh" },
  { to: "/cases", label: "پرونده‌ها", icon: "folder" },
  { to: "/register", label: "ثبت‌نام جدید", icon: "userPlus" },
  { to: "/withdrawals", label: "کنسلی / انصرافی", icon: "userX" },
  { to: "/dormant", label: "راکد", icon: "pause" },
  { to: "/graduates", label: "فارغ‌التحصیل‌ها", icon: "graduate" },
  { to: "/approvals", label: "صف تأیید", icon: "checkCircle", countKey: "approvals", countLabel: "مورد منتظر تأیید" },
  { to: "/news", label: "اطلاعیه‌های سنجش", icon: "bell", countKey: "news", countLabel: "اطلاعیه‌ی مهم خوانده‌نشده" },
  { to: "/reports", label: "گزارش و خروجی", icon: "chart" },
  { to: "/data-quality", label: "اصلاح داده", icon: "checkCircle", show: (u) => u.role !== "مالی" },
  { to: "/archive", label: "بایگانی و داده‌های قبلی", icon: "archive", show: (u) => can(u, "archive_view") },
  { to: "/wosool", label: "وصول مطالبات", icon: "wallet", show: (u) => can(u, "wosool") },
  { to: "/settings", label: "تنظیمات", icon: "settings", show: (u) => ["settings", "audit", "feedback_manage"].some((k) => can(u, k)), countKey: "feedback", countLabel: "گزارش اشکال کاربر در انتظار" },
  { to: "/help", label: "راهنمای کار با سامانه", icon: "help" },  // D-179: همه
  { to: "/guide", label: "راهنمای راه‌اندازی", icon: "help", show: (u) => u.role === "دسترسی_کل" },  // D-117: فقط دسترسی کل
  { to: "/daily-reports", label: "گزارش کار روزانه", icon: "file" },  // D-192: همه
  { to: "/exams", label: "سیستم امتحانات", icon: "exam" },  // D-206: همه (هر کس ردیف‌های خودش را می‌بیند)
];

function PasswordModal({ onClose }) {
  const [f, setF] = useState({ old_password: "", new_password: "", again: "" });
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);
  const save = async () => {
    if (f.new_password !== f.again) return setError(new Error("دو رمز جدید یکسان نیستند"));
    try {
      await api.post("/auth/change-password", { old_password: f.old_password, new_password: f.new_password });
      setDone(true);
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title="تغییر رمز عبور" onClose={onClose} actions={done ? <button className="btn primary" onClick={onClose}>بستن</button> : <>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={!f.old_password || f.new_password.length < 6}>ذخیره</button>
    </>}>
      {done ? <div className="alarm green">رمز عوض شد.</div> : <>
        <ErrorBox error={error} />
        <Field label="رمز فعلی"><input className="input ltr" type="password" value={f.old_password} onChange={(e) => setF({ ...f, old_password: e.target.value })} /></Field>
        <Field label="رمز جدید" hint="حداقل ۶ نویسه"><input className="input ltr" type="password" value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
        <Field label="تکرار رمز جدید"><input className="input ltr" type="password" value={f.again} onChange={(e) => setF({ ...f, again: e.target.value })} /></Field>
      </>}
    </Modal>
  );
}

export default function Layout() {
  const loc = useLocation();
  useEffect(() => { window.dispatchEvent(new Event("rd-route")); }, [loc.pathname]);
  const { user, logout, versionMismatch } = useSession();
  const [counts, setCounts] = useState({});
  const [pwModal, setPwModal] = useState(false);
  const [permModal, setPermModal] = useState(false);
  const [fbModal, setFbModal] = useState(false);
  const nav = NAV.filter((n) => !n.show || n.show(user));
  const [skin, setSkin] = useState(getSkin);
  // D-117: منوی جمع‌شونده تا جدول‌ها روی صفحه‌های کوچک‌تر جا شوند (در مرورگر هر کاربر به خاطر می‌ماند)
  const [collapsed, setCollapsed] = useState(() => {
    try { const v = localStorage.getItem("rd_nav_collapsed"); if (v !== null) return v === "1"; } catch { /* حافظه‌ی مرورگر در دسترس نیست */ }
    return window.innerWidth < 1500;
  });
  const toggleNav = () => setCollapsed((c) => { try { localStorage.setItem("rd_nav_collapsed", c ? "0" : "1"); } catch { /* — */ } return !c; });

  useEffect(() => {
    const loadDash = () => api.get("/dashboard/summary").then((d) => setCounts((c) => ({ ...c, sanjesh: d.sanjesh?.incomplete || 0, approvals: (d.approvals?.cases || 0) + (d.approvals?.cancellations || 0) }))).catch(() => {});
    loadDash();
    window.addEventListener("approvals-changed", loadDash);
    // D-82: شمارنده‌ی اطلاعیه‌های مهم؛ هر ۵ دقیقه و بعد از هر تغییر در صفحه‌ی اطلاعیه‌ها
    const loadNews = () => api.get("/news/summary").then((s) => setCounts((c) => ({ ...c, news: s.unread_important || 0, newsUrgent: s.unread_urgent || 0 }))).catch(() => {});
    loadNews();
    // D-116: گزارش‌های اشکال کاربران که هنوز رسیدگی نشده (فقط مدیر/دسترسی کل عدد دارد)
    const loadFb = () => api.get("/feedback/open-count").then((r) => setCounts((c) => ({ ...c, feedback: r.open || 0 }))).catch(() => {});
    loadFb();
    const t = setInterval(() => { loadNews(); loadFb(); }, 5 * 60 * 1000);
    window.addEventListener("news-changed", loadNews);
    return () => { clearInterval(t); window.removeEventListener("news-changed", loadNews); window.removeEventListener("approvals-changed", loadDash); };
  }, []);

  return (
    <div className={"shell" + (collapsed ? " collapsed" : "")}>
      <nav className="sidebar" aria-label="منوی اصلی">
        <button className="nav-toggle no-print" onClick={toggleNav} title={collapsed ? "باز کردن منو" : "جمع کردن منو (جای بیشتر برای جدول‌ها)"} aria-label={collapsed ? "باز کردن منو" : "جمع کردن منو"}>
          <Icon name={collapsed ? "chevronLeft" : "chevronRight"} size={18} />
        </button>
        <div className="brand">
          <img src="/logo.jpg" alt="لوگوی موسسه دانشیار" />
          <div><strong>دانشیار</strong><span>سامانه جامع موسسه</span></div>
        </div>
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} data-tip={collapsed ? n.label : undefined} data-tip-side="left" className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}>
            <Icon name={n.icon} /><span className="nav-label">{n.label}</span>
            {n.countKey && counts[n.countKey] > 0 && <span className="nav-count" aria-label={`${counts[n.countKey]} ${n.countLabel || "مورد ناقص"}`}>{faDigits(counts[n.countKey])}</span>}
          </NavLink>
        ))}
        <div className="sidebar-foot">
          <div className="user-chip" onClick={collapsed ? toggleNav : undefined} title={collapsed ? `${user.full_name} — باز کردن منو` : undefined}>
            <UserAvatar user={user} size={44} />
            <div><strong>{user.full_name}</strong><span>{ROLE_LABEL[user.role]} · {user.username}</span></div>
          </div>
          <div className="skin-switch" role="group" aria-label="حالت ظاهر">
            {SKINS.map((k) => (
              <button key={k.key} aria-pressed={skin === k.key} title={`حالت ${k.label}`} onClick={() => setSkin(applySkin(k.key))}>
                <Icon name={k.icon} size={15} /><span>{k.label}</span>
              </button>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn sm" style={{ flex: 1 }} onClick={() => setPwModal(true)}>تغییر رمز</button>
            <button className="btn sm danger" style={{ flex: 1 }} onClick={logout}>خروج</button>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn sm outline" style={{ flex: 1 }} onClick={() => setPermModal(true)}>دسترسی‌های من</button>
            <button className="btn sm primary" style={{ flex: 1 }} onClick={() => setFbModal(true)} title="اشکال دیدید یا پیشنهادی دارید؟">گزارش اشکال</button>
          </div>
          {/* D-125: در منوی جمع‌شده هم «گزارش اشکال» و «خروج» در دسترس باشند */}
          <div className="collapsed-only">
            <button className="btn sm primary" onClick={() => setFbModal(true)} title="گزارش اشکال / پیشنهاد" aria-label="گزارش اشکال"><Icon name="help" size={16} /></button>
            <button className="btn sm danger" onClick={logout} title="خروج" aria-label="خروج"><Icon name="x" size={16} /></button>
          </div>
          <span>توسعه‌دهنده: مهندس ابراهیم سلیمی · نسخه‌ی {faDigits(APP_VERSION)}</span>
        </div>
      </nav>
      <main className="main">
        {isReadOnly(user) && <div className="alarm blue no-print" role="status" style={{ fontSize: 13, marginBottom: 12 }}>
          <Icon name="eye" size={15} /><span>حالت <strong>فقط خواندنی</strong> (مهندس ناظر): همه‌ی بخش‌ها را می‌بینید و فایل‌ها را دانلود می‌کنید، ولی هیچ تغییری ثبت نمی‌شود.</span></div>}
        {versionMismatch && (
          <div className="alarm red" role="alert">
            <Icon name="warn" />
            <div className="txt"><strong>Backend با نسخه‌ی صفحه یکی نیست (Backend: {versionMismatch} · صفحه: {APP_VERSION})</strong>
              <span>تغییرات تازه کامل اعمال نشده؛ هر دو پنجره‌ی ترمینال را ببندید و با «start» دوباره اجرا کنید (یا در هر دو Ctrl+C و دوباره اجرا).</span></div>
          </div>
        )}
        <QuickSearch />
        <Outlet />
        <FileViewer />
      </main>
      <TipLayer />
      {pwModal && <PasswordModal onClose={() => setPwModal(false)} />}
      {fbModal && <FeedbackModal onClose={() => setFbModal(false)} />}
      {permModal && (
        <Modal title={`دسترسی‌های ${user.full_name} (${ROLE_LABEL[user.role]})`} onClose={() => setPermModal(false)}
          actions={<button className="btn primary" onClick={() => setPermModal(false)}>بستن</button>}>
          <p className="muted" style={{ margin: 0 }}>هر کاری بیرون از این فهرست را سامانه اجازه نمی‌دهد. برای تغییر نقش با «دسترسی کل» هماهنگ کنید.</p>
          <PermissionsTable onlyMine />
        </Modal>
      )}
    </div>
  );
}
