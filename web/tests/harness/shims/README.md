TEST-ONLY stand-ins, used solely by tests/harness to run the real page components in Chromium where Next.js and
the UI libraries cannot be installed. Never imported by the application. They render the same props (so the
pages' data handling, state and API calls are exercised for real) without the libraries' behaviour: the React Flow
canvas, Recharts drawing and Next.js routing are NOT verified by the harness; CI's Playwright suite
(tests/e2e/*.spec.ts) runs the real libraries.
