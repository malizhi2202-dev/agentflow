# WS-29 Frontend UI Design

- Stack: React 18 + TypeScript + Vite 5.4.21; SPA served on port 4207.
- Requests: same-origin `/api`; dev and preview proxy to `http://127.0.0.1:8207`.
- Layout: responsive two-column workspace on wide screens; question/results as the primary column and recent history as the secondary column. Stack on narrow screens.
- Components: `AskForm` owns question entry, `AnswerView` displays role analysis and answer, `HistoryList` selects past records, and `App` coordinates request/loading/error/selection state.
- Tokens: CSS custom properties for paper background, ink, muted text, teal accent, borders, spacing, radius and shadow. System UI font stack; no remote font dependency.
- Interaction: visible pending state while POST is active, retry after failures, selectable history details, keyboard-operable controls, reduced-motion support.
