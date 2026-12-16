
"use client";

import { useEffect, useState } from "react";
import {
  RefreshCw,
  Loader2,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiRequest } from "@/lib/api";

type DashboardStats = {
  total: number;
  new: number;
  shortlisted: number;
  selected: number;
  rejected: number;
};

const colors = ["#6375ed", "#e9ad52", "#36a779", "#df7771"];

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats>({
    total: 0,
    new: 0,
    shortlisted: 0,
    selected: 0,
    rejected: 0,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function fetchStats() {
    setLoading(true);
    setError("");

    try {
      const data = await apiRequest<DashboardStats>(
        "/api/dashboard/stats"
      );
      setStats(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load dashboard statistics."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fetchStats();
    }, 0);

    return () => window.clearTimeout(timer);
  }, []);

  const chartData = [
    { name: "New", count: stats.new },
    { name: "Shortlisted", count: stats.shortlisted },
    { name: "Selected", count: stats.selected },
    { name: "Rejected", count: stats.rejected },
  ];

  const cards = [
    {
      label: "Total candidates",
      value: stats.total,
      foot: "All CVs in workspace",
      color: "#6375ed",
    },
    {
      label: "New",
      value: stats.new,
      foot: "Awaiting review",
      color: "#6389d9",
    },
    {
      label: "Shortlisted",
      value: stats.shortlisted,
      foot: "Moving forward",
      color: "#e9ad52",
    },
    {
      label: "Selected",
      value: stats.selected,
      foot: "Final selections",
      color: "#36a779",
    },
  ];

  return (
    <div className="mx-auto max-w-7xl">
      <header className="page-heading">
        <div>
          <div className="eyebrow">OVERVIEW</div>
          <h1 className="page-title">Dashboard</h1>
          <p className="page-subtitle">
            Here&apos;s what&apos;s happening across your candidate pipeline.
          </p>
        </div>

        <button
          onClick={() => void fetchStats()}
          disabled={loading}
          className="btn ghost flex items-center gap-2"
        >
          {loading ? (
            <Loader2 size={15} className="animate-spin" />
          ) : (
            <RefreshCw size={15} />
          )}
          Refresh
        </button>
      </header>

      {error && (
        <div
          role="alert"
          className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <p>{error}</p>
          <button
            onClick={() => void fetchStats()}
            className="font-semibold underline"
          >
            Try again
          </button>
        </div>
      )}

      <section className="stat-grid">
        {cards.map((card) => (
          <div className="stat-card" key={card.label}>
            <div className="stat-label">
              <span
                className="stat-dot"
                style={{ background: card.color }}
              />
              {card.label}
            </div>

            <div className="stat-value">
              {loading ? "..." : card.value}
            </div>

            <div className="stat-foot">{card.foot}</div>
          </div>
        ))}
      </section>

      <section className="dashboard-grid">
        <div className="panel">
          <h2 className="panel-title">Candidate pipeline</h2>
          <p className="panel-subtitle">
            Candidates by current review status
          </p>

          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={chartData}
                margin={{ top: 10, right: 10, left: -20, bottom: 0 }}
              >
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="#edf0f5"
                />

                <XAxis
                  dataKey="name"
                  tick={{ fontSize: 10, fill: "#8792a5" }}
                  axisLine={false}
                  tickLine={false}
                />

                <YAxis
                  allowDecimals={false}
                  tick={{ fontSize: 10, fill: "#8792a5" }}
                  axisLine={false}
                  tickLine={false}
                />

                <Tooltip />

                <Bar dataKey="count" radius={[5, 5, 0, 0]}>
                  {chartData.map((entry, index) => (
                    <Cell
                      key={entry.name}
                      fill={colors[index]}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="panel">
          <h2 className="panel-title">Status distribution</h2>
          <p className="panel-subtitle">
            Share of all candidates
          </p>

          <div style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={chartData}
                  dataKey="count"
                  nameKey="name"
                  innerRadius={55}
                  outerRadius={83}
                  paddingAngle={3}
                >
                  {chartData.map((entry, index) => (
                    <Cell
                      key={entry.name}
                      fill={colors[index]}
                    />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>

          <div className="flex flex-wrap gap-3 text-xs text-slate-500">
            {chartData.map((item, index) => (
              <span key={item.name}>
                <i
                  className="stat-dot"
                  style={{ background: colors[index] }}
                />
                {item.name} · {item.count}
              </span>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
