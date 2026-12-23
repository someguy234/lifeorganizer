import { extractUrlsFromInput } from "./components/QuickCaptureBar";

export function urlsFromShareParams(search: string): string[] {
  const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  const chunks = [params.get("url"), params.get("text"), params.get("title")].filter(
    (value): value is string => Boolean(value && value.trim())
  );
  const found: string[] = [];
  const seen = new Set<string>();
  for (const chunk of chunks) {
    for (const url of extractUrlsFromInput(chunk)) {
      if (!seen.has(url)) {
        seen.add(url);
        found.push(url);
      }
    }
  }
  return found;
}

export function isSharePath(pathname: string): boolean {
  return pathname === "/share" || pathname === "/share/";
}
