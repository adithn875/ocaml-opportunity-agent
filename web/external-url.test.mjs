import assert from "node:assert/strict";
import test from "node:test";

import { externalHttpUrl } from "./external-url.js";

test("external links accept only absolute HTTP(S) URLs", () => {
  assert.equal(externalHttpUrl("https://jobs.example.test/opening?id=42"), "https://jobs.example.test/opening?id=42");
  assert.equal(externalHttpUrl("http://jobs.example.test/opening"), "http://jobs.example.test/opening");
  for (const unsafe of ["javascript:alert(1)", "data:text/html,unsafe", "file:///private/data", "/relative-job", null]) {
    assert.equal(externalHttpUrl(unsafe), null);
  }
});
