const DAY_MS = 24 * 60 * 60 * 1000;

export const SOURCE_MAX_AGE_DAYS = 7;
export const MIN_RELEVANCE = 35;
export const HIDDEN_SOURCE_PREFIX = "agent-search:";

// These feeds keep old posts forever, so being seen in them says nothing about
// whether a role is still open. Only the posting date is meaningful.
// Academic posts on TYPES/announce usually have deadlines within two months.
const FEED_MAX_AGE_DAYS = {
  "OCaml Discuss Jobs": 180,
  "OCaml.org jobs": 180,
  "TYPES/announce": 60,
  Suggested: 60,
};
const isFeedSource = (source) => Object.hasOwn(FEED_MAX_AGE_DAYS, source || "");

// Accepts "Wed, 16 Apr 2025 15:11:22 +0000", "2026-04-06" and ISO timestamps.
export function parseDate(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? null : date;
}

export function formatDate(date) {
  // UTC keeps a plain "2026-04-06" on the same day in every time zone.
  return date.toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
  });
}

// Without a description, a low score only means there was nothing to judge.
function isOffTopic(job) {
  return job.source !== "Suggested" // The site owner has already approved it.
    && typeof job.llm_score === "number" && job.llm_score < MIN_RELEVANCE
    && Boolean((job.description || "").trim());
}

export function isListed(job) {
  return !(job.source || "").startsWith(HIDDEN_SOURCE_PREFIX) && !isOffTopic(job);
}

export function isCurrent(job, now) {
  if (job.closed_at) return false;
  const isFeed = isFeedSource(job.source);
  // last_seen_at stays empty until a job is seen a second time.
  const date = parseDate(isFeed ? job.posted_date : job.last_seen_at || job.first_seen);
  const maxAgeDays = isFeed ? FEED_MAX_AGE_DAYS[job.source] : SOURCE_MAX_AGE_DAYS;
  return date !== null && now - date <= maxAgeDays * DAY_MS;
}

export function listingDate(job) {
  return parseDate(job.posted_date) || parseDate(job.first_seen);
}

export function dateLabel(job) {
  const posted = parseDate(job.posted_date);
  const found = parseDate(job.first_seen);
  const seen = parseDate(job.last_seen_at);
  const labels = [];
  if (posted) labels.push(`Posted ${formatDate(posted)}`);
  else if (found) labels.push(`Found ${formatDate(found)}`);
  if (seen && !isFeedSource(job.source)) {
    labels.push(`Listed at source on ${formatDate(seen)}`);
  }
  const online = parseDate(job.link_ok_at);
  if (online && !job.closed_at && isFeedSource(job.source)) {
    labels.push(`Page online on ${formatDate(online)}`);
  }
  return labels.join(" · ");
}
