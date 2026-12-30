import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import { SessionProvider, useSession } from "./lib/session.jsx";
import Auth from "./pages/Auth.jsx";
import { Loading } from "./components/ui.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Sanjesh from "./pages/Sanjesh.jsx";
import Cases from "./pages/Cases.jsx";
import Profile from "./pages/Profile.jsx";
import Register from "./pages/Register.jsx";
import News from "./pages/News.jsx";
import Approvals from "./pages/Approvals.jsx";
import Withdrawals from "./pages/Withdrawals.jsx";
import Graduates from "./pages/Graduates.jsx";
import Guide from "./pages/Guide.jsx";
import Help from "./pages/Help.jsx";
import DailyReports from "./pages/DailyReports.jsx";
import Wosool from "./pages/Wosool.jsx";
import Reports from "./pages/Reports.jsx";
import Settings from "./pages/Settings.jsx";
import Archive from "./pages/Archive.jsx";
import DataQuality from "./pages/DataQuality.jsx";
import Exams from "./pages/Exams.jsx";

function Gate({ children }) {
  const { status } = useSession();
  if (status === "loading") return <Loading text="در حال اتصال به سرور…" />;
  if (status !== "ready") return <Auth />;
  return children;
}

export default function App() {
  return (
    <SessionProvider>
      <Gate>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="sanjesh" element={<Sanjesh />} />
          <Route path="cases" element={<Cases />} />
          <Route path="cases/:id" element={<Profile />} />
          <Route path="register" element={<Register />} />
          <Route path="news" element={<News />} />
          <Route path="approvals" element={<Approvals />} />
          <Route path="withdrawals" element={<Withdrawals space="cancel" key="cancel" />} />
          <Route path="guide" element={<Guide />} />
          <Route path="help" element={<Help />} />
          <Route path="daily-reports" element={<DailyReports />} />
          <Route path="wosool" element={<Wosool />} />
          <Route path="dormant" element={<Withdrawals space="dormant" key="dormant" />} />
          <Route path="graduates" element={<Graduates />} />
          <Route path="reports" element={<Reports />} />
          <Route path="settings" element={<Settings />} />
          <Route path="archive" element={<Archive />} />
          <Route path="data-quality" element={<DataQuality />} />
          <Route path="exams" element={<Exams />} />
          <Route path="*" element={<div className="empty">صفحه پیدا نشد.</div>} />
        </Route>
      </Routes>
      </Gate>
    </SessionProvider>
  );
}
