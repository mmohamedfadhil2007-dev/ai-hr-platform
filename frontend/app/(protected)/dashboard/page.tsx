"use client";

import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, BriefcaseBusiness, CheckCircle2, ChevronDown, Clock3, FileText, RefreshCw, Sparkles, Users, MoreHorizontal } from "lucide-react";
import { apiRequest } from "@/lib/api";
import styles from "./dashboard.module.css";

type DashboardStats = { total: number; new: number; shortlisted: number; selected: number; rejected: number };
type Resume = { id: number; filename: string; candidate_name: string; status: "new" | "shortlisted" | "selected" | "rejected" };
type Candidate = { id: number; name: string; role: string; status: string; color: string };

const STATUS_META: Record<Resume["status"], { label: string; color: string }> = {
  new: { label: "New", color: "#3b82f6" },
  shortlisted: { label: "Shortlisted", color: "#6366f1" },
  selected: { label: "Selected", color: "#10b981" },
  rejected: { label: "Rejected", color: "#f43f5e" },
};
const EMPTY_STATS: DashboardStats = { total: 0, new: 0, shortlisted: 0, selected: 0, rejected: 0 };

function initials(name: string) { return name.split(" ").map((part) => part[0]).join("").slice(0, 2).toUpperCase(); }
function liveCandidate(resume: Resume): Candidate { const meta = STATUS_META[resume.status]; return { id: resume.id, name: resume.candidate_name || resume.filename, role: "Role not provided", status: meta.label, color: meta.color }; }

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats>(EMPTY_STATS);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function fetchDashboard() {
    setLoading(true); setError("");
    try {
      const [dashboardStats, resumeData] = await Promise.all([
        apiRequest<DashboardStats>("/api/dashboard/stats"),
        apiRequest<Resume[]>("/api/resumes"),
      ]);
      setStats(dashboardStats); setResumes(Array.isArray(resumeData) ? resumeData : []);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to load dashboard data."); setResumes([]); }
    finally { setLoading(false); }
  }
  useEffect(() => { const timer = window.setTimeout(() => void fetchDashboard(), 0); return () => window.clearTimeout(timer); }, []);

  const candidates = resumes.map(liveCandidate);
  const statusData = [
    { name: "New", count: stats.new, color: "#3b82f6" },
    { name: "Shortlisted", count: stats.shortlisted, color: "#6366f1" },
    { name: "Selected", count: stats.selected, color: "#10b981" },
    { name: "Rejected", count: stats.rejected, color: "#f43f5e" },
  ];
  const progressCount = stats.shortlisted + stats.selected;
  const matchRate = stats.total ? Math.round((progressCount / stats.total) * 100) : 0;
  const kpis = [
    { label: "Total Resumes", value: stats.total, foot: "All CVs in workspace", icon: FileText, tone: "indigo" },
    { label: "New / Applied", value: stats.new, foot: "Awaiting review", icon: Users, tone: "blue" },
    { label: "Shortlisted", value: stats.shortlisted, foot: "Moving forward", icon: Sparkles, tone: "violet" },
    { label: "Closed / Hired", value: `${stats.selected} of ${Math.max(stats.total, stats.selected)}`, foot: "Final selections", icon: CheckCircle2, tone: "emerald" },
  ];

  return <main className={styles.dashboard}>
    <header className={styles.header}><div className={styles.headerCopy}><div className={styles.eyebrow}>WORKSPACE OVERVIEW</div><h1>Dashboard</h1><p>Live overview of your candidate pipeline and hiring activity.</p></div><div className={styles.headerActions}><div className={styles.filters}>
      <label className={styles.selectWrap}><Clock3 size={15} /><select defaultValue="This Month" aria-label="Date range"><option>This Month</option><option>Last 30 days</option><option>This Quarter</option></select><ChevronDown size={14} /></label>
      <label className={styles.selectWrap}><BriefcaseBusiness size={15} /><select defaultValue="All roles" aria-label="Department filter"><option>All roles</option></select><ChevronDown size={14} /></label>
      <button className={styles.refreshButton} onClick={() => void fetchDashboard()} disabled={loading} aria-label="Refresh dashboard"><RefreshCw size={15} className={loading ? styles.spin : ""} /> Refresh</button>
    </div></div></header>
    {error && <div className={styles.alert} role="alert"><span>{error}</span><button onClick={() => void fetchDashboard()}>Try again</button></div>}
    <section className={styles.kpiGrid} aria-label="Key metrics">{kpis.map((kpi) => { const Icon = kpi.icon; return <article className={styles.kpiCard} key={kpi.label}><div className={styles.kpiTop}><span className={`${styles.iconBox} ${styles[kpi.tone]}`}><Icon size={17} /></span><button className={styles.cardMenu} aria-label={`More options for ${kpi.label}`}><MoreHorizontal size={17} /></button></div><div className={styles.kpiLabel}>{kpi.label}</div><strong>{loading ? "—" : kpi.value}</strong><span className={styles.kpiFoot}>{kpi.foot}</span>{kpi.label === "Closed / Hired" && <div className={styles.progressTrack}><span style={{ width: `${stats.total ? Math.min(100, (stats.selected / stats.total) * 100) : 0}%` }} /></div>}</article>; })}</section>
    <section className={styles.chartGrid}>
      <article className={`${styles.card} ${styles.pipelineCard}`}><div className={styles.cardHeading}><div><h2>Candidate Pipeline Activity</h2><p>Current candidate volume by workflow status</p></div><span className={styles.liveDot}><i /> Live pipeline</span></div><div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><BarChart data={statusData} margin={{ top: 12, right: 6, left: -20, bottom: 0 }} barCategoryGap="28%"><CartesianGrid vertical={false} stroke="#eef1f6" /><XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 11 }} /><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 11 }} /><Tooltip cursor={{ fill: "#f8fafc" }} /><Bar dataKey="count" radius={[8, 8, 2, 2]}>{statusData.map((entry) => <Cell key={entry.name} fill={entry.color} />)}</Bar></BarChart></ResponsiveContainer></div><div className={styles.legend}>{statusData.map((item) => <span key={item.name}><i style={{ background: item.color }} />{item.name}<b>{item.count}</b></span>)}</div></article>
      <article className={`${styles.card} ${styles.donutCard}`}><div className={styles.cardHeading}><div><h2>Shortlist / Match Rate</h2><p>Progressed candidates</p></div><Activity size={17} className={styles.mutedIcon} /></div><div className={styles.donut}><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={[{ value: matchRate }, { value: 100 - matchRate }]} dataKey="value" innerRadius="68%" outerRadius="86%" startAngle={90} endAngle={-270} paddingAngle={2} stroke="none"><Cell fill="#10b981" /><Cell fill="#e8eef5" /></Pie></PieChart></ResponsiveContainer><strong>{matchRate}%</strong></div><div className={styles.centerLegend}><span><i className={styles.emeraldDot} />Shortlisted + selected</span><small>{progressCount} candidates</small></div></article>
      <article className={`${styles.card} ${styles.sourceCard}`}><div className={styles.cardHeading}><div><h2>Status Split</h2><p>Candidate distribution</p></div></div><div className={styles.pie}><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={statusData} dataKey="count" nameKey="name" innerRadius="48%" outerRadius="78%" paddingAngle={3} stroke="none">{statusData.map((entry) => <Cell key={entry.name} fill={entry.color} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer></div><div className={styles.miniLegend}>{statusData.map((item) => <span key={item.name}><i style={{ background: item.color }} />{item.name}<b>{item.count}</b></span>)}</div></article>
    </section>
    <section className={styles.bottomGrid}><article className={`${styles.card} ${styles.tableCard}`}><div className={styles.cardHeading}><div><h2>Candidate Status</h2><p>Most recent profiles in your workspace</p></div><button className={styles.filterButton}>Filter &amp; Sort <ChevronDown size={14} /></button></div><div className={styles.tableWrap}><table><thead><tr><th>Candidate</th><th>Role / Dept</th><th>Match Score</th><th>Status</th></tr></thead><tbody>{candidates.length === 0 ? <tr><td colSpan={4}><span className={styles.emptyState}>No resume data is available yet. Upload resumes to populate this view.</span></td></tr> : candidates.map((candidate) => <tr key={candidate.id}><td><span className={styles.avatar} style={{ background: `${candidate.color}18`, color: candidate.color }}>{initials(candidate.name)}</span><span className={styles.candidateName}>{candidate.name}</span></td><td className={styles.role}>{candidate.role}</td><td><span className={styles.notAvailable}>Not provided</span></td><td><span className={styles.status} style={{ color: candidate.color, background: `${candidate.color}14` }}>{candidate.status}</span></td></tr>)}</tbody></table></div></article><article className={`${styles.card} ${styles.summaryCard}`}><div className={styles.cardHeading}><div><h2>Pipeline Composition</h2><p>Where candidates are today</p></div><BriefcaseBusiness size={17} className={styles.mutedIcon} /></div><div className={styles.summaryList}>{statusData.map((item) => <div className={styles.summaryRow} key={item.name}><span className={styles.summaryIcon} style={{ color: item.color, background: `${item.color}14` }}><i style={{ background: item.color }} /></span><span>{item.name}</span><b>{item.count} {item.count === 1 ? "candidate" : "candidates"}</b></div>)}</div><div className={styles.summaryFooter}><span><CheckCircle2 size={16} /> Pipeline health</span><strong>{stats.total ? "On track" : "No activity"}</strong></div></article></section>
  </main>;
}
