import { findLanguage } from "./languages.js";

export const SUMMARY_LENGTH = 200;

const SOURCE_NAMES = {
  "OCaml Discuss Jobs": "OCaml Discuss",
  "OCaml.org jobs": "OCaml.org",
  "HN Who's Hiring": "Hacker News",
  Suggested: "Suggested by a visitor",
};

const BOARD_HOSTS = {
  "discuss.ocaml.org": "OCaml Discuss",
  "news.ycombinator.com": "Hacker News",
  "lists.seas.upenn.edu": "TYPES/announce",
  "forum.elixirforum.com": "Elixir Forum",
  "discourse.haskell.org": "Haskell Discourse",
};

const LOCATION_CODES = {
  NYC: "New York",
  LDN: "London",
  HKG: "Hong Kong",
  SGP: "Singapore",
  UK: "United Kingdom",
};

export function collapseWhitespace(value) {
  return (value || "").replace(/\s+/g, " ").trim();
}

/** Lower-case text without accents, for comparing and searching. */
export function fold(value) {
  return collapseWhitespace(value).normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

export function sourceName(source) {
  return SOURCE_NAMES[source] || source || "";
}

const ROLE_WORDS = /\b(?:engineers?|engineering|developers?|programmers?|scientists?|architects?|research(?:er)?|intern(?:ship)?s?|designers?|managers?|lead|founding|roles|positions?)\b/i;

/** Hacker News titles are a whole first line: "Company | Role | Place | …", in any order. */
export function displayTitle(job) {
  const title = collapseWhitespace(job.title);
  if (job.source !== "HN Who's Hiring") return title;
  const [company, ...parts] = title.split("|");
  if (fold(company) !== fold(job.company)) return title;
  const role = parts.find((part) => ROLE_WORDS.test(part));
  if (!role) return title;
  return role.replace(/\(OCaml\)\s*$/i, "").trim() || title;
}

/** A Hacker News description without its first line, when that line is the title. */
export function descriptionBody(job) {
  const description = job.description || "";
  if (job.source !== "HN Who's Hiring") return description;
  const [firstLine, ...rest] = description.trim().split("\n");
  return collapseWhitespace(firstLine) === collapseWhitespace(job.title) ? rest.join("\n") : description;
}

export function companyLabel(job) {
  // Some Hacker News posts add the company's address to its name.
  const company = collapseWhitespace(job.company).replace(/\s*\(?https?:\/\/\S+\)?.*$/, "").replace(/\s+-+$/, "");
  return company || `Posted on ${sourceName(job.source)}`;
}

export function expandLocation(location) {
  return collapseWhitespace(location)
    .replace(/\b(NYC|LDN|HKG|SGP|UK)\b/g, (code) => LOCATION_CODES[code]);
}

export function jobType(job) {
  const title = job.title || "";
  if (job.employment_type === "event") return "Event";
  if (job.employment_type === "intern" || /\b(intern|internship|stage)\b/i.test(title)) return "Internship";
  if (/phd|post-?doc|doctora|professor|faculty|tenure|studentship|fellow/i.test(title)) return "Research";
  return "Job";
}

/** Text of an untrusted HTML description. The parsed page is never displayed. */
export function htmlToText(html, parse = (value) => new DOMParser().parseFromString(value, "text/html")) {
  // Style attributes are useless here, and the page's security policy would
  // report each one as a violation.
  const page = parse((html || "").replace(/<[^>]+>/g, (tag) => tag.replace(/\sstyle(?=\s*=)/gi, " data-style")));
  for (const element of page.querySelectorAll("script, style")) element.remove();
  // Without this, "<p>One</p><p>Two</p>" would read "OneTwo".
  for (const element of page.querySelectorAll("p, li, br, div, h1, h2, h3, h4, h5, h6")) element.append(" ");
  return collapseWhitespace(page.body.textContent);
}

export function summarize(text) {
  if (text.length <= SUMMARY_LENGTH) return text;
  const cut = text.slice(0, SUMMARY_LENGTH);
  const lastSpace = cut.lastIndexOf(" ");
  return `${cut.slice(0, lastSpace > 0 ? lastSpace : SUMMARY_LENGTH - 1)}…`;
}

/** The first sentence that mentions a language, cut around that word when it is long. */
export function languageSentence(text, language) {
  const sentence = (text.match(/[^.!?]+[.!?]*/g) || []).find((part) => findLanguage(part, language))?.trim();
  if (!sentence || sentence.length <= SUMMARY_LENGTH) return sentence || "";
  const start = Math.max(0, findLanguage(sentence, language).index - SUMMARY_LENGTH / 2);
  const from = start ? sentence.indexOf(" ", start) + 1 : 0;
  return (from ? "…" : "") + summarize(sentence.slice(from));
}

/** Name where a link really goes: OCaml.org listings often link to the employer. */
export function linkLabel(job, url) {
  const host = new URL(url).hostname;
  if (BOARD_HOSTS[host]) return `View on ${BOARD_HOSTS[host]}`;
  return `View at ${collapseWhitespace(job.company) || host.replace(/^www\./, "")}`;
}

/** Jobs sharing a key are shown as one card. Jobs without a company never are. */
export function groupKey(job) {
  const company = fold(job.company);
  if (!company) return `job:${job.id}`;
  return `${company}|${fold(displayTitle(job)).replace(/&/g, "and")}`;
}
