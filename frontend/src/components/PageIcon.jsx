// D-199 ۹-۴: آیکون رنگی هر بخش کنار عنوان صفحه، تا کاربر همیشه بداند کجاست
import { useLocation } from "react-router-dom";
import Icon from "./Icon.jsx";

const MAP = [
  ["/sanjesh", "clipboard", "#C48A00"],
  ["/cases", "folder", "var(--blue)"],
  ["/register", "userPlus", "#1E7F4F"],
  ["/withdrawals", "userX", "#C21414"],
  ["/dormant", "pause", "#6B7785"],
  ["/graduates", "graduate", "#1E7F4F"],
  ["/approvals", "checkCircle", "#7B4BB0"],
  ["/news", "bell", "#C48A00"],
  ["/reports", "chart", "var(--blue)"],
  ["/data-quality", "checkCircle", "#1E7F4F"],
  ["/archive", "archive", "#6B7785"],
  ["/wosool", "wallet", "#1E7F4F"],
  ["/settings", "settings", "#6B7785"],
  ["/help", "help", "var(--blue)"],
  ["/guide", "help", "var(--blue)"],
  ["/daily-reports", "file", "#7B4BB0"],
];

export default function PageIcon() {
  const { pathname } = useLocation();
  const hit = MAP.find(([p]) => pathname.startsWith(p)) || ["/", "home", "var(--blue)"];
  return <span className="page-icon" style={{ "--pi": hit[2] }} aria-hidden="true"><Icon name={hit[1]} size={24} /></span>;
}
