import assert from "node:assert/strict";
import test from "node:test";

import { CHOICE_KEY, createAnalytics, MEASUREMENT_ID } from "./analytics.js";

function createPage({ storage = new Map(), blocked = false } = {}) {
  const scripts = [];
  const cookies = [];
  return {
    scripts,
    cookies,
    storage,
    location: { hostname: "example.test" },
    localStorage: {
      getItem(key) { if (blocked) throw new Error("blocked"); return storage.get(key) ?? null; },
      setItem(key, value) { if (blocked) throw new Error("blocked"); storage.set(key, value); },
    },
    document: {
      createElement: () => ({}),
      head: { append: (script) => scripts.push(script) },
      get cookie() { return "_ga=1; other=2; _ga_ABC=3"; },
      set cookie(value) { cookies.push(value); },
    },
  };
}

test("nothing is loaded until analytics is accepted and loaded once", () => {
  const page = createPage();
  const analytics = createAnalytics(page);
  assert.equal(analytics.choice(), null);
  assert.equal(page.scripts.length, 0);
  assert.equal(page.dataLayer, undefined);

  analytics.accept();
  analytics.load();
  analytics.load();
  assert.equal(page.scripts.length, 1);
  assert.match(page.scripts[0].src, /^https:\/\/www\.googletagmanager\.com\/gtag\/js\?id=G-/);
  assert.equal(page.dataLayer.length, 2);
});

test("the choice is remembered, and declining removes only analytics cookies", () => {
  const page = createPage();
  createAnalytics(page).decline();
  assert.equal(page.storage.get(CHOICE_KEY), "declined");
  assert.equal(createAnalytics(page).choice(), "declined");
  assert.equal(page.scripts.length, 0);
  assert.equal(page[`ga-disable-${MEASUREMENT_ID}`], true);
  assert.ok(page.cookies.length);
  assert.ok(page.cookies.every((cookie) => /^_ga\w*=; .*max-age=0/.test(cookie)));
});

test("the choice still works when storage is blocked", () => {
  const analytics = createAnalytics(createPage({ blocked: true }));
  assert.equal(analytics.choice(), null);
  analytics.decline();
  assert.equal(analytics.choice(), "declined");
});
