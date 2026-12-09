# MeloReel Design System

## Direction

The Velvet Vault interface uses a deep obsidian canvas, restrained elevated surfaces, hairline dividers and a consistent typography scale. Artwork remains the visual focus. Controls should be quiet until they are needed.

## Core tokens

| Token | Value | Use |
| --- | --- | --- |
| Canvas | `#0B0A10` | Main application and workspace background |
| Surface | `#14121D` | Cards and panels |
| Raised surface | `#1B1826` | Inputs, raised controls and selected surfaces |
| Music accent | `#FF6B4A` | Music workspace and persistent music player |
| Studio accent | `#FFB347` | Web Audio Studio controls |
| Cinema accent | `#8B5CF6` | Cinema workspace and movie actions |
| Analytics accent | `#38BDF8` | Analytics metrics and highlights |
| Primary text | `#F4F3F8` | Main labels and content |
| Muted text | `#A1A1AA` | Supporting information |
| Hairline border | `rgba(255, 255, 255, 0.08)` | Quiet panel separation |

## Implementation

- `meloreel.ui.theme` owns semantic palettes, the application stylesheet and workspace tagging.
- `install_application_theme()` installs the stylesheet at application startup. It is also safe to call from UI components created by tests.
- `apply_workspace_theme(widget, "music")` or `apply_workspace_theme(widget, "cinema")` tags a root widget. The stylesheet uses that property to apply the correct accent to focus rings, progress indicators and primary actions.
- The persistent music player keeps the Music accent even while Cinema is active.
- `meloreel.ui.icons.svg_icon()` renders bundled monochrome SVG artwork into tintable Qt icons. Icon markup is shipped with the application and does not require network access.
- The shell navigation rail expands to 220px or collapses to a 68px icon rail. Navigation destinations and Ctrl+1 through Ctrl+5 shortcuts remain available in both modes.
- Ctrl+K opens the global Command Center. Its search uses the local SQLite catalogue for tracks, artists, albums, movies, manual and smart playlists, and Cinema collections. No remote lookup or duplicate search index is created.
- Command Center actions navigate between workspaces, start scans through the existing page workers, and resume an existing local playback session. The previous direct Music search remains available as the Search Music command.
- `ToastNotification` provides short-lived shell feedback for queue restoration and media scans while detailed progress remains on the relevant workspace page.

## Music library command hierarchy

The Music workspace keeps its native Qt library and playback services. Its primary row exposes folder registration and the selected-folder scan. Secondary library operations (relocation, read-only audit and refresh) are grouped under **Library Tools**. Optional local Genre AI setup and classification are grouped under **Genre AI**, with menu availability mirroring worker and model state.

Track playback and queue insertion remain together in the main playback row. Playlist editing and playlist-file operations are placed inside the Playlist tab so they are only shown in the context where they apply. These controls continue to call the existing Music page actions and services; the menus do not introduce another playback or persistence path.

## Rules for subsequent UI work

1. Preserve stable object names where practical, and add tests for interactions when a widget's public behaviour changes.
2. Keep artwork and metadata readable. Accent colours are for emphasis, not large decorative surfaces.
3. Prefer context menus, compact toolbars and progressive disclosure over additional permanent rows of controls.
4. Keep media scanning, playback tracking and watch history in their existing services. Presentation changes must not duplicate those responsibilities.
5. Do not introduce runtime network dependencies or modify source media files for visual effects.
