import { useState } from "react";
import { tokenStore } from "../lib/api.js";

// D-103: عکس کاربر (اگر گذاشته باشد)، وگرنه حرف اول نامش
export default function UserAvatar({ user, size = 38 }) {
  const [bad, setBad] = useState(null);
  const src = user?.photo_v ? `/api/users/${user.id}/photo?token=${encodeURIComponent(tokenStore.get())}&v=${user.photo_v}` : null;
  const st = { width: size, height: size, fontSize: Math.round(size * 0.42) };
  if (src && bad !== src) return <img className="avatar" src={src} alt="" aria-hidden="true" style={{ ...st, objectFit: "cover" }} onError={() => setBad(src)} />;
  return <span className="avatar" aria-hidden="true" style={st}>{(user?.full_name || "?").trim()[0]}</span>;
}
