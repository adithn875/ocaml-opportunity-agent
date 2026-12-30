import { fold } from "./job-display.js";
import { findLanguage, jobLanguages } from "./languages.js";

const DAY_MS = 24 * 60 * 60 * 1000;

export const SOURCE_MAX_AGE_DAYS = 7;
export const MIN_RELEVANCE = 35;
const NEWLY_FOUND_DAYS = 14;
export const HIDDEN_SOURCE_PREFIX = "agent-search:";

// These feeds keep old posts forever, so being seen in them says nothing about
// whether a role is still open. Only the posting date is meaningful.
// Academic posts on TYPES/announce usually have deadlines within two months.
const FEED_MAX_AGE_DAYS = {
  "OCaml Discuss Jobs": 180,
  "OCaml.org jobs": 180,
  "TYPES/announce": 60,
  Suggested: 60,
  "Elixir Forum": 90,
  "Haskell Discourse": 90,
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

/** An event's posted_date and deadline are its first and last day. */
function eventDays(job) {
  if (job.employment_type !== "event") return null;
  const start = parseDate(job.posted_date);
  const end = parseDate(job.deadline);
  return start && end ? { start, end } : null;
}

/** True from the day after an event's last day or a job's closing date. */
export function hasEnded(job, now) {
  const end = parseDate(job.deadline);
  return end !== null && now - end >= DAY_MS;
}

function formatDays({ start, end }) {
  const last = formatDate(end);
  const first = formatDate(start);
  if (first === last) return last;
  if (first.slice(-8) === last.slice(-8)) return `${start.getUTCDate()}–${last}`;
  return `${first} – ${last}`;
}

// The model scores jobs, so its score does not decide on an event about a language.
function isLanguageEvent(job) {
  return job.employment_type === "event"
    && jobLanguages(job).some((language) => findLanguage(job.title, language));
}

// Without a description, a low score only means there was nothing to judge.
function hasLowScore(job) {
  return typeof job.llm_score === "number" && job.llm_score < MIN_RELEVANCE
    && Boolean((job.description || "").trim());
}

function isOffTopic(job) {
  // The site owner has already approved suggestions.
  if (job.source === "Suggested" || isLanguageEvent(job)) return false;
  return !jobLanguages(job).length || hasLowScore(job);
}

export function isListed(job) {
  return !(job.source || "").startsWith(HIDDEN_SOURCE_PREFIX) && !isOffTopic(job);
}

export function isCurrent(job, now) {
  if (job.closed_at || hasEnded(job, now)) return false;
  const isFeed = isFeedSource(job.source);
  // last_seen_at stays empty until a job is seen a second time.
  const date = parseDate(isFeed ? job.posted_date : job.last_seen_at || job.first_seen);
  const maxAgeDays = isFeed ? FEED_MAX_AGE_DAYS[job.source] : SOURCE_MAX_AGE_DAYS;
  return date !== null && now - date <= maxAgeDays * DAY_MS;
}

/**
 * Drop FVjobs roles that another source also lists. Their titles and links differ,
 * so the same employer and closing date mean the same role.
 */
export function withoutCopies(jobs, now) {
  const key = (job) => job.company && job.deadline && `${fold(job.company)}|${job.deadline.slice(0, 10)}`;
  const originals = new Set(
    jobs.filter((job) => job.source !== "FVjobs" && isCurrent(job, now)).map(key).filter(Boolean),
  );
  return jobs.filter((job) => job.source !== "FVjobs" || !originals.has(key(job)));
}

/** The day a role was added here. Roles from the same daily run are then ordered by score. */
export function dayFound(job) {
  return Math.floor((parseDate(job.first_seen)?.valueOf() ?? 0) / DAY_MS);
}

export function dateLabel(job, now) {
  const posted = parseDate(job.posted_date);
  const found = parseDate(job.first_seen);
  const seen = parseDate(job.last_seen_at);
  const labels = [];
  const days = eventDays(job);
  const listed = seen && !isFeedSource(job.source);
  if (days) labels.push(`Event: ${formatDays(days)}`);
  if (posted && !days) labels.push(`Posted ${formatDate(posted)}`);
  // An old "Found" date would make a job that is still listed look out of date.
  else if (found && (!listed || now - found <= NEWLY_FOUND_DAYS * DAY_MS)) labels.push(`Found ${formatDate(found)}`);
  // FVjobs is another board: being listed there does not mean the employer still lists it.
  const where = job.source === "FVjobs" ? "on FVjobs, " : "on ";
  if (listed) labels.push(`${isCurrent(job, now) ? "Still" : "Last"} listed ${where}${formatDate(seen)}`);
  const deadline = parseDate(job.deadline);
  if (deadline && !days) labels.push(`Deadline ${formatDate(deadline)}`);
  const online = parseDate(job.link_ok_at);
  if (online && !job.closed_at && isFeedSource(job.source)) {
    labels.push(`Page online on ${formatDate(online)}`);
  }
  return labels.join(" · ");
}
