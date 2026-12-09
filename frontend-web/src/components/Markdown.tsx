import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";

export function Markdown({text, onCitation}: {text: string; onCitation?: (key: string) => void}) {
  const content = onCitation ? text.split(/(```[\s\S]*?```|`[^`\n]+`)/g).map((part, index) => index % 2 ? part : part.replace(/\[(E\d+|Source \d+)\](?!\()/g, (_match, key: string) => `[${key}](#kip-citation-${key.replace(" ", "-")})`)).join("") : text;
  return <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[[rehypeKatex, {trust: false, maxExpand: 100, maxSize: 10}]]} components={{
    a: ({href, children}) => href?.startsWith("#kip-citation-") && onCitation ?
      <button type="button" className="citation" onClick={() => onCitation(href.slice(14).replace("Source-", "Source "))}>{children}</button> :
      <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>,
    img: ({alt}) => <span>{alt}</span>,
  }}>{content}</ReactMarkdown></div>;
}
