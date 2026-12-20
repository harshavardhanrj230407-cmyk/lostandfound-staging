import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Browser, Cookie, Page } from "@playwright/test";

const CACHE_FILE = path.join(os.tmpdir(), "findit_e2e", "role_cookies.json");

function readCache(): Record<string, Cookie[]> {
  try {
    if (fs.existsSync(CACHE_FILE)) {
      return JSON.parse(fs.readFileSync(CACHE_FILE, "utf-8")) as Record<string, Cookie[]>;
    }
  } catch {
    // ignore corrupt cache and refresh
  }
  return {};
}

function writeCache(data: Record<string, Cookie[]>): void {
  fs.mkdirSync(path.dirname(CACHE_FILE), { recursive: true });
  fs.writeFileSync(CACHE_FILE, JSON.stringify(data), "utf-8");
}

export async function applySharedRoleSession(
  page: Page,
  browser: Browser,
  apiBase: string,
  role: "student" | "staff" | "admin",
  loginFn: (p: Page, role: "student" | "staff" | "admin") => Promise<void>,
): Promise<void> {
  const cache = readCache();
  if (!cache[role]) {
    const ctx = await browser.newContext();
    const p = await ctx.newPage();
    await loginFn(p, role);
    cache[role] = await ctx.cookies(apiBase);
    writeCache(cache);
    await ctx.close();
  }
  await page.context().clearCookies();
  await page.context().addCookies(cache[role]);
}
