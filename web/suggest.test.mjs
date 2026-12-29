import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { sendSuggestion } from "./suggest.js";

const config = { supabaseUrl: "https://db.example", supabasePublishableKey: "public" };

test("a suggestion is trimmed and sent without asking for the row back", async () => {
  let request;
  const result = await sendSuggestion(
    { title: " OCaml Developer ", location: "  " }, config,
    async (url, options) => { request = { url, ...options }; return { ok: true }; },
  );
  assert.equal(result.sent, true);
  assert.equal(request.url, "https://db.example/rest/v1/employer_submissions");
  assert.equal(request.headers.Prefer, "return=minimal");
  assert.deepEqual(JSON.parse(request.body), { title: "OCaml Developer", location: null });
});

test("a refused or failed request is reported", async () => {
  const refused = await sendSuggestion({}, config, async () => ({ ok: false }));
  const offline = await sendSuggestion({}, config, async () => { throw new TypeError("offline"); });
  assert.equal(refused.sent, false);
  assert.deepEqual(offline, refused);
});

test("the new pages have no inline or third-party scripts", async () => {
  for (const name of ["suggest.html", "paid-open-source.html", "how-it-works.html"]) {
    const page = await readFile(new URL(name, import.meta.url), "utf8");
    assert.doesNotMatch(page, /<script(?![^>]* src="(?!https?:|\/\/))/);
  }
});
