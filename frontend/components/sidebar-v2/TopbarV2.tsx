"use client";

import { useState } from "react";
import { Bell, ChevronDown, LogOut, Search } from "lucide-react";
import type { User } from "@/lib/auth";
import styles from "./sidebar-v2.module.css";

export default function TopbarV2({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [profileOpen, setProfileOpen] = useState(false);
  return <header className={styles.topbar}>
    <label className={styles.topSearch}><Search size={17} /><input aria-label="Search candidates and jobs" placeholder="Search candidates, jobs..." /></label>
    <div className={styles.topActions}>
      <button className={styles.notificationButton} aria-label="Notifications"><Bell size={20} /><i /></button>
      <div className={styles.topProfile}>
        <button className={styles.topUserButton} onClick={() => setProfileOpen((open) => !open)} aria-expanded={profileOpen} aria-haspopup="menu"><span className={styles.topAvatar}>{user.username.slice(0, 1).toUpperCase()}</span><span className={styles.topUserText}><strong>{user.username}</strong><small>{user.role} access</small></span><ChevronDown size={16} /></button>
        {profileOpen && <div className={styles.topProfileMenu} role="menu"><strong>{user.username}</strong><span>{user.role} access</span><button onClick={onLogout} role="menuitem"><LogOut size={15} /> Logout</button></div>}
      </div>
    </div>
  </header>;
}
