import { useApi } from "../lib/useApi.js";
import { api } from "../lib/api.js";
import { ROLE_LABEL } from "../lib/session.jsx";
import { ErrorBox, Loading } from "./ui.jsx";

// D-113: چه کسی چه کاری می‌تواند بکند — همان قانون‌های سرور (GET /auth/permissions)
const CELL = {
  yes: ["✔", "var(--green)", "بله"],
  own: ["فقط دانشجوهای خودش", "var(--blue)", "فقط پرونده‌هایی که کارشناس جذب یا ستادی‌شان است"],
  request: ["با تأیید مدیر", "var(--yellow-ink, #8a6d00)", "درخواست می‌دهد؛ مدیر یا دسترسی کل تأیید می‌کند"],
  owner: ["فقط مالک سامانه", "var(--red)", "فقط کسی که سامانه را راه‌اندازی کرده"],
  no: ["—", "var(--muted)", "ندارد"],
};

export default function PermissionsTable({ onlyMine = false }) {
  const perms = useApi(() => api.get("/auth/permissions"), []);
  if (perms.error) return <ErrorBox error={perms.error} />;
  if (!perms.data) return <Loading />;
  const { roles, my_role: mine, groups } = perms.data;
  const cols = onlyMine ? [mine] : roles;
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th scope="col">کار</th>{cols.map((r) => (
          <th key={r} scope="col" style={{ textAlign: "center", background: r === mine ? "var(--blue-50, #eaf3fb)" : undefined }}>
            {ROLE_LABEL[r] || r}{r === mine && !onlyMine ? " (شما)" : ""}</th>))}</tr></thead>
        <tbody>
          {groups.map((g) => [
            <tr key={g.title}><th colSpan={cols.length + 1} scope="colgroup" style={{ background: "var(--surface-2, #f4f5f7)", textAlign: "start" }}>{g.title}</th></tr>,
            ...g.rows.map((row) => (
              <tr key={g.title + row.label}>
                <td>{row.label}</td>
                {cols.map((r) => {
                  const [txt, color, title] = CELL[(onlyMine && row.mine) || row.values[r]] || CELL.no;
                  return <td key={r} title={title} style={{ textAlign: "center", color, fontWeight: 700, fontSize: 13, background: r === mine && !onlyMine ? "var(--blue-50, #eaf3fb)" : undefined }}>{txt}</td>;
                })}
              </tr>
            )),
          ])}
        </tbody>
      </table>
    </div>
  );
}
