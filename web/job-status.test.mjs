import assert from "node:assert/strict";
import test from "node:test";

import { dateLabel, hasEnded, isCurrent, isListed, listingDate, parseDate, withoutCopies } from "./job-status.js";

const DAY = 24 * 60 * 60 * 1000;
const NOW = Date.parse("2026-12-27T12:00:00Z");
const daysAgo = (days, extra = 0) => new Date(NOW - days * DAY - extra).toISOString();

test("all three source date formats are read, and bad dates are not", () => {
  assert.equal(parseDate("Wed, 16 Apr 2025 15:11:22 +0000").toISOString(), "2025-04-16T15:11:22.000Z");
  assert.equal(parseDate("2026-04-06").toISOString(), "2026-04-06T00:00:00.000Z");
  assert.equal(parseDate("2026-12-02T06:44:35Z").toISOString(), "2026-12-02T06:44:35.000Z");
  for (const missing of [null, undefined, "", "soon"]) assert.equal(parseDate(missing), null);
});

test("community feeds are current for 180 days after posting", () => {
  for (const source of ["OCaml Discuss Jobs", "OCaml.org jobs"]) {
    const job = (posted_date) => ({ source, posted_date, last_seen_at: daysAgo(0) });
    assert.equal(isCurrent(job(daysAgo(180)), NOW), true);
    assert.equal(isCurrent(job(daysAgo(180, 1)), NOW), false);
    assert.equal(isCurrent(job(null), NOW), false);
  }
});

test("other sources are current for 7 days after they were last seen", () => {
  for (const source of ["Jane Street", "HN Who's Hiring"]) {
    const job = (last_seen_at) => ({ source, posted_date: daysAgo(300), last_seen_at });
    assert.equal(isCurrent(job(daysAgo(7)), NOW), true);
    assert.equal(isCurrent(job(daysAgo(7, 1)), NOW), false);
    assert.equal(isCurrent(job(null), NOW), false);
    // A new job has no last_seen_at until its second sighting.
    assert.equal(isCurrent({ ...job(null), first_seen: daysAgo(1) }, NOW), true);
    assert.equal(isCurrent({ ...job(null), first_seen: daysAgo(8) }, NOW), false);
  }
});

test("agent-search rows are never listed", () => {
  assert.equal(isListed({ source: "agent-search:hn" }), false);
  assert.equal(isListed({ source: "Jane Street", tags: ["OCaml"] }), true);
  assert.equal(isListed({ source: null, tags: ["OCaml"] }), true);
});

test("clearly off-topic roles are not listed, unless there was nothing to judge", () => {
  const role = (llm_score, description = "Trade options.") => isListed({ source: "Jane Street", tags: ["Rust"], llm_score, description });
  assert.equal(role(34), false);
  assert.equal(role(0), false);
  assert.equal(role(35), true);
  assert.equal(role(90), true);
  assert.equal(role(null), true);
  assert.equal(role(0, null), true);
  assert.equal(role(0, "  "), true);
});

test("a role without a functional language is not listed, whatever its score", () => {
  for (const tags of [["Compilers", "Formal methods"], [], null, undefined]) {
    assert.equal(isListed({ source: "Inria", tags, llm_score: 90, description: "Text" }), false);
  }
});

test("a closed job is never current, and its page is not called online", () => {
  const job = { source: "OCaml.org jobs", posted_date: daysAgo(10), link_ok_at: "2026-12-26T08:00:00+00:00" };
  assert.equal(isCurrent(job, NOW), true);
  assert.match(dateLabel(job, NOW), / · Page online on 26 Dec 2026$/);
  const closed = { ...job, closed_at: "2026-12-27T08:00:00+00:00" };
  assert.equal(isCurrent(closed, NOW), false);
  assert.doesNotMatch(dateLabel(closed, NOW), /online/);
  // Frama-C keeps old job pages online after removing them from its list.
  assert.doesNotMatch(dateLabel({ ...job, source: "CEA / Frama-C" }, NOW), /online/);
});

test("mailing-list posts stop being current after two months", () => {
  const post = (days) => ({ source: "TYPES/announce", posted_date: daysAgo(days), last_seen_at: daysAgo(0) });
  assert.equal(isCurrent(post(59), NOW), true);
  assert.equal(isCurrent(post(61), NOW), false);
  assert.doesNotMatch(dateLabel(post(1), NOW), /listed on/);
});

test("an approved suggestion is listed whatever its score", () => {
  const job = { source: "Suggested", llm_score: 5, description: "Text" };
  assert.equal(isListed(job), true);
  assert.equal(isListed({ ...job, source: "Jane Street" }), false);
});

const EVENT = {
  title: "FUN OCaml 2027", source: "FP Launchpad", tags: ["OCaml"], employment_type: "event", description: "Talks.",
  posted_date: "2027-01-25", deadline: "2027-01-26",
  first_seen: "2026-12-29T01:00:00+00:00", last_seen_at: "2027-01-26T20:00:00+00:00",
};

test("an event stops being current the day after it ends", () => {
  const lastMoment = Date.parse("2027-01-26T23:59:59Z");
  assert.equal(isCurrent(EVENT, lastMoment), true);
  assert.equal(isCurrent(EVENT, lastMoment + 1000), false);
  assert.equal(hasEnded(EVENT, lastMoment + 1000), true);
  // The source still lists this workshop, long after it took place.
  const workshop = { ...EVENT, posted_date: "2026-09-25", deadline: "2026-09-25", last_seen_at: daysAgo(0) };
  assert.equal(isCurrent(workshop, NOW), false);
});

test("a job stops being current the day after its deadline", () => {
  const job = { source: "TYPES/announce", posted_date: "2026-12-01", deadline: "2026-12-22" };
  const lastMoment = Date.parse("2026-12-22T23:59:59Z");
  assert.equal(isCurrent(job, lastMoment), true);
  assert.equal(isCurrent(job, lastMoment + 1000), false);
  assert.equal(dateLabel(job, NOW), "Posted 1 Dec 2026 · Deadline 22 Dec 2026");
});

test("an event shows its own dates and is sorted by when it was found", () => {
  assert.equal(
    dateLabel(EVENT, NOW),
    "Event: 25–26 Jan 2027 · Found 29 Dec 2026 · Still listed on 26 Jan 2027",
  );
  const label = (posted_date, deadline) => dateLabel({ ...EVENT, posted_date, deadline }, NOW).split(" · ")[0];
  assert.equal(label("2026-09-25", "2026-09-25"), "Event: 25 Sept 2026");
  assert.equal(label("2027-01-30", "2027-02-02"), "Event: 30 Jan 2027 – 2 Feb 2027");
  assert.equal(listingDate(EVENT).toISOString(), "2026-12-29T01:00:00.000Z");
});

test("a low relevance score does not hide an event about a language", () => {
  assert.equal(isListed({ ...EVENT, llm_score: 10, title: "Haskell Symposium", tags: ["Haskell"] }), true);
  assert.equal(isListed({ ...EVENT, llm_score: 10 }), true);
  assert.equal(isListed({ ...EVENT, llm_score: 10, title: "Hackathon" }), false);
  assert.equal(isListed({ ...EVENT, llm_score: 10, employment_type: null }), false);
});

test("date labels say only what is known", () => {
  const dates = { first_seen: "2026-10-04T10:44:00+00:00", last_seen_at: "2026-12-27T07:40:20+00:00" };
  assert.equal(
    dateLabel({ ...dates, source: "OCaml Discuss Jobs", posted_date: "Wed, 16 Apr 2025 15:11:22 +0000" }, NOW),
    "Posted 16 Apr 2025",
  );
  assert.equal(dateLabel({ ...dates, source: "OCaml.org jobs", posted_date: null }, NOW), "Found 4 Oct 2026");
  assert.equal(
    dateLabel({ ...dates, source: "Jane Street" }, NOW),
    "Still listed on 27 Dec 2026",
  );
  assert.equal(
    dateLabel({ ...dates, source: "HN Who's Hiring", posted_date: "2026-12-02T06:44:35Z" }, NOW),
    "Posted 2 Dec 2026 · Still listed on 27 Dec 2026",
  );
  assert.equal(dateLabel({ source: "Jane Street" }, NOW), "");
  assert.equal(listingDate({ ...dates }).toISOString(), "2026-10-04T10:44:00.000Z");
});

test("a new job shows when it was found, and a job that left its source does not look current", () => {
  const job = { source: "Jane Street", first_seen: daysAgo(3), last_seen_at: daysAgo(0) };
  assert.match(dateLabel(job, NOW), /^Found .+ · Still listed on /);
  assert.match(dateLabel({ ...job, first_seen: daysAgo(60), last_seen_at: daysAgo(30) }, NOW), /^Last listed on /);
});

test("a role from FVjobs says where it is still listed", () => {
  const job = { source: "FVjobs", posted_date: "2026-12-01", last_seen_at: "2026-12-28T03:00:00+00:00" };
  const now = Date.parse("2026-12-28T12:00:00Z");
  assert.equal(dateLabel(job, now), "Posted 1 Dec 2026 · Still listed on FVjobs, 28 Dec 2026");
});

test("an FVjobs role is dropped only when a current role has its employer and closing date", () => {
  const post = {
    id: 1, source: "TYPES/announce", company: "IT University of Copenhagen",
    posted_date: "2026-11-19", deadline: "2027-01-01",
  };
  const copy = { ...post, id: 2, source: "FVjobs", posted_date: null, last_seen_at: daysAgo(0) };
  const ids = (...jobs) => withoutCopies(jobs, NOW).map(({ id }) => id);
  assert.deepEqual(ids(post, copy), [1]);
  assert.deepEqual(ids({ ...post, posted_date: "2026-09-01" }, copy), [1, 2]);
  assert.deepEqual(ids(post, { ...copy, deadline: "2027-01-11" }), [1, 2]);
  assert.deepEqual(ids({ ...post, deadline: null }, { ...copy, deadline: null }), [1, 2]);
  assert.deepEqual(ids({ ...post, company: null }, { ...copy, company: null }), [1, 2]);
  assert.deepEqual(ids(copy, { ...copy, id: 3 }), [2, 3]);
});
