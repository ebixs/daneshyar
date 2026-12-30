import { useState } from "react";
import { ErrorBox, Field } from "../components/ui.jsx";
import { useSession } from "../lib/session.jsx";

// صفحه‌ی ورود و راه‌اندازی اولیه (D-84)
export default function Auth() {
  const { status, login, setup, error: bootError, retry } = useSession();
  const isSetup = status === "setup";
  const [f, setF] = useState({ full_name: "", username: "", password: "", password2: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    if (isSetup && f.password !== f.password2) return setError(new Error("دو رمز یکسان نیستند"));
    setBusy(true);
    try {
      if (isSetup) await setup({ full_name: f.full_name, username: f.username.trim(), password: f.password });
      else await login(f.username.trim(), f.password);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <div className="brand" style={{ border: 0, marginBottom: 0, paddingBottom: 0 }}>
          <img src="/logo.jpg" alt="لوگوی موسسه دانشیار" />
          <div><strong>دانشیار</strong><span>سامانه جامع موسسه</span></div>
        </div>
        <h1 style={{ margin: 0, fontSize: 20 }}>{isSetup ? "راه‌اندازی اولیه‌ی سامانه" : status === "offline" ? "اتصال به سرور برقرار نیست" : "ورود به سامانه"}</h1>
        {status === "offline" ? (
          <>
            <ErrorBox error={bootError} />
            <p className="muted" style={{ margin: 0 }}>Backend روشن است؟ (در پوشه‌ی backend: <span className="ltr">uvicorn app.main:app</span>)</p>
            <button type="button" className="btn primary" onClick={retry}>دوباره امتحان کن</button>
          </>
        ) : (
          <>
            {isSetup && <p className="muted" style={{ margin: 0 }}>هنوز هیچ کاربری ساخته نشده. اولین کاربر با نقش «دسترسی کل» ساخته می‌شود؛ بقیه‌ی کاربران را بعداً از «تنظیمات» بسازید.</p>}
            <ErrorBox error={error} />
            {isSetup && <Field label="نام و نام خانوادگی"><input className="input" value={f.full_name} onChange={set("full_name")} autoFocus required /></Field>}
            <Field label="نام کاربری"><input className="input ltr" value={f.username} onChange={set("username")} autoComplete="username" autoFocus={!isSetup} required /></Field>
            <Field label="رمز عبور" hint={isSetup ? "حداقل ۶ نویسه" : undefined}><input className="input ltr" type="password" value={f.password} onChange={set("password")} autoComplete={isSetup ? "new-password" : "current-password"} required /></Field>
            {isSetup && <Field label="تکرار رمز عبور"><input className="input ltr" type="password" value={f.password2} onChange={set("password2")} autoComplete="new-password" required /></Field>}
            <button className="btn primary" disabled={busy}>{busy ? "صبر کنید…" : isSetup ? "ساخت کاربر و ورود" : "ورود"}</button>
            {!isSetup && <p className="muted" style={{ margin: 0, fontSize: 12 }}>رمز را فراموش کرده‌اید؟ کاربر «دسترسی کل» از تنظیمات رمز تازه می‌گذارد.</p>}
          </>
        )}
        <span className="muted" style={{ fontSize: 12, textAlign: "center" }}>توسعه‌دهنده: مهندس ابراهیم سلیمی</span>
      </form>
    </main>
  );
}
