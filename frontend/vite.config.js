import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// در حالت توسعه، هر درخواست /api به Backend (FastAPI روی پورت ۸۰۰۰) فرستاده می‌شود.
// آدرس Backend را می‌شود با متغیر محیطی API_TARGET عوض کرد.
const target = process.env.API_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: true,
    proxy: {
      // xfwd: Backend بفهمد درخواست از همین کامپیوتر است یا از شبکه (D-101، باز کردن فایل)
      "/api": { target, changeOrigin: true, xfwd: true, rewrite: (p) => p.replace(/^\/api/, "") },
    },
  },
});
