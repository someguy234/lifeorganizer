import { Collection, CollectionFolder } from "../api/client";

export interface CollectionGroup {
  folder: CollectionFolder | null;
  collections: Collection[];
}

/** Group collections by their assigned folder (in folder sort_order), followed by ungrouped collections. */
export function groupCollectionsByFolder(
  collections: Collection[],
  folders: CollectionFolder[]
): CollectionGroup[] {
  const sortedFolders = [...folders].sort(
    (a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)
  );
  const byFolderId = new Map<string, Collection[]>();
  for (const folder of sortedFolders) {
    byFolderId.set(folder.id, []);
  }
  const ungrouped: Collection[] = [];
  for (const col of collections) {
    if (col.folder_id && byFolderId.has(col.folder_id)) {
      byFolderId.get(col.folder_id)!.push(col);
    } else {
      ungrouped.push(col);
    }
  }
  const groups: CollectionGroup[] = sortedFolders.map((folder) => ({
    folder,
    collections: byFolderId.get(folder.id) || [],
  }));
  if (ungrouped.length > 0) {
    groups.push({ folder: null, collections: ungrouped });
  }
  return groups;
}

export function renderGroupedCollectionOptions(
  collections: Collection[],
  folders: CollectionFolder[] = []
) {
  if (folders.length === 0) {
    return collections.map((c) => (
      <option key={c.id} value={c.id}>
        {c.icon ? `${c.icon} ` : ""}
        {c.name}
      </option>
    ));
  }
  const groups = groupCollectionsByFolder(collections, folders).filter(
    (g) => g.collections.length > 0
  );
  return groups.map((group) =>
    group.folder ? (
      <optgroup
        key={group.folder.id}
        label={`${group.folder.icon ? `${group.folder.icon} ` : ""}${group.folder.name}`}
      >
        {group.collections.map((c) => (
          <option key={c.id} value={c.id}>
            {c.icon ? `${c.icon} ` : ""}
            {c.name}
          </option>
        ))}
      </optgroup>
    ) : (
      <optgroup key="__ungrouped" label="Other Collections">
        {group.collections.map((c) => (
          <option key={c.id} value={c.id}>
            {c.icon ? `${c.icon} ` : ""}
            {c.name}
          </option>
        ))}
      </optgroup>
    )
  );
}
