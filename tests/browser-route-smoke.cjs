const assert = require('node:assert/strict');
const { chromium } = require(process.env.SMOKE_PLAYWRIGHT);
(async () => {
  const browser=await chromium.launch({headless:true});
  try {
    const page=await browser.newPage({viewport:{width:390,height:844}});
    const base='http://127.0.0.1:3000';
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    // All external services are isolated; use only fixture routes.
    await page.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort());
    await page.route('**/api/summary',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'fixture unavailable'})}));
    await page.route('**/api/status',route=>route.fulfill({status:503,contentType:'application/json',body:'{}'}));
    await page.goto(base);
    await page.getByRole('heading',{name:'Command Center'}).waitFor();
    await page.getByText('Backend data stream degraded. Retrying automatically.',{exact:true}).waitFor();
    await page.getByPlaceholder('Search pods').fill('fixture');
    assert.equal(await page.getByPlaceholder('Search pods').inputValue(),'fixture');
    assert.deepEqual(errors,[]);
    console.log('Browser route smoke passed');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
