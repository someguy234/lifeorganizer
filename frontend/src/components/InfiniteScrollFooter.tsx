import { useEffect, useRef } from "react";
import { Loader2 } from "lucide-react";

interface Props {
  loadedCount: number;
  totalCount: number;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  onLoadMore: () => void;
  scrollRoot?: HTMLElement | null;
  itemLabel?: string;
  showEndSummary?: boolean;
}

export function InfiniteScrollFooter({
  loadedCount,
  totalCount,
  hasNextPage,
  isFetchingNextPage,
  onLoadMore,
  scrollRoot,
  itemLabel = "items",
  showEndSummary = false,
}: Props) {
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!hasNextPage || isFetchingNextPage) return;
    if (typeof IntersectionObserver === "undefined") return;
    const node = sentinelRef.current;
    if (!node) return;

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          onLoadMore();
        }
      },
      {
        root: scrollRoot ?? null,
        rootMargin: "300px 0px",
      }
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, [hasNextPage, isFetchingNextPage, onLoadMore, scrollRoot]);

  if (!hasNextPage && !isFetchingNextPage) {
    if (!showEndSummary || loadedCount === 0) return null;
    return (
      <div className="py-3 text-center text-xs text-slate-400">
        Showing all {loadedCount} {itemLabel}
      </div>
    );
  }

  return (
    <div
      ref={sentinelRef}
      className="flex flex-col items-center justify-center gap-2 py-4 text-xs text-slate-500"
    >
      {isFetchingNextPage ? (
        <span className="inline-flex items-center gap-2 text-slate-600">
          <Loader2 className="h-4 w-4 animate-spin text-slate-400" />
          Loading more {itemLabel} ({loadedCount} of {totalCount})...
        </span>
      ) : (
        <>
          <span>
            Showing {loadedCount} of {totalCount} {itemLabel}
          </span>
          <button
            type="button"
            onClick={onLoadMore}
            className="rounded-lg border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-medium text-slate-700 shadow-sm transition hover:bg-slate-50"
          >
            Load more {itemLabel}
          </button>
        </>
      )}
    </div>
  );
}
