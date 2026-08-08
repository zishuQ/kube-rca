import type { Citation } from "../api/types";

interface Props {
  citations: Citation[];
}

export function CitationPanel({ citations }: Props) {
  if (!citations.length) {
    return <p className="empty-state">没有已验证引用。</p>;
  }
  return (
    <div className="citation-list">
      {citations.map((citation, index) => {
        const external = citation.source_url.startsWith("http");
        return (
          <article className="citation" id={citation.id} key={citation.id}>
            <div className="citation__meta">
              <span className="citation__number">[{index + 1}]</span>
              <span>{citation.language}</span>
              <span>{citation.product_version}</span>
              <span className={citation.verified ? "verified" : "unverified"}>
                {citation.verified ? "已校验" : "未校验"}
              </span>
            </div>
            {external ? (
              <a href={citation.source_url} target="_blank" rel="noreferrer">
                {citation.title}
              </a>
            ) : (
              <strong>{citation.title}</strong>
            )}
            <blockquote>{citation.quote}</blockquote>
            <small>Commit: {citation.commit_sha}</small>
          </article>
        );
      })}
    </div>
  );
}

