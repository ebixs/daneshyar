import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setReadOnly, tokenStore } from "./api.js";
import { APP_VERSION } from "./version.js";

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// D-84: ورود با نام کاربری و رمز. نقش‌ها: کارشناس، مالی، مدیر، دسترسی_کل
const SessionContext = createContext(null);

export const ROLE_LABEL = { "کارشناس": "کارشناس", "مالی": "مالی", "مدیر": "مدیر", "دسترسی_کل": "دسترسی کل", "مهندس_ناظر": "مهندس ناظر" };
// D-185: مهندس ناظر همه‌ی صفحه‌ها را می‌بیند (مثل دسترسی کل) ولی هیچ تغییری نمی‌دهد
export const isReadOnly = (u) => !!u && u.role === "مهندس_ناظر";
export const isAdmin = (u) => !!u && ["مدیر", "دسترسی_کل", "مهندس_ناظر"].includes(u.role);
export const hasRole = (u, ...roles) => !!u && (u.role === "دسترسی_کل" || roles.includes(u.role) || (isReadOnly(u) && roles.includes("مدیر")));
// D-117: دسترسی نهایی هر کاربر (نقش + تنظیمات خاص دسترسی کل) از سرور: user.perms
export const can = (u, key) => !!u && (u.role === "دسترسی_کل" || !!u.perms?.[key]);  // D-186: ناظر = perms مدیر از سرور
export const isOwnerAdmin = (u) => !!u && u.role === "دسترسی_کل";
// کارشناس همه را می‌بیند ولی فقط پرونده‌ی خودش (جذب یا ستادی) را تغییر می‌دهد
export const canEditCase = (u, c, area = "") =>
  !!u && !!c && !isReadOnly(u) && (can(u, "edit_all_cases") || (area === "finance" && can(u, "finance")) || (can(u, "edit_own_cases") && [c.advisor_id, c.staff_officer_id, ...(c.university_staff_ids || [])].includes(u.id)));

export function SessionProvider({ children }) {
  const [status, setStatus] = useState("loading"); // loading | setup | login | ready | offline
  const [user, setUser] = useState(null);
  const [users, setUsers] = useState([]);
  const [error, setError] = useState(null);
  const [serverVersion, setServerVersion] = useState(null);

  const loadUsers = useCallback(async () => {
    try {
      setUsers((await api.get("/users")).filter((u) => u.active));
    } catch {
      /* */
    }
  }, []);

  const boot = useCallback(async () => {
    setStatus("loading");
    try {
      // D-94: اگر Backend هنوز در حال روشن‌شدن است (خطای ۵۰۰/اتصال)، چند ثانیه خودش دوباره امتحان می‌کند
      let st = null;
      for (let i = 0; ; i++) {
        try {
          st = await api.get("/auth/status");
          break;
        } catch (e) {
          if (i >= 14 || !(e.status === 0 || e.status >= 500)) throw e;
          await wait(1500);
        }
      }
      api.get("/health").then((h) => setServerVersion(h.version || "قدیمی")).catch(() => {});
      if (st.needs_setup) return setStatus("setup");
      if (!tokenStore.get()) return setStatus("login");
      const me = await api.get("/auth/me");
      setReadOnly(me.role === "مهندس_ناظر");
      setUser(me);
      setStatus("ready");
      loadUsers();
    } catch (e) {
      if (e.status === 401) return setStatus("login");
      setError(e);
      setStatus("offline");
    }
  }, [loadUsers]);

  useEffect(() => {
    boot();
    const expired = () => { setUser(null); setStatus("login"); };
    window.addEventListener("auth-expired", expired);
    return () => window.removeEventListener("auth-expired", expired);
  }, [boot]);

  const start = (s) => {
    tokenStore.set(s.token);
    setReadOnly(s.user?.role === "مهندس_ناظر");
    setUser(s.user);
    setStatus("ready");
    loadUsers();
  };
  const login = async (username, password) => start(await api.post("/auth/login", { username, password }));
  const setup = async (form) => start(await api.post("/auth/setup", form));
  const logout = () => {
    tokenStore.set("");
    setUser(null);
    setStatus("login");
  };

  return (
    <SessionContext.Provider value={{ status, user, users, error, login, setup, logout, retry: boot, reloadUsers: loadUsers, refreshMe: () => api.get("/auth/me").then(setUser).catch(() => {}),
      versionMismatch: serverVersion && serverVersion !== APP_VERSION ? serverVersion : null }}>
      {children}
    </SessionContext.Provider>
  );
}

export const useSession = () => useContext(SessionContext);
