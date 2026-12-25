import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { createPublicJobFeed, INITIAL_PAGE_SIZE, JOB_LIST_FIELDS } from "./public-feed.js";
import { externalHttpUrl } from "./external-url.js";

const publicPage = await readFile(new URL("./index.html", import.meta.url), "utf8");
const publicApp = await readFile(new URL("./app.js", import.meta.url), "utf8");
const adminPage = await readFile(new URL("./admin.html", import.meta.url), "utf8");
const adminApp = await readFile(new URL("./admin.js", import.meta.url), "utf8");
const adminDashboard = await readFile(new URL("./admin-dashboard.js", import.meta.url), "utf8");

test("public page has no candidate account controls", () => {
  for (const control of ["auth-form", "sign-up", "magic-link", "saved-filter", "notifications", "profile", "alerts", "submission"]) {
    assert.doesNotMatch(publicPage, new RegExp(`id=\\"${control}\\"`));
  }
  assert.match(publicPage, /href="admin\.html"/);
});

test("public job request is anonymous, bounded, and field-limited", () => {
  assert.doesNotMatch(publicApp, /auth\.getSession|onAuthStateChange/);
  assert.match(publicApp, /createPublicJobFeed/);
  assert.equal(JOB_LIST_FIELDS.split(", ").length, 17);
  assert.equal(INITIAL_PAGE_SIZE, 100);
});

test("administrator route checks authorization before dashboard queries", () => {
  assert.match(adminPage, /id="auth-form"/);
  assert.match(adminPage, /<section id="admin"[^>]* hidden>/);
  assert.match(adminDashboard, /client\.rpc\("is_admin"\)/);
  assert.match(adminApp, /createAdminDashboard/);
  assert.match(adminApp, /onAuthStateChange\(\(_, session\) => \{\s*\/\/ Supabase[\s\S]*?setTimeout\(\(\) => \{ void updateSession\(session\); \}, 0\);/);
});

class Element {
  constructor(tag = "div") {
    this.tag = tag;
    this.children = [];
    this.textContent = "";
    this.value = "";
  }

  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; this.textContent = ""; }
}

function createFeedHarness({ rows, error = null, requestError = null, times = [0, 0, 0] }) {
  const calls = [];
  const elements = {
    message: new Element(), jobsElement: new Element(), sourceFilter: new Element("select"),
    queryFilter: new Element("input"), scoreFilter: new Element("input"),
  };
  elements.scoreFilter.value = "0";
  const client = {
    from(table) {
      assert.equal(table, "jobs");
      return {
        select(fields) { calls.push(["select", fields]); return this; },
        order(field, options) { calls.push(["order", field, options]); return this; },
        range(start, end) {
          calls.push(["range", start, end]);
          if (requestError) return Promise.reject(requestError);
          return Promise.resolve({ data: rows.slice(start, end + 1), error });
        },
      };
    },
  };
  const feed = createPublicJobFeed({
    client,
    elements,
    matchJob: (job) => ({ score: job.final_score }),
    createElement: (tag) => new Element(tag),
    createOption: (text, value) => ({ text, value }),
    now: () => times.shift(),
  });
  return { calls, elements, feed };
}

function job(id, source, score) {
  return {
    id, source, final_score: score, title: `Job ${id}`, company: `Company ${id}`,
    description: source === "Board A" ? "Compiler work" : "Research work",
    source_url: `https://example.test/jobs/${id}`, tags: ["OCaml"],
  };
}

test("anonymous public loading renders the first 100 jobs in score order", async () => {
  const rows = Array.from({ length: 101 }, (_, index) => job(101 - index, index % 2 ? "Board A" : "Board B", 101 - index));
  const { calls, elements, feed } = createFeedHarness({ rows, times: [0, 25, 30] });

  const timing = await feed.loadJobs();

  assert.deepEqual(calls, [
    ["select", JOB_LIST_FIELDS],
    ["order", "final_score", { ascending: false, nullsFirst: false }],
    ["range", 0, 99],
  ]);
  assert.equal(timing.count, 100);
  assert.deepEqual(timing, { count: 100, newCount: 0, supabaseResponseMs: 25, javascriptProcessingMs: 5, requestToRenderMs: 30 });
  assert.equal(elements.jobsElement.children.length, 100);
  const link = elements.jobsElement.children[0].children[1].children[0];
  assert.equal(link.textContent, "Job 101");
  assert.equal(link.href, "https://example.test/jobs/101");
  assert.equal(link.target, "_blank");
  assert.equal(link.rel, "noreferrer");
});

test("source, score, and text filters update the rendered public jobs", async () => {
  const { elements, feed } = createFeedHarness({
    rows: [job(3, "Board B", 92), job(2, "Board A", 50), job(1, "Board A", 20)],
  });
  await feed.loadJobs();

  elements.sourceFilter.value = "Board A";
  elements.scoreFilter.value = "40";
  elements.queryFilter.value = "compiler";
  feed.renderJobs();
  assert.equal(elements.jobsElement.children.length, 1);
  assert.equal(elements.jobsElement.children[0].children[1].children[0].textContent, "Job 2");

  elements.queryFilter.value = "no matches";
  feed.renderJobs();
  assert.equal(elements.jobsElement.textContent, "No jobs match these filters.");
});

test("public loading errors preserve an explanatory empty state", async () => {
  const { elements, feed } = createFeedHarness({
    rows: [], error: { message: "network unavailable" }, times: [0, 12],
  });

  const timing = await feed.loadJobs();

  assert.equal(elements.message.textContent, "Could not load jobs: network unavailable");
  assert.equal(elements.jobsElement.children.length, 0);
  assert.equal(timing.supabaseResponseMs, 12);
});

test("public job links reject unsafe database URLs but preserve HTTP(S) links", async () => {
  const unsafe = job(1, "Board A", 90);
  unsafe.source_url = "javascript:alert(1)";
  const { elements, feed } = createFeedHarness({ rows: [unsafe, job(2, "Board A", 80)] });

  await feed.loadJobs();

  const unsafeTitle = elements.jobsElement.children[0].children[1];
  const safeLink = elements.jobsElement.children[1].children[1].children[0];
  assert.equal(unsafeTitle.textContent, "Job 1");
  assert.equal(unsafeTitle.children.length, 0);
  assert.equal(safeLink.href, "https://example.test/jobs/2");
  assert.equal(externalHttpUrl("data:text/html,unsafe"), null);
});

test("rejected public loading request leaves an explanatory error", async () => {
  const { elements, feed } = createFeedHarness({
    rows: [], requestError: new Error("connection lost"), times: [0, 18],
  });

  const timing = await feed.loadJobs();

  assert.equal(elements.message.textContent, "Could not load jobs: connection lost");
  assert.equal(timing.supabaseResponseMs, 18);
});
