# Client -- React Frontend

Shared frontend for all backends. Runs in the browser (web + Anki addon webview).

## Tech Stack

- React 19, Vite 6, TypeScript strict mode
- Tailwind CSS v4 (new `@theme` syntax)
- TanStack Query 5 (data fetching/caching)
- Zustand 5 (state management)

## Patterns

- **SSE streaming**: `chatApi.stream` POSTs via `fetch()` and reads the response as a `ReadableStream`, manually parsing SSE lines through an async generator that yields discriminated `SSEEvent` types
- **State**: Zustand for settings/chat persistence, TanStack Query for server data
- **Styling**: Tailwind utility classes, `cn()` helper for conditional classes
- **Components**: Functional components, `forwardRef` for UI primitives

## Interaction rules

Read `DOCS/interaction-guidelines.md` before any UI change. The overriding rule is no unexpected
behavior: Chat is home, Back goes up exactly one level, and only a tap starts a paid call.

## Boundaries

- **You own**: `client/` (React frontend)
- **You consume**: `shared/types.ts` (API contract -- do not modify without coordinating)
- **You do NOT touch**: `python-server/`, `anki-addon/`
- If you need an API change, note it clearly in your output.

## Dev Commands

```bash
npm run dev:client    # Vite dev server only
npm run dev           # Client + server together (from repo root)
```

See root CLAUDE.md for code quality rules.
See `DOCS/` for file map and implementation details.
See `PLANNING/` for upcoming work and design proposals.
