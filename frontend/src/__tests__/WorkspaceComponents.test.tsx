import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QuickCaptureBar, extractUrlsFromInput } from "../components/QuickCaptureBar";
import { ItemsTableView } from "../components/ItemsTableView";
import { ItemDetailDrawer } from "../components/ItemDetailDrawer";
import { CollectionSidebar } from "../components/CollectionSidebar";
import { SourcesView } from "../components/SourcesView";
import { api, Collection, KnowledgeItem, SourceSummary } from "../api/client";

const MOCK_COLLECTIONS: Collection[] = [
  {
    id: "col-1",
    slug: "coding",
    name: "Coding",
    icon: "💻",
    effective_resolution_mode: "code_repo",
    auto_created: false,
    is_builtin: true,
    default_view: "table",
    item_count: 1,
    notion_bound: false,
  },
];

const MOCK_ITEM: KnowledgeItem = {
  id: "item-1",
  source_post_id: "post-1",
  collection_id: "col-1",
  collection_slug: "coding",
  title: "uv",
  topic: "Python Packaging",
  item_type: "tool",
  summary_what: "Extremely fast Python package manager.",
  summary_good_for: "Replacing pip and venv.",
  themes: ["developer-experience"],
  source_url: "https://github.com/astral-sh/uv",
  source_url_confidence: "verified",
  candidate_urls: [
    {
      url: "https://github.com/astral-sh/uv",
      title: "astral-sh/uv",
      reason: "Official repo",
      score: 0.99,
    },
  ],
  original_post_url: "https://www.youtube.com/watch?v=abc12345678",
  platform: "youtube",
  review_status: "needs_review",
  tags: [{ id: "t-1", slug: "python", name: "Python", color: "blue" }],
  item_date: "2026-03-01T00:00:00Z",
  created_at: "2026-03-01T00:00:00Z",
  updated_at: "2026-03-01T00:00:00Z",
};

describe("LifeOrganizer React Components", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("QuickCaptureBar submits a URL to /ingest", async () => {
    const ingestSpy = vi
      .spyOn(api, "ingestUrl")
      .mockResolvedValue({ job_id: "job-1", duplicate: false, status: "queued" });
    const onCaptured = vi.fn();

    render(<QuickCaptureBar collections={MOCK_COLLECTIONS} onCaptured={onCaptured} />);

    const input = screen.getByLabelText("Capture URL");
    fireEvent.change(input, { target: { value: "https://github.com/astral-sh/uv" } });
    fireEvent.click(screen.getByText("Capture"));

    await waitFor(() => {
      expect(ingestSpy).toHaveBeenCalledWith(
        expect.objectContaining({ url: "https://github.com/astral-sh/uv" })
      );
      expect(onCaptured).toHaveBeenCalled();
    });
  });

  it("QuickCaptureBar bulk-extracts and submits raw HTML anchor links and rich clipboard HTML", async () => {
    const html = `
      <ul>
        <li><a href="https://github.com/microsoft/TokenEconomizer">TokenEconomizer</a></li>
        <li><a href="https://www.instagram.com/example_creator/reel/ABC123xyz/?a=1&amp;b=2">Reel</a></li>
        <li><a href="https://github.com/microsoft/TokenEconomizer">Duplicate</a></li>
      </ul>
    `;
    expect(extractUrlsFromInput(html)).toEqual([
      "https://github.com/microsoft/TokenEconomizer",
      "https://www.instagram.com/example_creator/reel/ABC123xyz/?a=1&b=2",
    ]);

    const batchSpy = vi.spyOn(api, "ingestBatch").mockResolvedValue({
      enqueued_count: 2,
      duplicate_count: 0,
      invalid_count: 0,
    });
    const onCaptured = vi.fn();

    render(<QuickCaptureBar collections={MOCK_COLLECTIONS} onCaptured={onCaptured} />);

    const input = screen.getByLabelText("Capture URL");
    fireEvent.paste(input, {
      clipboardData: {
        getData: (type: string) => (type === "text/html" ? html : "TokenEconomizer\nReel"),
      },
    });

    expect(screen.getByText("2 links detected")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Capture 2"));

    await waitFor(() => {
      expect(batchSpy).toHaveBeenCalledWith(
        [
          "https://github.com/microsoft/TokenEconomizer",
          "https://www.instagram.com/example_creator/reel/ABC123xyz/?a=1&b=2",
        ],
        undefined,
        "default"
      );
      expect(onCaptured).toHaveBeenCalled();
    });
  });

  it("ItemsTableView renders title, topic, sub-tags, and triggers selection", () => {
    const onSelect = vi.fn();
    render(<ItemsTableView items={[MOCK_ITEM]} onSelect={onSelect} />);

    expect(screen.getByText("uv")).toBeInTheDocument();
    expect(screen.getByText("Topic: Python Packaging")).toBeInTheDocument();
    expect(screen.getByText("Python")).toBeInTheDocument();

    fireEvent.click(screen.getByText("uv"));
    expect(onSelect).toHaveBeenCalledWith(MOCK_ITEM);
  });

  it("ItemDetailDrawer approves an item via PATCH", async () => {
    vi.spyOn(api, "getItem").mockResolvedValue(MOCK_ITEM);
    const updateSpy = vi
      .spyOn(api, "updateItem")
      .mockResolvedValue({ ...MOCK_ITEM, review_status: "approved" });
    const onUpdated = vi.fn();

    render(
      <ItemDetailDrawer
        item={MOCK_ITEM}
        collections={MOCK_COLLECTIONS}
        onClose={vi.fn()}
        onUpdated={onUpdated}
      />
    );

    fireEvent.click(screen.getByText("Save & Approve"));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        "item-1",
        expect.objectContaining({ review_status: "approved" })
      );
      expect(onUpdated).toHaveBeenCalled();
    });
  });

  it("CollectionSidebar displays live queued count next to Ingestion Queue", () => {
    const onSelect = vi.fn();
    render(
      <CollectionSidebar
        collections={MOCK_COLLECTIONS}
        queuedCount={38}
        active={{ kind: "all" }}
        onSelect={onSelect}
      />
    );
    expect(screen.getByLabelText("Queued jobs count")).toHaveTextContent("38");
    fireEvent.click(screen.getByText("By Source URL"));
    expect(onSelect).toHaveBeenCalledWith({ kind: "sources" });
  });

  it("CollectionSidebar collapses into an icon rail and expands again", () => {
    const onSelect = vi.fn();
    const onToggleCollapsed = vi.fn();
    const { rerender } = render(
      <CollectionSidebar
        collections={MOCK_COLLECTIONS}
        queuedCount={38}
        active={{ kind: "all" }}
        onSelect={onSelect}
        collapsed={false}
        onToggleCollapsed={onToggleCollapsed}
      />
    );

    expect(screen.getByText("LifeOrganizer")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(onToggleCollapsed).toHaveBeenCalledTimes(1);

    rerender(
      <CollectionSidebar
        collections={MOCK_COLLECTIONS}
        queuedCount={38}
        active={{ kind: "all" }}
        onSelect={onSelect}
        collapsed
        onToggleCollapsed={onToggleCollapsed}
      />
    );

    expect(screen.getByRole("complementary")).toHaveAttribute("data-collapsed", "true");
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "By Source URL" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "By Source URL" }));
    expect(onSelect).toHaveBeenCalledWith({ kind: "sources" });
  });

  it("SourcesView lists item counts per source URL, opens extracted items, and jumps to ingestion job", () => {
    const mockSources: SourceSummary[] = [
      {
        id: "src-1",
        canonical_url: "https://www.instagram.com/example_creator/reel/ABC123xyz/",
        platform: "instagram",
        title: "Video by example_creator",
        item_count: 1,
        items: [
          {
            id: "item-1",
            title: "TokenEconomizer",
            collection_slug: "coding",
            source_url: "https://github.com/microsoft/TokenEconomizer",
            source_url_confidence: "verified",
            review_status: "pending_review",
          },
        ],
        latest_job: {
          id: "job-99",
          status: "completed",
          items_extracted_count: 1,
          attempts: 1,
        },
      },
    ];
    const onOpenItem = vi.fn();
    const onInspectJob = vi.fn();
    render(
      <SourcesView
        sources={mockSources}
        searchQuery=""
        onSearchChange={vi.fn()}
        platform=""
        onPlatformChange={vi.fn()}
        onOpenItem={onOpenItem}
        onInspectJob={onInspectJob}
        onRefresh={vi.fn()}
      />
    );

    expect(screen.getByText("1 item")).toBeInTheDocument();
    fireEvent.click(screen.getByText("TokenEconomizer"));
    expect(onOpenItem).toHaveBeenCalledWith("item-1");

    fireEvent.click(screen.getByText("View Job"));
    expect(onInspectJob).toHaveBeenCalledWith("job-99");
  });
});
