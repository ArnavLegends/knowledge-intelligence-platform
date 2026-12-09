import { useEffect, useId, useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import type { ResponseBlock } from "../types/api";
import { Markdown } from "./Markdown";

function diagramCode(block: ResponseBlock) {
  const nodes = block.nodes ?? [];
  const edges = block.edges ?? [];
  if (nodes.length === 0 || nodes.length > 30 || edges.length > 60) return "";
  const ids = new Map(nodes.map((node, index) => [node.id, `node${index}`]));
  if (ids.size !== nodes.length || edges.some((edge) => !ids.has(edge.source) || !ids.has(edge.target))) return "";
  const label = (value: string) => value.slice(0, 100).replace(/[^\p{L}\p{N} .,:/%()+_-]/gu, " ");
  return ["flowchart TD", ...nodes.map((node) => `${ids.get(node.id)}["${label(node.label)}"]`),
    ...edges.map((edge) => `${ids.get(edge.source)} -->${edge.label ? `|"${label(edge.label)}"|` : ""} ${ids.get(edge.target)}`)].join("\n");
}

function Diagram({block, dark}: {block: ResponseBlock; dark: boolean}) {
  const id = useId().replace(/:/g, "");
  const code = diagramCode(block);
  const [svg, setSvg] = useState("");
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    setSvg("");
    setError(false);
    if (!code) return;
    void import("mermaid").then(async ({default: mermaid}) => {
      if (!active) return;
      mermaid.initialize({startOnLoad: false, securityLevel: "strict", htmlLabels: false,
        maxTextSize: 9000, maxEdges: 60, theme: dark ? "dark" : "neutral"});
      await mermaid.parse(code);
      if (!active) return;
      const result = await mermaid.render(`kip-diagram-${id}`, code);
      if (active) setSvg(result.svg);
    }).catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [code, dark, id]);
  if (!code || error) return <p className="notice">The diagram could not be displayed.</p>;
  if (!svg) return <p role="status" className="muted">Drawing diagram…</p>;
  return <div className="table-wrap" dangerouslySetInnerHTML={{__html: svg}} />;
}

function Chart({block}: {block: ResponseBlock}) {
  const rows = block.data?.slice(0, 300);
  const {x_key: x, y_key: y} = block;
  if (!rows?.length || !x || !y || !rows.some((row) => typeof row[y] === "number")) return null;
  const background = {background: "var(--surface)", color: "var(--text)", borderColor: "var(--border)"};
  const axes = <><CartesianGrid stroke="var(--border)" strokeDasharray="3 3" /><XAxis dataKey={x} stroke="var(--muted)" fontSize={12} /><YAxis stroke="var(--muted)" fontSize={12} /><Tooltip contentStyle={background} itemStyle={{color: "var(--text)"}} /></>;
  return <div className="panel stack"><h3>{block.title ?? "Chart"}</h3><div style={{height: 270, minWidth: 0}}>
    <ResponsiveContainer width="100%" height="100%">
      {block.chart_type === "line" ? <LineChart data={rows}>{axes}<Line dataKey={y} stroke="var(--primary)" strokeWidth={2} isAnimationActive={false} /></LineChart>
        : block.chart_type === "area" ? <AreaChart data={rows}>{axes}<Area dataKey={y} stroke="var(--primary)" fill="var(--primary-muted)" isAnimationActive={false} /></AreaChart>
        : block.chart_type === "scatter" ? <ScatterChart><CartesianGrid stroke="var(--border)" /><XAxis dataKey={x} type="number" stroke="var(--muted)" /><YAxis dataKey={y} type="number" stroke="var(--muted)" /><Tooltip contentStyle={background} /><Scatter data={rows} fill="var(--primary)" isAnimationActive={false} /></ScatterChart>
        : <BarChart data={rows}>{axes}<Bar dataKey={y} fill="var(--primary)" radius={[4, 4, 0, 0]} isAnimationActive={false} /></BarChart>}
    </ResponsiveContainer>
  </div></div>;
}

export function ResponseBlockRenderer({blocks, dark}: {blocks: ResponseBlock[]; dark: boolean}) {
  if (!blocks.length) return null;
  return <div className="stack">{blocks.map((block, index) => {
    switch (block.type) {
      case "heading": return <h3 key={index}>{block.text}</h3>;
      case "paragraph": return <Markdown key={index} text={block.text ?? ""} />;
      case "metric": return <div key={index} className="metric"><span>{block.label}</span><strong>{block.value} {block.unit}</strong>{block.source_ref && <small>{block.source_ref}</small>}</div>;
      case "warning": return <p key={index} className="notice">{block.text}</p>;
      case "diagram": return <div key={index} className="panel stack">{block.title && <h3>{block.title}</h3>}<Diagram block={block} dark={dark} /></div>;
      case "chart": return <Chart key={index} block={block} />;
      case "table": return <div key={index} className="table-wrap">{block.title && <h3>{block.title}</h3>}<table><thead><tr>{block.columns?.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{block.rows?.map((row, index) => <tr key={index}>{block.columns?.map((column) => <td key={column}>{String(row[column] ?? "—")}</td>)}</tr>)}</tbody></table></div>;
      default: return null;
    }
  })}</div>;
}
