# web/ — Next.js target frontend (not yet build-verified)

**Status: implemented, framework build not verified.** This is the target enterprise frontend (Next.js App
Router, TanStack Query, Tailwind 4, React Flow, Recharts, pdf.js). It uses the v1 data routes and the
`/api/v2/cases` server-sent-event stream.

What has been checked in the development environment (no npm registry access):

- TypeScript type check against local type stubs (`tsconfig.local.json`)
- esbuild bundles of every entry point
- Tailwind 4 compilation of `app/globals.css`
- library unit tests (`npm run test:lib`)
- a harness build that renders the pages in Chromium against the real backend (`npm run harness`)

What has **not** run: `npm ci`, `next build`, `vitest`, and the Playwright suite against `next start`. These are
backlog items WEB-01 to WEB-03. The legacy UI in `frontend/` remains the working frontend until they pass.

```sh
npm ci
npm run typecheck && npm test && npm run build
BACKEND_URL=http://localhost:8000 npm start
WEB_URL=http://localhost:3000 npx playwright test
```
