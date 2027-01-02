import { externalHttpUrl } from "./external-url.js";
import {
  companyLabel, descriptionBody, displayTitle, expandLocation, fold, groupKey, htmlToText as parseHtml,
  jobType, languageSentence, linkLabel, sourceName, summarize,
} from "./job-display.js";
import { dateLabel, dayFound, formatDate, hasEnded, isCurrent, isListed, parseDate, withoutCopies } from "./job-status.js";
import { findLanguage, jobLanguages, LANGUAGES } from "./languages.js";

export const MAX_JOBS = 1000;
export const JOB_FILE_MAX_AGE_DAYS = 2;
export const CARDS_PER_PAGE = 20;
// Long enough for a slow phone: the published roles stay on screen meanwhile.
const FILE_TIMEOUT_MS = 15_000;
const SUPABASE_TIMEOUT_MS = 45_000; // The full list can take 10 seconds on a good connection.
export const JOB_LIST_FIELDS = [
  "id", "source_url", "title", "company", "description", "location", "source",
  "posted_date", "last_seen_at", "tags", "employment_type", "llm_score", "final_score", "first_seen",
  "closed_at", "link_ok_at", "deadline",
].join(", ");

const NO_DESCRIPTION = "No description provided. See the original listing.";
// Links from before the site had a Language filter.
const OLD_TOPICS = { "Rocq / Coq": "Rocq", "Functional programming": "Other functional" };
const LOAD_ERROR = "We couldn't load the jobs. Please try again.";

async function fetchJobFile() {
  const response = await fetch("jobs.json", { signal: AbortSignal.timeout(FILE_TIMEOUT_MS) });
  if (!response.ok) throw new Error(`jobs.json returned HTTP ${response.status}`);
  return response.json();
}

export function createPublicJobFeed({
  client,
  loadJobFile = fetchJobFile,
  elements,
  createElement = (tag) => document.createElement(tag),
  createOption = (text, value) => new Option(text, value),
  htmlToText = parseHtml,
  now = () => Date.now(),
  search = "",
  contactAddress = "",
  onSearchChange = () => {},
  logError = (error) => console.error("Could not load jobs:", error),
}) {
  const {
    message, jobsElement, moreButton, queryFilter, typeFilter, locationFilter,
    languageFilter, sourceFilter, remoteFilter, olderFilter, sortFilter,
  } = elements;
  // Filter controls and their names in the page address.
  const fields = {
    q: queryFilter, type: typeFilter, location: locationFilter,
    language: languageFilter, source: sourceFilter, sort: sortFilter,
  };
  let listings = null;
  // The published page already lists the roles, so they stay on screen until the full cards are ready.
  const publishedRoles = [...jobsElement.children];
  let visibleCards = CARDS_PER_PAGE;

  function element(tag, className, text) {
    const node = createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function button(text, onClick) {
    const node = element("button", "", text);
    node.type = "button";
    node.addEventListener("click", onClick);
    return node;
  }

  function prepare(job) {
    const title = displayTitle(job);
    const location = expandLocation(job.location);
    const text = htmlToText(job.description);
    const type = jobType(job);
    const languages = jobLanguages(job);
    return {
      job,
      title,
      location,
      text,
      summary: htmlToText(descriptionBody(job)),
      type,
      url: externalHttpUrl(job.source_url),
      source: sourceName(job.source),
      languages,
      current: isCurrent(job, now()),
      time: dayFound(job),
      score: Number(job.final_score) || 0,
      searchText: fold([job.title, job.company, text, job.location, location, type, ...languages].join(" ")),
      placeText: fold([job.title, job.location, location].join(" ")),
    };
  }

  function matchingListings() {
    const words = fold(queryFilter.value).split(" ").filter(Boolean);
    const place = fold(locationFilter.value);
    return listings.filter((listing) => (
      words.every((word) => listing.searchText.includes(word))
      && listing.placeText.includes(place)
      && (!remoteFilter.checked || /\bremote\b/.test(listing.placeText))
      && (!typeFilter.value || listing.type === typeFilter.value)
      && (!languageFilter.value || listing.languages.includes(languageFilter.value))
      && (!sourceFilter.value || listing.source === sourceFilter.value)
    ));
  }

  function compareListings(a, b) {
    const currentFirst = Number(b.current) - Number(a.current);
    if (currentFirst) return currentFirst;
    if (sortFilter.value === "relevant") {
      return Number(Boolean(b.text)) - Number(Boolean(a.text)) || b.score - a.score || b.time - a.time;
    }
    return b.time - a.time || b.score - a.score;
  }

  /** One group per card, in sorted order. Current and older listings never mix. */
  function groupListings(items) {
    const groups = new Map();
    for (const listing of [...items].sort(compareListings)) {
      const key = `${listing.current}|${groupKey(listing.job)}`;
      if (groups.has(key)) groups.get(key).push(listing);
      else groups.set(key, [listing]);
    }
    return [...groups.values()];
  }

  function createLink(listing, before, text) {
    const link = element("a");
    link.href = listing.url;
    link.target = "_blank";
    link.rel = "noreferrer";
    link.append(
      ...(before ? [element("span", "visually-hidden", before)] : []),
      element("span", "", text),
      element("span", "visually-hidden", " (opens in a new tab)"),
    );
    return link;
  }

  function createLinks(group) {
    const container = element("div", "job-links");
    const byLabel = new Map();
    for (const listing of group.filter(({ url }) => url)) {
      const label = linkLabel(listing.job, listing.url);
      byLabel.set(label, [...(byLabel.get(label) || []), listing]);
    }
    for (const [label, items] of byLabel) {
      const row = element("p");
      if (items.length === 1) {
        row.append(createLink(items[0], "", label));
      } else {
        row.append(element("span", "", `${label}:`));
        const seen = new Map();
        for (const listing of items) {
          const place = listing.location || "Listing";
          const count = (seen.get(place) || 0) + 1;
          seen.set(place, count);
          row.append(createLink(listing, `${label}, `, count > 1 ? `${place} (${count})` : place));
        }
      }
      container.append(row);
    }
    return container;
  }

  function createReportLink({ title, url }) {
    const link = element("a", "report-link");
    const body = `Listing: ${title}\n${url || ""}\n\nWhat is wrong: `;
    link.href = `mailto:${contactAddress}?subject=${encodeURIComponent(`Correction: ${title}`)}&body=${encodeURIComponent(body)}`;
    link.append(element("span", "", "Something wrong?"), element("span", "visually-hidden", ` Email us about ${title}`));
    return link;
  }

  /** What the listing says about its main language, unless the card already shows it. */
  function createMention({ languages: [language], title, text }, summary) {
    if (!language || findLanguage(`${title} ${summary}`, language)) return null;
    const sentence = languageSentence(text, language);
    if (!sentence) return null;
    const name = language === "Other functional" ? findLanguage(sentence, language)[0] : language;
    return element("p", "job-mention", `What it says about ${name}: “${sentence}”`);
  }

  function createCard(group) {
    const [first] = group;
    const card = element("article", "job-card");
    const title = element("h2", "", first.title);
    title.tabIndex = -1;
    const locations = [...new Set(group.map(({ location }) => location).filter(Boolean))];
    const summary = summarize(group.find((listing) => listing.summary)?.summary || "") || NO_DESCRIPTION;
    const languages = [...new Set(group.flatMap((listing) => listing.languages))];
    const tags = element("div", "job-tags");
    for (const language of languages) tags.append(element("span", "", language));
    const mention = createMention(first, summary);
    const dates = element("p", "job-meta");
    if (!first.current) {
      const endedLabel = first.type === "Event" ? "Ended" : "Deadline passed";
      const label = first.job.closed_at ? "Closed" : hasEnded(first.job, now()) ? endedLabel : "May be closed";
      dates.append(element("strong", "job-older", label));
    }
    dates.append(element("span", "", dateLabel(first.job, now())));
    card.append(
      tags,
      element("p", "job-company", companyLabel(first.job)),
      title,
      element("p", "job-meta", [locations.join("; "), first.type].filter(Boolean).join(" · ")),
      element("p", "job-summary", summary),
      ...(mention ? [mention] : []),
      dates,
      createLinks(group),
      createReportLink(first),
    );
    return card;
  }

  function lastUpdate(jobs) {
    return Math.max(0, ...jobs.map((job) => parseDate(job.last_seen_at)?.valueOf() ?? 0));
  }

  function statusText(groups) {
    const total = groups.length;
    const current = groups.filter(([first]) => first.current).length;
    const noun = total === 1 ? "role" : "roles";
    const count = olderFilter.checked
      ? `${total} ${noun}: ${current} current, ${total - current} older.`
      : `${total} current ${noun}.`;
    const newest = lastUpdate(listings.map(({ job }) => job));
    return newest > 0 ? `${count} Updated ${formatDate(new Date(newest))}` : count;
  }

  function createEmptyState(olderCount) {
    const panel = element("div", "feed-panel");
    panel.append(
      element("p", "", "No roles match these filters"),
      button("Clear filters", () => { clearFilters(); jobsElement.focus(); }),
    );
    if (olderCount) {
      panel.append(button(`Include older listings (${olderCount})`, () => {
        olderFilter.checked = true;
        applyFilters();
        jobsElement.focus();
      }));
    }
    return panel;
  }

  /** Each language with its number of cards. Languages without a role are left out. */
  function showLanguages(selected = languageFilter.value) {
    const groups = groupListings(listings.filter(({ current }) => current || olderFilter.checked));
    const options = LANGUAGES.map((language) => {
      const count = groups.filter((group) => group.some(({ languages }) => languages.includes(language))).length;
      return count || language === selected ? createOption(`${language} (${count})`, language) : null;
    });
    languageFilter.replaceChildren(createOption("All languages", ""), ...options.filter(Boolean));
    languageFilter.value = LANGUAGES.includes(selected) ? selected : "";
  }

  function renderJobs() {
    if (!listings) return;
    const matches = matchingListings();
    const groups = groupListings(olderFilter.checked ? matches : matches.filter(({ current }) => current));
    message.textContent = statusText(groups);
    moreButton.hidden = groups.length <= visibleCards;
    if (groups.length) {
      jobsElement.replaceChildren(...groups.slice(0, visibleCards).map(createCard));
    } else {
      jobsElement.replaceChildren(createEmptyState(groupListings(matches).length));
    }
  }

  function writeSearch() {
    const params = new URLSearchParams(search);
    params.delete("topic");
    for (const [name, field] of Object.entries(fields)) {
      const value = field.value.trim();
      // "newest" is the default order, so it stays out of the address.
      if (value && value !== "newest") params.set(name, value);
      else params.delete(name);
    }
    if (remoteFilter.checked) params.set("remote", "1");
    else params.delete("remote");
    if (olderFilter.checked) params.set("older", "1");
    else params.delete("older");
    onSearchChange(params.toString());
  }

  function readSearch(names) {
    const params = new URLSearchParams(search);
    for (const name of names) {
      const field = fields[name];
      const value = params.get(name);
      // Ignore a select value that is not one of its options.
      if (value && (!field.options || [...field.options].some((option) => option.value === value))) {
        field.value = value;
      }
    }
  }

  function applyFilters() {
    if (!listings) return;
    visibleCards = CARDS_PER_PAGE;
    showLanguages();
    writeSearch();
    renderJobs();
  }

  function clearFilters() {
    for (const field of [queryFilter, typeFilter, locationFilter, languageFilter, sourceFilter]) field.value = "";
    remoteFilter.checked = false;
    olderFilter.checked = false;
    applyFilters();
  }

  function showMore() {
    const firstNewCard = visibleCards;
    visibleCards += CARDS_PER_PAGE;
    renderJobs();
    // The button may now be hidden, so move keyboard focus to the new cards.
    [...jobsElement.children][firstNewCard]?.children[2].focus();
  }

  function populate(select, allText, values) {
    select.replaceChildren(
      createOption(allText, ""),
      ...[...new Set(values)].filter(Boolean).sort().map((value) => createOption(value, value)),
    );
  }

  function showPlaceholders() {
    message.textContent = "Loading roles…";
    moreButton.hidden = true;
    if (publishedRoles.length) {
      jobsElement.replaceChildren(...publishedRoles);
      return;
    }
    jobsElement.replaceChildren(...Array.from({ length: 3 }, () => {
      const card = element("div", "job-card placeholder");
      card.setAttribute("aria-hidden", "true");
      card.append(element("span"), element("span"), element("span"));
      return card;
    }));
  }

  function showError(error) {
    logError(error);
    message.textContent = "";
    const text = element("p", "", LOAD_ERROR);
    text.setAttribute("role", "alert");
    const panel = element("div", "feed-panel");
    panel.append(text, button("Retry", () => { jobsElement.focus(); void loadJobs(); }));
    jobsElement.replaceChildren(panel, ...publishedRoles);
  }

  /** The file made after each daily run. An out-of-date file is used only when Supabase fails. */
  async function readJobs() {
    let fileRows = null;
    try {
      const rows = await loadJobFile();
      const updated = lastUpdate(rows);
      if (now() - updated <= JOB_FILE_MAX_AGE_DAYS * 24 * 60 * 60 * 1000) return rows;
      if (updated) fileRows = rows;
    } catch {
      // Missing or broken, so ask Supabase.
    }
    try {
      return await readSupabase();
    } catch (error) {
      if (!fileRows) throw error;
      logError(error);
      return fileRows;
    }
  }

  async function readSupabase() {
    const { data, error } = await client
      .from("jobs")
      .select(JOB_LIST_FIELDS)
      .not("final_score", "is", null)
      .order("final_score", { ascending: false })
      .range(0, MAX_JOBS - 1)
      .abortSignal(AbortSignal.timeout(SUPABASE_TIMEOUT_MS));
    if (error) throw error;
    return data;
  }

  async function loadJobs() {
    showPlaceholders();
    let rows;
    try {
      rows = await readJobs();
    } catch (error) {
      showError(error);
      return;
    }
    const firstLoad = !listings;
    listings = withoutCopies(rows.filter(isListed), now()).map(prepare);
    if (firstLoad) {
      const params = new URLSearchParams(search);
      const topic = params.get("topic");
      showLanguages(params.get("language") || OLD_TOPICS[topic] || topic || "");
      populate(sourceFilter, "All sources", listings.map(({ source }) => source));
      readSearch(["source"]);
    } else {
      showLanguages();
    }
    writeSearch();
    renderJobs();
  }

  // Read these before loading, so nothing typed while loading is overwritten.
  readSearch(["q", "type", "location", "sort"]);
  if (new URLSearchParams(search).get("remote") === "1") remoteFilter.checked = true;
  if (new URLSearchParams(search).get("older") === "1") olderFilter.checked = true;

  return { applyFilters, clearFilters, loadJobs, showMore };
}
