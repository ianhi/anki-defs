# Shared -- API Contract Types

This directory defines the TypeScript types shared between the frontend and all backends.
`types.ts` is the source of truth for the API contract.

## Boundaries

- **You own**: `shared/` (type definitions)
- **Consumed by**: `client/`, `python-server/`, and `anki-addon/`
- Changes here affect both backends and the frontend
- After changes: run `npm run check` (web) and `npm run check:py`

See `DOCS/` for type reference and API endpoint details.
