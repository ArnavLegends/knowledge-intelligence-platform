import { Markdown } from "../components/Markdown";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, Download, FileSpreadsheet, SlidersHorizontal } from "lucide-react";
import { ResponseBlockRenderer } from "../components/ResponseBlockRenderer";
import { download, Empty, ErrorMessage, PageTitle, useRequestSignal } from "../components/ui";
import { endpointUnavailable, kipApi } from "../services/api";
import type { AgentResponse, AnalyticsRequest, AnalyticsResult, DocumentItem, NumericOp, WorkspaceCredentials } from "../types/api";

const operations: Record<AnalyticsRequest["operation"], string> = {
  inspect: "Preview", describe: "Descriptive statistics", aggregate: "Aggregate", group_by: "Group by",
  correlation: "Correlation", period_comparison: "Period growth", filter: "Filter rows",
  top_n: "Sort and rank", duplicates: "Find duplicate rows", quality: "Data quality",
};
const statistics: Record<NumericOp, string> = {
  sum: "Sum", mean: "Mean", median: "Median", min: "Minimum", max: "Maximum", count: "Count",
  distinct_count: "Distinct count", std: "Standard deviation", var: "Variance", percentile: "Percentile",
};

export function DataIntelligence({docs, credentials, dark}: {docs: DocumentItem[]; credentials: WorkspaceCredentials; dark: boolean}) {
  const ready = useQuery({
    queryKey: ["workspace", credentials.workspaceId, "analytics-datasets"],
    queryFn: async ({signal}) => {
      try {return await kipApi.analyticsDatasets(credentials, signal);}
      catch (error) {if (endpointUnavailable(error)) return null; throw error;}
    },
  });
  const datasets = ready.data ?? (ready.isSuccess ? docs.filter((doc) => doc.analytics_ready ?? /\.(csv|tsv|xlsx)$/i.test(doc.filename)) : []);
  const [selected, setSelected] = useState("");
  const dataset = datasets.find((doc) => doc.document_id === selected) ?? datasets[0];
  return <section className="stack">
    <PageTitle title="Data Intelligence" description="Explore worksheets and calculate results from the source rows." />
    {ready.isPending && <p className="panel item-skeleton" role="status">Loading validated datasets…</p>}
    <ErrorMessage>{ready.error?.message}</ErrorMessage>
    {ready.isSuccess && !dataset && <Empty title="Upload a dataset">Add a CSV, TSV or XLSX file in Document Library.</Empty>}
    {dataset && (
      <Dataset key={dataset.document_id} dataset={dataset} datasets={datasets} onDatasetChange={setSelected} credentials={credentials} dark={dark} />
    )}
  </section>;
}

function Dataset({dataset, datasets, onDatasetChange, credentials, dark}: {
  dataset: DocumentItem; datasets: DocumentItem[]; onDatasetChange: (id: string) => void;
  credentials: WorkspaceCredentials; dark: boolean;
}) {
  const [sheet, setSheet] = useState("");
  const [offset, setOffset] = useState(0);
  const preview = useQuery<AnalyticsResult>({queryKey: ["workspace", credentials.workspaceId, "dataset", dataset.document_id, sheet, offset],
    placeholderData: (previous, query) => query?.queryKey[4] === sheet ? previous : undefined,
    queryFn: ({signal}) => kipApi.runAnalytics(credentials, {document_id: dataset.document_id, operation: "inspect", sheet_name: sheet || undefined, offset}, signal)});
  const data = preview.data;
  const columns = (data?.values.columns ?? []) as string[];
  const sheets = (data?.values.sheets ?? []) as string[];
  const types = (data?.values.dtypes ?? {}) as Record<string, string>;
  const missing = (data?.values.missing ?? {}) as Record<string, number>;
  return <div className="analytics-layout">
    <section className="panel stack dataset-panel">
      <h2 className="section-title"><FileSpreadsheet size={19} /> Dataset preview</h2>
      <label>Dataset<select value={dataset.document_id} onChange={(event) => onDatasetChange(event.target.value)}>{datasets.map((doc) => <option key={doc.document_id} value={doc.document_id}>{doc.filename}</option>)}</select></label>
      {dataset.semantic_ready === false && <p className="notice">Ready for calculations. Search indexing is still pending.</p>}
      {sheets.length > 0 && <label>Worksheet<select value={sheet || data?.sheet_name || ""} onChange={(event) => {setOffset(0); setSheet(event.target.value);}}>{sheets.map((name) => <option key={name}>{name}</option>)}</select></label>}
      {preview.isPending && <p role="status" className="muted">Loading the source rows…</p>}
      {preview.isError && <ErrorMessage>{preview.error.message}</ErrorMessage>}
      {data && <>
        <p className="muted panel-caption">{data.row_count.toLocaleString()} {data.is_complete ? "rows" : "rows read"} · {columns.length} columns</p>
        {data.warnings.map((warning) => <p key={warning} className="notice">{warning}</p>)}
        <ResponseBlockRenderer blocks={[{type: "table", columns, rows: data.table_rows}]} dark={dark} />
        {data.row_count > 25 && <div className="actions"><button className="button" disabled={offset === 0} onClick={() => setOffset(offset - 25)}>Previous rows</button><button className="button" disabled={offset + 25 >= data.row_count} onClick={() => setOffset(offset + 25)}>Next rows</button></div>}
        <details><summary>Columns and missing values</summary><div className="table-wrap"><table><thead><tr><th>Column</th><th>Type</th><th>Missing</th></tr></thead><tbody>{columns.map((column) => <tr key={column}><td>{column}</td><td>{types[column]}</td><td>{missing[column]}</td></tr>)}</tbody></table></div></details>
      </>}
    </section>
    {columns.length > 0 && <AnalysisControls key={sheet || "default"} id={dataset.document_id} sheet={data?.sheet_name} columns={columns} credentials={credentials} dark={dark} />}
  </div>;
}

function AnalysisControls({id, sheet, columns, credentials, dark}: {id: string; sheet?: string; columns: string[]; credentials: WorkspaceCredentials; dark: boolean}) {
  const signalForRequest = useRequestSignal();
  const [operation, setOperation] = useState<AnalyticsRequest["operation"]>("describe");
  const [column, setColumn] = useState(columns[0]);
  const [second, setSecond] = useState(columns[1] ?? columns[0]);
  const [op, setOp] = useState<NumericOp>("sum");
  const [percentile, setPercentile] = useState(50);
  const [limit, setLimit] = useState(25);
  const [descending, setDescending] = useState(true);
  const [filter, setFilter] = useState("");
  const [operator, setOperator] = useState<NonNullable<AnalyticsRequest["filters"]>[number]["op"]>("contains");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<AnalyticsResult>();
  const [report, setReport] = useState<AgentResponse>();
  const secondNeeded = ["group_by", "correlation", "period_comparison"].includes(operation);
  const aggregating = operation === "aggregate" || operation === "group_by";
  const columnNeeded = !["describe", "duplicates", "quality"].includes(operation);

  async function run(natural: boolean) {
    const signal = signalForRequest();
    setBusy(true); setError(""); setResult(undefined); setReport(undefined);
    try {
      if (natural) {
        const answer = await kipApi.runAgent(credentials, {task: sheet ? `${question.trim()}\nUse worksheet ${JSON.stringify(sheet)}.` : question.trim(), mode: "agentic_research", profile: "intelligent", document_ids: [id], analytics_only: true}, signal);
        setReport(answer);
      } else {
        const filters = operation === "filter" ? [{column, op: operator, value: operator !== "contains" && filter.trim() && Number.isFinite(Number(filter)) ? Number(filter) : filter}] : undefined;
        setResult(await kipApi.runAnalytics(credentials, {
          document_id: id, operation, sheet_name: sheet, column: columnNeeded ? column : undefined,
          group_col: column, value_col: second, col_b: second, op, filters,
          percentile: aggregating && op === "percentile" ? percentile : undefined,
          limit: operation === "top_n" ? limit : undefined, descending: operation === "top_n" ? descending : undefined,
        }, signal));
      }
    } catch (reason) { if (!signal?.aborted) setError(reason instanceof Error ? reason.message : "Analysis failed."); }
    finally { setBusy(false); }
  }

  return <div className="stack">
    <section className="panel stack">
    <h2 className="section-title"><SlidersHorizontal size={19} /> Run an analysis</h2>
    <form className="form-row" onSubmit={(event) => {event.preventDefault(); void run(false);}}>
      <label>Operation<select value={operation} onChange={(event) => setOperation(event.target.value as typeof operation)}>
        {Object.entries(operations).filter(([key]) => key !== "inspect").map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      {columnNeeded && <label>{operation === "period_comparison" ? "Period column (source order)" : "Column"}<select value={column} onChange={(event) => setColumn(event.target.value)}>{columns.map((col) => <option key={col}>{col}</option>)}</select></label>}
      {secondNeeded && <label>{operation === "correlation" ? "Second column" : "Value column"}<select value={second} onChange={(event) => setSecond(event.target.value)}>{columns.map((col) => <option key={col}>{col}</option>)}</select></label>}
      {aggregating && <label>Statistic<select value={op} onChange={(event) => setOp(event.target.value as NumericOp)}>{Object.entries(statistics).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>}
      {aggregating && op === "percentile" && <label>Percentile<input type="number" min={0} max={100} step="any" required value={percentile} onChange={(event) => setPercentile(event.target.valueAsNumber)} /></label>}
      {operation === "top_n" && <>
        <label>Rows to return<input type="number" min={1} max={100} required value={limit} onChange={(event) => setLimit(event.target.valueAsNumber)} /></label>
        <label>Sort order<select value={descending ? "desc" : "asc"} onChange={(event) => setDescending(event.target.value === "desc")}><option value="desc">Descending</option><option value="asc">Ascending</option></select></label>
      </>}
      {operation === "filter" && <><label>Match<select value={operator} onChange={(event) => setOperator(event.target.value as typeof operator)}>{["contains", "eq", "ne", "gt", "gte", "lt", "lte"].map((value) => <option key={value}>{value}</option>)}</select></label><label>Filter value<input required value={filter} onChange={(event) => setFilter(event.target.value)} /></label></>}
      <button className="button primary" disabled={busy || (secondNeeded && second === column)}>{busy ? "Calculating…" : "Calculate"}</button>
    </form>
    <form className="form-row" onSubmit={(event) => {event.preventDefault(); void run(true);}}>
      <label>Ask about this dataset<input value={question} maxLength={1700} onChange={(event) => setQuestion(event.target.value)} placeholder="What is the total revenue?" /></label>
      <button className="button" disabled={busy || !question.trim()}>Ask with analytics tools</button>
    </form>
    <ErrorMessage>{error}</ErrorMessage>
    </section>
    {result && <AnalyticsOutput result={result} dark={dark} />}
    {report && <section className="panel stack"><Markdown text={report.report} />{report.warnings.map((warning) => <p className="notice" key={warning}>{warning}</p>)}<ResponseBlockRenderer dark={dark} blocks={report.blocks.filter((block) => !["heading", "paragraph"].includes(block.type))} /><button className="button" onClick={() => download(JSON.stringify(report, null, 2), "kip-dataset-analysis.json", "application/json")}>Export analysis</button></section>}
  </div>;
}

function AnalyticsOutput({result, dark}: {result: AnalyticsResult; dark: boolean}) {
  const rows = result.table_rows;
  const stats = result.values.numeric_summary as Record<string, Record<string, unknown>> | undefined;
  const missing = result.values.missing_by_column as Record<string, number> | undefined;
  const distinct = result.values.distinct_by_column as Record<string, number> | undefined;
  const periodGrowth = result.operation === "period_comparison";
  const body = stats ? Object.entries(stats).map(([column, values]) => ({column, ...values}))
    : missing ? Object.keys(missing).map((column) => ({Column: column, Missing: missing[column], Distinct: distinct?.[column]}))
    : periodGrowth ? rows.map((row) => ({ Period: row.period, Value: row.value, "Change (%)": row.change_percent })) : rows;
  const metrics = [
    ["Result", result.values.result], ["Growth (%)", result.values.growth_percent], ["Highest period", result.values.highest_period],
    ["Pearson r", result.values.pearson_r], ["Extra duplicate rows", result.values.excess_duplicate_rows],
    ["Completely missing rows", result.values.all_missing_rows],
  ].filter(([, value]) => value != null);
  return <div className="panel stack calculation-panel">
    <div className="spread"><h2 className="section-title"><BarChart3 size={19} /> Calculation results</h2><button className="button" onClick={() => download(JSON.stringify(result, null, 2), "kip-calculation.json", "application/json")}><Download size={16} /> Export calculation</button></div>
    <p className="muted panel-caption">{result.row_count} source rows · {result.calculation_id} · {result.is_complete ? "Complete" : "Partial data"}{result.source_version != null ? ` · Source version ${result.source_version}` : ""}</p>
    {result.warnings.map((warning) => <p className="notice" key={warning}>{warning}</p>)}
    {result.operation === "duplicates" && !rows.length && <p className="muted">No duplicate rows found in the data read.</p>}
    {metrics.length > 0 && <div className="metrics">{metrics.map(([label, value]) => <div className="metric" key={String(label)}><span>{String(label)}</span><strong>{String(value)}</strong></div>)}</div>}
    {periodGrowth && rows.length > 0 && <ResponseBlockRenderer dark={dark} blocks={[{type: "chart", chart_type: "line", title: `${result.values.value_column ?? "Value"} by period`, data: body, x_key: "Period", y_key: "Value"}]} />}
    {body.length > 0 && <ResponseBlockRenderer dark={dark} blocks={[{type: "table", columns: Object.keys(body[0]), rows: body}]} />}
  </div>;
}
