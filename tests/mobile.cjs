/* Optional smoke test. Start the local server and provide Playwright + the selected browser. */
"use strict";
const assert = require("node:assert/strict");
const { chromium, webkit } = require("playwright-core");
const engine = process.argv[2] || "chromium";
const base = process.argv[3] || "http://127.0.0.1:8000/";

async function checkWidth(browser, width, height) {
  const page = await browser.newPage({
    viewport: { width, height }, isMobile: true, hasTouch: true, deviceScaleFactor: 2, locale: "ja-JP",
  });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(base);
  await page.waitForSelector("#start:enabled");
  await page.tap("input[value=response]");
  await page.tap('input[name=limit][value="0"]');
  await page.tap("#play-options summary");
  await page.selectOption("#sort", "ordered");
  await page.tap("#start");
  await page.waitForSelector("#show");
  await page.evaluate(() => {
    const el = id => document.getElementById(id);
    const box = id => el(id).getBoundingClientRect();
    function checkButton(id) {
      const r = box(id);
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      if (r.top < 0 || r.bottom > innerHeight + 0.1 || r.left < 0 || r.right > innerWidth
          || r.width < 47.9 || r.height < 47.9 || !el(id).contains(hit)) {
        throw Error(el("position").textContent + ": inaccessible " + id);
      }
    }
    for (let n = 1; n <= 360; n++) {
      if (el("position").textContent !== n + " / 360" || el("cue").hidden
          || !el("answer").hidden || !el("japanese").hidden) throw Error("Unexpected prompt " + n);
      checkButton("show");
      const bottom = box("show").bottom;
      el("show").click();
      for (const id of ["previous", "pause", "next", "good", "unsure", "hard"]) checkButton(id);
      if (Math.abs(box("next").bottom - bottom) > 1 || box("english").top > box("lesson").bottom
          || document.documentElement.scrollWidth > innerWidth) throw Error("Layout " + n);
      el("good").click();
      checkButton("next");
      el("next").click();
    }
  });
  assert.equal(await page.innerText("#count-good"), "360");
  assert.deepEqual(errors, []);
  await page.close();
  console.log(engine, width, height, "PASS: 360 dialogues");
}

(async () => {
  const browser = await ({ chromium, webkit })[engine].launch({
    executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH,
  });
  try {
    for (const size of [[320, 568], [360, 800], [375, 667], [390, 844], [430, 932]]) {
      await checkWidth(browser, ...size);
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
