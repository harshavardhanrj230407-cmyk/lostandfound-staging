import AxeBuilder from "@axe-core/playwright";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { Browser, expect, Page, test } from "@playwright/test";
import { applySharedRoleSession } from "./auth_cache";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../docs/screenshots");
fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

const DEMO_PASSWORD = process.env.FINDIT_DEMO_PASSWORD || "FindItDemo!2026";
const DEMO_ADMIN_TOTP_SECRET = "JBSWY3DPEHPK3PXP";
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

function generateTotp(base32Secret: string): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of base32Secret.toUpperCase().replace(/=+$/, "")) {
    const val = alphabet.indexOf(ch);
    if (val >= 0) bits += val.toString(2).padStart(5, "0");
  }
  const bytes: number[] = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) {
    bytes.push(Number.parseInt(bits.slice(i, i + 8), 2));
  }
  const key = Buffer.from(bytes);
  const counter = Math.floor(Date.now() / 1000 / 30);
  const buf = Buffer.alloc(8);
  buf.writeUInt32BE(Math.floor(counter / 0x100000000), 0);
  buf.writeUInt32BE(counter & 0xffffffff, 4);
  const hmac = crypto.createHmac("sha1", key).update(buf).digest();
  const offset = hmac[hmac.length - 1] & 0x0f;
  const code =
    ((hmac[offset] & 0x7f) << 24) |
    ((hmac[offset + 1] & 0xff) << 16) |
    ((hmac[offset + 2] & 0xff) << 8) |
    (hmac[offset + 3] & 0xff);
  return String(code % 1_000_000).padStart(6, "0");
}

function shot(name: string, isMobile: boolean): string {
  return path.join(SCREENSHOT_DIR, isMobile ? name.replace(/\.png$/, "_mobile.png") : name);
}

async function assertNoSeriousA11y(page: Page, routeName: string) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const blocking = results.violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical",
  );
  expect(
    blocking,
    `Serious/critical axe violations on ${routeName}: ${blocking.map((b) => `${b.id} (${b.impact})`).join(", ")}`,
  ).toEqual([]);
}

async function applyRoleSession(page: Page, browser: Browser, role: "student" | "staff" | "admin") {
  await applySharedRoleSession(page, browser, API_BASE, role, async (p, r) => {
    if (r === "admin") {
      await loginAs(p, "admin@example.test", DEMO_PASSWORD, generateTotp(DEMO_ADMIN_TOTP_SECRET));
    } else {
      await loginAs(p, `${r}@example.test`, DEMO_PASSWORD);
    }
  });
}

async function loginAs(page: Page, email: string, password: string, totp?: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password);
  if (totp) await page.locator("#login-totp").fill(totp);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 15_000 });
}

test.describe("Public platform routes, accessibility & Jayanagar wallet demo", () => {
  test("Public routes render cleanly with no serious/critical axe issues", async ({
    page,
  }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const routes = [
      { path: "/", shotName: "demo_landing.png" },
      { path: "/venues", shotName: "demo_venues.png" },
      { path: "/safety", shotName: "demo_safety.png" },
      { path: "/privacy", shotName: "demo_privacy.png" },
      { path: "/terms", shotName: "demo_terms.png" },
    ];
    for (const r of routes) {
      await page.goto(r.path);
      await page.waitForLoadState("networkidle");
      await assertNoSeriousA11y(page, r.path);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow).toBeLessThanOrEqual(2);
      await page.screenshot({ path: shot(r.shotName, isMobile), fullPage: true });
    }
  });

  test("6-step Jayanagar black wallet demo end-to-end", async ({ page, browser }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const tag = `${isMobile ? "m" : "d"}${Date.now()}`;
    const walletTitle = `Black leather wallet Jayanagar ${tag}`;

    // Step 1: Student reports lost black wallet in Jayanagar
    await applyRoleSession(page, browser, "student");
    let csrf =
      (await page.context().cookies(API_BASE)).find((c) => c.name === "findit_csrf")?.value || "";
    const lostRes = await page.request.post(`${API_BASE}/api/v1/reports/lost`, {
      headers: { "X-CSRF-Token": csrf },
      data: {
        category: "wallet",
        title: walletTitle,
        description: `Black leather wallet lost near Jayanagar 4th Block metro ${tag}.`,
        brand: "Wildcraft",
        color: "Black",
        distinguishing_marks: `Red stitching ${tag}`,
        lost_at: new Date().toISOString(),
        latitude: 12.925,
        longitude: 77.5938,
        approx_area_name: "Jayanagar",
        private_proof: {
          bag_contents: "Namma Metro pass",
          serial_last4: "4829",
          custom_facts: [`Sticker ${tag}`],
        },
        captcha_token: "dev-e2e-token",
      },
    });
    expect(lostRes.status(), await lostRes.text()).toBe(201);
    const lostId = ((await lostRes.json()) as { id: string }).id;

    // Step 2: Finder reports black wallet found nearby (no private contents public)
    await applyRoleSession(page, browser, "staff");
    csrf =
      (await page.context().cookies(API_BASE)).find((c) => c.name === "findit_csrf")?.value || "";
    const foundRes = await page.request.post(`${API_BASE}/api/v1/reports/found`, {
      headers: { "X-CSRF-Token": csrf },
      data: {
        category: "wallet",
        description: `Found black leather wallet near Jayanagar 4th Block metro ${tag}.`,
        brand: "Wildcraft",
        color: "Black",
        distinguishing_marks: `Red stitching ${tag}`,
        found_at: new Date().toISOString(),
        latitude: 12.9253,
        longitude: 77.594,
        approx_area_name: "Jayanagar",
        held_at_type: "security_desk",
        inspection_notes: "Namma Metro pass inside",
        captcha_token: "dev-e2e-token",
      },
    });
    expect(foundRes.status(), await foundRes.text()).toBe(201);
    const foundId = ((await foundRes.json()) as { id: string }).id;

    // Step 3: Admin approves both reports & triggers match
    await applyRoleSession(page, browser, "admin");
    csrf =
      (await page.context().cookies(API_BASE)).find((c) => c.name === "findit_csrf")?.value || "";
    expect(
      (
        await page.request.post(`${API_BASE}/api/v1/admin/reports/lost/${lostId}/review`, {
          headers: { "X-CSRF-Token": csrf },
          data: { decision: "approve", reason: "Verified demo lost wallet." },
        })
      ).status(),
    ).toBe(200);
    expect(
      (
        await page.request.post(`${API_BASE}/api/v1/admin/reports/found/${foundId}/review`, {
          headers: { "X-CSRF-Token": csrf },
          data: { decision: "approve", reason: "Verified demo found wallet." },
        })
      ).status(),
    ).toBe(200);
    await page.request.post(`${API_BASE}/api/v1/matches/rerun`, {
      headers: { "X-CSRF-Token": csrf },
    });

    // Step 4: Owner views explainable match & submits claim
    await applyRoleSession(page, browser, "student");
    await page.goto("/matches");
    await expect(page.getByText(/match lead/i).first()).toBeVisible();
    await page.screenshot({ path: shot("demo_jayanagar_match.png", isMobile), fullPage: true });

    const matchCard = page
      .locator("article")
      .filter({ has: page.locator(`a[href="/reports/lost/${lostId}"]`) })
      .first();
    await matchCard.getByRole("button", { name: /Start Claim & Verification/i }).click();
    await expect(page).toHaveURL(/\/verification\?claimId=/);
    await page.screenshot({ path: shot("demo_jayanagar_claim.png", isMobile), fullPage: true });

    // Check notifications centre & venue dashboard load cleanly
    await page.goto("/notifications");
    await expect(page.getByRole("heading", { name: /Notification Centre/i })).toBeVisible();
    await page.screenshot({ path: shot("demo_notifications.png", isMobile), fullPage: true });

    await page.goto("/venue-dashboard");
    await expect(page.getByRole("heading", { name: /Manage Venue Inventory/i })).toBeVisible();
    await page.screenshot({ path: shot("demo_venue_dashboard.png", isMobile), fullPage: true });

    // Step 5 & 6: Admin approves claim and records handover
    await applyRoleSession(page, browser, "admin");
    await page.goto("/admin");
    await page.getByRole("tab", { name: /Claims/i }).click();
    const claimCard = page.locator("article", { hasText: walletTitle }).first();
    await expect(claimCard).toBeVisible();
    await claimCard
      .locator('input[placeholder*="Recorded reason"]')
      .fill("Verified ownership at Jayanagar counter.");
    await claimCard.getByRole("button", { name: /Approve claim/i }).click();
    await expect(page.getByText(/Claim approved/i)).toBeVisible();
    await claimCard.getByRole("button", { name: /Record handover/i }).click();
    await expect(page.getByText(/Returned to Owner\/Closed/i).first()).toBeVisible();

    await page.goto(`/reports/lost/${lostId}`);
    await expect(page.getByText(/Returned to Owner\/Closed/i).first()).toBeVisible();
    await page.screenshot({ path: shot("demo_jayanagar_closed.png", isMobile), fullPage: true });
  });
});
