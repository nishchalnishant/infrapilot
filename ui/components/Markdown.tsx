import ReactMarkdown from "react-markdown";

// Model text is untrusted. react-markdown builds React elements (no innerHTML) and, with
// no rehype-raw plugin, drops raw HTML. Links are limited to http(s) and open safely.
export function Markdown({ children }: { children: string }) {
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      <ReactMarkdown
        skipHtml
        components={{
          a: ({ href, children }) =>
            href && /^https?:\/\//.test(href) ? (
              <a href={href} target="_blank" rel="noopener noreferrer" className="underline">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
