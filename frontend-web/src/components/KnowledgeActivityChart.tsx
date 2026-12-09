import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export default function KnowledgeActivityChart({points}: {points: {label: string; documents: number}[]}) {
  return <ResponsiveContainer width="100%" height={220}>
    <AreaChart data={points} margin={{ top: 12, right: 16, left: 0, bottom: 0 }}>
      <defs><linearGradient id="knowledge-activity-fill" x1="0" x2="0" y1="0" y2="1">
        <stop offset="0%" stopColor="var(--primary)" stopOpacity={0.28} />
        <stop offset="100%" stopColor="var(--primary)" stopOpacity={0.02} />
      </linearGradient></defs>
      <CartesianGrid vertical={false} stroke="var(--border)" />
      <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} minTickGap={24} />
      <YAxis allowDecimals={false} width={32} axisLine={false} tickLine={false} tick={{ fill: "var(--muted)", fontSize: 12 }} />
      <Tooltip contentStyle={{ background: "var(--surface)", color: "var(--text)", borderColor: "var(--border)", borderRadius: 8 }} />
      <Area type="monotone" name="Documents" dataKey="documents" stroke="var(--primary)" strokeWidth={2.5} fill="url(#knowledge-activity-fill)" activeDot={{ r: 5 }} isAnimationActive={false} />
    </AreaChart>
  </ResponsiveContainer>;
}
