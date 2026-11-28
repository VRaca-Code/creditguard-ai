# frontend/ — legacy React review UI (working, kept)

**Status: working.** This is the original single-page React review frontend. Its production bundle is
committed in `creditguard/static/app/` and served by the backend at `/app`. It has been exercised end to end
with Playwright Chromium against the running backend (screenshots in `docs/screenshots/react-legacy/`).

It stays in the repository until the Next.js frontend in `web/` has been built with `next build`, run against
the integrated stack, and passed its Playwright suite (backlog item WEB-01). Do not delete it before then.

```sh
npm install            # needs registry access
npm run typecheck
npm run build          # writes ../creditguard/static/app
```

Without registry access, `ESBUILD=/path/to/esbuild sh build.sh` uses an existing esbuild binary.
