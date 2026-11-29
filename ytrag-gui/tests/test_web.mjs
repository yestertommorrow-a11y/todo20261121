// Drives the HTML version in a real browser (Playwright + Chromium) like a user would.
//   node tests/test_web.mjs            (needs: npm i playwright, or a global Playwright)
// Starts ytrag_web.py --simulate on a free port with a throw-away HOME folder.
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import http from "node:http";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const HERE = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const PY = process.env.PYTHON || "python3";
const SHOTS = process.env.YTRAG_SHOTS || "";
const PORT = 18765 + Math.floor(Math.random() * 500);
const home = fs.mkdtempSync(path.join(os.tmpdir(), "ytrag-home-"));
const out1 = fs.mkdtempSync(path.join(os.tmpdir(), "ytrag-out-"));
const out2 = fs.mkdtempSync(path.join(os.tmpdir(), "ytrag-out-"));
fs.mkdirSync(path.join(home, "Downloads", "My Transcripts"), { recursive: true });

let passed = 0, failed = 0;
function check(cond, msg) {
  if (cond) { passed++; console.log("  ok   " + msg); }
  else { failed++; console.log("  FAIL " + msg); }
}

const server = spawn(PY, [path.join(HERE, "ytrag_web.py"), "--simulate", "--no-browser", "--port", String(PORT)], {
  env: { ...process.env, HOME: home, USERPROFILE: home, YTRAG_FAKE_DELAY: "0.3", YTRAG_FAKE_VIDEOS: "12" },
  stdio: ["ignore", "pipe", "inherit"],
});
const url = await new Promise((resolve, reject) => {
  let buf = "";
  server.stdout.on("data", (d) => { buf += d; const m = buf.match(/running at (http\S+)/); if (m) resolve(m[1]); });
  setTimeout(() => reject(new Error("server did not start: " + buf)), 15000);
});
console.log("server:", url);

function rawGet(p, headers) {
  return new Promise((resolve) => {
    http.get({ host: "127.0.0.1", port: new URL(url).port, path: p, headers }, (res) => { res.resume(); resolve(res.statusCode); });
  });
}

const browser = await chromium.launch();
try {
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 1000 }, acceptDownloads: true });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(String(e)));
  // the server answers rejected form entries with HTTP 400 on purpose; the browser logs those
  page.on("console", (m) => { if (m.type() === "error" && !/status of 400/.test(m.text())) consoleErrors.push(m.text()); });

  console.log("\n# Page loads with English defaults");
  await page.goto(url);
  await page.waitForFunction(() => document.getElementById("lang").value !== "");
  check(await page.inputValue("#lang") === "en", "subtitle language defaults to en (English)");
  check(await page.isChecked("#english_labels"), "English labels ticked by default");
  check(await page.isChecked("#simulate"), "--simulate ticks Simulation mode");
  check(await page.isVisible("#simBadge"), "Simulation badge visible");
  check((await page.inputValue("#outdir")).includes("ytrag-output"), "default output folder is under Downloads");

  console.log("\n# Simulated data entry: wrong values are rejected");
  const bad = [
    [{ url: "" }, /enter a YouTube/i, "url"],
    [{ url: "https://vimeo.com/123" }, /doesn't look like a YouTube/i, "url"],
    [{ url: "https://www.youtube.com/@demo", lang: "english please" }, /language/i, "lang"],
    [{ lang: "en", volumes: "0" }, /between 1 and/i, "volumes"],
    [{ volumes: "4", marker: "-2" }, /marker/i, "marker"],
    [{ marker: "3", sleep_min: "30", sleep_max: "5" }, /less than the minimum/i, "sleep_max"],
    [{ sleep_min: "0", sleep_max: "0", outdir: "relative/folder" }, /full folder path/i, "outdir"],
  ];
  for (const [fields, re, badField] of bad) {
    for (const [k, v] of Object.entries(fields)) await page.fill("#" + k, v);
    await page.click("#startBtn");
    await page.waitForSelector("#formError.show");
    const msg = await page.textContent("#formError");
    check(re.test(msg), `${JSON.stringify(fields)} -> "${msg}"`);
    check(await page.$eval("#" + badField, (el) => el.classList.contains("bad")), `  ${badField} box is highlighted`);
  }
  check(await page.isEnabled("#startBtn"), "nothing started after bad input");

  console.log("\n# Folder browser");
  await page.click("#browseBtn");
  await page.waitForSelector("#dirDlg[open]");
  await page.waitForFunction(() => document.getElementById("dlgPath").value !== "");  // first listing loaded
  await page.fill("#dlgPath", path.join(home, "Downloads"));
  await page.click("#dlgGo");
  await page.getByRole("button", { name: /My Transcripts/ }).click();
  await page.waitForFunction(() => document.getElementById("dlgPath").value.endsWith("My Transcripts"));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "web_folder_dialog.png") });
  await page.click("#dlgUse");
  check((await page.inputValue("#outdir")).endsWith("My Transcripts"), "chosen folder is put into the box");

  console.log("\n# Full simulated run");
  await page.fill("#url", "youtube.com/@demo");
  await page.fill("#outdir", out1);
  await page.fill("#volumes", "4");
  await page.click("#startBtn");
  await page.waitForFunction(() => document.getElementById("startBtn").disabled);
  check(await page.inputValue("#url") === "https://youtube.com/@demo", "URL without https:// is fixed up");
  check(await page.isDisabled("#url"), "inputs are locked while running");
  await page.waitForFunction(() => /of 12 videos checked/.test(document.getElementById("stageTxt").textContent), null, { timeout: 20000 });
  check(true, "live per-video progress shown");
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "web_running.png"), fullPage: true });
  await page.waitForFunction(() => document.getElementById("status").textContent.startsWith("Done"), null, { timeout: 40000 });
  const t = async (id) => (await page.textContent("#" + id)).trim();
  check(await t("tChecked") === "12/12", "videos checked 12/12");
  check(await t("tTranscripts") === "9", "9 transcripts saved");
  check(await t("tNone") === "2", "2 without transcript");
  check(await t("tFailed") === "1", "1 failed");
  check(await t("tVolumes") === "3/3", "3 of 3 volumes");
  check(await t("overallTxt") === "100%", "overall 100%");
  await page.waitForTimeout(600);  // let the bar animation finish
  const fill = await page.$eval("#overallBar", (b) => b.firstElementChild.getBoundingClientRect().width / b.getBoundingClientRect().width);
  check(fill > 0.99, `overall bar is drawn full (${(fill * 100).toFixed(1)}%)`);
  check((await t("issuesTab")).startsWith("Issues (2)"), "issues tab counts 2");
  check(await page.isEnabled("#zipBtn"), "Download ZIP enabled");
  await page.getByRole("tab", { name: "Summary" }).click();
  check(/RUN SUMMARY - COMPLETED/.test(await t("summary")), "summary tab filled");
  await page.getByRole("tab", { name: "Output files" }).click();
  const links = await page.$$eval("#filesBody a", (as) => as.map((a) => a.textContent));
  check(links.some((l) => l.includes("rag-volumes")), "output files listed with download links");
  const vol = fs.readdirSync(path.join(out1, "ytrag-Demo Channel", "rag-volumes"));
  check(vol.length === 3, "3 volume files on the local drive in the chosen folder");
  const volText = fs.readFileSync(path.join(out1, "ytrag-Demo Channel", "rag-volumes", vol[0]), "utf8");
  check(volText.includes("=== COLLECTION:") && !volText.includes("FIN DE"), "volume labels are English");
  await page.getByRole("tab", { name: "Summary" }).click();
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "web_done.png"), fullPage: true });

  console.log("\n# NotebookLM file");
  const pageToken = await page.evaluate(() => TOKEN);
  const TOKEN_FROM_PAGE = () => pageToken;
  check(/NotebookLM file ready/.test(await t("nlmResult")), "run reports the NotebookLM file");
  const [nlmDl] = await Promise.all([page.waitForEvent("download"), page.click("#nlmResult a")]);
  const nlmPath = path.join(out2, "nlm.txt");
  await nlmDl.saveAs(nlmPath);
  const nlmText = fs.readFileSync(nlmPath, "utf8");
  check(nlmDl.suggestedFilename() === "Demo Channel_NotebookLM.txt", "NotebookLM file downloads: " + nlmDl.suggestedFilename());
  const again = await page.request.get(url + "api/state?since=0", { headers: { "X-Ytrag-Token": TOKEN_FROM_PAGE() }, timeout: 5000 });
  check(again.status() === 200, "helper still answers after a download");
  check(nlmText.includes("=== Demo Channel: YouTube transcript library ===") && (nlmText.match(/\n## /g) || []).length === 9,
        "it holds all 9 transcripts");
  fs.rmSync(path.join(out1, "ytrag-Demo Channel", "notebooklm"), { recursive: true });
  await page.fill("#nlm_words", "999");
  await page.click("#nlmBtn");
  await page.waitForSelector("#formError.show");
  check(/between 1000/.test(await t("formError")), "too small a word limit is refused");
  await page.fill("#nlm_words", "480000");
  await page.click("#nlmBtn");
  await page.waitForFunction(() => /NotebookLM file ready/.test(document.getElementById("nlmResult").textContent));
  check(fs.existsSync(path.join(out1, "ytrag-Demo Channel", "notebooklm", "Demo Channel_NotebookLM.txt")),
        "the button makes it again for an existing folder");

  const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#zipBtn")]);
  const zipPath = path.join(out2, "x.zip");
  await dl.saveAs(zipPath);
  const zipBuf = fs.readFileSync(zipPath);
  check(dl.suggestedFilename() === "ytrag-Demo Channel.zip" && zipBuf.subarray(0, 2).toString() === "PK", "ZIP download works");
  check(zipBuf.includes(Buffer.from("rag-volumes/Demo Channel_Vol01.txt")), "ZIP contains the volumes");
  await page.getByRole("tab", { name: "Output files" }).click();
  const [dl2] = await Promise.all([page.waitForEvent("download"), page.click("#filesBody a >> nth=0")]);
  check(!!dl2.suggestedFilename(), "single file download works: " + dl2.suggestedFilename());

  console.log("\n# Reload keeps the finished run");
  await page.reload();
  await page.waitForFunction(() => document.getElementById("status").textContent.startsWith("Done"));
  check(await t("tTranscripts") === "9", "state restored after reload");
  check(await page.inputValue("#outdir") === out1, "settings remembered");

  console.log("\n# Cancel");
  await page.fill("#outdir", out2);
  await page.click("#startBtn");
  await page.waitForFunction(() => /videos checked/.test(document.getElementById("stageTxt").textContent));
  await page.waitForTimeout(800);
  await page.click("#cancelBtn");
  await page.waitForFunction(() => document.getElementById("status").textContent.startsWith("Cancelled"), null, { timeout: 20000 });
  check(true, "run cancelled");
  check(await page.isVisible("#notice.show"), "notice shown after cancel");
  check(fs.readdirSync(out2).some((n) => n.startsWith("ytrag-partial-subtitles-")), "partial subtitles kept on disk");
  check(await page.isEnabled("#startBtn") && await page.isEnabled("#url"), "form usable again");

  console.log("\n# Security");
  check(await rawGet("/api/state", {}) === 403, "API without token refused");
  check(await rawGet("/api/state", { Host: "evil.example" }) === 403, "API with foreign Host refused (DNS rebinding)");
  check(await rawGet("/api/download?path=../../etc/passwd&token=x", {}) === 403, "download needs token");
  const token = await page.evaluate(() => TOKEN);
  check(await rawGet(`/api/download?token=${token}&path=${encodeURIComponent("../../../../etc/passwd")}`, {}) === 404,
        "download can't leave the output folder");

  console.log("\n# Phone width");
  const phone = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await phone.goto(url);
  await phone.waitForFunction(() => document.getElementById("status").textContent.length > 0);
  const overflow = await phone.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(overflow <= 0, `no sideways scrolling on a phone (overflow ${overflow}px)`);
  if (SHOTS) await phone.screenshot({ path: path.join(SHOTS, "web_phone.png"), fullPage: true });

  console.log("\n# Opened as a plain file (no helper running)");
  const fpage = await browser.newPage();
  await fpage.goto("file://" + path.join(HERE, "ytrag_web.html"));
  check(await fpage.isVisible("#offline.show"), "explains how to start the helper");

  check(consoleErrors.length === 0, "no JavaScript errors" + (consoleErrors.length ? ": " + consoleErrors.join(" | ") : ""));
} finally {
  await browser.close();
  server.kill();
  for (const d of [home, out1, out2]) fs.rmSync(d, { recursive: true, force: true });
}
console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
