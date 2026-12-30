// The current jobs as plain HTML, for visitors without JavaScript, and as an RSS feed.
import { externalHttpUrl } from "../web/external-url.js";
import { companyLabel, displayTitle, expandLocation, groupKey, jobType } from "../web/job-display.js";
import { dateLabel, isCurrent, isListed, listingDate, parseDate, withoutCopies } from "../web/job-status.js";
import { jobLanguages } from "../web/languages.js";

const SITE = "https://ocaml-agent.pages.dev/";
const EMPTY_LIST = '<section id="jobs" aria-label="Job listings" tabindex="-1"></section>';
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Job text comes from other websites, so nothing reaches a page without this. */
export function escape(value) {
  return String(value)
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, "") // Not allowed in XML.
    .replace(/[&<>"']/g, (character) => ESCAPES[character]);
}

/** One entry per card on the website, in its default order. */
export function currentRoles(jobs, now) {
  const time = (job) => listingDate(job)?.valueOf() ?? 0;
  const groups = new Map();
  const listed = withoutCopies(jobs.filter(isListed), now)
    .filter((job) => isCurrent(job, now) && externalHttpUrl(job.source_url));
  for (const job of listed.sort((a, b) => time(b) - time(a) || b.final_score - a.final_score)) {
    const key = groupKey(job);
    groups.set(key, [...(groups.get(key) || []), job]);
  }
  return [...groups].map(([key, group]) => {
    const [first] = group;
    const places = [...new Set(group.map(({ location }) => expandLocation(location)).filter(Boolean))];
    return {
      key,
      languages: [...new Set(group.flatMap(jobLanguages))],
      title: displayTitle(first),
      company: companyLabel(first),
      facts: [places.join("; "), jobType(first)].filter(Boolean).join(" · "),
      dates: dateLabel(first, now),
      url: externalHttpUrl(first.source_url),
      found: Math.min(...group.map(({ first_seen }) => parseDate(first_seen)?.valueOf() ?? now)),
    };
  });
}

/** Return index.html with the roles in its job list. JavaScript replaces them with full cards. */
export function addRoles(page, roles) {
  if (!page.includes(EMPTY_LIST)) throw new Error("index.html has no empty job list");
  const cards = roles.map((role) => `
        <article class="job-card">
          <div class="job-tags">${role.languages.map((language) => `<span>${escape(language)}</span>`).join(" ")}</div>
          <p class="job-company">${escape(role.company)}</p>
          <h2><a href="${escape(role.url)}" rel="noreferrer">${escape(role.title)}</a></h2>
          <p class="job-meta">${escape(role.facts)}</p>
          <p class="job-meta">${escape(role.dates)}</p>
        </article>`);
  // A function, because "$" has a special meaning in a replacement string.
  return page.replace(EMPTY_LIST, () => EMPTY_LIST.replace("></", () => `>${cards.join("")}\n      </`));
}

/** Return an RSS feed of the roles, with the newest found first. */
export function feed(roles, now) {
  const items = [...roles].sort((a, b) => b.found - a.found).map((role) => `
    <item>
      <title>${escape(`${role.title} — ${role.company}`)}</title>
      <link>${escape(role.url)}</link>
      <guid isPermaLink="false">${escape(role.key)}</guid>
      <pubDate>${new Date(role.found).toUTCString()}</pubDate>
      <description>${escape([role.languages.join(", "), role.facts, role.dates].filter(Boolean).join(" · "))}</description>
    </item>`);
  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>OCaml Jobs</title>
    <link>${SITE}</link>
    <atom:link href="${SITE}feed.xml" rel="self" type="application/rss+xml" />
    <description>New jobs, internships and research positions that use a functional programming language.</description>
    <language>en</language>
    <lastBuildDate>${new Date(now).toUTCString()}</lastBuildDate>${items.join("")}
  </channel>
</rss>
`;
}
