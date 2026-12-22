"use client";

import Link from "next/link";
import { BriefcaseBusiness, LayoutDashboard, Menu, PanelLeftClose, Search, Settings, Users } from "lucide-react";
import type { User } from "@/lib/auth";
import styles from "./sidebar-v2.module.css";

type SidebarLink = { label: string; href: string; icon: typeof LayoutDashboard };
type SidebarProps = { user: User; pathname: string; open: boolean; onToggle: () => void; onNavigate: () => void };

const baseLinks: SidebarLink[] = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "Candidates", href: "/resumes", icon: Users },
  { label: "Candidate Search", href: "/search", icon: Search },
  { label: "JD Builder", href: "/jd-builder", icon: BriefcaseBusiness },
];

export default function SidebarV2({ user, pathname, open, onToggle, onNavigate }: SidebarProps) {
  const links = user.role === "admin"
    ? [...baseLinks, { label: "Settings", href: "/settings", icon: Settings }]
    : baseLinks;

  return <>
    <button type="button" className={`${styles.toggleButton} ${open ? styles.toggleOpen : ""}`} onClick={onToggle} aria-label={open ? "Hide sidebar" : "Show sidebar"} aria-expanded={open}>
      <span className={styles.toggleIcon}>{open ? <PanelLeftClose size={18} /> : <Menu size={18} />}</span>
    </button>
    <button type="button" className={`${styles.backdrop} ${open ? styles.backdropVisible : ""}`} aria-label="Close navigation menu" tabIndex={open ? 0 : -1} onClick={onToggle} />
    <aside className={`${styles.sidebar} ${open ? "" : styles.sidebarHidden}`} aria-hidden={!open}>
      <span className={`${styles.disc} ${styles.discTop}`} aria-hidden="true" />
      <span className={`${styles.disc} ${styles.discMid}`} aria-hidden="true" />
      <span className={`${styles.disc} ${styles.discBottom}`} aria-hidden="true" />
      <div className={styles.railSpacer} aria-hidden="true" />
      <nav className={styles.navList} aria-label="Workspace navigation">
        {links.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href;
          return <Link key={item.href} href={item.href} onClick={onNavigate} tabIndex={open ? 0 : -1} className={`${styles.navLink} ${active ? styles.active : ""}`} title={item.label}>
            <span className={styles.iconWrap}><Icon size={19} strokeWidth={active ? 2.3 : 1.9} fill={active ? "currentColor" : "none"} fillOpacity={active ? 0.25 : 0} /></span>
            <span className={styles.linkLabel}>{item.label}</span>
          </Link>;
        })}
      </nav>
      <div className={styles.promo}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className={styles.rocket} src="/rocket.png" alt="" aria-hidden="true" />
        <div className={styles.promoCard}>
          <blockquote className={styles.promoQuote}>“People are definitely a company&apos;s greatest asset.”</blockquote>
        </div>
      </div>
    </aside>
  </>;
}
