# Library folder relocation

MeloReel can update a registered Music or Cinema library when the entire folder has moved to another drive or directory.

## User workflow

1. Open **Music** or **Cinema**.
2. Select the registered library folder in the folder selector.
3. Choose **Relocate Folder**.
4. Select the destination folder containing the moved library.
5. Confirm the relocation.
6. Choose **Scan Selected** to discover new media and refresh any changed files.

Keep the internal subfolder names and media filenames unchanged. The selected destination must be a separate folder and must not overlap another registered library of the same media type.

## What relocation changes

The operation updates the registered `library_locations.path` and remaps each indexed media path using its path relative to the old library root.

The existing Track or Movie database row is updated in place. Its ID is not replaced. This preserves references from playlists, listening sessions, movie collections, ratings, watch sessions, resume positions and analytics.

For each expected destination path:

- A regular file with a supported media extension is marked available.
- A file not found at the expected relative path, a file symlink, or an unsupported file is marked unavailable.
- When a file is present but its size differs from the indexed size, the old size and modification timestamp are retained so the next scan reprocesses its metadata.
- For a same-size file, the current modification timestamp is recorded so an ordinary scan can treat a copied, unchanged file as unchanged.

The location's last-scanned timestamp is cleared. New files in the destination are discovered by the next normal scan.

## Safety properties

- The operation only changes MeloReel database records.
- It does not move, rename, edit, rewrite or delete source media.
- All destination paths are validated before the database mapping is applied.
- A destination overlapping another registered library of the same type is rejected.
- Destination path collisions with records from another location are rejected.
- A record whose indexed path is outside its registered root causes the relocation to fail rather than silently remapping an inconsistent record.
- If a library contains indexed media but none of the expected relative paths exist in the selected destination, relocation is rejected and the original registration remains unchanged.
- File symlinks and directory symlinks or junctions are not accepted as relocated media paths.
- Missing media records remain in the database and are marked unavailable.

The relocation runs in a database transaction. It does not introduce a schema migration.

## Matching limitations

Relocation matches a file by its relative path and supported extension. It does not hash media content, compare audio fingerprints, or inspect movie bytes. Choose the correct destination root and preserve the original folder structure. A different file placed at the same relative path can be treated as the corresponding file.

If folders or filenames have changed, a root relocation cannot infer the new locations safely. The user should scan the destination and review unavailable records. Individual file relinking is outside the scope of this feature.

## Why IDs are preserved

Music playlists and listening sessions reference Track IDs. Cinema collections and watch sessions reference Movie IDs. Replacing catalogue rows would break those relationships. Relocation therefore updates the existing record's path and availability instead of deleting and recreating the record.
