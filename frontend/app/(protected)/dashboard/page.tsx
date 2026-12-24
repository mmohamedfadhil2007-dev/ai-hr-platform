"use client";

import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  ArrowRightLeft, BriefcaseBusiness, CalendarDays, Check, CheckCircle2, ChevronDown, ChevronRight, Clock3,
  FileText, MoreHorizontal, RefreshCw, Target, Users, ChartColumn, ChartPie, ArrowUp, ArrowDown,
} from "lucide-react";
import { apiRequest } from "@/lib/api";
import CandidateDrawer, { type DrawerCandidate } from "@/components/CandidateDrawer";
import styles from "./dashboard.module.css";

type Status = "new" | "shortlisted" | "selected" | "rejected";
type DashboardStats = { total: number; new: number; shortlisted: number; selected: number; rejected: number };
type RoleOption = { value: string; label: string; count: number; kind: string };
type Resume = {
  id: number;
  filename: string;
  candidate_name: string;
  email?: string | null;
  phone?: string | null;
  skills?: string[];
  experience_years?: number;
  summary?: string;
  status: Status;
  pipeline_status?: string;
  uploaded_at?: string | null;
};
type CandidateRow = { resume: Resume; name: string; role: string; status: string; color: string; soft: string; ink: string };

const STATUS_META: Record<Status, { label: string; color: string; soft: string; ink: string; from: string; to: string }> = {
  new: { label: "New", color: "#3b82f6", soft: "#dbeafe", ink: "#2563eb", from: "#4d9bff", to: "#2f6df0" },
  shortlisted: { label: "Shortlisted", color: "#7c5cf5", soft: "#e6e0fd", ink: "#5b3fe0", from: "#9a7dff", to: "#6a45ec" },
  selected: { label: "Selected", color: "#10b981", soft: "#d6f6e8", ink: "#0e9f6e", from: "#2fd58f", to: "#0fb37a" },
  rejected: { label: "Rejected", color: "#f43f5e", soft: "#ffdce4", ink: "#e11d48", from: "#ff6b86", to: "#f43f5e" },
};
const EMPTY_STATS: DashboardStats = { total: 0, new: 0, shortlisted: 0, selected: 0, rejected: 0 };
const PERIOD_MAP: Record<string, string> = {
  "This Month": "this_month",
  "Last 30 days": "last_30_days",
  "This Quarter": "this_quarter",
};

function initials(name: string) { return name.split(" ").filter(Boolean).map((part) => part[0]).join("").slice(0, 2).toUpperCase(); }
function liveCandidate(resume: Resume): CandidateRow {
  const meta = STATUS_META[resume.status] ?? STATUS_META.new;
  const roleHint = Array.isArray(resume.skills) && resume.skills.length > 0
    ? resume.skills.slice(0, 2).join(" · ")
    : "Role not provided";
  return { resume, name: resume.candidate_name || resume.filename, role: roleHint, status: meta.label, color: meta.color, soft: meta.soft, ink: meta.ink };
}

function periodCutoff(periodLabel: string): number {
  const now = new Date();
  if (periodLabel === "Last 30 days") return now.getTime() - 30 * 24 * 3600 * 1000;
  if (periodLabel === "This Quarter") return new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1).getTime();
  return new Date(now.getFullYear(), now.getMonth(), 1).getTime();
}

function monthTrend(resumes: Resume[], match: (r: Resume) => boolean) {
  const now = new Date();
  const thisStart = new Date(now.getFullYear(), now.getMonth(), 1).getTime();
  const lastStart = new Date(now.getFullYear(), now.getMonth() - 1, 1).getTime();
  let current = 0; let previous = 0;
  for (const r of resumes) {
    if (!match(r) || !r.uploaded_at) continue;
    const t = new Date(r.uploaded_at).getTime();
    if (t >= thisStart) current += 1; else if (t >= lastStart) previous += 1;
  }
  return previous === 0 ? (current > 0 ? 100 : 0) : Math.round(((current - previous) / previous) * 100);
}

function smooth(values: number[], passes = 3) {
  let out = values;
  for (let p = 0; p < passes; p++) out = out.map((v, i) => { const a = out[Math.max(0, i - 1)]; const b = out[Math.min(out.length - 1, i + 1)]; return (a + 2 * v + b) / 4; });
  return out;
}

function sparkSeries(resumes: Resume[], match: (r: Resume) => boolean) {
  const days = 14; const day = 24 * 3600 * 1000; const end = Date.now();
  const stamps = resumes.filter(match).map((r) => (r.uploaded_at ? new Date(r.uploaded_at).getTime() : 0));
  const raw = Array.from({ length: days }, (_, i) => { const bucketEnd = end - (days - 1 - i) * day; return stamps.filter((t) => t <= bucketEnd).length; });
  return smooth(raw);
}

function Sparkline({ values, color, max }: { values: number[]; color: string; max: number }) {
  const id = useId().replace(/:/g, "");
  const data = values.map((v, i) => ({ i, v }));
  return <ResponsiveContainer width="100%" height="100%">
    <AreaChart data={data} margin={{ top: 4, right: 2, left: 2, bottom: 2 }}><YAxis hide domain={[0, Math.max(max, 1)]} />
      <defs><linearGradient id={`sp${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={color} stopOpacity={0.28} /><stop offset="100%" stopColor={color} stopOpacity={0} /></linearGradient></defs>
      <Area type="basis" dataKey="v" stroke={color} strokeWidth={2.6} fill={`url(#sp${id})`} dot={false} activeDot={false} isAnimationActive animationDuration={900} animationEasing="ease-in-out" />
    </AreaChart>
  </ResponsiveContainer>;
}

function Dropdown({
  icon,
  options,
  value,
  onChange,
  primary,
  label,
  disabled,
}: {
  icon: ReactNode;
  options: string[];
  value: string;
  onChange: (val: string) => void;
  primary?: boolean;
  label: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function onDown(e: MouseEvent) { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); }
    function onKey(e: KeyboardEvent) { if (e.key === "Escape") setOpen(false); }
    document.addEventListener("mousedown", onDown); document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, []);
  return <div className={styles.dropdown} ref={ref}>
    <button
      type="button"
      className={`${styles.selectWrap} ${primary ? styles.selectPrimary : ""} ${disabled ? styles.selectDisabled : ""}`}
      onClick={() => { if (!disabled) setOpen((o) => !o); }}
      aria-haspopup="listbox"
      aria-expanded={open}
      aria-label={label}
      disabled={disabled}
      title={disabled ? "No roles available yet" : undefined}
    >
      {icon}<span>{value}</span><ChevronDown size={14} className={`${styles.caret} ${open ? styles.caretOpen : ""}`} />
    </button>
    {open && !disabled && <ul className={styles.menu} role="listbox">{options.map((opt) => <li key={opt}><button type="button" role="option" aria-selected={opt === value} className={opt === value ? styles.menuActive : ""} onClick={() => { onChange(opt); setOpen(false); }}>{opt}{opt === value && <Check size={14} />}</button></li>)}</ul>}
  </div>;
}

function Trend({ pct }: { pct: number }) {
  const down = pct < 0;
  return <span className={`${styles.trend} ${down ? styles.trendDown : ""}`}>{down ? <ArrowDown size={12} strokeWidth={3} /> : <ArrowUp size={12} strokeWidth={3} />}<b>{Math.abs(pct)}%</b> vs last month</span>;
}

export default function DashboardPage() {
  const router = useRouter();
  const [stats, setStats] = useState<DashboardStats>(EMPTY_STATS);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [roles, setRoles] = useState<RoleOption[]>([]);
  const [period, setPeriod] = useState("This Month");
  const [selectedRole, setSelectedRole] = useState("All roles");
  const [activeCandidate, setActiveCandidate] = useState<DrawerCandidate | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!error) return;
    const timer = window.setTimeout(() => setError(""), 5000);
    return () => window.clearTimeout(timer);
  }, [error]);

  const fetchDashboard = useCallback(async (roleValue: string, periodLabel: string) => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams();
      if (roleValue && roleValue !== "All roles") params.set("role", roleValue);
      if (PERIOD_MAP[periodLabel]) params.set("period", PERIOD_MAP[periodLabel]);
      const qs = params.toString() ? `?${params.toString()}` : "";

      const [dashboardStats, resumeData, roleData] = await Promise.all([
        apiRequest<DashboardStats>(`/api/dashboard/stats${qs}`),
        apiRequest<Resume[]>("/api/resumes"),
        apiRequest<{ roles: RoleOption[] }>("/api/dashboard/roles").catch(() => ({ roles: [] })),
      ]);
      setStats(dashboardStats);
      setResumes(Array.isArray(resumeData) ? resumeData : []);
      setRoles(Array.isArray(roleData?.roles) ? roleData.roles : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load dashboard data.");
      setResumes([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void fetchDashboard(selectedRole, period), 0);
    return () => window.clearTimeout(timer);
  }, [fetchDashboard, selectedRole, period]);

  // Filter candidate rows consistently with the selected period & role.
  const cutoff = periodCutoff(period);
  const roleLower = selectedRole !== "All roles" ? selectedRole.toLowerCase() : "";
  const filteredResumes = resumes.filter((r) => {
    if (r.uploaded_at) {
      const ts = new Date(r.uploaded_at).getTime();
      if (ts < cutoff) return false;
    }
    if (roleLower) {
      const skillsText = Array.isArray(r.skills) ? r.skills.join(" ").toLowerCase() : "";
      const summaryText = (r.summary || "").toLowerCase();
      if (!skillsText.includes(roleLower) && !summaryText.includes(roleLower)) return false;
    }
    return true;
  });

  const candidates = filteredResumes.map(liveCandidate);
  const roleOptions = ["All roles", ...roles.map((r) => r.label)];
  const order: Status[] = ["new", "shortlisted", "selected", "rejected"];
  const statusData = order.map((key) => ({ key, name: STATUS_META[key].label, count: stats[key], color: STATUS_META[key].color }));
  const splitData = (["new", "rejected", "selected", "shortlisted"] as Status[]).map((key) => ({ key, name: STATUS_META[key].label, count: stats[key] }));
  const splitTotal = splitData.reduce((sum, item) => sum + item.count, 0);
  const progressCount = stats.shortlisted + stats.selected;
  const matchRate = stats.total ? Math.round((progressCount / stats.total) * 100) : 0;
  const hiredPct = stats.total ? Math.min(100, (stats.selected / stats.total) * 100) : 0;
  const barMax = Math.max(4, ...statusData.map((d) => d.count));

  const kpis = [
    { label: "Total Resumes", value: stats.total, icon: FileText, tone: styles.toneBlue, color: "#3b82f6", trend: monthTrend(filteredResumes, () => true), spark: sparkSeries(filteredResumes, () => true) },
    { label: "New / Applied", value: stats.new, icon: Users, tone: styles.toneGreen, color: "#10b981", trend: monthTrend(filteredResumes, (r) => r.status === "new"), spark: sparkSeries(filteredResumes, (r) => r.status === "new") },
    { label: "Shortlisted", value: stats.shortlisted, icon: ArrowRightLeft, tone: styles.toneOrange, color: "#f97316", trend: monthTrend(filteredResumes, (r) => r.status === "shortlisted"), spark: sparkSeries(filteredResumes, (r) => r.status === "shortlisted") },
  ];

  function handleDrawerUpdated(updated: DrawerCandidate) {
    setActiveCandidate(updated);
    setResumes((prev) =>
      prev.map((r) => (r.id === updated.id ? { ...r, ...updated, skills: Array.isArray(updated.skills) ? updated.skills : r.skills } : r))
    );
  }

  return <div className={styles.dashboard}>
    <header className={styles.header}>
      <div className={styles.headerCopy}><div className={styles.eyebrow}>WORKSPACE OVERVIEW</div><h1>Dashboard</h1><p>Live overview of your candidate pipeline and hiring activity.</p></div>
      <div className={styles.filters}>
        <Dropdown primary label="Date range" icon={<Clock3 size={16} />} options={["This Month", "Last 30 days", "This Quarter"]} value={period} onChange={setPeriod} />
        <Dropdown label="Role filter" icon={<BriefcaseBusiness size={16} />} options={roleOptions} value={selectedRole} onChange={setSelectedRole} disabled={roles.length === 0} />
        <button className={styles.refreshButton} onClick={() => void fetchDashboard(selectedRole, period)} disabled={loading} aria-label="Refresh dashboard"><RefreshCw size={16} className={loading ? styles.spin : ""} /> Refresh</button>
      </div>
    </header>
    {error && <div className={styles.alert} role="alert"><span>{error}</span><button onClick={() => void fetchDashboard(selectedRole, period)}>Try again</button></div>}

    <section className={styles.kpiGrid} aria-label="Key metrics">
      {kpis.map((kpi) => { const Icon = kpi.icon; return <article className={`${styles.kpiCard} ${kpi.tone}`} key={kpi.label}>
        <div className={styles.kpiTop}><span className={styles.iconBox}><Icon size={18} /></span><button className={styles.cardMenu} aria-label={`More options for ${kpi.label}`}><MoreHorizontal size={16} /></button></div>
        <div className={styles.kpiLabel}>{kpi.label}</div>
        <strong>{loading ? "—" : kpi.value}</strong>
        <Trend pct={kpi.trend} />
        <div className={styles.spark}><Sparkline values={kpi.spark} color={kpi.color} max={Math.max(stats.total, 1)} /></div>
      </article>; })}
      <article className={`${styles.kpiCard} ${styles.toneTeal}`}>
        <div className={styles.kpiTop}><span className={styles.iconBox}><CheckCircle2 size={18} /></span><button className={styles.cardMenu} aria-label="More options for Closed / Hired"><MoreHorizontal size={16} /></button></div>
        <div className={styles.kpiLabel}>Closed / Hired</div>
        <strong>{loading ? "—" : `${stats.selected} of ${Math.max(stats.total, stats.selected)}`}</strong>
        <span className={styles.kpiFoot}>Final selection</span>
        <div className={styles.progressTrack}><span style={{ width: `${hiredPct}%` }} /></div>
        <div className={styles.hiredBadge} aria-hidden="true"><span><Check size={30} strokeWidth={3.2} /></span></div>
      </article>
    </section>

    <section className={styles.chartGrid}>
      <article className={`${styles.card} ${styles.pipelineCard}`}>
        <div className={styles.cardHeading}><span className={styles.headIcon}><ChartColumn size={20} /></span><div><h2>Candidate Pipeline Activity</h2><p>Current candidate volume by workflow status</p></div><span className={styles.liveDot}><i /> Live pipeline</span></div>
        <div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><BarChart data={statusData} margin={{ top: 22, right: 8, left: -22, bottom: 0 }}>
          <defs>{order.map((key) => <linearGradient key={key} id={`bar-${key}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={STATUS_META[key].from} /><stop offset="100%" stopColor={STATUS_META[key].to} /></linearGradient>)}</defs>
          <CartesianGrid vertical={false} stroke="#e8eaf6" />
          <XAxis dataKey="name" axisLine={{ stroke: "#d9dcee" }} tickLine={false} tick={{ fill: "#475169", fontSize: 12 }} />
          <YAxis allowDecimals={false} domain={[0, barMax]} axisLine={{ stroke: "#d9dcee" }} tickLine={false} tick={{ fill: "#475169", fontSize: 12 }} />
          <Tooltip cursor={{ fill: "rgb(124 92 245 / 6%)" }} contentStyle={{ borderRadius: 12, border: "1px solid #e4e6f5", boxShadow: "0 10px 24px rgb(79 70 229 / 12%)" }} />
          <Bar dataKey="count" radius={[8, 8, 2, 2]} barSize={64}>
            {statusData.map((entry) => <Cell key={entry.key} fill={`url(#bar-${entry.key})`} />)}
            <LabelList dataKey="count" position="top" style={{ fill: "#1e2540", fontSize: 13, fontWeight: 700 }} />
          </Bar>
        </BarChart></ResponsiveContainer></div>
        <div className={styles.legend}>{statusData.map((item) => <span key={item.name}><i style={{ background: item.color }} />{item.name}<b>{item.count}</b></span>)}</div>
      </article>

      <article className={`${styles.card} ${styles.donutCard}`}>
        <div className={styles.cardHeading}><span className={`${styles.headIcon} ${styles.headIconRing}`}><Target size={20} /></span><div><h2>Shortlist / Match Rate</h2><p>Progressed candidates</p></div><button className={styles.cardMenu} aria-label="More options for match rate"><MoreHorizontal size={16} /></button></div>
        <div className={styles.donut}>
          <ResponsiveContainer width="100%" height="100%"><PieChart>
            <defs><linearGradient id="matchGrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stopColor="#35d58f" /><stop offset="100%" stopColor="#0fb0b8" /></linearGradient></defs>
            <Pie data={[{ value: matchRate }, { value: 100 - matchRate }]} dataKey="value" innerRadius="74%" outerRadius="94%" startAngle={90} endAngle={-270} stroke="none" cornerRadius={matchRate > 0 && matchRate < 100 ? 10 : 0} isAnimationActive={false}>
              <Cell fill="url(#matchGrad)" /><Cell fill="#e2e5fb" />
            </Pie>
          </PieChart></ResponsiveContainer>
          <strong>{matchRate}%</strong>
        </div>
        <div className={styles.centerLegend}><span><i className={styles.emeraldDot} />Shortlisted + selected</span><small>{progressCount} {progressCount === 1 ? "candidate" : "candidates"}</small></div>
      </article>

      <article className={`${styles.card} ${styles.sourceCard}`}>
        <div className={styles.cardHeading}><span className={`${styles.headIcon} ${styles.headIconPlain}`}><ChartPie size={20} /></span><div><h2>Status Split</h2></div><button className={styles.cardMenu} aria-label="More options for status split"><MoreHorizontal size={16} /></button></div>
        <div className={styles.pie}><ResponsiveContainer width="100%" height="100%"><PieChart>
          <defs>{order.map((key) => <linearGradient key={key} id={`pie-${key}`} x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stopColor={STATUS_META[key].from} /><stop offset="100%" stopColor={STATUS_META[key].to} /></linearGradient>)}</defs>
          <Pie data={splitTotal ? splitData : [{ key: "empty", name: "None", count: 1 }]} dataKey="count" nameKey="name" innerRadius="60%" outerRadius="96%" startAngle={90} endAngle={-270} paddingAngle={splitTotal ? 2 : 0} stroke="none" isAnimationActive={false}>
            {splitTotal ? splitData.map((entry) => <Cell key={entry.key} fill={`url(#pie-${entry.key})`} />) : <Cell fill="#e2e5fb" />}
          </Pie>
          {splitTotal > 0 && <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e4e6f5" }} />}
        </PieChart></ResponsiveContainer></div>
        <div className={styles.miniLegend}>{statusData.map((item) => <span key={item.name}><i style={{ background: item.color }} />{item.name}<b>{item.count}</b></span>)}</div>
      </article>
    </section>

    <section className={styles.bottomGrid}>
      <article className={`${styles.card} ${styles.tableCard}`}>
        <div className={styles.cardHeading}><span className={`${styles.headIcon} ${styles.headIconPlain}`}><Users size={20} /></span><div><h2>Candidate Status</h2><p>Most recent profiles in your workspace</p></div><button className={styles.filterButton} onClick={() => router.push("/resumes")}>View All <ChevronRight size={14} /></button></div>
        <div className={styles.tableWrap}><table><thead><tr><th>Candidate</th><th>Role / Skills</th><th>Match Score</th><th>Status</th><th aria-hidden="true" /></tr></thead>
          <tbody>{candidates.length === 0 ? <tr><td colSpan={5}><span className={styles.emptyState}>No resume data matches the current filter. Upload resumes to populate this view.</span></td></tr> : candidates.map((c) => <tr
            key={c.resume.id}
            className={styles.clickableRow}
            onClick={() => setActiveCandidate(c.resume)}
          >
            <td><span className={styles.avatar} style={{ background: c.soft, color: c.ink }}>{initials(c.name)}</span><span className={styles.candidateName}>{c.name}</span></td>
            <td className={styles.role}>{c.role}</td>
            <td className={styles.role}>—</td>
            <td><span className={styles.status} style={{ color: c.ink, background: c.soft }}>{c.status}</span></td>
            <td className={styles.chevron}>
              <button
                type="button"
                className={styles.rowArrowBtn}
                onClick={(e) => { e.stopPropagation(); setActiveCandidate(c.resume); }}
                aria-label={`Open profile for ${c.name}`}
              >
                <ChevronRight size={16} />
              </button>
            </td>
          </tr>)}</tbody></table></div>
      </article>

      <article className={`${styles.card} ${styles.summaryCard}`}>
        <div className={styles.cardHeading}><span className={`${styles.headIcon} ${styles.headIconRing}`}><ChartPie size={20} /></span><div><h2>Pipeline Composition</h2><p>Where candidates are today</p></div><button className={styles.calendarButton} aria-label="Calendar"><CalendarDays size={16} /></button></div>
        <div className={styles.summaryBody}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={styles.illustration} src="/pipeline-illustration.png" alt="" aria-hidden="true" />
          <div className={styles.summaryList}>{statusData.map((item) => <button
            type="button"
            className={styles.summaryRow}
            key={item.name}
            onClick={() => router.push(`/resumes?status=${item.key}`)}
          ><i style={{ background: item.color }} /><span>{item.name}</span><b>{item.count} {item.count === 1 ? "candidate" : "candidates"}</b><ChevronRight size={14} /></button>)}</div>
        </div>
      </article>
    </section>

    <CandidateDrawer candidate={activeCandidate} onClose={() => setActiveCandidate(null)} onUpdated={handleDrawerUpdated} />
  </div>;
}
