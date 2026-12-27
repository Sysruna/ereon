# EreOn DESIGN.md — Agent-Readable UI & Theme Token Contract

Companion specification to `contracts/theme-manifest.schema.json` (RFC-001 v2).
Any AI coding agent or human contributor creating or modifying EreOn UI components
**must** consume CSS custom properties from the active Theme Pack rather than
hard-coding hex colors, radii, or layout presets.

## 1. Layout Presets (`layout_preset`)

| Preset | Purpose | Required Slots |
| :--- | :--- | :--- |
| `single_timeline` | Minimal assistant timeline (1-on-1 focus) | `message_bubble`, `read_indicator`, `approval_card`, `typing_indicator` |
| `split_messenger` | Sidebar rooms + active chat pane | All 5 slots (`buddy_row` active) |
| `classic_buddy_popup` | Vertical buddy list + popup DM windows | All 5 slots (`compact_tree_with_status`) |

## 2. Core Design Tokens (CSS Variables)

Every Theme Pack (`theme-manifest.json`) must supply semantic tokens so layout
switches never break contrast, readability, or approval card visibility:

- `--bg-canvas` — Outer workspace background surface
- `--bg-window` — Window, card, or panel background surface
- `--border-window` — Structural border (e.g., flat `1px solid` or classic `2px outset`)
- `--bubble-self-bg` — Outgoing user message surface
- `--bubble-other-bg` — Incoming agent / peer message surface
- `--unread-badge-color` — Unread counter / receipt indicator accent
- `--font-ui` — Primary UI typeface stack (Korean + Latin safe fallback)
- `--radius-bubble` — Bubble corner radius (`0px`–`16px`)

## 3. Built-in Reference Themes

1. **`minimal-assistant`** — Calm single-column workspace (`layout_preset: single_timeline`, `read_indicator: assistant_status_pill`, `approval_card: inline_timeline_card`).
2. **`retro-buddy-kr` / `classic-messenger`** — 1st-gen desktop messenger aesthetic (`layout_preset: classic_buddy_popup`, `read_indicator: kakao_unread_number`, `approval_card: classic_popup_dialog`).

## 4. Security & UX Invariants (Non-Negotiable Across Themes)

- **Zero-leak waiting state**: Approval-pending cards must never reveal source room names or private data previews in non-private rooms.
- **Separation of artifacts vs documents**: Generated mini-apps/artifacts render strictly inside the canvas pane; user documents and settings render inside dedicated modals/tabs.
- **Responsive baseline**: Zero horizontal overflow at both desktop (`1920x945`) and mobile (`390x844`).
- **Accessibility**: Maintain readable foreground/background contrast (`>= 4.5:1` for body text) and never convey HITL approval risk purely by color (pair with icon/label).
