import { act, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QuickCaptureBar, extractUrlsFromInput } from "../components/QuickCaptureBar";
import { ItemsTableView } from "../components/ItemsTableView";
import { ItemDetailDrawer } from "../components/ItemDetailDrawer";
import { JobsQueueView } from "../components/JobsQueueView";
import { CollectionSidebar } from "../components/CollectionSidebar";
import { FolderManagerModal } from "../components/FolderManagerModal";
import { InfiniteScrollFooter } from "../components/InfiniteScrollFooter";
import { SourcesView } from "../components/SourcesView";
import { FilterToolbar } from "../components/FilterToolbar";
import { AskSearchPanel } from "../components/AskSearchPanel";
import { VaultsSettings } from "../components/VaultsSettings";
import {
  HEALTH_ACTIVE_POLL_MS,
  ITEMS_PAGE_SIZE,
  WorkspacePage,
  getHealthRefetchInterval,
} from "../pages/WorkspacePage";
import {
  api,
  Collection,
  CollectionFolder,
  IngestionJob,
  KnowledgeItem,
  SourceSummary,
} from "../api/client";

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

  it("FilterToolbar can switch from keyword search to Ask mode", () => {
    const onSearchModeChange = vi.fn();
    render(
      <FilterToolbar
        searchQuery=""
        onSearchChange={vi.fn()}
        searchMode="keyword"
        onSearchModeChange={onSearchModeChange}
        tags={[]}
        selectedTags={[]}
        onToggleTag={vi.fn()}
        platform=""
        onPlatformChange={vi.fn()}
        viewMode="table"
        onViewModeChange={vi.fn()}
        total={3}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(onSearchModeChange).toHaveBeenCalledWith("ask");
  });

  it("AskSearchPanel submits a comprehensive question and opens cited notes", async () => {
    const onAsk = vi.fn();
    const onOpenItem = vi.fn();
    render(
      <AskSearchPanel
        query="which of those is fastest?"
        onQueryChange={vi.fn()}
        vaults={[]}
        vaultId=""
        onVaultIdChange={vi.fn()}
        askModel="google:gemini-2.5-flash"
        loading={false}
        messages={[
          { id: "u1", role: "user", content: "python linter" },
          {
            id: "a1",
            role: "assistant",
            content: "**Ruff** is the saved Python linter.\n\n- Fast\n- Written in Rust",
            mode: "llm",
            model: "google:gemini-2.5-flash",
            trace: [
              {
                step: 1,
                tool: "search_items",
                label: "Searched Coding",
                detail: "Showing 1-1 of 1 matches",
                count: 1,
                duration_ms: 12,
              },
            ],
            hits: [
              {
                id: "item-1",
                title: "Ruff",
                collection_slug: "coding",
                collection_name: "Coding",
                summary_what: "Fast Python linter",
                summary_good_for: "Linting",
                tags: ["python"],
                score: 1,
                excerpt: "Fast Python linter",
              },
            ],
          },
        ]}
        error={null}
        onAsk={onAsk}
        onNewChat={vi.fn()}
        onOpenItem={onOpenItem}
      />
    );
    expect(screen.getByText("Model: google:gemini-2.5-flash")).toBeInTheDocument();
    expect(screen.getByText("Searched in 1 step")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Searched in 1 step"));
    expect(screen.getByText("Searched Coding")).toBeInTheDocument();

    // Item title in the rendered answer is auto-linked inline and opens the item directly
    const inlineLink = screen.getByRole("link", { name: "Ruff" });
    expect(inlineLink).toHaveAttribute("href", "#item-item-1");
    expect(screen.getByText("Written in Rust")).toBeInTheDocument();
    fireEvent.click(inlineLink);
    expect(onOpenItem).toHaveBeenCalledWith("item-1");

    // Cited notes section is collapsed by default and expands on click
    expect(screen.getByText("Cited notes (1)")).toBeInTheDocument();
    expect(screen.queryByText("Coding · Fast Python linter")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("Cited notes (1)"));
    expect(screen.getByText("Coding · Fast Python linter")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Ruff", { selector: ".text-xs.font-semibold" }));
    expect(onOpenItem).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onAsk).toHaveBeenCalled();
  });

  it("AskSearchPanel renders explicit inline #item- links even during streaming", () => {
    const onOpenItem = vi.fn();
    render(
      <AskSearchPanel
        query=""
        onQueryChange={vi.fn()}
        vaults={[]}
        vaultId=""
        onVaultIdChange={vi.fn()}
        askModel="google:gemini-helium"
        loading={true}
        messages={[
          { id: "u1", role: "user", content: "summer snacks" },
          {
            id: "a1",
            role: "assistant",
            content:
              "### [Pickled Watermelon Rind](#item-rec-42)\n\nPickled Watermelon Rind is crisp and refreshing.",
            streaming: true,
            model: "google:gemini-helium",
            statusText: "Writing answer…",
            hits: [
              {
                id: "rec-42",
                title: "Pickled Watermelon Rind",
                collection_slug: "recipes",
                collection_name: "Recipes",
                summary_what: "Crisp snack",
                summary_good_for: "Summer",
                tags: ["snack"],
                score: 1,
                excerpt: "Crisp snack",
              },
            ],
            trace: [
              {
                step: 1,
                tool: "list_tags",
                label: "Checked tags in Recipes",
                detail: "snack (41), summer (4)",
                count: 62,
                duration_ms: 4,
              },
            ],
          },
        ]}
        error={null}
        onAsk={vi.fn()}
        onNewChat={vi.fn()}
        onOpenItem={onOpenItem}
      />
    );
    expect(screen.getByText("Checked tags in Recipes")).toBeInTheDocument();
    expect(screen.getByText("Writing answer…")).toBeInTheDocument();
    // Only the heading title is linked — repeated title in body is not double-linked
    const links = screen.getAllByRole("link", { name: "Pickled Watermelon Rind" });
    expect(links).toHaveLength(1);
    fireEvent.click(links[0]);
    expect(onOpenItem).toHaveBeenCalledWith("rec-42");
  });

  it("VaultsSettings creates a vault from selected topics", async () => {
    vi.spyOn(api, "listVaults").mockResolvedValue([]);
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    const createSpy = vi.spyOn(api, "createVault").mockResolvedValue({
      id: "vault-1",
      slug: "coding-research",
      name: "Coding research",
      collection_ids: ["col-1"],
      tag_slugs: [],
      include_archived: false,
      auto_sync: true,
      note_count: 1,
      path: "/tmp/vaults/coding-research",
    });
    vi.spyOn(api, "listVaultNotes").mockResolvedValue({
      items: [{ path: "Index.md", title: "Index", collection: "" }],
      vault: {
        id: "vault-1",
        slug: "coding-research",
        name: "Coding research",
        collection_ids: ["col-1"],
        tag_slugs: [],
        include_archived: false,
        auto_sync: true,
        note_count: 1,
        path: "/tmp/vaults/coding-research",
      },
    });
    vi.spyOn(api, "getVaultNote").mockResolvedValue({ path: "Index.md", content: "# Index" });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <VaultsSettings collections={MOCK_COLLECTIONS} />
      </QueryClientProvider>
    );
    fireEvent.change(screen.getByPlaceholderText("Coding research"), {
      target: { value: "Coding research" },
    });
    fireEvent.click(screen.getByRole("button", { name: "💻 Coding" }));
    fireEvent.click(screen.getByRole("button", { name: "Create vault" }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Coding research",
          collection_ids: ["col-1"],
        })
      );
    });
  });

  it("QuickCaptureBar submits email content to /ingest/content", async () => {
    const contentSpy = vi.spyOn(api, "ingestContent").mockResolvedValue({
      job_id: "job-email-1",
      source_post_id: "src-email-1",
      canonical_url: "content://email/abc123",
      platform: "email",
      title: "Weekly Tools Digest",
      duplicate: false,
      status: "queued",
    });
    const onCaptured = vi.fn();

    render(<QuickCaptureBar collections={MOCK_COLLECTIONS} onCaptured={onCaptured} />);

    fireEvent.click(screen.getByText("Content / Email"));
    fireEvent.change(screen.getByLabelText("Content Title"), {
      target: { value: "Weekly Tools Digest" },
    });
    fireEvent.change(screen.getByLabelText("Content Author"), {
      target: { value: "Alice <alice@example.com>" },
    });
    fireEvent.change(screen.getByLabelText("Capture Content"), {
      target: { value: "Check out uv for Python packaging." },
    });
    fireEvent.click(screen.getByText("Capture"));

    await waitFor(() => {
      expect(contentSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          content: "Check out uv for Python packaging.",
          title: "Weekly Tools Digest",
          author: "Alice <alice@example.com>",
          source_type: "email",
        })
      );
      expect(onCaptured).toHaveBeenCalled();
    });
  });

  it("ItemsTableView and SourcesView render non-HTTP email sources without broken links", () => {
    const emailItem: KnowledgeItem = {
      ...MOCK_ITEM,
      id: "item-email-1",
      original_post_url: "content://email/deadbeef",
      source_title: "Weekly Tools Digest",
      platform: "email",
    };

    render(<ItemsTableView items={[emailItem]} onSelect={vi.fn()} />);
    expect(screen.getByText("Weekly Tools Digest")).toBeInTheDocument();
    expect(document.querySelector('a[href^="content://"]')).toBeNull();

    const emailSource: SourceSummary = {
      id: "src-email-1",
      canonical_url: "content://email/deadbeef",
      platform: "email",
      title: "Newsletter #42",
      author_handle: "news@example.com",
      item_count: 1,
      items: [],
      latest_job: null,
    };

    render(
      <SourcesView
        sources={[emailSource]}
        searchQuery=""
        onSearchChange={vi.fn()}
        platform=""
        onPlatformChange={vi.fn()}
        onOpenItem={vi.fn()}
        onInspectJob={vi.fn()}
        onRefresh={vi.fn()}
      />
    );
    expect(screen.getByText("Newsletter #42")).toBeInTheDocument();
    expect(screen.getByText("from news@example.com")).toBeInTheDocument();
    expect(document.querySelector('a[href^="content://"]')).toBeNull();
  });

  it("getHealthRefetchInterval polls only when jobs are queued", () => {
    expect(getHealthRefetchInterval(undefined)).toBe(false);
    expect(getHealthRefetchInterval(0)).toBe(false);
    expect(getHealthRefetchInterval(1)).toBe(HEALTH_ACTIVE_POLL_MS);
    expect(getHealthRefetchInterval(5)).toBe(HEALTH_ACTIVE_POLL_MS);
  });

  it("WorkspacePage stops polling /health once queued_jobs reaches 0", async () => {
    const origMatchMedia = window.matchMedia;
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockReturnValue({
        matches: false,
        media: "",
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }),
    });

    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const healthSpy = vi
        .spyOn(api, "getHealth")
        .mockResolvedValueOnce({
          status: "ok",
          db_ok: true,
          worker_running: true,
          queued_jobs: 2,
          active_extractor: "pydantic_ai",
        })
        .mockResolvedValue({
          status: "ok",
          db_ok: true,
          worker_running: true,
          queued_jobs: 0,
          active_extractor: "pydantic_ai",
        });
      vi.spyOn(api, "listFolders").mockResolvedValue([]);
      vi.spyOn(api, "listCollections").mockResolvedValue(MOCK_COLLECTIONS);
      vi.spyOn(api, "listTags").mockResolvedValue([]);
      vi.spyOn(api, "listItems").mockResolvedValue({ items: [], total: 0 });
      vi.spyOn(api, "listJobs").mockResolvedValue({ items: [], total: 0 });

      const qc = new QueryClient({
        defaultOptions: { queries: { retry: false } },
      });
      render(
        <QueryClientProvider client={qc}>
          <WorkspacePage />
        </QueryClientProvider>
      );

      await waitFor(() => expect(healthSpy).toHaveBeenCalledTimes(1));

      // While queued_jobs === 2, it should poll again after HEALTH_ACTIVE_POLL_MS
      await act(async () => {
        await vi.advanceTimersByTimeAsync(HEALTH_ACTIVE_POLL_MS + 100);
      });
      await waitFor(() => expect(healthSpy).toHaveBeenCalledTimes(2));

      // Now queued_jobs === 0, so advancing further should not trigger more polls
      await act(async () => {
        await vi.advanceTimersByTimeAsync(HEALTH_ACTIVE_POLL_MS * 3);
      });
      expect(healthSpy).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
      Object.defineProperty(window, "matchMedia", {
        writable: true,
        configurable: true,
        value: origMatchMedia,
      });
    }
  });

  it("CollectionSidebar renders collapsible folders, toggles children, and supports drag-and-drop", () => {
    localStorage.clear();
    const folders: CollectionFolder[] = [
      {
        id: "fld-food",
        slug: "food-drink",
        name: "Food & Drink",
        icon: "🍽️",
        sort_order: 10,
        collection_count: 2,
        item_count: 7,
      },
    ];
    const cols: Collection[] = [
      {
        ...MOCK_COLLECTIONS[0],
        id: "col-recipes",
        slug: "recipes",
        name: "Recipes",
        icon: "🍳",
        folder_id: "fld-food",
        folder_slug: "food-drink",
        item_count: 4,
      },
      {
        ...MOCK_COLLECTIONS[0],
        id: "col-cocktails",
        slug: "cocktails",
        name: "Cocktails & Drinks",
        icon: "🍸",
        folder_id: "fld-food",
        folder_slug: "food-drink",
        item_count: 3,
      },
      {
        ...MOCK_COLLECTIONS[0],
        id: "col-politics",
        slug: "politics",
        name: "Politics",
        icon: "🏛️",
        folder_id: null,
        item_count: 2,
      },
    ];

    const onSelect = vi.fn();
    const onMove = vi.fn();
    const onManageFolders = vi.fn();

    render(
      <CollectionSidebar
        collections={cols}
        folders={folders}
        queuedCount={0}
        active={{ kind: "all" }}
        onSelect={onSelect}
        onMoveCollectionToFolder={onMove}
        onManageFolders={onManageFolders}
      />
    );

    // Folders start collapsed so sidebar stays compact; ungrouped collections remain visible
    const folderBtn = screen.getByRole("button", { name: "Food & Drink" });
    expect(folderBtn).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Recipes" })).toBeNull();
    expect(screen.getByRole("button", { name: "Politics" })).toBeInTheDocument();

    // Expanding folder reveals its child collections
    fireEvent.click(folderBtn);
    expect(folderBtn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Recipes" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cocktails & Drinks" })).toBeInTheDocument();

    // Clicking "View all in Food & Drink" navigates to folder view
    fireEvent.click(screen.getByRole("button", { name: "View all in Food & Drink" }));
    expect(onSelect).toHaveBeenCalledWith({ kind: "folder", slug: "food-drink" });

    // Clicking "Manage folders" opens folder manager
    fireEvent.click(screen.getByRole("button", { name: "Manage folders" }));
    expect(onManageFolders).toHaveBeenCalledTimes(1);

    // Dragging an ungrouped collection onto a folder moves it into that folder
    const dataTransfer = {
      data: {} as Record<string, string>,
      setData(k: string, v: string) {
        this.data[k] = v;
      },
      getData(k: string) {
        return this.data[k] || "";
      },
      effectAllowed: "move",
      dropEffect: "move",
    };
    fireEvent.dragStart(screen.getByRole("button", { name: "Politics" }), { dataTransfer });
    fireEvent.dragOver(folderBtn, { dataTransfer });
    fireEvent.drop(folderBtn, { dataTransfer });
    expect(onMove).toHaveBeenCalledWith("col-politics", "fld-food");
  });

  it("FolderManagerModal creates folders and assigns collections", async () => {
    const folders: CollectionFolder[] = [
      {
        id: "fld-1",
        slug: "food-drink",
        name: "Food & Drink",
        icon: "🍽️",
        sort_order: 10,
        collection_count: 0,
        item_count: 0,
      },
    ];
    const createSpy = vi.spyOn(api, "createFolder").mockResolvedValue({
      id: "fld-2",
      slug: "travel",
      name: "Travel",
      icon: "✈️",
      sort_order: 20,
      collection_count: 0,
      item_count: 0,
    });
    const updateColSpy = vi
      .spyOn(api, "updateCollection")
      .mockResolvedValue({ ...MOCK_COLLECTIONS[0], folder_id: "fld-1" });
    const onChanged = vi.fn();

    render(
      <FolderManagerModal
        open={true}
        folders={folders}
        collections={MOCK_COLLECTIONS}
        onClose={vi.fn()}
        onChanged={onChanged}
      />
    );

    fireEvent.change(screen.getByLabelText("New folder name"), { target: { value: "Travel" } });
    fireEvent.click(screen.getByRole("button", { name: "Add Folder" }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({ name: "Travel" })
      );
      expect(onChanged).toHaveBeenCalled();
    });

    fireEvent.change(screen.getByLabelText("Folder for Coding"), {
      target: { value: "fld-1" },
    });

    await waitFor(() => {
      expect(updateColSpy).toHaveBeenCalledWith("col-1", { folder_id: "fld-1" });
    });
  });

  it("JobsQueueView displays extractor_model and sends model_override on retry", async () => {
    const job: IngestionJob = {
      id: "job-model-1",
      source_post_id: "post-1",
      canonical_url: "https://example.com/post",
      platform: "web",
      job_type: "full_ingest",
      status: "completed",
      extractor_backend: "default",
      extractor_model: "openai:gpt-6-luna",
      attempts: 1,
      max_attempts: 3,
      last_stage_completed: "extracted",
      items_extracted_count: 1,
      created_at: "2026-12-26T00:00:00Z",
      completed_at: "2026-12-26T00:01:00Z",
    };
    vi.spyOn(api, "getJob").mockResolvedValue(job);
    const retrySpy = vi.spyOn(api, "retryJob").mockResolvedValue({
      ...job,
      status: "queued",
      model_override: "google:gemini-4-neon",
    });
    const onRefresh = vi.fn();

    render(<JobsQueueView jobs={[job]} onRefresh={onRefresh} />);

    expect(screen.getByText("openai:gpt-6-luna")).toBeInTheDocument();

    fireEvent.click(screen.getByText("https://example.com/post"));
    const overrideInput = await screen.findByLabelText("Retry model override");
    fireEvent.change(overrideInput, { target: { value: "google:gemini-4-neon" } });
    fireEvent.click(screen.getByRole("button", { name: "Retry Now" }));

    await waitFor(() => {
      expect(retrySpy).toHaveBeenCalledWith("job-model-1", {
        manual_text: undefined,
        model_override: "google:gemini-4-neon",
      });
      expect(onRefresh).toHaveBeenCalled();
    });
  });

  it("ItemDetailDrawer shows extractor_model and forwards model_override on Re-extract", async () => {
    const itemWithModel: KnowledgeItem = {
      ...MOCK_ITEM,
      extractor_model: "google:gemini-4-neon",
    };
    vi.spyOn(api, "getItem").mockResolvedValue(itemWithModel);
    vi.spyOn(api, "listEvaluations").mockResolvedValue([]);
    const reExtractSpy = vi.spyOn(api, "reExtractSource").mockResolvedValue({
      id: "job-re-1",
      source_post_id: itemWithModel.source_post_id,
      canonical_url: itemWithModel.original_post_url,
      platform: "youtube",
      job_type: "re_extract",
      status: "queued",
      extractor_backend: "default",
      model_override: "google:gemini-helium",
      attempts: 0,
      max_attempts: 3,
      items_extracted_count: 0,
      created_at: "2026-12-26T00:00:00Z",
    });
    const onUpdated = vi.fn();

    render(
      <ItemDetailDrawer
        item={itemWithModel}
        collections={MOCK_COLLECTIONS}
        onClose={vi.fn()}
        onUpdated={onUpdated}
      />
    );

    expect(screen.getAllByText("google:gemini-4-neon").length).toBeGreaterThan(0);

    fireEvent.change(screen.getByLabelText("Re-extract model override"), {
      target: { value: "google:gemini-helium" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Re-extract" }));

    await waitFor(() => {
      expect(reExtractSpy).toHaveBeenCalledWith(
        itemWithModel.source_post_id,
        "default",
        "google:gemini-helium"
      );
      expect(onUpdated).toHaveBeenCalled();
    });
  });

  it("InfiniteScrollFooter triggers onLoadMore on intersection and via button click", () => {
    const onLoadMore = vi.fn();
    let observerCallback: IntersectionObserverCallback | null = null;
    const observe = vi.fn();
    const disconnect = vi.fn();
    const origObserver = globalThis.IntersectionObserver;

    class MockIntersectionObserver {
      constructor(cb: IntersectionObserverCallback) {
        observerCallback = cb;
      }
      observe = observe;
      disconnect = disconnect;
      unobserve = vi.fn();
      takeRecords = vi.fn(() => []);
      root = null;
      rootMargin = "";
      thresholds = [];
    }

    globalThis.IntersectionObserver =
      MockIntersectionObserver as unknown as typeof IntersectionObserver;
    try {
      render(
        <InfiniteScrollFooter
          loadedCount={50}
          totalCount={210}
          hasNextPage={true}
          isFetchingNextPage={false}
          onLoadMore={onLoadMore}
        />
      );

      expect(screen.getByText("Showing 50 of 210 items")).toBeInTheDocument();
      expect(observe).toHaveBeenCalledTimes(1);

      act(() => {
        observerCallback?.(
          [{ isIntersecting: true } as IntersectionObserverEntry],
          {} as IntersectionObserver
        );
      });
      expect(onLoadMore).toHaveBeenCalledTimes(1);

      fireEvent.click(screen.getByRole("button", { name: "Load more items" }));
      expect(onLoadMore).toHaveBeenCalledTimes(2);
    } finally {
      globalThis.IntersectionObserver = origObserver;
    }
  });

  it("WorkspacePage paginates items beyond the first 50 using offset and limit", async () => {
    const origMatchMedia = window.matchMedia;
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockReturnValue({
        matches: false,
        media: "",
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }),
    });

    const page1Items: KnowledgeItem[] = Array.from({ length: ITEMS_PAGE_SIZE }, (_, idx) => ({
      ...MOCK_ITEM,
      id: `item-${idx + 1}`,
      title: `Cocktail #${idx + 1}`,
    }));
    const page2Items: KnowledgeItem[] = [
      { ...MOCK_ITEM, id: "item-51", title: "Cocktail #51" },
      { ...MOCK_ITEM, id: "item-52", title: "Cocktail #52" },
    ];

    try {
      vi.spyOn(api, "getHealth").mockResolvedValue({
        status: "ok",
        db_ok: true,
        worker_running: true,
        queued_jobs: 0,
        active_extractor: "pydantic_ai",
      });
      vi.spyOn(api, "listFolders").mockResolvedValue([]);
      vi.spyOn(api, "listCollections").mockResolvedValue(MOCK_COLLECTIONS);
      vi.spyOn(api, "listTags").mockResolvedValue([]);
      const listItemsSpy = vi.spyOn(api, "listItems").mockImplementation(async (params) => {
        if ((params.offset ?? 0) === 0) {
          return { items: page1Items, total: 52 };
        }
        return { items: page2Items, total: 52 };
      });

      const qc = new QueryClient({
        defaultOptions: { queries: { retry: false } },
      });
      render(
        <QueryClientProvider client={qc}>
          <WorkspacePage />
        </QueryClientProvider>
      );

      expect(await screen.findByText("Cocktail #1")).toBeInTheDocument();
      expect(screen.getByText("Showing 50 of 52 items")).toBeInTheDocument();
      expect(screen.queryByText("Cocktail #51")).toBeNull();

      fireEvent.click(screen.getByRole("button", { name: "Load more items" }));

      expect(await screen.findByText("Cocktail #51")).toBeInTheDocument();
      expect(screen.getByText("Cocktail #52")).toBeInTheDocument();
      expect(screen.getByText("Showing all 52 items")).toBeInTheDocument();
      expect(listItemsSpy).toHaveBeenCalledWith(
        expect.objectContaining({ limit: ITEMS_PAGE_SIZE, offset: 0 })
      );
      expect(listItemsSpy).toHaveBeenCalledWith(
        expect.objectContaining({ limit: ITEMS_PAGE_SIZE, offset: ITEMS_PAGE_SIZE, sort: "date_desc" })
      );

      // Toggling the sort button switches from date_desc to date_asc and reloads from offset 0
      fireEvent.click(screen.getByRole("button", { name: "Sort by date: newest first" }));
      await waitFor(() => {
        expect(listItemsSpy).toHaveBeenCalledWith(
          expect.objectContaining({ limit: ITEMS_PAGE_SIZE, offset: 0, sort: "date_asc" })
        );
      });
      expect(
        screen.getByRole("button", { name: "Sort by date: oldest first" })
      ).toBeInTheDocument();
    } finally {
      Object.defineProperty(window, "matchMedia", {
        writable: true,
        configurable: true,
        value: origMatchMedia,
      });
    }
  });
});
