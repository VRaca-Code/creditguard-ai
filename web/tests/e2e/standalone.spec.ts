// Real Next.js + real libraries + FastAPI backend (CI and docker compose). The same journeys as the harness test
// (tests/e2e/test_next_pages_harness.py), plus the React Flow canvas and Recharts drawing.
import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, name: string) {
  await page.goto("/sign-in");
  await page.getByRole("button", { name }).click();
  await expect(page).toHaveURL(/\/overview$/);
}

test("navigation, subtitle and the not-performed band", async ({ page }) => {
  await signIn(page, "Rhea Reviewer");
  await expect(page.locator("nav[aria-label=Workspaces] a")).toHaveCount(13);
  await expect(page.getByText("Intelligent Corporate Credit Underwriting Platform")).toBeVisible();
  await expect(page.getByRole("note")).toContainText("Independent validation: Not performed.");
});

test("an underwriting run streams through the real LangGraph graph", async ({ page }) => {
  await signIn(page, "Ari Analyst");
  await page.goto("/underwriting");
  await page.getByLabel("Synthetic demonstration case").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Run with LangGraph (live)" }).click();
  await expect(page).toHaveURL(/\/execution/);
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await expect(page.getByText(/status: awaiting_standalone_review/)).toBeVisible({ timeout: 180_000 });
  await expect(page.locator(".react-flow__node", { hasText: "independent validation" })).toContainText("not performed");
});

test("financial analysis draws the ratio chart", async ({ page }) => {
  await signIn(page, "Rhea Reviewer");
  await page.goto("/financials");
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
});
