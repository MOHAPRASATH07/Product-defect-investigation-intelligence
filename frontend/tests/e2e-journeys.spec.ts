import { expect, test } from "@playwright/test";
import path from "node:path";

const CAPTURE_SCREENSHOTS = process.env.SQIP_CAPTURE_SCREENSHOTS === "1";
const SCREENSHOT_DIR = path.resolve(process.cwd(), "..", "docs", "screenshots");

test.describe.serial("SQIP End-to-End Release Journeys (1-4 + Investigation Assistant)", () => {
  test("Journeys 1-3: Auth, Overview, Onboarding, Quality Records, 8D, Graph, Search & Assistant", async ({
    page,
  }) => {
    test.setTimeout(150_000);
    // Journey 1: Login & Workspace Selection
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Sign in to SQIP Workspace/i })).toBeVisible();
    await expect(page.getByText("Evidence-Traceable Defect Investigation Workspace")).toBeVisible();
    await expect(page.getByText(/Milestone 3/i)).toHaveCount(0);

    await page.getByLabel(/Email/i).fill("alpha.admin@test-tenant.local");
    await page.getByLabel(/Password/i).fill("TestTenantPass!2026");
    await page.getByRole("button", { name: /^Sign In$/i }).click();

    const workspaceSelect = page.locator("#workspace-select");
    await expect(workspaceSelect).toBeVisible();
    const demoOption = workspaceSelect.locator("option", { hasText: "NHTSA Public Defect Demo" });
    const demoVal = await demoOption.getAttribute("value");
    expect(demoVal).toBeTruthy();
    await workspaceSelect.selectOption(demoVal!);

    // Workspace Overview (no internal "Screen 2" prefix)
    await expect(page.getByRole("heading", { name: /^Workspace Overview$/i })).toBeVisible();
    await expect(page.getByText("Not Applicable / No Verified Records")).toBeVisible();
    await expect(page.getByText(/Screen 2/i)).toHaveCount(0);
    if (CAPTURE_SCREENSHOTS) {
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "01-overview.png"), fullPage: false });
    }

    // Quality Records Explorer & Detail
    await page.getByRole("button", { name: "Quality Records" }).click();
    await expect(page.getByRole("heading", { name: /Quality Records/i }).first()).toBeVisible();
    await expect(page.getByRole("table").first()).toBeVisible();
    // Open first record detail row cleanly
    const inspectBtn = page.getByRole("button", { name: /^Inspect$/ }).first();
    await expect(inspectBtn).toBeVisible();
    await inspectBtn.click();
    await expect(page.getByRole("heading", { name: /Quality Record Detail:/i })).toBeVisible();
    await expect(page.getByText(/Screen 9/i)).toHaveCount(0);

    // Data Onboarding (inspect, mapping & validation view)
    await page.getByRole("button", { name: "Data Onboarding" }).click();
    await expect(page.getByRole("heading", { name: /Data Onboarding/i })).toBeVisible();
    const viewFilesBtn = page.getByRole("button", { name: /^View Files$/ }).first();
    await expect(viewFilesBtn).toBeVisible();
    await viewFilesBtn.click();
    await expect(page.getByText(/File Inspection:/i).first()).toBeVisible();
    await expect(page.getByText(/Screen [4567]/i)).toHaveCount(0);
    if (CAPTURE_SCREENSHOTS) {
      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, "02-onboarding-validation.png"),
        fullPage: false,
      });
    }

    // Journey 2: 8D Investigations & CAPA vs Recall Remedy Distinction
    await page.getByRole("button", { name: "Investigations (8D)" }).click();
    await expect(page.getByRole("heading", { name: /8D Investigations/i })).toBeVisible();
    await expect(page.getByText(/Screen 10|Screen 15/i)).toHaveCount(0);
    const firstInvRow = page.locator("table tbody tr button").first();
    if ((await firstInvRow.count()) > 0) {
      await firstInvRow.click();
      await expect(
        page.getByRole("heading", { name: /D5–D7 Internal CAPA & Effectiveness Verification/i })
      ).toBeVisible();
      await expect(page.getByText(/Screen 15/i)).toHaveCount(0);
    }

    // Journey 3a: Evidence Graph
    await page.getByRole("button", { name: "Evidence Graph" }).click();
    await expect(page.getByRole("heading", { name: /^Evidence Graph Explorer$/i })).toBeVisible();
    await expect(page.locator('svg[role="img"]')).toBeVisible();
    await expect(page.getByText(/Screen 13/i)).toHaveCount(0);
    if (CAPTURE_SCREENSHOTS) {
      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, "03-evidence-graph.png"),
        fullPage: false,
      });
    }

    // Journey 3b: Historical Search
    await page.getByRole("button", { name: "Historical Search" }).click();
    await expect(
      page.getByRole("heading", { name: /^Historical Search & Retrieval Benchmarks$/i })
    ).toBeVisible();
    await expect(page.getByText(/Screen 12/i)).toHaveCount(0);
    await page.locator("#hist-search-q").fill("23V236000");
    await page.getByRole("button", { name: /^Search Evidence$/ }).click();
    await expect(page.getByText(/EV-\d{4}/).first()).toBeVisible();
    if (CAPTURE_SCREENSHOTS) {
      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, "04-historical-search.png"),
        fullPage: false,
      });
    }

    // Journey 3c: Investigation Intelligence Assistant (Abstention + Grounded Query + Runs)
    await page.getByRole("button", { name: "Investigation Assistant" }).click();
    await expect(
      page.getByRole("heading", { name: /^Investigation Intelligence Assistant$/i })
    ).toBeVisible();
    await expect(page.getByText(/Screen 14/i)).toHaveCount(0);
    await expect(page.getByText(/Failed to fetch/i)).toHaveCount(0);

    // 1. Fast Factory CAPA Abstention Check
    await page.getByRole("button", { name: "Factory CAPA Abstention Check" }).click();
    await page.getByRole("button", { name: /^Run Evidence-Grounded Query$/i }).click();
    await expect(page.getByText(/Abstained|Insufficient/i).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText(/Unknown \/ Not Present in Source/i).first()).toBeVisible();

    // 2. Grounded NHTSA Query + Citations + Evidence Drawer
    await page.getByRole("button", { name: "23V236000 Kia Carnival Sliding Door" }).click();
    await page.getByRole("button", { name: /^Run Evidence-Grounded Query$/i }).click();
    await expect(
      page.getByRole("heading", { name: /^Grounded Synthesis$/i })
    ).toBeVisible({ timeout: 120_000 });
    await expect(
      page.getByRole("button", { name: /^Run Evidence-Grounded Query$/i })
    ).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(/Failed to fetch/i)).toHaveCount(0);
    await expect(page.getByText(/EV-\d{4}/).first()).toBeVisible();
    if (CAPTURE_SCREENSHOTS) {
      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, "05-investigation-assistant.png"),
        fullPage: false,
      });
    }

    // Model Runs subtab loads cleanly
    await page.getByRole("tab", { name: /Model Runs/i }).click();
    await expect(page.getByText(/Failed to fetch/i)).toHaveCount(0);

    // Sign out
    await page.getByRole("button", { name: "Sign Out" }).click();
    await expect(page.getByRole("heading", { name: /Sign in to SQIP Workspace/i })).toBeVisible();
  });

  test("Journey 4: Cross-tenant isolation verified for Beta Admin", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel(/Email/i).fill("beta.admin@test-tenant.local");
    await page.getByLabel(/Password/i).fill("TestTenantPass!2026");
    await page.getByRole("button", { name: /^Sign In$/i }).click();

    const workspaceSelect = page.locator("#workspace-select");
    await expect(workspaceSelect).toBeVisible();
    await expect(workspaceSelect).toContainText("Test Tenant Beta (Security QA)");
    await expect(workspaceSelect).not.toContainText("NHTSA Public Defect Demo");
    await expect(workspaceSelect).not.toContainText("Test Tenant Alpha");

    await expect(page.getByRole("heading", { name: /^Workspace Overview$/i })).toBeVisible();
    await expect(page.getByText("Not Applicable / No Verified Records")).toBeVisible();
    await expect(page.getByText("No quality records imported yet.")).toBeVisible();

    await page.getByRole("button", { name: "Investigation Assistant" }).click();
    await page.getByRole("tab", { name: /Model Runs/i }).click();
    await expect(page.getByText(/23V236000/i)).toHaveCount(0);
  });
});
