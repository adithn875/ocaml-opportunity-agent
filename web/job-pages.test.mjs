import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { addRoles, currentRoles, escape, feed } from "../scripts/job_pages.mjs";

const NOW = Date.parse("2026-12-29T12:00:00Z");
const page = await readFile(new URL("./index.html", import.meta.url), "utf8");

function job(id, changes = {}) {
  return {
    id, source: "Jane Street", company: "Jane Street", title: `Job ${id}`, location: "NYC", llm_score: 80,
    final_score: 80, description: "OCaml", tags: ["OCaml"], source_url: `https://example.test/${id}?a=1&b=2`,
    first_seen: "2026-12-01T00:00:00+00:00", last_seen_at: "2026-12-29T07:00:00+00:00", ...changes,
  };
}

test("only current roles are published, one per card", () => {
  const roles = currentRoles([
    job(1, { title: "Compiler Engineer" }),
    job(2, { title: "Compiler Engineer", location: "LDN", first_seen: "2026-11-01T00:00:00+00:00" }),
    job(3, { closed_at: "2026-12-28T00:00:00+00:00" }),
    job(4, { llm_score: 10 }),
    job(5, { deadline: "2026-12-20" }),
    job(6, { source_url: "javascript:alert(1)" }),
    job(7, { tags: ["Compilers"] }),
  ], NOW);
  assert.equal(roles.length, 1);
  assert.deepEqual(roles[0].languages, ["OCaml"]);
  assert.equal(roles[0].facts, "New York; London · Job");
  assert.equal(roles[0].found, Date.parse("2026-11-01T00:00:00Z"));
});

test("text from other websites cannot add markup to the page or the feed", () => {
  const roles = currentRoles([job(1, { title: "<script>alert(1)</script> \"R&D\" $& $'", company: "A<b>\u0008", location: "<img src=x>" })], NOW);
  for (const output of [addRoles(page, roles), feed(roles, NOW)]) {
    assert.doesNotMatch(output, /<script>|<img|<b>|\u0008/);
    assert.ok(output.includes("&lt;script&gt;alert(1)&lt;/script&gt; &quot;R&amp;D&quot; $&amp; $&#39;"));
    assert.ok(output.includes("https://example.test/1?a=1&amp;b=2"));
  }
  assert.equal(escape(null), "null");
});

test("the page keeps everything around its job list", () => {
  const result = addRoles(page, currentRoles([job(1)], NOW));
  assert.equal(result.match(/<article/g).length, 1);
  assert.equal(result.replace(/>\s*<article[\s\S]*<\/article>\s*<\/section>/, "></section>"), page);
  assert.throws(() => addRoles("<html></html>", []), /no empty job list/);
});

test("the feed lists the newest found role first", () => {
  const xml = feed(currentRoles([job(1), job(2, { first_seen: "2026-12-20T00:00:00+00:00" })], NOW), NOW);
  assert.deepEqual(xml.match(/<title>Job \d/g), ["<title>Job 2", "<title>Job 1"]);
  assert.match(xml, /<description>OCaml · New York · Job/);
  assert.match(xml, /<guid isPermaLink="false">jane street\|job 2<\/guid>/);
  assert.match(xml, /<pubDate>Sun, 20 Dec 2026 00:00:00 GMT<\/pubDate>/);
});
