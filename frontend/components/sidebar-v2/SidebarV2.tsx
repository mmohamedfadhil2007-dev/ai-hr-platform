"use client";

import Link from "next/link";
import { useState } from "react";
import { BriefcaseBusiness, FileText, LayoutDashboard, Menu, Search, Settings, X } from "lucide-react";
import type { User } from "@/lib/auth";
import styles from "./sidebar-v2.module.css";

type SidebarLink = { label: string; href: string; icon: typeof LayoutDashboard };
type SidebarProps = { user: User; pathname: string };

const baseLinks: SidebarLink[] = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "All CVs", href: "/resumes", icon: FileText },
  { label: "Candidate Search", href: "/search", icon: Search },
  { label: "JD Builder", href: "/jd-builder", icon: BriefcaseBusiness },
];

export default function SidebarV2({ user, pathname }: SidebarProps) {
  const [expanded, setExpanded] = useState(false);
  const links = user.role === "admin"
    ? [...baseLinks, { label: "Settings", href: "/settings", icon: Settings }]
    : baseLinks;

  return <>
    <button type="button" className={styles.menuButton} onClick={() => setExpanded((open) => !open)} aria-label={expanded ? "Close navigation" : "Open navigation"} aria-expanded={expanded}>
      {expanded ? <X size={18} /> : <Menu size={18} />}
    </button>
    {expanded && <button className={styles.backdrop} aria-label="Close navigation menu" onClick={() => setExpanded(false)} />}
    <aside className={`${styles.sidebar} ${expanded ? styles.expanded : ""}`}>
      <div className={styles.railSpacer} aria-hidden="true" />
      <nav className={styles.navList} aria-label="Workspace navigation">
        {links.map((item) => { const Icon = item.icon; const active = pathname === item.href; return <Link key={item.href} href={item.href} onClick={() => setExpanded(false)} className={`${styles.navLink} ${active ? styles.active : ""}`} title={item.label}><span className={styles.iconWrap}><Icon size={19} strokeWidth={active ? 2.3 : 1.8} /></span><span className={styles.linkLabel}>{item.label}</span></Link>; })}
      </nav>
      <div className={styles.sidebarFooter} aria-hidden="true" />
    </aside>
  </>;
}
