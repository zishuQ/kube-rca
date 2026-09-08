import type { Citation } from "../api/types";

function cleanTitle(title: string, quote: string): string {
  const value = title.replace(/<[^>]*>/g, " ").replace(/&lt;|&gt;|&amp;/g, " ").replace(/\s+/g, " ").trim();
  if (value && !/^table\b|^style\b|^width\b/i.test(value) && value.length > 3) return value;
  const firstLine = quote.replace(/<[^>]*>/g, " ").split(/\n|。|；/).map((item) => item.trim()).find(Boolean);
  return firstLine ? (firstLine.length > 110 ? `${firstLine.slice(0, 107)}...` : firstLine) : "Kubernetes 资料章节";
}

function cleanQuote(quote: string): string {
  return quote.replace(/<[^>]*>/g, " ").replace(/&lt;|&gt;|&amp;/g, " ").replace(/\s+/g, " ").trim();
}

interface Props {
  citations: Citation[];
}

export function CitationPanel({ citations }: Props) {
  if (!citations.length) {
    return <p className="empty-state">没有已验证引用。</p>;
  }
  const grouped = Array.from(
    citations.reduce((groups, citation) => {
      const key = `${citation.section_id}|${citation.source_url}|${citation.quote}`;
      const current = groups.get(key);
      if (current) current.push(citation);
      else groups.set(key, [citation]);
      return groups;
    }, new Map<string, Citation[]>()).values()
  );
  return (
    <div className="citation-list">
      {grouped.map((items, index) => {
        const citation = items[0];
        const external = citation.source_url.startsWith("http");
        const title = cleanTitle(citation.title, citation.quote);
        const quote = cleanQuote(citation.quote);
        return (
          <article className="citation" id={citation.id} key={citation.id}>
            {items.slice(1).map((item) => <span className="sr-only" id={item.id} key={item.id} />)}
            <div className="citation__meta">
              <span className="citation__number">[{index + 1}]</span>
              <span>{citation.language}</span>
              <span>{citation.product_version}</span>
              <span className={citation.verified ? "verified" : "unverified"}>
                {citation.verified ? "已校验" : "未校验"}
              </span>
              {items.length > 1 && <span>支撑 {items.length} 条结论</span>}
            </div>
            {external ? (
              <a href={citation.source_url} target="_blank" rel="noreferrer">
                {title}
              </a>
            ) : (
              <strong>{title}</strong>
            )}
            {citation.source_anchor && <small className="citation__anchor">章节：{citation.source_anchor}</small>}
            <blockquote>{quote}</blockquote>
            <small>Commit: {citation.commit_sha}</small>
          </article>
        );
      })}
    </div>
  );
}
