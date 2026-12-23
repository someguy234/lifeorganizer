import { render, screen, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { SharePage } from "../pages/SharePage";
import { isSharePath, urlsFromShareParams } from "../shareTarget";
import { api } from "../api/client";

describe("share target helpers", () => {
  it("reads a URL from the share url param", () => {
    expect(urlsFromShareParams("?url=https://example.com/article")).toEqual([
      "https://example.com/article",
    ]);
  });

  it("extracts a URL buried in Android share text", () => {
    expect(
      urlsFromShareParams("?title=Cool+post&text=Check+this+out+https://example.com/from-text")
    ).toEqual(["https://example.com/from-text"]);
  });

  it("dedupes the same URL appearing in url and text", () => {
    expect(
      urlsFromShareParams("?url=https://example.com/same&text=https://example.com/same")
    ).toEqual(["https://example.com/same"]);
  });

  it("recognizes the share path", () => {
    expect(isSharePath("/share")).toBe(true);
    expect(isSharePath("/share/")).toBe(true);
    expect(isSharePath("/")).toBe(false);
  });
});

describe("SharePage", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/share?url=https://example.com/shared");
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState({}, "", "/");
  });

  it("auto-saves a shared URL", async () => {
    const ingestSpy = vi.spyOn(api, "ingestUrl").mockResolvedValue({
      job_id: "job-1",
      duplicate: false,
      status: "queued",
    });

    render(<SharePage />);

    await waitFor(() => {
      expect(ingestSpy).toHaveBeenCalledWith({ url: "https://example.com/shared" });
    });
    expect(await screen.findByText("Queued for extraction.")).toBeInTheDocument();
    expect(screen.getByText("https://example.com/shared")).toBeInTheDocument();
  });

  it("shows a paste field when the share payload has no URL", async () => {
    window.history.replaceState({}, "", "/share?text=no+link+here");
    render(<SharePage />);
    expect(await screen.findByPlaceholderText("https://")).toBeInTheDocument();
  });
});
