// End-to-end simulated data entry in a real browser (Playwright + Chromium).
//   node build.js && node tests/e2e.js
// Types into the form like a user, calculates, saves/updates/deletes CSV
// records, exports a report, re-opens the CSV and runs the in-page self-test.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const FILE = 'file://' + path.join(__dirname, '..', 'BaZi_Analyzer.html');
const OUT = process.env.OUT_DIR || path.join(__dirname, 'output');
fs.mkdirSync(OUT, { recursive: true });

let failures = 0;
const check = (cond, msg) => { console.log(`${cond ? 'PASS' : 'FAIL'}  ${msg}`); if (!cond) failures++; };

async function typeEntry(page, e) {
  await page.click('nav button[data-tab="input"]');
  await page.click('#btnClear');
  await page.selectOption('#calendar', e.calendar || 'Gregorian / Western');
  await page.fill('#name', ''); await page.type('#name', e.name);
  await page.selectOption('#gender', e.gender || 'Male');
  if (e.dayunRule) await page.selectOption('#dayunRule', e.dayunRule);
  await page.fill('#date', ''); await page.type('#date', e.date);
  if (e.leapMonth) await page.check('#leapMonth');
  if (e.unknownTime) await page.check('#unknownTime');
  else { await page.fill('#time', ''); await page.type('#time', e.time); }
  if (e.timezone) await page.fill('#timezone', e.timezone);
  if (e.longitude) await page.fill('#longitude', e.longitude);
  if (e.place) await page.fill('#place', e.place);
  if (e.trueSolar) await page.check('#trueSolar');
  if (e.notes) await page.fill('#notes', e.notes);
  await page.click('#btnCalc');
}
const pillars = (page) => page.evaluate(() => window.__bazi.result && window.__bazi.result.pillars.map((p) => p.ganZhi).join(' '));
const dialogText = async (page) => (await page.isVisible('#dlg.show')) ? page.textContent('#dlgMsg') : null;
const closeDialog = (page) => page.click('#dlgBtns button:last-child');

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // In-memory stand-in for the "Save As" dialog so the File System Access
  // path can be exercised headlessly: records what would be written to disk.
  await page.addInitScript(() => {
    window.__disk = {};
    const handle = (name) => ({
      name, kind: 'file',
      queryPermission: async () => 'granted', requestPermission: async () => 'granted',
      createWritable: async () => { let buf = ''; return { write: async (t) => { buf += t; }, close: async () => { window.__disk[name] = buf; } }; },
      getFile: async () => new File([window.__disk[name] || ''], name),
    });
    window.showSaveFilePicker = async ({ suggestedName }) => handle(window.__nextSaveName || suggestedName);
    window.showOpenFilePicker = async () => [handle(window.__nextOpenName)];
  });
  await page.goto(FILE);
  check((await page.textContent('#status')).includes('engine ready'), 'calendar engine loads offline from the single HTML file');

  // 1. Typed Gregorian entry
  await typeEntry(page, { name: 'Alex Tan', date: '1990-05-20', time: '14:30' });
  check((await pillars(page)) === '庚午 辛巳 乙酉 癸未', 'typed 1990-05-20 14:30 → 庚午 辛巳 乙酉 癸未');
  check(await page.isVisible('section[data-tab="chart"].active'), 'jumps to the chart tab after calculating');
  await page.screenshot({ path: path.join(OUT, 'chart-desktop.png'), fullPage: true });

  // 2. Validation messages
  await typeEntry(page, { name: 'Bad Date', date: '2023-02-30', time: '10:00' });
  check(/not a real Gregorian date/.test(await dialogText(page) || ''), 'impossible date shows a plain-language error');
  await closeDialog(page);
  await typeEntry(page, { name: 'Bad Time', date: '1990-05-20', time: '7pm' });
  check(/HH:MM/.test(await dialogText(page) || ''), 'bad time format shows a plain-language error');
  await closeDialog(page);

  // 3. Xia calendar + leap month + Other gender
  await typeEntry(page, { name: 'Leap Person', calendar: 'Chinese Xia Calendar / 夏历', date: '2023-02-01', leapMonth: true, time: '09:05', gender: 'Other', dayunRule: 'Female-pattern' });
  const leap = await page.evaluate(() => window.__bazi.result.solarDate);
  check(leap === '2023-03-22', `Xia 2023 闰二月初一 → ${leap}`);

  // 4. Save to a chosen file (File System Access path)
  await page.evaluate(() => { window.__nextSaveName = 'my_clients.csv'; });
  await page.click('#btnSave');
  await page.waitForSelector('#dlg.show');
  check(/saved/.test(await dialogText(page)), 'Save Record → "saved" confirmation');
  await closeDialog(page);
  let disk = await page.evaluate(() => window.__disk['my_clients.csv'] || '');
  check(disk.includes('Leap Person') && disk.includes('Leap_Month'), 'CSV written to the user-chosen file my_clients.csv');

  await typeEntry(page, { name: '王小明', gender: 'Female', date: '1985-10-03', time: '06:15', trueSolar: true, longitude: '116.4074', notes: 'Likes "tea", 北京' });
  await page.click('#btnSave'); await page.waitForSelector('#dlg.show'); await closeDialog(page);
  disk = await page.evaluate(() => window.__disk['my_clients.csv']);
  check((disk.match(/\r\n/g) || []).length === 3, 'second record appended to the same file (header + 2 rows)');

  // 5. Update the same Record ID (no duplicate row)
  await page.click('nav button[data-tab="input"]');
  await page.fill('#notes', 'updated note');
  await page.click('#btnSave'); await page.waitForSelector('#dlg.show');
  check(/updated/.test(await dialogText(page)), 'saving again with the same Record ID → "updated"');
  await closeDialog(page);
  disk = await page.evaluate(() => window.__disk['my_clients.csv']);
  check((disk.match(/\r\n/g) || []).length === 3 && disk.includes('updated note'), 'update replaced the row instead of duplicating');

  // 6. Database tab: search, load, delete
  await page.click('nav button[data-tab="db"]');
  await page.fill('#dbSearch', 'Leap');
  check((await page.$$('#dbTable tbody tr[data-id]')).length === 1, 'search filters the record list');
  await page.click('#dbTable tbody tr[data-id]');
  await page.click('#btnLoadSel');
  check((await page.inputValue('#name')) === 'Leap Person' && (await page.isChecked('#leapMonth')), 'Load Selected restores the form, including the leap-month box');
  check((await page.evaluate(() => window.__bazi.result.solarDate)) === '2023-03-22', 'loaded record recalculates to the same date');
  await page.click('nav button[data-tab="db"]');
  await page.fill('#dbSearch', '');
  await page.click('#dbTable tbody tr[data-id]');
  await page.click('#btnDelSel'); await page.waitForSelector('#dlg.show'); await closeDialog(page);
  await page.waitForFunction(() => (window.__disk['my_clients.csv'].match(/\r\n/g) || []).length === 2);
  check(true, 'Delete Selected removes the row from the file');
  await page.screenshot({ path: path.join(OUT, 'database.png'), fullPage: true });

  // 7. Export report to a chosen file
  await page.evaluate(() => { window.__nextSaveName = 'report.txt'; });
  await page.click('#btnExport');
  await page.waitForFunction(() => window.__disk['report.txt']);
  const rep = await page.evaluate(() => window.__disk['report.txt']);
  check(rep.includes('Four Pillars') && rep.includes('DISCLAIMER'), 'Export Report writes the text report to the chosen file');

  // 8. Re-open a CSV through the open picker
  await page.evaluate(() => { window.__nextOpenName = 'my_clients.csv'; });
  await page.click('#btnDbOpen');
  await page.waitForFunction(() => document.querySelector('#dbFile').textContent.includes('1 record'));
  check(true, 'Open CSV reads the file back (1 record)');

  // 9. Fallback browsers (no File System Access): downloads
  const ctx2 = await browser.newContext({ acceptDownloads: true });
  const p2 = await ctx2.newPage();
  await p2.addInitScript(() => { delete window.showSaveFilePicker; delete window.showOpenFilePicker; });
  await p2.goto(FILE);
  await typeEntry(p2, { name: 'Download User', date: '2000-01-01', time: '00:00' });
  check((await pillars(p2)) === '己卯 丙子 戊午 壬子', 'second session: 2000-01-01 00:00 → 己卯 丙子 戊午 壬子');
  const [dl] = await Promise.all([p2.waitForEvent('download'), p2.click('#btnExport')]);
  await dl.saveAs(path.join(OUT, dl.suggestedFilename()));
  check(/^BaZi_Download User_2000-01-01\.txt$/.test(dl.suggestedFilename()), `fallback: report downloads as ${dl.suggestedFilename()}`);
  const [dl2] = await Promise.all([p2.waitForEvent('download'), p2.click('#btnSave')]);
  await dl2.saveAs(path.join(OUT, dl2.suggestedFilename()));
  check(dl2.suggestedFilename() === 'bazi_database.csv', 'fallback: CSV downloads as bazi_database.csv');
  await p2.waitForSelector('#dlg.show'); await closeDialog(p2);
  // Load the downloaded CSV back through the <input type=file>
  await p2.click('#btnClear');
  await p2.setInputFiles('#fileIn', path.join(OUT, 'bazi_database.csv'));
  await p2.waitForFunction(() => window.__bazi.records.length === 1);
  check(true, 'fallback: downloaded CSV opens again via the file chooser');

  // 10. In-page self-test
  await page.click('nav button[data-tab="settings"]');
  await page.click('#btnSelfTest');
  const st = await page.textContent('#testOut p');
  check(/^(\d+)\/\1 passed$/.test(st), `in-page self-test: ${st}`);

  // 11. Phone width: no horizontal page scroll
  const phone = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await phone.goto(FILE);
  await typeEntry(phone, { name: 'Phone', date: '1990-05-20', time: '14:30' });
  const sw = await phone.evaluate(() => document.documentElement.scrollWidth);
  check(sw <= 390, `phone layout fits 390px (scrollWidth ${sw})`);
  await phone.screenshot({ path: path.join(OUT, 'chart-phone.png'), fullPage: true });

  check(errors.length === 0, 'no JavaScript errors' + (errors.length ? ': ' + errors.join('; ') : ''));
  await browser.close();
  console.log(failures ? `\n${failures} check(s) FAILED` : '\nAll browser checks passed');
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
