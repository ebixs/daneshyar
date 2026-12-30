import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import UserAvatar from "../components/UserAvatar.jsx";
import { resetUniversities } from "../components/UniversitySelect.jsx";
import Icon from "../components/Icon.jsx";
import PermissionsTable from "../components/PermissionsTable.jsx";
import { FeedbackImage } from "../components/Feedback.jsx";
import DatePicker from "../components/DatePicker.jsx";
import { Empty, ErrorBox, Field, Loading, Modal } from "../components/ui.jsx";
import { api, tokenStore } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { ROLE_LABEL, can, hasRole, useSession } from "../lib/session.jsx";
import { LEVELS, faDateTime, faDigits, faNum } from "../lib/format.js";

// تنظیمات (D-84): کاربران (فقط دسترسی کل)، نمایندگی‌ها، فهرست مدارک، گزارش فعالیت، پشتیبان

function UsersTab() {
  const { reloadUsers, refreshMe, user: me } = useSession();
  const users = useApi(() => api.get("/users"), []);
  const unis = useApi(() => api.get("/universities"), []); // D-128: کارشناس ستادیِ کدام دانشگاه‌ها
  const [modal, setModal] = useState(null);
  const [error, setError] = useState(null);
  const done = () => { setModal(null); users.reload(); reloadUsers(); };
  const toggle = async (u) => {
    try {
      await api.put(`/users/${u.id}`, { active: !u.active });
      done();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <section className="card">
      <div className="card-head"><h2>کاربران</h2><button className="btn primary sm" onClick={() => setModal({ type: "new" })}><Icon name="plus" size={16} />کاربر جدید</button></div>
      <p className="muted" style={{ margin: 0 }}>نقش‌ها: <strong>کارشناس</strong> فقط دانشجوها و دانش‌آموزهای خودش را می‌بیند و تغییر می‌دهد؛ کارشناسی که در «دانشگاه‌ها» کارشناس ستادیِ دانشگاهی شده، همه‌ی دانشجوهای آن دانشگاه را هم (ویرایش، سنجش، مدارک، عوض کردن کارشناس جذب) · <strong>مالی</strong> قرارداد و تأیید مالی · <strong>مدیر</strong> همه‌ی پرونده‌ها، تأیید مدیر و تنظیمات · <strong>دسترسی کل</strong> همه‌چیز + کاربران و پشتیبان.</p>
      <ErrorBox error={error || users.error} />
      {users.loading && !users.data ? <Loading /> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>نام</th><th>نام کاربری</th><th>نقش</th><th>کارشناس ستادیِ دانشگاه‌های</th><th>وضعیت</th><th></th></tr></thead>
          <tbody>{(users.data || []).map((u) => (
            <tr key={u.id}>
              <td><span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}><UserAvatar user={u} size={32} />{u.full_name}</span>{u.id === me.id && <span className="badge blue" style={{ marginInlineStart: 6 }}>شما</span>}{u.is_owner && <span className="badge yellow" style={{ marginInlineStart: 6 }}>مالک سامانه</span>}</td>
              <td className="ltr">{u.username}</td><td>{ROLE_LABEL[u.role]}</td>
              <td style={{ fontSize: 12, maxWidth: 260, whiteSpace: "normal" }}>{(unis.data || []).filter((x) => [x.staff_officer_id, x.staff_officer2_id, x.staff_officer3_id].includes(u.id)).map((x) => x.name).join("، ") || <span className="muted">—</span>}</td>
              <td>{u.active ? <span className="badge green">فعال</span> : <span className="badge gray">غیرفعال</span>}</td>
              <td style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                <button className="btn sm" onClick={() => setModal({ type: "edit", u })}>ویرایش</button>
                <button className="btn sm" onClick={() => setModal({ type: "pw", u })}>رمز تازه</button>
                {!u.is_owner && <button className="btn sm" onClick={() => toggle(u)}>{u.active ? "غیرفعال کن" : "فعال کن"}</button>}
                {u.id !== me.id && !u.is_owner && <button className="btn sm danger" onClick={() => setModal({ type: "del", u })}>حذف</button>}
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {modal?.type === "new" && <UserModal all={users.data || []} onEditInstead={(u, f) => setModal({ type: "edit", u, preset: f })} onClose={() => { setModal(null); users.reload(); }} onDone={done} />}
      {modal?.type === "edit" && <UserModal u={modal.u} preset={modal.preset} onPhoto={() => { users.reload(); refreshMe(); }} onClose={() => { setModal(null); users.reload(); }} onDone={done} />}
      {modal?.type === "pw" && <PasswordResetModal u={modal.u} onClose={() => setModal(null)} />}
      {modal?.type === "del" && <DeleteUserModal u={modal.u} onClose={() => setModal(null)} onDone={done} />}
    </section>
  );
}

// D-97: کارشناس‌هایی که از اکسل آمده‌اند (مثل «کارشناس ۱») از قبل کاربرند؛ به‌جای کاربر تازه همان را ویرایش کنید
const nameKey = (s) => String(s || "").replace(/^(خانم|آقای|آقا)\s+/, "").replace(/[\s\u200c]/g, "").replace(/ي/g, "ی").replace(/ك/g, "ک");
function similarUser(all, fullName) {
  const k = nameKey(fullName);
  if (k.length < 3) return null;
  return all.find((x) => { const xk = nameKey(x.full_name); return xk.length >= 3 && (k.endsWith(xk) || xk.endsWith(k)); }) || null;
}

// D-103: عکس کاربر در ویرایش؛ همان‌جا ذخیره می‌شود و در منوی کناری خودِ کاربر دیده می‌شود
function UserPhoto({ u, onChanged }) {
  const [cur, setCur] = useState(u);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const send = async (file) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const x = await api.upload(`/users/${u.id}/photo`, fd);
      setCur(x);
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    try { setCur(await api.del(`/users/${u.id}/photo`)); onChanged(); } catch (e) { setError(e); }
  };
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
      <UserAvatar user={cur} size={72} />
      <label className="btn sm outline" style={{ cursor: "pointer" }}>
        <Icon name="upload" size={15} />{busy ? "در حال بارگذاری…" : cur.photo_v ? "عوض کردن عکس" : "بارگذاری عکس"}
        <input type="file" className="sr-only" accept="image/*" onChange={(e) => { send(e.target.files[0]); e.target.value = ""; }} />
      </label>
      {!!cur.photo_v && <button type="button" className="btn sm" onClick={remove}>برداشتن عکس</button>}
      <span className="muted" style={{ fontSize: 12 }}>عکس در منوی کناری همین کاربر و فهرست کاربران دیده می‌شود.</span>
      <ErrorBox error={error} />
    </div>
  );
}

// D-117: دسترسی‌های هر کاربر جدا از نقش (فقط دسترسی کل می‌بیند و تغییر می‌دهد)
function PermEditor({ role, value, onChange }) {
  const defs = useApi(() => api.get("/users/permission-defs"), []);
  if (role === "دسترسی_کل") return <div className="alarm blue" style={{ fontSize: 13 }}><span>«دسترسی کل» همه‌ی دسترسی‌ها را دارد.</span></div>;
  if (role === "مهندس_ناظر") return <div className="alarm blue" style={{ fontSize: 13 }}><span>«مهندس ناظر» به اندازه‌ی «مدیر» می‌بیند (نه دسترسی کل)؛ هیچ تغییری نمی‌تواند بدهد (D-186).</span></div>;
  if (!defs.data) return defs.error ? <ErrorBox error={defs.error} /> : <Loading />;
  return (
    <fieldset style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, display: "flex", flexDirection: "column", gap: 6 }}>
      <legend style={{ fontWeight: 800, padding: "0 6px" }}>دسترسی‌های این کاربر</legend>
      <span className="muted" style={{ fontSize: 12 }}>تیک پیش‌فرض از نقش می‌آید؛ هر کدام را برای همین کاربر روشن یا خاموش کنید. «تغییر‌یافته» یعنی با نقش فرق دارد.</span>
      {defs.data.map((d) => {
        const def = !!d.defaults[role];
        const on = value[d.key] ?? def;
        return (
          <label key={d.key} className="check" style={{ margin: 0, display: "flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={on} onChange={(e) => onChange({ ...value, [d.key]: e.target.checked })} />
            <span style={{ flex: 1 }}>{d.label}</span>
            {on !== def && <span className="badge yellow" style={{ fontSize: 11 }}>تغییر‌یافته</span>}
          </label>
        );
      })}
      {Object.keys(value).length > 0 && <button type="button" className="btn sm outline" style={{ alignSelf: "flex-start" }} onClick={() => onChange({})}>برگشت به پیش‌فرض نقش</button>}
    </fieldset>
  );
}

function UserModal({ u, preset, all = [], onEditInstead, onClose, onDone, onPhoto }) {
  const [f, setF] = useState(u ? { full_name: u.full_name, username: u.username, role: u.role, password: "", ...(preset || {}) }
    : { full_name: "", username: "", role: "کارشناس", password: "" });
  const [perm, setPerm] = useState(u?.permissions || {});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const twin = !u ? similarUser(all, f.full_name) : null;
  const save = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (u) {
        const body = { full_name: f.full_name.trim(), username: f.username.trim(), role: f.role, permissions: perm };
        if (f.password) body.password = f.password;
        await api.put(`/users/${u.id}`, body);
      } else await api.post("/users", { ...f, full_name: f.full_name.trim(), username: f.username.trim() });
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal title={u ? `ویرایش ${u.full_name}` : "کاربر جدید"} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy || !f.full_name || !f.username || (!u && f.password.length < 6) || (u && f.password && f.password.length < 6)}>{busy ? "در حال ذخیره…" : "ذخیره"}</button>
    </>}>
      <ErrorBox error={error} />
      {twin && (
        <div className="alarm yellow" style={{ flexDirection: "column", alignItems: "flex-start", gap: 6 }}>
          <span>کاربر «<strong>{twin.full_name}</strong>» ({twin.username}{twin.active ? "" : "، غیرفعال"}) از قبل هست — احتمالاً همان کارشناسی که از اکسل آمده و پرونده‌ها به نام اوست.</span>
          <span>اگر همان شخص است، کاربر تازه نسازید؛ همان را ویرایش کنید (نام کامل، نام کاربری و رمز) تا پرونده‌هایش به او بماند.</span>
          <button type="button" className="btn sm primary" onClick={() => onEditInstead(twin, { full_name: f.full_name, ...(f.username ? { username: f.username } : {}), ...(f.password ? { password: f.password } : {}), role: twin.role })}>ویرایش «{twin.full_name}» به‌جای کاربر تازه</button>
        </div>
      )}
      {u && <UserPhoto u={u} onChanged={onPhoto} />}
      <div className="form-grid">
        <Field label="نام کامل"><input className="input" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="نام کاربری" hint="طبق D-66 نام خودِ فرد"><input className="input ltr" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
        <Field label="نقش"><select className="select" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        {!u && <Field label="رمز اولیه" hint="حداقل ۶ نویسه؛ فرد بعد از ورود از «تغییر رمز» عوضش کند"><input className="input ltr" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>}
        {u && <Field label="رمز تازه (اختیاری)" hint="خالی بماند یعنی رمز عوض نمی‌شود؛ برای کاربرهای آمده از اکسل حتماً بگذارید"><input className="input ltr" type="password" value={f.password || ""} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>}
      </div>
      {u && <PermEditor role={f.role} value={perm} onChange={setPerm} />}
    </Modal>
  );
}

// D-93: حذف کاربر — ستادی از پرونده‌ها برداشته می‌شود؛ کارشناس جذب و فعالیت‌ها با نامش می‌ماند
function DeleteUserModal({ u, onClose, onDone }) {
  const usage = useApi(() => api.get(`/users/${u.id}/usage`), [u.id]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.del(`/users/${u.id}`));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const x = usage.data;
  return (
    <Modal title={`حذف ${u.full_name}`} onClose={result ? onDone : onClose} actions={result ? <button className="btn primary" onClick={onDone}>بستن</button> : <>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn danger" onClick={run} disabled={busy || !x}>{busy ? "در حال حذف…" : "حذف کاربر"}</button>
    </>}>
      <ErrorBox error={error || usage.error} />
      {result ? (
        <div className="alarm green" style={{ flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
          <strong>{u.full_name} حذف شد.</strong>
          {result.staff_cases_cleared > 0 && <span><a href="/cases?nostaff=1">فهرست پرونده‌های بدون کارشناس ستادی</a> — از {faNum(result.staff_cases_cleared)} پرونده به‌عنوان کارشناس ستادی برداشته شد؛ در «پرونده‌ها» تیک «بدون کارشناس ستادی» را بزنید و برای هر پرونده فرد دیگری را تعیین کنید.</span>}
          {result.kept_history ? <span>نامش به‌عنوان کارشناس جذب و در گزارش فعالیت‌ها می‌ماند.</span> : <span>هیچ سابقه‌ای نداشت و کامل پاک شد.</span>}
        </div>
      ) : !x ? <Loading /> : (
        <>
          <ul style={{ margin: 0, paddingInlineStart: 20, lineHeight: 2 }}>
            <li>کارشناس ستادیِ <strong>{faNum(x.staff_cases)}</strong> پرونده است → از این پرونده‌ها <strong>برداشته می‌شود</strong> تا فرد دیگری را تعیین کنید.</li>
            <li>کارشناس جذبِ <strong>{faNum(x.advisor_cases)}</strong> پرونده و <strong>{faNum(x.sanjesh_entries)}</strong> ردیف سنجش است → <strong>با همین نام می‌ماند</strong>.</li>
            <li><strong>{faNum(x.activities)}</strong> فعالیت ثبت‌شده → در گزارش فعالیت با نامش <strong>می‌ماند</strong>.</li>
            <li>دیگر نمی‌تواند وارد شود، در فهرست کاربران و انتخاب کارشناس دیده نمی‌شود و نام کاربری «{u.username}» برای فرد دیگری آزاد می‌شود.</li>
          </ul>
          <p className="muted" style={{ margin: 0 }}>اگر فقط موقتاً کار نمی‌کند، به‌جای حذف «غیرفعال کن» را بزنید.</p>
        </>
      )}
    </Modal>
  );
}

function PasswordResetModal({ u, onClose }) {
  const [pw, setPw] = useState("");
  const [error, setError] = useState(null);
  const [ok, setOk] = useState(false);
  const save = async () => {
    try {
      await api.post(`/users/${u.id}/set-password`, { new_password: pw });
      setOk(true);
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title={`رمز تازه برای ${u.full_name}`} onClose={onClose} actions={ok ? <button className="btn primary" onClick={onClose}>بستن</button> : <>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={pw.length < 6}>ذخیره</button>
    </>}>
      {ok ? <div className="alarm green">رمز عوض شد. آن را به خودِ فرد بگویید تا بعد از ورود از «تغییر رمز» عوضش کند.</div> : <>
        <ErrorBox error={error} />
        <Field label="رمز موقت"><input className="input ltr" type="text" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
      </>}
    </Modal>
  );
}

// D-110: دانشگاه‌های طرف قرارداد — دیدن برای همه، تغییر فقط مدیر و دسترسی کل
const UNI_SYSTEMS = [["", "هر دو / نامشخص"], ["علمی‌کاربردی", "علمی‌کاربردی"], ["غیرانتفاعی", "غیرانتفاعی"]];
// D-138: تا سه کارشناس ستادی برای هر دانشگاه
const STAFF_SLOTS = [["staff_officer_id", "کارشناس ستادی"], ["staff_officer2_id", "کارشناس ستادی دوم"], ["staff_officer3_id", "کارشناس ستادی سوم"]];
function UniversitiesTab() {
  const { user } = useSession();
  const admin = can(user, "settings");
  const { users } = useSession();
  const list = useApi(() => api.get("/universities"), []);
  const sug = useApi(() => (admin ? api.get("/universities/suggestions") : Promise.resolve([])), [admin]);
  const [f, setF] = useState({ name: "", education_system: "", city: "" });
  const [edit, setEdit] = useState(null);
  const [error, setError] = useState(null);
  const reload = () => { resetUniversities(); list.reload(); sug.reload(); };
  const run = async (fn) => {
    setError(null);
    try { await fn(); reload(); } catch (e) { setError(e); }
  };
  const add = (body) => run(async () => { await api.post("/universities", body); setF({ name: "", education_system: "", city: "" }); });
  return (
    <section className="card">
      <div className="card-head"><h2>دانشگاه‌های طرف قرارداد</h2><span className="badge blue">{faNum((list.data || []).filter((u) => u.active && !u.is_schools).length)} فعال</span></div>
      <p className="muted" style={{ margin: 0 }}>در سنجش، پرونده و دوره‌ی خدمت فقط همین دانشگاه‌ها قابل انتخاب‌اند. افزودن، ویرایش و حذف فقط برای مدیر و دسترسی کل است؛ با حذف یا غیرفعال کردن، نام دانشگاه روی پرونده‌های قبلی می‌ماند. اگر نامی را اصلاح کنید، روی همه‌ی پرونده‌ها و ردیف‌های قبلی هم اصلاح می‌شود. <strong>نظام آموزشی هر دانشگاه را حتماً تعیین کنید:</strong> با ذخیره، نظام پرونده‌ها و ردیف‌های سنجشیِ این دانشگاه که خالی مانده (مثلاً چون اکسل ستون نظام نداشت) خودکار پر می‌شود. <strong>کارشناس ستادی:</strong> با «ویرایش» برای هر دانشگاه کارشناسی را انتخاب کنید؛ همه‌ی دانشجوها و داوطلب‌های آن دانشگاه خودکار به او سپرده می‌شوند (و دانشجوی تازه‌ای که این دانشگاه را بگیرد هم). هر دانشگاه می‌تواند تا سه کارشناس ستادی داشته باشد؛ دومی و سومی اختیاری‌اند و همان دسترسیِ کارشناس ستادی را به دانشجوهای آن دانشگاه دارند.</p>
      <p className="muted" style={{ margin: 0 }}><strong>مدارس:</strong> ردیف «مدارس» برای همه‌ی پرونده‌های دیپلم و مهارت است؛ تا سه کارشناس ستادی برایش انتخاب کنید تا این دانش‌آموزها به آن‌ها سپرده شوند. نام آن ثابت است و حذف نمی‌شود.</p>
      <ErrorBox error={error || list.error} />
      {admin && (
        <div style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
          <Field label="نام دانشگاه / واحد"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="مثلاً برج آوران" /></Field>
          <Field label="نظام آموزشی"><select className="select" value={f.education_system} onChange={(e) => setF({ ...f, education_system: e.target.value })}>
            {UNI_SYSTEMS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="شهر (اختیاری)"><input className="input" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} /></Field>
          <button className="btn primary" disabled={f.name.trim().length < 2} onClick={() => add(f)}><Icon name="plus" size={16} />افزودن</button>
        </div>
      )}
      {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty>هنوز دانشگاهی تعریف نشده.</Empty> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>نام</th><th>نظام آموزشی</th><th>شهر</th><th>کارشناس ستادی</th><th>کارشناس ستادی دوم</th><th>کارشناس ستادی سوم</th><th>پرونده / ردیف</th><th>وضعیت</th>{admin && <th><span className="sr-only">کارها</span></th>}</tr></thead>
          <tbody>{list.data.map((u) => edit?.id === u.id ? (
            <tr key={u.id}>
              {u.is_schools ? <><td style={{ fontWeight: 600 }}>{u.name} <span className="badge blue">دیپلم و مهارت</span></td><td>—</td><td>—</td></> : <>
              <td><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></td>
              <td><select className="select" value={edit.education_system} onChange={(e) => setEdit({ ...edit, education_system: e.target.value })}>{UNI_SYSTEMS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
              <td><input className="input" value={edit.city || ""} onChange={(e) => setEdit({ ...edit, city: e.target.value })} /></td></>}
              {/* D-138: تا سه کارشناس ستادی؛ کسی که در یک ستون انتخاب شده در ستون‌های دیگر نمی‌آید */}
              {STAFF_SLOTS.map(([key, label]) => (
                <td key={key}><select className="select" aria-label={`انتخاب ${label}`} value={edit[key] || ""} onChange={(e) => setEdit({ ...edit, [key]: Number(e.target.value) || null })}>
                  <option value="">— خالی —</option>
                  {users.filter((x) => ((x.role === "کارشناس" && x.active !== false) || x.id === edit[key])
                    && !STAFF_SLOTS.some(([k]) => k !== key && edit[k] === x.id)).map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
                </select></td>
              ))}
              <td>{faNum(u.used)}</td><td />
              <td style={{ display: "flex", gap: 6 }}>
                <button className="btn sm primary" onClick={() => run(async () => { await api.put(`/universities/${u.id}`, edit); setEdit(null); })}>ذخیره</button>
                <button className="btn sm" onClick={() => setEdit(null)}>انصراف</button>
              </td>
            </tr>
          ) : (
            <tr key={u.id}>
              <td style={{ fontWeight: 600 }}>{u.name}{u.is_schools && <span className="badge blue" style={{ marginInlineStart: 6 }}>دیپلم و مهارت</span>}</td><td>{u.education_system || "—"}</td><td>{u.city || "—"}</td>
              <td>{u.staff_officer_name || <span className="muted">تعیین نشده</span>}</td>
              <td>{u.staff_officer2_name || <span className="muted">—</span>}</td>
              <td>{u.staff_officer3_name || <span className="muted">—</span>}</td><td>{faNum(u.used)}</td>
              <td>{u.active ? <span className="badge green">فعال</span> : <span className="badge gray">غیرفعال</span>}</td>
              {admin && <td style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                <button className="btn sm" onClick={() => setEdit({ ...u })}>ویرایش</button>
                {!u.is_schools && <>
                <button className="btn sm" onClick={() => run(() => api.put(`/universities/${u.id}`, { ...u, active: !u.active }))}>{u.active ? "غیرفعال کن" : "فعال کن"}</button>
                <button className="btn sm danger" onClick={() => run(() => api.del(`/universities/${u.id}`))}>حذف</button></>}
              </td>}
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {admin && sug.data?.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <strong style={{ fontSize: 14 }}>دانشگاه‌هایی که در داده‌ها (اکسل، سنجش، پرونده‌ها) هست ولی هنوز در فهرست نیست</strong>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {sug.data.map((x) => (
              <button key={x.name} className="btn sm outline" onClick={() => add({ name: x.name, education_system: "" })} title="افزودن به فهرست">
                <Icon name="plus" size={14} />{x.name} <span className="muted">({faNum(x.count)})</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

function AgenciesTab() {
  const ag = useApi(() => api.get("/agencies"), []);
  const [f, setF] = useState({ code: "", name: "" });
  const [error, setError] = useState(null);
  const add = async () => {
    try {
      await api.post("/agencies", f);
      setF({ code: "", name: "" });
      ag.reload();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <section className="card">
      <h2>نمایندگی‌ها</h2>
      <p className="muted" style={{ margin: 0 }}>کد دورقمی نمایندگی (۰۱ تا ۹۹) داخل کد موسسه‌ی پرونده‌ها می‌آید؛ برای همین کد و حذف فقط تا وقتی نمایندگی پرونده‌ای ندارد ممکن است. نام همیشه قابل اصلاح است. فقط مدیر و دسترسی کل.</p>
      <ErrorBox error={error || ag.error} />
      {!ag.data?.length ? <Empty>هنوز نمایندگی‌ای تعریف نشده.</Empty> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>کد</th><th>نام</th><th>پرونده‌ها</th><th></th></tr></thead>
          <tbody>{ag.data.map((a) => <AgencyRow key={a.id} a={a} onSaved={ag.reload} setError={setError} />)}</tbody>
        </table></div>
      )}
      <div className="form-grid">
        <Field label="کد دورقمی"><input className="input num" maxLength={2} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/\D/g, "") })} placeholder="05" /></Field>
        <Field label="نام نمایندگی"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="تهران" /></Field>
      </div>
      <button className="btn outline" style={{ alignSelf: "flex-start" }} disabled={f.code.length !== 2 || f.name.length < 2} onClick={add}>+ افزودن نمایندگی</button>
    </section>
  );
}

function AgencyRow({ a, onSaved, setError }) {
  const { user } = useSession();
  const admin = can(user, "settings");
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ name: a.name, code: a.code });
  const [busy, setBusy] = useState(false);
  const locked = a.cases_count > 0;
  const save = async () => {
    setBusy(true);
    try {
      await api.patch(`/agencies/${a.id}`, { name: f.name.trim(), ...(locked ? {} : { code: f.code }) });
      setEdit(false);
      onSaved();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const del = async () => {
    if (!window.confirm(`نمایندگی «${a.name}» (کد ${a.code}) حذف شود؟`)) return;
    try {
      await api.del(`/agencies/${a.id}`);
      onSaved();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <tr>
      <td className="ltr">{faDigits(a.code)}</td>
      <td>{a.name}</td>
      <td>{faNum(a.cases_count || 0)} پرونده</td>
      <td style={{ whiteSpace: "nowrap" }}>
        {admin && <button className="btn sm" onClick={() => { setF({ name: a.name, code: a.code }); setEdit(true); }}>ویرایش</button>}{" "}
        {admin && <button className="btn sm danger outline" disabled={locked} title={locked ? "نمایندگی‌ای که پرونده دارد حذف نمی‌شود (کد پرونده‌ها به آن وابسته است)" : ""} onClick={del}>حذف</button>}
        {edit && (
          <Modal title={`ویرایش نمایندگی ${a.name}`} onClose={() => setEdit(false)} actions={<>
            <button className="btn" onClick={() => setEdit(false)}>انصراف</button>
            <button className="btn primary" disabled={busy || f.name.trim().length < 2 || f.code.length !== 2} onClick={save}>ذخیره</button>
          </>}>
            <div className="form-grid">
              <Field label="نام نمایندگی"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label="کد دورقمی" hint={locked ? `کد در کد موسسه‌ی ${faNum(a.cases_count)} پرونده آمده و عوض نمی‌شود` : "تا وقتی پرونده‌ای ندارد قابل تغییر است"}>
                <input className="input num" maxLength={2} disabled={locked} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/\D/g, "") })} /></Field>
            </div>
          </Modal>
        )}
      </td>
    </tr>
  );
}

function DocTypesTab() {
  const types = useApi(() => api.get("/document-types", { include_inactive: true }), []);
  const [f, setF] = useState({ name: "", gender: "", levels: [], personal: false });
  const [error, setError] = useState(null);
  const add = async () => {
    try {
      await api.post("/document-types", { name: f.name, gender: f.gender || null, levels: f.levels.length ? f.levels : null, personal: f.personal });
      setF({ name: "", gender: "", levels: [], personal: false });
      types.reload();
    } catch (e) {
      setError(e);
    }
  };
  const toggle = async (t, field = "active") => {
    try {
      await api.patch(`/document-types/${t.id}`, { [field]: !t[field] });
      types.reload();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <section className="card">
      <h2>فهرست مدارک لازم</h2>
      <p className="muted" style={{ margin: 0 }}>برای هر پرونده‌ی تازه، از روی همین فهرست چک‌لیست «ناقص» ساخته می‌شود (D-75). برای پرونده‌های قبلی، در تب مدارک پرونده «افزودن مدارک تازه‌تعریف‌شده» را بزنید.</p>
      <p className="muted" style={{ margin: 0 }}>مدرک «شخصی» (مثل کارت ملی) یک بار بارگذاری می‌شود و در همه‌ی پرونده‌های همان کد ملی، حتی پرونده‌ی تازه، خودکار هست (D-168). مدرک «مال پرونده» (مثل مدرک تحصیلی) برای هر پرونده جدا خواسته می‌شود.</p>
      <ErrorBox error={error || types.error} />
      <div className="table-wrap"><table className="data">
        <thead><tr><th>مدرک</th><th>مقاطع</th><th>جنسیت</th><th>مشترک</th><th>وضعیت</th><th></th></tr></thead>
        <tbody>{(types.data || []).map((t) => (
          <tr key={t.id}><td>{t.name}</td><td>{t.levels?.length ? t.levels.map((l) => LEVELS[l]).join("، ") : "همه"}</td><td>{t.gender || "همه"}</td>
            <td><button className="btn sm" onClick={() => toggle(t, "personal")} title="کلیک: عوض کردن">{t.personal ? "شخصی (همه‌ی پرونده‌ها)" : "مال همین پرونده"}</button></td>
            <td>{t.active ? <span className="badge green">فعال</span> : <span className="badge gray">غیرفعال</span>}</td>
            <td><button className="btn sm" onClick={() => toggle(t)}>{t.active ? "غیرفعال کن" : "فعال کن"}</button></td></tr>
        ))}</tbody>
      </table></div>
      <div className="form-grid">
        <Field label="نام مدرک"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="مثلاً گواهی سلامت" /></Field>
        <Field label="فقط برای"><select className="select" value={f.gender} onChange={(e) => setF({ ...f, gender: e.target.value })}><option value="">همه</option><option>مرد</option><option>زن</option></select></Field>
      </div>
      <label className="check"><input type="checkbox" checked={f.personal} onChange={(e) => setF({ ...f, personal: e.target.checked })} />شخصی است (یک بار برای همه‌ی پرونده‌های این نفر)</label>
      <fieldset style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 12, display: "flex", flexWrap: "wrap", gap: 12 }}>
        <legend style={{ padding: "0 6px", fontWeight: 700 }}>مقاطع (هیچ‌کدام = همه)</legend>
        {Object.entries(LEVELS).map(([k, v]) => (
          <label key={k} className="check"><input type="checkbox" checked={f.levels.includes(k)} onChange={(e) => setF({ ...f, levels: e.target.checked ? [...f.levels, k] : f.levels.filter((x) => x !== k) })} />{v}</label>
        ))}
      </fieldset>
      <button className="btn outline" style={{ alignSelf: "flex-start" }} disabled={f.name.trim().length < 2} onClick={add}>+ افزودن مدرک</button>
    </section>
  );
}

// D-116: گزارش‌های اشکال / پیشنهاد کاربران — پاسخ و «رسیدگی شد»
function FeedbackTab({ onChange }) {
  const [status, setStatus] = useState("OPEN");
  const list = useApi(() => api.get("/feedback", status ? { status } : {}), [status]);
  const [reply, setReply] = useState({});
  const [error, setError] = useState(null);
  const resolve = async (r, done) => {
    try {
      await api.post(`/feedback/${r.id}/resolve`, { reply: reply[r.id] ?? r.reply ?? "", done });
      list.reload();
      onChange?.();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <section className="card">
      <div className="card-head"><h2 style={{ margin: 0 }}>گزارش‌های اشکال و پیشنهاد کاربران</h2>
        <select className="select" style={{ width: "auto" }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="OPEN">در انتظار رسیدگی</option><option value="DONE">رسیدگی‌شده</option><option value="">همه</option>
        </select></div>
      <p className="muted" style={{ margin: 0 }}>هر کاربر از دکمه‌ی «گزارش اشکال» پایین منو می‌فرستد؛ صفحه‌ای که در آن بوده خودکار ثبت می‌شود. پاسخ شما را خودش در همان‌جا می‌بیند.</p>
      <ErrorBox error={error || list.error} />
      {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty>گزارشی نیست.</Empty> : list.data.map((r) => (
        <div key={r.id} className="card" style={{ padding: 14, gap: 8, boxShadow: "none" }}>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span className={`badge ${r.kind === "اشکال" ? "red" : r.kind === "پیشنهاد" ? "blue" : ""}`}>{r.kind}</span>
            <strong>{r.user}</strong>
            <span className="muted" style={{ fontSize: 12 }}>{faDateTime(r.created_at)}</span>
            {r.page && <a className="ltr" style={{ fontSize: 12 }} href={r.page}>{decodeURI(r.page)}</a>}
            <span className={`badge ${r.status === "DONE" ? "green" : "yellow"}`} style={{ marginInlineStart: "auto" }}>{r.status === "DONE" ? `رسیدگی شد · ${r.done_by || ""}` : "در انتظار"}</span>
          </div>
          <span style={{ whiteSpace: "pre-wrap" }}>{r.text}</span>
          {r.has_image && <FeedbackImage id={r.id} />}
          <div style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
            <label className="field" style={{ flex: "1 1 300px", margin: 0 }}>پاسخ به {r.user}
              <input className="input" value={reply[r.id] ?? r.reply ?? ""} onChange={(e) => setReply({ ...reply, [r.id]: e.target.value })} placeholder="مثلاً: درست شد، سامانه را به‌روز کنید" /></label>
            {r.status === "DONE"
              ? <button className="btn sm" onClick={() => resolve(r, false)}>باز کردن دوباره</button>
              : <button className="btn sm primary" onClick={() => resolve(r, true)}>ثبت پاسخ و رسیدگی شد</button>}
          </div>
        </div>
      ))}
    </section>
  );
}

function AuditTab() {
  const users = useApi(() => api.get("/users"), []);
  const [flt, setFlt] = useState({ user_id: "", action: "", date_from: "", date_to: "", page: 1 });
  const [error, setError] = useState(null);
  const log = useApi(() => api.get("/audit", flt), [flt.user_id, flt.action, flt.date_from, flt.date_to, flt.page]);
  const pages = Math.max(1, Math.ceil((log.data?.total || 0) / 50));
  const set = (k, v) => setFlt({ ...flt, [k]: v, page: 1 });
  const detail = (d) => (!d ? "" : typeof d !== "object" ? String(d)
    : Object.entries(d).filter(([, v]) => v !== null && v !== "" && typeof v !== "object").map(([k, v]) => `${k}: ${v}`).join(" · "));
  return (
    <section className="card">
      <div className="card-head"><h2 style={{ margin: 0 }}>گزارش فعالیت کاربران</h2>
        <button className="btn sm" onClick={() => api.download("/audit.xlsx", { user_id: flt.user_id, action: flt.action, date_from: flt.date_from, date_to: flt.date_to }).catch(setError)}><Icon name="download" size={15} />خروجی اکسل</button></div>
      <p className="muted" style={{ margin: 0 }}>هر کار از هر کامپیوتر شبکه با نام کاربر ثبت می‌شود: ثبت‌نام، ویرایش، بارگذاری و دیدن/دانلود مدارک، قرارداد، تأییدها، کنسلی و راکد، وصول مطالبات.</p>
      <div className="form-grid">
        <Field label="کاربر"><select className="select" value={flt.user_id} onChange={(e) => set("user_id", e.target.value)}><option value="">همه</option>{(users.data || []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select></Field>
        <Field label="نوع کار"><select className="select" value={flt.action} onChange={(e) => set("action", e.target.value)}><option value="">همه</option>{Object.entries(log.data?.actions || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        <Field label="از تاریخ"><DatePicker value={flt.date_from} onChange={(v) => set("date_from", v || "")} /></Field>
        <Field label="تا تاریخ"><DatePicker value={flt.date_to} onChange={(v) => set("date_to", v || "")} /></Field>
      </div>
      <ErrorBox error={log.error || error} />
      {log.loading && !log.data ? <Loading /> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>زمان</th><th>کاربر</th><th>کار</th><th>دانشجو / مورد</th><th>جزئیات</th></tr></thead>
          <tbody>{(log.data?.items || []).map((r) => (
            <tr key={r.id}><td style={{ whiteSpace: "nowrap" }}>{faDateTime(r.created_at)}</td><td>{r.user_name}</td><td>{r.action_label}</td>
              <td>{r.subject ? (r.subject.case_id
                ? <a href={`/cases/${r.subject.case_id}`}>{r.subject.name}{r.subject.code ? <span className="muted ltr"> · {faDigits(r.subject.code)}</span> : null}</a>
                : r.subject.name) : <span className="muted">—</span>}</td>
              <td className="muted" style={{ fontSize: 12, maxWidth: 360, wordBreak: "break-word" }}>{detail(r.detail)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      <div className="pager">
        <span className="grow">{faNum(log.data?.total || 0)} رویداد</span>
        <button className="btn sm" disabled={flt.page <= 1} onClick={() => setFlt({ ...flt, page: flt.page - 1 })}>›</button>
        <span>صفحه‌ی {faNum(flt.page)} از {faNum(pages)}</span>
        <button className="btn sm" disabled={flt.page >= pages} onClick={() => setFlt({ ...flt, page: flt.page + 1 })}>‹</button>
      </div>
    </section>
  );
}

// مشخصات موسسه روی قرارداد، فرم و فیش (نام، شماره ثبت، نشانی، تلفن) و لوگوی سربرگ
const INSTITUTE_FIELDS = [
  ["name", "نام موسسه", "مثلاً: موسسه آموزشی نمونه"],
  ["reg_no", "شماره ثبت", ""],
  ["address", "نشانی", ""],
  ["phone", "تلفن موسسه", ""],
  ["admin_phone", "شماره امور اداری (روی قرارداد)", ""],
];

function InstituteTab() {
  const { user } = useSession();
  const info = useApi(() => api.get("/settings/institute"), []);
  const [form, setForm] = useState(null);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(false);
  const [logoSrc, setLogoSrc] = useState(null);
  const [logoV, setLogoV] = useState(0);
  const admin = hasRole(user, "دسترسی_کل");
  useEffect(() => { if (info.data && !form) setForm(Object.fromEntries(INSTITUTE_FIELDS.map(([k]) => [k, info.data[k] || ""]))); }, [info.data, form]);
  useEffect(() => {
    let url = null;
    let alive = true;
    fetch(`/api/settings/logo/image?v=${logoV}`, { headers: { Authorization: `Bearer ${tokenStore.get()}` } })
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => { if (b && alive) { url = URL.createObjectURL(b); setLogoSrc(url); } })
      .catch(() => {});
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [logoV]);
  const save = async (e) => {
    e.preventDefault();
    setError(null);
    setSaved(false);
    try { await api.put("/settings/institute", form); info.reload(); setSaved(true); } catch (err) { setError(err); }
  };
  const uploadLogo = async (file) => {
    if (!file) return;
    setError(null);
    try { const fd = new FormData(); fd.append("file", file); await api.upload("/settings/logo", fd); info.reload(); setLogoV((v) => v + 1); } catch (err) { setError(err); }
  };
  const removeLogo = async () => {
    setError(null);
    try { await api.del("/settings/logo"); info.reload(); setLogoV((v) => v + 1); } catch (err) { setError(err); }
  };
  return (
    <section className="card">
      <h2>مشخصات موسسه</h2>
      <p className="muted" style={{ margin: 0 }}>
        این مشخصات در سربرگ و متن قراردادها، فرم ثبت‌نام و فیش اقساط چاپ می‌شود. اگر قالب Word خودتان را می‌خواهید،
        فایل‌های «قرارداد دانشگاهی.docx»، «قرارداد ارشد.docx»، «قرارداد دیپلم و مهارت.docx» و «فرم ثبت نام.docx» را با جای‌نگهدارهای
        {" {{نام_موسسه}} "}و مانند آن در پوشه‌ی قالب‌ها (TEMPLATES_DIR) بگذارید.
      </p>
      {info.data && !info.data.customized && <p className="muted" style={{ margin: 0, color: "var(--warn, #b26b00)" }}>هنوز مشخصات موسسه وارد نشده و اسناد با مقادیر نمونه چاپ می‌شوند.</p>}
      <ErrorBox error={error || info.error} />
      {form && (
        <form onSubmit={save} style={{ display: "grid", gap: 10, maxWidth: 560 }}>
          {INSTITUTE_FIELDS.map(([k, label, ph]) => (
            <label key={k} style={{ display: "grid", gap: 4 }}>
              <span>{label}</span>
              <input value={form[k]} placeholder={ph} disabled={!admin} onChange={(e) => { setSaved(false); setForm({ ...form, [k]: e.target.value }); }} />
            </label>
          ))}
          {admin ? (
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <button className="btn primary" type="submit">ذخیره</button>
              {saved && <span className="muted">ذخیره شد ✔</span>}
            </div>
          ) : <span className="muted">تغییر مشخصات فقط با نقش «دسترسی کل» است.</span>}
        </form>
      )}
      <h3 style={{ marginBottom: 0 }}>لوگوی سربرگ اسناد</h3>
      <div style={{ display: "flex", gap: 20, alignItems: "center", flexWrap: "wrap" }}>
        <div style={{ width: 140, height: 140, border: "2px dashed var(--line)", borderRadius: 12, display: "flex", alignItems: "center", justifyContent: "center" }}>
          {logoSrc ? <img src={logoSrc} alt="لوگوی سربرگ" style={{ maxWidth: 120, maxHeight: 120 }} /> : <span className="muted">—</span>}
        </div>
        {admin && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <label className="btn" style={{ cursor: "pointer" }}><Icon name="upload" size={16} />{info.data?.has_logo ? "جایگزینی لوگو" : "بارگذاری لوگوی موسسه"}
              <input type="file" className="sr-only" accept="image/png,image/jpeg" onChange={(e) => uploadLogo(e.target.files[0])} />
            </label>
            {info.data?.has_logo && <button className="btn danger" type="button" onClick={removeLogo}>برگشت به لوگوی عمومی</button>}
          </div>
        )}
      </div>
    </section>
  );
}

// D-89: تصویر مهر و امضای موسسه برای درج خودکار در قرارداد، فیش و فرم (بعد از تأیید مالی و مدیر)
function StampTab() {
  const { user } = useSession();
  const info = useApi(() => api.get("/settings/stamp"), []);
  const [src, setSrc] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const admin = hasRole(user, "دسترسی_کل");
  const exists = info.data?.exists;
  const updated = info.data?.updated;
  useEffect(() => {
    if (!exists) { setSrc(null); return undefined; }
    let url = null;
    let alive = true;
    fetch(`/api/settings/stamp/image?v=${encodeURIComponent(updated || "")}`, { headers: { Authorization: `Bearer ${tokenStore.get()}` } })
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => { if (b && alive) { url = URL.createObjectURL(b); setSrc(url); } })
      .catch(() => {});
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [exists, updated]);
  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api.upload("/settings/stamp", fd);
      info.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    setError(null);
    try { await api.del("/settings/stamp"); info.reload(); } catch (e) { setError(e); }
  };
  return (
    <section className="card">
      <h2>مهر و امضای موسسه</h2>
      <p className="muted" style={{ margin: 0 }}>
        تصویر مهر و امضای موسسه را یک بار این‌جا بارگذاری کنید (بهتر است PNG با پس‌زمینه‌ی سفید یا شفاف باشد؛ سفیدی خودکار شفاف می‌شود).
        بعد از <strong>تأیید مالی و تأیید مدیر</strong>، هنگام ساخت قرارداد یا فرم، گزینه‌ی «درج خودکار مهر و امضای موسسه» فعال می‌شود و مهر در همه‌ی جاهای امضای موسسه (پایین هر صفحه و فیش اقساط) می‌نشیند.
      </p>
      <p className="muted" style={{ margin: 0, fontSize: 12 }}>این تصویر فقط روی کامپیوتر موسسه (پوشه‌ی «_تنظیمات» بایگانی) نگه داشته می‌شود و هیچ‌جا بیرون فرستاده نمی‌شود.</p>
      <ErrorBox error={error || info.error} />
      <div style={{ display: "flex", gap: 20, alignItems: "center", flexWrap: "wrap" }}>
        <div style={{ width: 220, height: 220, border: "2px dashed var(--line)", borderRadius: 12, display: "flex", alignItems: "center", justifyContent: "center",
          background: "repeating-conic-gradient(#f3f5f7 0% 25%, #fff 0% 50%) 50% / 20px 20px" }}>
          {src ? <img src={src} alt="مهر و امضای موسسه" style={{ maxWidth: 200, maxHeight: 200 }} /> : <span className="muted">مهری بارگذاری نشده</span>}
        </div>
        {admin ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <label className="btn primary" style={{ cursor: "pointer" }}><Icon name="upload" size={16} />{busy ? "در حال بارگذاری…" : exists ? "جایگزینی تصویر مهر" : "بارگذاری تصویر مهر"}
              <input type="file" className="sr-only" accept="image/png,image/jpeg" onChange={(e) => upload(e.target.files[0])} />
            </label>
            {exists && <button className="btn danger" onClick={remove}>حذف مهر</button>}
          </div>
        ) : <span className="muted">بارگذاری و تغییر مهر فقط با نقش «دسترسی کل» است.</span>}
      </div>
    </section>
  );
}

function BackupTab() {
  const [error, setError] = useState(null);
  const [ok, setOk] = useState(false);
  const auto = useApi(() => api.get("/admin/backup/auto"), []);
  const run = async () => {
    setError(null);
    try {
      await api.download("/admin/backup");
      setOk(true);
    } catch (e) {
      setError(e);
    }
  };
  const now = async () => {
    setError(null);
    try {
      await api.post("/admin/backup/auto");
      setTimeout(auto.reload, 1500);
    } catch (e) {
      setError(e);
    }
  };
  useEffect(() => {
    if (!auto.data?.running) return undefined;
    const t = setInterval(auto.reload, 3000);
    return () => clearInterval(t);
  }, [auto.data?.running]); // eslint-disable-line react-hooks/exhaustive-deps
  const a = auto.data;
  const last = a?.last;
  return (
    <>
      <section className="card">
        <h2>پشتیبان خودکار روزانه</h2>
        <p className="muted" style={{ margin: 0 }}>هر روز ساعت {faDigits(a?.hour ?? 16)}:۰۰ خودکار: یک کپی از دیتابیس (۱۴ روز آخر نگه داشته می‌شود) و آینه‌ی کامل پوشه‌ی بایگانی (مدارک، قراردادها، اکسل‌ها، مهر) — فقط فایل‌های تازه و عوض‌شده کپی می‌شوند و از پشتیبان چیزی پاک نمی‌شود. اگر سرور ساعت {faDigits(a?.hour ?? 16)} خاموش بود، اولین بار که روشن شود همان روز گرفته می‌شود.</p>
        <ErrorBox error={error || auto.error} />
        {a && (
          <>
            <div className="muted ltr" style={{ fontSize: 12, background: "var(--ground)", borderRadius: 8, padding: "10px 12px", direction: "rtl", wordBreak: "break-all" }}>پوشه: {a.folder}</div>
            {a.running ? <div className="alarm blue"><span>در حال پشتیبان‌گیری…</span></div>
              : !last ? <div className="alarm yellow"><span>هنوز پشتیبانی گرفته نشده؛ اولین بار ساعت {faDigits(a.hour)} امروز (یا همین حالا با دکمه‌ی پایین).</span></div>
              : last.ok ? <div className={`alarm ${last.error_count ? "yellow" : "green"}`}><span>آخرین پشتیبان: {faDateTime(last.at)} ({last.reason}) · {faNum(last.copied)} فایل تازه کپی شد · {faNum(last.unchanged)} فایل بی‌تغییر · {faNum(last.seconds)} ثانیه
                  {last.error_count ? ` · ${faNum(last.error_count)} فایل کپی نشد (شاید باز بودند؛ فردا دوباره)` : ""}</span></div>
              : <div className="alarm red"><span>آخرین پشتیبان ناموفق بود ({faDateTime(last.at)}): {last.error}</span></div>}
            {!a.enabled && <div className="alarm yellow"><span>پشتیبان خودکار خاموش است (AUTO_BACKUP=0).</span></div>}
            <button className="btn" style={{ alignSelf: "flex-start" }} disabled={a.running} onClick={now}><Icon name="refresh" size={16} />همین حالا پشتیبان بگیر</button>
          </>
        )}
      </section>
      <section className="card">
        <h2>دانلود پشتیبان دیتابیس</h2>
        <p className="muted" style={{ margin: 0 }}>یک فایل کامل از دیتابیس (همه‌ی پرونده‌ها، سنجش، قراردادها، کاربران) دانلود می‌شود؛ برای نگه‌داری روی فلش یا هارد جدا.</p>
        {ok && <div className="alarm green">فایل پشتیبان دانلود شد؛ روی فلش یا هارد جدا نگه دارید.</div>}
        <button className="btn primary" style={{ alignSelf: "flex-start" }} onClick={run}><Icon name="download" size={16} />دانلود پشتیبان دیتابیس</button>
      </section>
    </>
  );
}

export default function Settings() {
  const { user } = useSession();
  const fbCount = useApi(() => api.get("/feedback/open-count"), []);
  const fbOpen = fbCount.data?.open || 0;
  const [params, setParams] = useSearchParams();
  const tabs = [
    ...(hasRole(user, "دسترسی_کل") ? [["users", "کاربران"]] : []),
    ...(can(user, "feedback_manage") ? [["feedback", `گزارش‌های کاربران${fbOpen ? ` (${faNum(fbOpen)})` : ""}`]] : []),
    ["permissions", "دسترسی‌ها"],
    ...(can(user, "settings") ? [["agencies", "نمایندگی‌ها"], ["universities", "دانشگاه‌ها"], ["docs", "فهرست مدارک"], ["institute", "مشخصات موسسه"], ["stamp", "مهر و امضا"]] : []),
    ...(can(user, "audit") ? [["audit", "گزارش فعالیت"]] : []),
    ...(hasRole(user, "دسترسی_کل") ? [["backup", "پشتیبان"]] : []),
  ];
  const tab = params.get("tab") || tabs[0][0];
  return (
    <>
      <header className="page-head"><PageIcon /><div className="grow"><h1>تنظیمات</h1></div></header>
      <div className="tabs" role="tablist" aria-label="بخش‌های تنظیمات">
        {tabs.map(([k, l]) => <button key={k} role="tab" className="tab" aria-selected={tab === k} onClick={() => setParams({ tab: k }, { replace: true })}>{l}</button>)}
      </div>
      {tab === "users" && <UsersTab />}
      {tab === "feedback" && <FeedbackTab onChange={fbCount.reload} />}
      {tab === "permissions" && (
        <section className="card">
          <h2>دسترسی هر نقش</h2>
          <p className="muted" style={{ margin: 0 }}>دسترسی پیش‌فرض هر نقش. دسترسی کل می‌تواند برای هر کاربر جدا هر کدام را روشن یا خاموش کند: «تنظیمات ← کاربران ← ویرایش ← دسترسی‌های این کاربر». هر کار ثبت‌شده در «گزارش فعالیت» با نام کاربر می‌آید.</p>
          <PermissionsTable />
        </section>
      )}
      {tab === "agencies" && <AgenciesTab />}
      {tab === "universities" && <UniversitiesTab />}
      {tab === "docs" && <DocTypesTab />}
      {tab === "audit" && <AuditTab />}
      {tab === "backup" && <BackupTab />}
      {tab === "institute" && <InstituteTab />}
      {tab === "stamp" && <StampTab />}
    </>
  );
}
