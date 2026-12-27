import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const ITEM_LINK_PREFIX = "#item-";

export function MarkdownBody({
  content,
  onOpenItem,
}: {
  content: string;
  onOpenItem?: (itemId: string) => void;
}) {
  return (
    <div className="ask-markdown text-sm leading-6 text-slate-800">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            if (href && href.startsWith(ITEM_LINK_PREFIX) && onOpenItem) {
              const itemId = href.slice(ITEM_LINK_PREFIX.length);
              return (
                <a
                  href={href}
                  onClick={(e) => {
                    e.preventDefault();
                    onOpenItem(itemId);
                  }}
                  className="cursor-pointer text-indigo-700 underline decoration-indigo-300 underline-offset-2 hover:text-indigo-900 hover:decoration-indigo-600"
                >
                  {children}
                </a>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
