/* Render the editable threat-model source to its agreed PDF.
 * Documentation tooling only; Playwright is not an application dependency.
 * Set PLAYWRIGHT_MODULE to an installed module path if it is not on Node's path.
 * Set THREAT_MODEL_BROWSER to a Chromium/Edge executable if needed.
 * Example (PowerShell):
 *   $env:PLAYWRIGHT_MODULE = './.local/joud-browser-tools/node_modules/playwright'
 *   $env:THREAT_MODEL_BROWSER = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
 *   node scripts/build_threat_model.cjs
 */
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

const root = path.resolve(__dirname, '..');
const moduleName = process.env.PLAYWRIGHT_MODULE;
const { chromium } = require(moduleName ? path.resolve(root, moduleName) : 'playwright');
const source = path.join(root, 'docs', 'threat_model', 'Marketplace_Threat_Model_v2.html');
const output = path.join(root, 'docs', 'threat_model', 'Marketplace_Threat_Model_v2.pdf');

(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.THREAT_MODEL_BROWSER
      ? { executablePath: process.env.THREAT_MODEL_BROWSER }
      : {}),
  });
  try {
    // Match the A4 content width when checking print layout before rendering.
    const page = await browser.newPage({ viewport: { width: 680, height: 960 } });
    await page.emulateMedia({ media: 'print' });
    await page.goto(pathToFileURL(source).href);
    await page.evaluate(() => document.fonts.ready);
    const problems = await page.evaluate(() => {
      const overflowing = [...document.querySelectorAll('table, .trace, svg')]
        .filter(el => el.scrollWidth > el.clientWidth + 2)
        .map(el => el.id || el.tagName);
      return { title: document.title, overflowing };
    });
    if (problems.overflowing.length) {
      throw new Error(`Horizontal overflow: ${problems.overflowing.join(', ')}`);
    }
    await page.pdf({
      path: output,
      preferCSSPageSize: true,
      printBackground: true,
      displayHeaderFooter: true,
      outline: true,
      tagged: true,
      headerTemplate: '<div></div>',
      footerTemplate: '<div style="width:100%;padding:0 16mm;font:8px Arial,sans-serif;color:#5b6b7a;display:flex;justify-content:space-between"><span>Multi-Vendor Marketplace · Threat Model</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>',
    });
    console.log(`Rendered ${path.relative(root, output)} (${fs.statSync(output).size} bytes)`);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
