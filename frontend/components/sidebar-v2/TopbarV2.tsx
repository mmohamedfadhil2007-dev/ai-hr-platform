"use client";

import { useState } from "react";
import { ChevronDown, LogOut, Search, Snowflake } from "lucide-react";
import type { User } from "@/lib/auth";
import Snowfall from "@/components/Snowfall";
import styles from "./sidebar-v2.module.css";

export default function TopbarV2({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [profileOpen, setProfileOpen] = useState(false);
  const [snowing, setSnowing] = useState(false);
  return <>
  <Snowfall active={snowing} />
  <header className={styles.topbar}>
    <label className={styles.topSearch}><Search size={17} /><input aria-label="Search candidates and jobs" placeholder="Search candidates, jobs..." /></label>
    <div className={styles.topActions}>
      <button
        type="button"
        className={`${styles.snowBubble} ${snowing ? styles.snowBubbleActive : ""}`}
        onClick={() => setSnowing((on) => !on)}
        aria-label={snowing ? "Turn snowfall off" : "Turn snowfall on"}
        aria-pressed={snowing}
        title={snowing ? "Stop snow" : "Let it snow"}
      >
        <Snowflake size={18} />
      </button>
      <div className={styles.topProfile}>
        <button className={styles.topUserButton} onClick={() => setProfileOpen((open) => !open)} aria-expanded={profileOpen} aria-haspopup="menu"><span className={styles.topAvatar}>{user.username.slice(0, 1).toUpperCase()}</span><span className={styles.topUserText}><strong>{user.username}</strong><small>{user.role} access</small></span><ChevronDown size={16} /></button>
        {profileOpen && <div className={styles.topProfileMenu} role="menu"><strong>{user.username}</strong><span>{user.role} access</span><button onClick={onLogout} role="menuitem"><LogOut size={15} /> Logout</button></div>}
      </div>
    </div>
  </header>
  </>;
}
