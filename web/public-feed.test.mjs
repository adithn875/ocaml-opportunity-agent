import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { createPublicJobFeed, CARDS_PER_PAGE, JOB_LIST_FIELDS, MAX_JOBS } from "./public-feed.js";
import { externalHttpUrl } from "./external-url.js";

const publicPage = await readFile(new URL("./index.html", import.meta.url), "utf8");
const privacyPage = await readFile(new URL("./privacy.html", import.meta.url), "utf8");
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
  assert.match(JOB_LIST_FIELDS, /\bllm_score\b/);
  assert.equal(MAX_JOBS, 1000);
  assert.equal(CARDS_PER_PAGE, 20);
});

test("administrator route checks authorization before dashboard queries", () => {
  assert.match(adminPage, /id="auth-form"/);
  assert.match(adminPage, /<section id="admin"[^>]* hidden>/);
  assert.match(adminDashboard, /client\.rpc\("is_admin"\)/);
  assert.match(adminApp, /createAdminDashboard/);
  assert.match(adminApp, /onAuthStateChange\(\(_, session\) => \{\s*\/\/ Supabase[\s\S]*?setTimeout\(\(\) => \{ void updateSession\(session\); \}, 0\);/);
});

test("pages load no third-party or inline scripts", () => {
  for (const page of [publicPage, adminPage, privacyPage]) {
    assert.doesNotMatch(page, /<script(?![^>]* src="(?!https?:|\/\/))/);
    assert.doesNotMatch(page, /googletagmanager|esm\.sh/);
  }
  assert.doesNotMatch(publicApp + adminApp, /https?:\/\//);
  assert.match(adminPage, /<meta name="robots" content="noindex"/);
});

class Element {
  constructor(tag = "div") {
    this.tag = tag;
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.value = "";
    this.text = "";
  }

  get textContent() { return this.text + this.children.map((child) => child.textContent).join(""); }
  set textContent(text) { this.children = []; this.text = text; }
  get options() { return this.tag === "select" ? this.children : undefined; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.text = ""; this.children = children; }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(type, listener) { this.listeners[type] = listener; }
  click() { this.listeners.click(); }
  focus() { Element.focused = this; }
  // Links to listings, without the "Something wrong?" link.
  jobLinks() { return this.all("a").filter(({ className }) => className !== "report-link"); }
  all(tag) { return this.children.flatMap((child) => [...(child.tag === tag ? [child] : []), ...child.all(tag)]); }
}

const NOW = Date.parse("2026-12-27T12:00:00Z");
const TODAY = "2026-12-27T07:40:20+00:00";

function job(id, changes = {}) {
  return {
    id, source: "Jane Street", final_score: 50, title: `Job ${id}`, company: "Example",
    description: "Compiler work", source_url: `https://example.test/jobs/${id}`, tags: ["OCaml"],
    first_seen: "2026-12-01T00:00:00+00:00", last_seen_at: TODAY, posted_date: null, location: null,
    ...changes,
  };
}

function createHarness({ rows = [], responses, search = "", jobsElement = new Element(), loadJobFile = async () => { throw new Error("HTTP 404"); } }) {
  const select = (...values) => {
    const element = new Element("select");
    element.children = values.map((value) => ({ value, all: () => [] }));
    return element;
  };
  const elements = {
    message: new Element(), jobsElement, moreButton: new Element("button"),
    queryFilter: new Element("input"), locationFilter: new Element("input"),
    typeFilter: select("", "Job", "Internship", "Research", "Event"),
    languageFilter: select(""), sourceFilter: select(""),
    remoteFilter: Object.assign(new Element("input"), { checked: false }),
    olderFilter: Object.assign(new Element("input"), { checked: false }),
    sortFilter: Object.assign(select("newest", "relevant"), { value: "newest" }),
  };
  const calls = [];
  const errors = [];
  const searches = [];
  const queue = responses || [{ data: rows, error: null }];
  const query = {
    select(...args) { calls.push(["select", ...args]); return query; },
    not(...args) { calls.push(["not", ...args]); return query; },
    order(...args) { calls.push(["order", ...args]); return query; },
    range(...args) {
      calls.push(["range", ...args]);
      return query;
    },
    abortSignal(signal) {
      assert.ok(signal instanceof AbortSignal);
      const response = queue.shift();
      return response instanceof Error ? Promise.reject(response) : Promise.resolve(response);
    },
  };
  const feed = createPublicJobFeed({
    client: { from(table) { assert.equal(table, "jobs"); return query; } },
    loadJobFile,
    elements,
    createElement: (tag) => new Element(tag),
    createOption: (text, value) => ({ text, value, all: () => [] }),
    htmlToText: (html) => html || "",
    now: () => NOW,
    search,
    contactAddress: "owner@example.test",
    onSearchChange: (value) => searches.push(value),
    logError: (error) => errors.push(error),
  });
  const cards = () => elements.jobsElement.children.filter((child) => child.tag === "article");
  return {
    calls, cards, elements, errors, feed, searches,
    titles: () => cards().map((card) => card.children[2].textContent),
    button: (text) => elements.jobsElement.all("button").find((item) => item.textContent.startsWith(text)),
    set(field, value) {
      if (["olderFilter", "remoteFilter"].includes(field)) elements[field].checked = value;
      else elements[field].value = value;
      feed.applyFilters();
    },
  };
}

test("every scored job is requested and cards appear 20 at a time", async () => {
  const rows = Array.from({ length: 45 }, (_, index) => job(index));
  const { calls, cards, elements, feed } = createHarness({ rows });
  await feed.loadJobs();

  assert.deepEqual(calls, [
    ["select", JOB_LIST_FIELDS],
    ["not", "final_score", "is", null],
    ["order", "final_score", { ascending: false }],
    ["range", 0, 999],
  ]);
  assert.equal(elements.message.textContent, "45 current roles. Updated 27 Dec 2026");
  assert.equal(cards().length, 20);
  assert.equal(elements.moreButton.hidden, false);

  feed.showMore();
  assert.equal(cards().length, 40);
  assert.equal(Element.focused, cards()[20].children[2]);
  feed.showMore();
  assert.equal(cards().length, 45);
  assert.equal(elements.moreButton.hidden, true);
});

test("a fresh job file is used without asking Supabase", async () => {
  const { calls, errors, feed, titles } = createHarness({ loadJobFile: async () => [job(1), job(2)] });
  await feed.loadJobs();
  assert.deepEqual(titles(), ["Job 1", "Job 2"]);
  assert.deepEqual(calls, []);
  assert.deepEqual(errors, []);
});

test("a missing, empty, broken or old job file falls back to Supabase", async () => {
  const files = [
    async () => { throw new Error("HTTP 404"); },
    async () => [],
    async () => ({ message: "not a list" }),
    async () => [job(1, { last_seen_at: "2026-12-24T07:40:20+00:00" })],
  ];
  for (const loadJobFile of files) {
    const { errors, feed, titles } = createHarness({ rows: [job(7)], loadJobFile });
    await feed.loadJobs();
    assert.deepEqual(titles(), ["Job 7"]);
    assert.deepEqual(errors, []);
  }
});

test("search covers jobs beyond the first hundred", async () => {
  const rows = Array.from({ length: 150 }, (_, index) => job(index));
  rows[149].title = "Verification Internship";
  const harness = createHarness({ rows });
  await harness.feed.loadJobs();
  harness.set("queryFilter", "internship");
  assert.deepEqual(harness.titles(), ["Verification Internship"]);
});

test("older and agent-search rows are hidden, and older cards are marked", async () => {
  const harness = createHarness({
    rows: [
      job(1),
      job(2, { last_seen_at: "2026-12-01T00:00:00+00:00", first_seen: "2026-12-20T00:00:00+00:00" }),
      job(3, { source: "agent-search:hn" }),
    ],
  });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.titles(), ["Job 1"]);
  assert.doesNotMatch(harness.elements.jobsElement.textContent, /May be closed/);

  harness.set("olderFilter", true);
  assert.deepEqual(harness.titles(), ["Job 1", "Job 2"]);
  assert.match(harness.cards()[1].textContent, /May be closed/);
  assert.equal(harness.elements.message.textContent, "2 roles: 1 current, 1 older. Updated 27 Dec 2026");
  assert.deepEqual(harness.elements.sourceFilter.children.map(({ value }) => value), ["", "Jane Street"]);
});

test("a card shows its facts once, in order", async () => {
  const harness = createHarness({
    rows: [job(1, {
      title: "Software Engineer\n      Internship", company: null, source: "HN Who's Hiring", location: "LDN",
      description: null, tags: ["OCaml", "Compilers", "Rust", "Haskell", "Lean", "Rocq"], posted_date: "2026-12-02T06:44:35Z",
      source_url: "https://news.ycombinator.com/item?id=1",
    })],
  });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.cards()[0].children.map((child) => child.textContent), [
    "OCamlRustHaskellLeanRocq",
    "Posted on Hacker News",
    "Software Engineer Internship",
    "London · Internship",
    "No description provided. See the original listing.",
    "Posted 2 Dec 2026 · Still listed on 27 Dec 2026",
    "View on Hacker News (opens in a new tab)",
    "Something wrong? Email us about Software Engineer Internship",
  ]);
});

test("offices of one role share a card that keeps every link", async () => {
  const office = (id, location, changes) => job(id, { title: "Compiler Engineer", company: "Jane Street", location, ...changes });
  const harness = createHarness({
    rows: [
      office(1, "NYC"), office(2, "LDN"), office(3, "NYC"),
      office(4, "HKG", { last_seen_at: "2026-11-01T00:00:00+00:00" }),
    ],
  });
  await harness.feed.loadJobs();
  assert.equal(harness.cards().length, 1);
  const [card] = harness.cards();
  assert.equal(card.children[3].textContent, "New York; London · Job");
  assert.deepEqual(card.jobLinks().map(({ href }) => href), [1, 2, 3].map((id) => `https://example.test/jobs/${id}`));
  assert.deepEqual(card.jobLinks().map((link) => link.children[1].textContent), ["New York", "London", "New York (2)"]);

  // An office that may be closed is never mixed into a current card.
  harness.set("olderFilter", true);
  assert.equal(harness.cards().length, 2);
  assert.equal(harness.cards()[1].jobLinks()[0].href, "https://example.test/jobs/4");
});

test("the same role on Hacker News and OCaml.org is one card with both links", async () => {
  const company = "Seeing Systems";
  const harness = createHarness({
    rows: [
      job(1, {
        company, source: "HN Who's Hiring", posted_date: "2026-12-02T06:44:35Z",
        title: "Seeing Systems | Software Engineering Intern (OCaml) | London, UK | ONSITE | £2,500-£3,000/month",
        description: "Seeing Systems | Software Engineering Intern (OCaml) | London, UK | ONSITE | £2,500-£3,000/month\nWe build autonomous drones.",
        source_url: "https://news.ycombinator.com/item?id=50725947",
      }),
      job(2, {
        company, source: "OCaml.org jobs", posted_date: "2026-12-02", description: null,
        title: "Software Engineering Intern", location: "London, United Kingdom",
      }),
    ],
  });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.titles(), ["Software Engineering Intern"]);
  const [card] = harness.cards();
  assert.equal(card.children[3].textContent, "London, United Kingdom · Internship");
  assert.equal(card.children[4].textContent, "We build autonomous drones.");
  assert.deepEqual(card.jobLinks().map(({ href }) => href), [
    "https://news.ycombinator.com/item?id=50725947", "https://example.test/jobs/2",
  ]);
  harness.set("locationFilter", "london, uk");
  assert.equal(harness.cards().length, 1);
});

test("recently added and most relevant orders", async () => {
  const harness = createHarness({
    rows: [
      job(1, { final_score: 99, description: null }),
      job(2, { final_score: 90, posted_date: "2026-01-01" }),
      job(3, { final_score: 80, first_seen: "2026-12-10T00:00:00+00:00" }),
      job(4, { final_score: 85, posted_date: "Wed, 23 Dec 2026 10:00:00 +0000" }),
    ],
  });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.titles(), ["Job 3", "Job 1", "Job 2", "Job 4"]);
  harness.set("sortFilter", "relevant");
  assert.deepEqual(harness.titles(), ["Job 2", "Job 4", "Job 3", "Job 1"]);
});

test("roles found on the same day are ordered by score", async () => {
  const harness = createHarness({
    rows: [
      job(1, { final_score: 60, first_seen: "2026-12-10T17:09:00+00:00" }),
      job(2, { final_score: 90, first_seen: "2026-12-10T17:05:00+00:00" }),
      job(3, { final_score: 40, first_seen: "2026-12-11T01:00:00+00:00" }),
    ],
  });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.titles(), ["Job 3", "Job 2", "Job 1"]);
});

test("remote only looks at the title and location, and is kept in the address", async () => {
  const rows = [
    job(1, { location: "London or remote within the UK" }),
    job(2, { description: "Some remote meetings", location: "Paris" }),
  ];
  const harness = createHarness({ rows });
  await harness.feed.loadJobs();
  harness.set("remoteFilter", true);
  assert.deepEqual(harness.titles(), ["Job 1"]);
  assert.equal(harness.searches.at(-1), "remote=1");
  harness.feed.clearFilters();
  assert.equal(harness.cards().length, 2);
  assert.equal(harness.searches.at(-1), "");

  const shared = createHarness({ rows, search: "remote=1" });
  await shared.feed.loadJobs();
  assert.deepEqual(shared.titles(), ["Job 1"]);
});

test("job type, language, source and location filters", async () => {
  const harness = createHarness({
    rows: [
      job(1, { title: "Compiler Internship", location: "NYC" }),
      job(2, { title: "Remote Engineer", source: "HN Who's Hiring", tags: ["Haskell"] }),
      job(3, { description: "Some remote meetings", location: "Orléans, France" }),
    ],
  });
  await harness.feed.loadJobs();
  for (const [field, value, expected] of [
    ["typeFilter", "Internship", "Compiler Internship"],
    ["languageFilter", "Haskell", "Remote Engineer"],
    ["sourceFilter", "Hacker News", "Remote Engineer"],
    ["locationFilter", "remote", "Remote Engineer"],
    ["locationFilter", "new york", "Compiler Internship"],
    ["locationFilter", "nyc", "Compiler Internship"],
    ["locationFilter", "orleans", "Job 3"],
  ]) {
    harness.set(field, value);
    assert.deepEqual(harness.titles(), [expected], `${field}=${value}`);
    harness.feed.clearFilters();
  }
  assert.equal(harness.cards().length, 3);
});

test("filters are kept in, and restored from, the page address", async () => {
  const rows = [job(1, { title: "Compiler Internship" }), job(2)];
  const search = "utm=x&q=compiler&type=Internship&language=OCaml&source=Jane+Street&sort=relevant&older=1";
  const harness = createHarness({ rows, search });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.titles(), ["Compiler Internship"]);
  assert.equal(harness.elements.sortFilter.value, "relevant");
  assert.equal(harness.elements.olderFilter.checked, true);
  assert.deepEqual(new Set(harness.searches.at(-1).split("&")), new Set(search.split("&")));

  harness.set("sortFilter", "newest");
  harness.feed.clearFilters();
  assert.equal(harness.searches.at(-1), "utm=x");

  const unknown = createHarness({ rows, search: "source=agent-search%3Ahn&type=Nope" });
  await unknown.feed.loadJobs();
  assert.equal(unknown.cards().length, 2);
});

test("the language filter counts cards, in a fixed order, and leaves out empty languages", async () => {
  const rows = [
    job(1, { tags: ["Haskell"] }),
    job(2, { tags: ["OCaml", "Haskell"], title: "Same role" }),
    job(3, { tags: ["OCaml", "Haskell"], title: "Same role", location: "LDN" }),
    job(4, { tags: ["F#"], last_seen_at: null }),
  ];
  const harness = createHarness({ rows });
  await harness.feed.loadJobs();
  const options = () => harness.elements.languageFilter.children.map(({ text }) => text);
  assert.deepEqual(options(), ["All languages", "OCaml (1)", "Haskell (2)"]);
  for (const [language, cards] of [["OCaml", 1], ["Haskell", 2]]) {
    harness.set("languageFilter", language);
    assert.equal(harness.cards().length, cards);
    assert.doesNotMatch(harness.elements.jobsElement.textContent, /May be closed/);
  }
  harness.set("olderFilter", true);
  assert.deepEqual(options(), ["All languages", "OCaml (1)", "Haskell (2)", "F# (1)"]);
  assert.equal(harness.elements.languageFilter.value, "Haskell");
});

test("language links can be shared, and old topic links still work", async () => {
  const rows = [
    job(1, { tags: ["OCaml"] }), job(2, { tags: ["F#"] }), job(3, { tags: ["Rocq"] }),
    job(4, { tags: ["Scala"], last_seen_at: null }),
  ];
  for (const [search, titles, address] of [
    ["language=OCaml", ["Job 1"], "language=OCaml"],
    ["language=F%23", ["Job 2"], "language=F%23"],
    ["language=Cobol", ["Job 1", "Job 2", "Job 3"], ""],
    ["topic=OCaml", ["Job 1"], "language=OCaml"],
    ["topic=Rocq+%2F+Coq", ["Job 3"], "language=Rocq"],
    ["topic=Compilers", ["Job 1", "Job 2", "Job 3"], ""],
    // A language with only older roles stays selected, and the page offers them.
    ["language=Scala", [], "language=Scala"],
  ]) {
    const harness = createHarness({ rows, search });
    await harness.feed.loadJobs();
    assert.deepEqual(harness.titles(), titles, search);
    assert.equal(harness.searches.at(-1), address, search);
    if (!titles.length) assert.ok(harness.button("Include older listings (1)"));
  }
});

test("no matches offers to clear filters or include older listings", async () => {
  const harness = createHarness({
    rows: [job(1), job(2, { title: "Old proof role", last_seen_at: null })],
  });
  await harness.feed.loadJobs();
  harness.set("queryFilter", "proof");
  assert.match(harness.elements.jobsElement.textContent, /^No roles match these filters/);
  assert.match(harness.elements.message.textContent, /^0 current roles\./);
  harness.button("Include older listings (1)").click();
  assert.deepEqual(harness.titles(), ["Old proof role"]);

  harness.set("queryFilter", "nothing at all");
  assert.equal(harness.button("Include older listings"), undefined);
  harness.button("Clear filters").click();
  assert.deepEqual(harness.titles(), ["Job 1"]);
});

test("failed requests show a plain message and Retry loads the jobs", async () => {
  const details = { message: "JWT expired" };
  const harness = createHarness({
    responses: [new Error("connection lost"), { data: null, error: details }, { data: [job(1)], error: null }],
  });
  await harness.feed.loadJobs();
  for (const expected of ["connection lost", "JWT expired"]) {
    assert.equal(harness.elements.jobsElement.textContent, "We couldn't load the jobs. Please try again.Retry");
    assert.equal(harness.errors.at(-1).message, expected);
    harness.button("Retry").click();
    assert.equal(harness.elements.jobsElement.children.length, 3); // loading placeholders
    await new Promise(setImmediate);
  }
  assert.deepEqual(harness.titles(), ["Job 1"]);
});

test("roles already in the page stay until the full cards are ready", async () => {
  const harness = createHarness({ rows: [job(1)], jobsElement: Object.assign(new Element(), { children: [new Element("article")] }) });
  const [published] = harness.elements.jobsElement.children;
  const loading = harness.feed.loadJobs();
  assert.deepEqual(harness.elements.jobsElement.children, [published]);
  await loading;
  assert.deepEqual(harness.titles(), ["Job 1"]);
});

test("an old job file is used when Supabase fails", async () => {
  const old = [job(1, { last_seen_at: "2026-12-23T07:40:20+00:00" })];
  const harness = createHarness({ responses: [new Error("offline")], loadJobFile: async () => old });
  await harness.feed.loadJobs();
  assert.deepEqual(harness.titles(), ["Job 1"]);
  assert.match(harness.elements.message.textContent, /Updated 23 Dec 2026/);
  assert.equal(harness.errors.length, 1);
});

test("published roles stay below the error, and through a retry", async () => {
  const jobsElement = new Element();
  const published = new Element("article");
  jobsElement.append(published);
  const harness = createHarness({ jobsElement, responses: [new Error("offline"), { data: [job(1)], error: null }] });
  await harness.feed.loadJobs();
  assert.equal(jobsElement.children.length, 2);
  assert.equal(jobsElement.children[1], published);
  harness.button("Retry").click();
  assert.deepEqual(jobsElement.children, [published]);
  await new Promise((resolve) => setTimeout(resolve));
  assert.deepEqual(harness.titles(), ["Job 1"]);
});

test("the page still works when the Supabase library does not load", () => {
  assert.match(publicApp, /config\?\.supabaseUrl && window\.supabase\s*\?/);
});

test("public job links reject unsafe database URLs but preserve HTTP(S) links", async () => {
  const harness = createHarness({ rows: [job(1, { source_url: "javascript:alert(1)" }), job(2)] });
  await harness.feed.loadJobs();

  const [unsafe, safe] = harness.cards();
  assert.equal(unsafe.jobLinks().length, 0);
  assert.ok(unsafe.all("a").every(({ href }) => href.startsWith("mailto:")));
  assert.equal(safe.jobLinks()[0].href, "https://example.test/jobs/2");
  assert.equal(safe.jobLinks()[0].target, "_blank");
  assert.equal(safe.jobLinks()[0].rel, "noreferrer");
  assert.equal(externalHttpUrl("data:text/html,unsafe"), null);
});

test("a card says how the role uses its language, unless that is already visible", async () => {
  const intro = "We run Windows machines. ".repeat(10);
  const harness = createHarness({
    rows: [
      job(1, { title: "Windows Engineer", description: `${intro}You will learn how we use OCaml daily.` }),
      job(2, { title: "Compiler Engineer", description: "You write OCaml daily." }),
      job(3, { title: "Proof Engineer", description: "You write Lean at OCamlPro." }),
      job(4, { title: "Backend Engineer", tags: ["Haskell", "OCaml"], description: `${intro}Our services are in Haskell. OCaml helps.` }),
      job(5, { title: "Web Engineer", tags: ["Other functional"], description: `${intro}We teach you Clojure.` }),
    ],
  });
  await harness.feed.loadJobs();
  const mention = (title) => harness.cards().find((card) => card.children[2].textContent === title)
    .all("p").find(({ className }) => className === "job-mention")?.textContent;
  assert.equal(mention("Windows Engineer"), "What it says about OCaml: “You will learn how we use OCaml daily.”");
  assert.equal(mention("Compiler Engineer"), undefined);
  assert.equal(mention("Proof Engineer"), undefined);
  assert.equal(mention("Backend Engineer"), "What it says about Haskell: “Our services are in Haskell.”");
  assert.equal(mention("Web Engineer"), "What it says about Clojure: “We teach you Clojure.”");
});

test("the report link opens an email that names the listing", async () => {
  const harness = createHarness({ rows: [job(1, { title: "R&D? Engineer" })] });
  await harness.feed.loadJobs();
  const link = harness.cards()[0].all("a").find(({ className }) => className === "report-link");
  const url = new URL(link.href);
  assert.equal(url.pathname, "owner@example.test");
  assert.equal(url.searchParams.get("subject"), "Correction: R&D? Engineer");
  assert.match(url.searchParams.get("body"), /https:\/\/example\.test\/jobs\/1/);
});
