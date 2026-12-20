import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { Browser, Cookie, expect, Page, test } from "@playwright/test";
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

function shotPath(name: string, isMobile: boolean): string {
  const base = isMobile ? name.replace(/\.png$/, "_mobile.png") : name;
  return path.join(SCREENSHOT_DIR, base);
}

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(2);
}

async function assertNoTokensInStorage(page: Page) {
  const keys = await page.evaluate(() => ({
    local: Object.keys(window.localStorage),
    session: Object.keys(window.sessionStorage),
    localVals: Object.values(window.localStorage).join(" "),
    sessionVals: Object.values(window.sessionStorage).join(" "),
  }));
  const joined = `${keys.local.join(" ")} ${keys.session.join(" ")} ${keys.localVals} ${keys.sessionVals}`;
  expect(joined.toLowerCase()).not.toContain("access_token");
  expect(joined.toLowerCase()).not.toContain("refresh_token");
  expect(joined).not.toMatch(/eyJ[A-Za-z0-9_-]{10,}\./);
}

async function loginAs(page: Page, email: string, password: string, totpCode?: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password);
  if (totpCode) {
    await page.locator("#login-totp").fill(totpCode);
  }
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 15_000 });
}

async function getCsrfHeader(page: Page): Promise<string> {
  const cookies = await page.context().cookies(API_BASE);
  const csrf = cookies.find((c) => c.name === "findit_csrf");
  if (!csrf) {
    await page.request.get(`${API_BASE}/api/v1/auth/csrf`);
    const refreshed = await page.context().cookies(API_BASE);
    return refreshed.find((c) => c.name === "findit_csrf")?.value || "";
  }
  return csrf.value;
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

async function applyFreshOwnerSession(page: Page, email: string) {
  await page.context().clearCookies();
  await page.goto("/signup");
  await page.locator("#signup-name").fill("Lockout Owner");
  await page.locator("#signup-email").fill(email);
  await page.locator("#signup-password").fill("StrongPass!2026");
  await page.locator('input[type="checkbox"]').check();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Verify your email" })).toBeVisible();
  await page.getByRole("button", { name: "Verify email" }).click();
  await expect(page.getByText(/verified/i).first()).toBeVisible();
  await loginAs(page, email, "StrongPass!2026");
  return await page.context().cookies(API_BASE);
}

async function createUniquePairAndMatch(
  page: Page,
  browser: Browser,
  tag: string,
  freshOwnerEmail?: string,
): Promise<{ lostId: string; foundId: string; matchId: string; uniqueWord: string }> {
  const uniqueWord = `Zenith${tag}`;
  const nowIso = new Date().toISOString();

  // 1. Owner submits unique lost report
  let ownerCookies: Cookie[] | null = null;
  if (freshOwnerEmail) {
    ownerCookies = await applyFreshOwnerSession(page, freshOwnerEmail);
  } else {
    await applyRoleSession(page, browser, "student");
  }
  let csrf = await getCsrfHeader(page);
  const lostResp = await page.request.post(`${API_BASE}/api/v1/reports/lost`, {
    headers: { "X-CSRF-Token": csrf },
    data: {
      category: "phone",
      title: `${uniqueWord} Bluetooth Earbuds`,
      description: `${uniqueWord} black matte wireless earbuds case left near KSIT Library.`,
      brand: uniqueWord,
      color: "Black",
      distinguishing_marks: `Tiny scratch ${uniqueWord}`,
      lost_at: nowIso,
      latitude: 12.905,
      longitude: 77.5619,
      approx_area_name: "Library",
      campus_location_id: "ksit-library",
      private_proof: {
        serial_last4: "4829",
        scratches: `Tiny scratch ${uniqueWord}`,
        custom_facts: [`Sticker ${uniqueWord} inside lid`],
      },
      captcha_token: "dev-e2e-token",
    },
  });
  expect(lostResp.status()).toBe(201);
  const lostData = (await lostResp.json()) as { id: string };

  // 2. Seeded staff finder creates matching found report
  await applyRoleSession(page, browser, "staff");
  csrf = await getCsrfHeader(page);
  const foundResp = await page.request.post(`${API_BASE}/api/v1/reports/found`, {
    headers: { "X-CSRF-Token": csrf },
    data: {
      category: "phone",
      description: `Found ${uniqueWord} black matte wireless earbuds case near KSIT Library.`,
      brand: uniqueWord,
      color: "Black",
      distinguishing_marks: `Tiny scratch ${uniqueWord}`,
      found_at: nowIso,
      latitude: 12.905,
      longitude: 77.5619,
      approx_area_name: "Library",
      campus_location_id: "ksit-library",
      held_at_type: "security_desk",
      held_at_details: "Main Gate Security Desk",
      inspection_notes: `Sticker ${uniqueWord} inside lid`,
      captcha_token: "dev-e2e-token",
    },
  });
  expect(foundResp.status()).toBe(201);
  const foundData = (await foundResp.json()) as { id: string };

  // 3. Admin approves both reports so matching publishes leads
  await applyRoleSession(page, browser, "admin");
  csrf = await getCsrfHeader(page);
  const approveLost = await page.request.post(
    `${API_BASE}/api/v1/admin/reports/lost/${lostData.id}/review`,
    {
      headers: { "X-CSRF-Token": csrf },
      data: { decision: "approve", reason: "Verified E2E lost report." },
    },
  );
  expect(approveLost.status(), await approveLost.text()).toBe(200);
  const approveFound = await page.request.post(
    `${API_BASE}/api/v1/admin/reports/found/${foundData.id}/review`,
    {
      headers: { "X-CSRF-Token": csrf },
      data: { decision: "approve", reason: "Verified E2E found report." },
    },
  );
  expect(approveFound.status(), await approveFound.text()).toBe(200);

  // 4. Owner fetches matchId
  if (ownerCookies) {
    await page.context().clearCookies();
    await page.context().addCookies(ownerCookies);
  } else {
    await applyRoleSession(page, browser, "student");
  }
  csrf = await getCsrfHeader(page);
  await page.request.post(`${API_BASE}/api/v1/matches/rerun`, {
    headers: { "X-CSRF-Token": csrf },
  });
  const matchesResp = await page.request.get(`${API_BASE}/api/v1/matches/mine`);
  expect(matchesResp.status()).toBe(200);
  const matchesBody = (await matchesResp.json()) as {
    matches: Array<{ match_id?: string; id?: string; lost_report_id: string; found_report_id: string }>;
  };
  const foundMatch = matchesBody.matches.find(
    (m) => m.lost_report_id === lostData.id && m.found_report_id === foundData.id,
  );
  expect(foundMatch, `Expected match for ${uniqueWord}`).toBeTruthy();
  const matchId = foundMatch!.match_id || foundMatch!.id || "";
  expect(matchId, `Expected match_id for ${uniqueWord}`).toBeTruthy();
  return {
    lostId: lostData.id,
    foundId: foundData.id,
    matchId,
    uniqueWord,
  };
}

test.describe("FindIt KSIT Campus E2E (T1-T10)", () => {
  test("T1: register, email resend cooldown, verify email, login, keyboard nav, storage safety & CSRF", async ({
    page,
  }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const suffix = `${isMobile ? "m" : "d"}-${Date.now()}`;
    const newUserEmail = `t1.${suffix}@example.test`;

    const missingCsrf: string[] = [];
    page.on("request", (req) => {
      const method = req.method().toUpperCase();
      if (
        ["POST", "PUT", "PATCH", "DELETE"].includes(method) &&
        req.url().includes("/api/v1/") &&
        !req.url().includes("/auth/csrf")
      ) {
        const headers = req.headers();
        if (!headers["x-csrf-token"]) {
          missingCsrf.push(`${method} ${req.url()}`);
        }
      }
    });

    await page.goto("/signup");
    await assertNoHorizontalOverflow(page);
    await page.locator("#signup-name").fill("E2E T1 Student");
    await page.locator("#signup-email").fill(newUserEmail);
    await page.locator("#signup-phone").fill("+919000000099");
    await page.locator("#signup-password").fill("StrongPass!2026");
    await page.locator('input[type="checkbox"]').check();
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { name: "Verify your email" })).toBeVisible();

    // Resend button starts in 60s cooldown state and stays disabled
    const resendBtn = page.getByRole("button", { name: /Resend/i });
    await expect(resendBtn).toBeVisible();
    await expect(resendBtn).toBeDisabled();
    await expect(resendBtn).toContainText(/Resend code in \d+s/i);

    await page.getByRole("button", { name: "Verify email" }).click();
    await expect(page.getByText(/verified/i).first()).toBeVisible();

    await page.goto("/login");
    await assertNoHorizontalOverflow(page);
    await page.screenshot({
      path: shotPath("fig_7_3_register_login.png", isMobile),
      fullPage: true,
    });

    // Keyboard navigation reaches email, password, TOTP, and submit button
    await page.locator("#login-email").focus();
    await page.keyboard.press("Tab");
    await expect(page.locator("#login-password")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.locator("#login-totp")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeFocused();

    await loginAs(page, newUserEmail, "StrongPass!2026");
    await expect(page).toHaveURL(/\/dashboard/);
    await assertNoTokensInStorage(page);
    await assertNoHorizontalOverflow(page);
    expect(missingCsrf, `State-changing requests missing X-CSRF-Token: ${missingCsrf.join(", ")}`).toEqual([]);
  });

  test("T2, T3, T4, T5, T10: required-field rejection, report submit, admin denied/approve, search filters & status history", async ({
    page,
    browser,
  }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const suffix = `${isMobile ? "m" : "d"}-${Date.now()}`;

    await applyRoleSession(page, browser, "student");

    // T10: Normal user denied admin dashboard
    await page.goto("/admin");
    await expect(page.getByRole("heading", { name: "Access denied" })).toBeVisible();

    // T3: Required field empty rejected
    await page.goto("/report-lost");
    await assertNoHorizontalOverflow(page);
    await page.getByRole("button", { name: "Submit Lost Report" }).click();
    await expect(page.getByRole("alert").filter({ hasText: /title|description/i })).toBeVisible();

    // T2: Submit Lost report -> starts Submitted/Pending Review
    const reportTitle = `Blue Scientific Calculator ${suffix}`;
    await page.locator("#lost-cat").selectOption("other");
    await page.locator("#lost-loc").selectOption("ksit-library");
    await page.locator("#lost-title").fill(reportTitle);
    await page
      .locator("#lost-desc")
      .fill("Blue Casio scientific calculator left on second floor reading table.");
    await page.locator("#lost-color").fill("Blue");
    await page.locator("#proof-contents").fill("Label with room 204");
    await page.locator("#proof-serial").fill("7C91");
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: shotPath("fig_7_4_report_submission.png", isMobile),
      fullPage: true,
    });
    await page.getByRole("button", { name: "Submit Lost Report" }).click();
    await expect(page.getByText(/Submitted\/Pending Review/i).first()).toBeVisible();

    const historyHref = await page
      .getByRole("link", { name: /View status history/i })
      .getAttribute("href");
    expect(historyHref).toMatch(/^\/reports\/lost\//);
    await applyRoleSession(page, browser, "admin");
    await page.goto("/admin");
    await expect(page).toHaveURL(/\/admin/);
    await assertNoHorizontalOverflow(page);
    await expect(page.getByText(reportTitle)).toBeVisible();
    await page.screenshot({
      path: shotPath("fig_7_8_admin_dashboard.png", isMobile),
      fullPage: true,
    });
    const card = page.locator("article", { hasText: reportTitle });
    await card.getByRole("button", { name: /Approve & Publish/i }).click();
    await expect(page.getByText(/approved & published/i)).toBeVisible();

    // T5: Search with keyword, category, date, and campus-area filters
    const today = new Date().toISOString().slice(0, 10);
    await page.goto("/search");
    await assertNoHorizontalOverflow(page);
    await page.getByRole("button", { name: "Lost items" }).click();
    await page.locator("#search-q").fill("Calculator");
    await page.locator("#search-cat").selectOption("other");
    await page.locator("#search-area").selectOption("Library");
    await page.locator("#search-from").fill(today);
    await page.locator("#search-to").fill(today);
    await page.getByRole("button", { name: "Filter" }).click();
    await expect(page.getByText(reportTitle)).toBeVisible();
    await page.screenshot({
      path: shotPath("fig_7_5_search_filters.png", isMobile),
      fullPage: true,
    });

    // Status history page
    await page.goto(historyHref!);
    await assertNoHorizontalOverflow(page);
    await expect(page.getByText("Approved/Published").first()).toBeVisible();
    await page.screenshot({
      path: shotPath("fig_7_9_status_history.png", isMobile),
      fullPage: true,
    });
  });

  test("T6 & T7: possible match shown as lead only (no identity/proof), claim passes automated questions", async ({
    page,
    browser,
  }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const tag = `${isMobile ? "m" : "d"}${Date.now()}`;
    const { lostId, uniqueWord } = await createUniquePairAndMatch(page, browser, tag);

    // T6: Possible match shown as a lead only (no finder identity or private proof)
    await page.goto("/matches");
    await assertNoHorizontalOverflow(page);
    await expect(page.getByText(/match lead/i).first()).toBeVisible();
    await expect(page.getByText("staff@example.test")).toHaveCount(0);
    await expect(page.getByText("4829")).toHaveCount(0);
    await page.screenshot({
      path: shotPath("fig_7_6_possible_match.png", isMobile),
      fullPage: true,
    });

    // Start claim -> Claim Submitted/Verification in Progress
    const matchCard = page
      .locator("article")
      .filter({ has: page.locator(`a[href="/reports/lost/${lostId}"]`) })
      .first();
    await matchCard.getByRole("button", { name: /Start Claim & Verification/i }).click();
    await expect(page).toHaveURL(/\/verification\?claimId=/);
    await expect(page.getByText(/Attempts remaining:/i)).toBeVisible();
    await assertNoHorizontalOverflow(page);
    await page.screenshot({
      path: shotPath("fig_7_7_claim_form.png", isMobile),
      fullPage: true,
    });

    // Answer automated questions correctly
    const qInputs = page.locator('form input[id^="q-"]');
    const qCount = await qInputs.count();
    expect(qCount).toBeGreaterThanOrEqual(2);
    for (let i = 0; i < qCount; i++) {
      const inp = qInputs.nth(i);
      const id = (await inp.getAttribute("id")) || "";
      if (id.includes("serial")) {
        await inp.fill("4829");
      } else if (id.includes("marks") || id.includes("scratch")) {
        await inp.fill(`Tiny scratch ${uniqueWord}`);
      } else if (id.includes("fact") || id.includes("inspection")) {
        await inp.fill(`Sticker ${uniqueWord} inside lid`);
      } else {
        await inp.fill(`${uniqueWord} Black matte`);
      }
    }
    await page.getByRole("button", { name: /Submit ownership answers/i }).click();
    await expect(page.getByText(/Verification passed/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Submit ownership answers/i })).toBeDisabled();
  });

  test("T7 lockout: 3 failed verification attempts lock the claim with countdown", async ({
    page,
    browser,
  }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const tag = `lock${isMobile ? "m" : "d"}${Date.now()}`;
    const { matchId } = await createUniquePairAndMatch(
      page,
      browser,
      tag,
      `lock.${tag}@example.test`,
    );

    const csrf = await getCsrfHeader(page);
    const startResp = await page.request.post(`${API_BASE}/api/v1/claims/start`, {
      headers: { "X-CSRF-Token": csrf },
      data: { match_id: matchId, captcha_token: "dev-e2e-token" },
    });
    expect(startResp.status(), await startResp.text()).toBe(201);
    const startData = (await startResp.json()) as { claim_id: string };

    await page.goto(`/verification?claimId=${encodeURIComponent(startData.claim_id)}`);
    await expect(page.getByText(/Attempts remaining:\s*3/i)).toBeVisible();

    for (let attempt = 1; attempt <= 3; attempt++) {
      const qInputs = page.locator('form input[id^="q-"]');
      const count = await qInputs.count();
      for (let i = 0; i < count; i++) {
        await qInputs.nth(i).fill(`completely wrong answer ${attempt}`);
      }
      await page.getByRole("button", { name: /Submit ownership answers/i }).click();
      if (attempt < 3) {
        await expect(
          page.getByText(new RegExp(`Attempts remaining:\\s*${3 - attempt}`, "i")).first(),
        ).toBeVisible();
      }
    }

    await expect(page.getByText(/Claim temporarily locked\. Time remaining:/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Submit ownership answers/i })).toBeDisabled();
  });

  test("T8 & T9: admin declines claim with stored reason (item stays Published), approves claim & records handover", async ({
    page,
    browser,
  }, testInfo) => {
    const isMobile = testInfo.project.name === "mobile";
    const tag = `adm${isMobile ? "m" : "d"}${Date.now()}`;
    const { matchId, uniqueWord } = await createUniquePairAndMatch(page, browser, tag);

    const csrf = await getCsrfHeader(page);
    const startResp = await page.request.post(`${API_BASE}/api/v1/claims/start`, {
      headers: { "X-CSRF-Token": csrf },
      data: { match_id: matchId, captcha_token: "dev-e2e-token" },
    });
    expect(startResp.status()).toBe(201);

    // Admin declines with reason (item returns to Published), then approves & records handover
    await applyRoleSession(page, browser, "admin");
    await page.goto("/admin");
    await page.getByRole("tab", { name: /Claims/i }).click();
    const claimCard = page.locator("article", { hasText: uniqueWord }).first();
    await expect(claimCard).toBeVisible();

    await claimCard
      .locator('input[placeholder*="Recorded reason"]')
      .fill("Need clearer ID check.");
    await claimCard.getByRole("button", { name: /Decline/i }).click();
    await expect(page.getByText(/returned to Approved\/Published/i)).toBeVisible();

    await claimCard
      .locator('input[placeholder*="Recorded reason"]')
      .fill("Verified at main gate desk.");
    await claimCard.getByRole("button", { name: /Approve claim/i }).click();
    await expect(page.getByText(/Claim approved/i)).toBeVisible();

    await claimCard.getByRole("button", { name: /Record handover/i }).click();
    await expect(page.getByText(/Returned to Owner\/Closed/i).first()).toBeVisible();
  });
});
