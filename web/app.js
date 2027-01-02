import { createPublicJobFeed } from "./public-feed.js";

const SEARCH_DELAY_MS = 200;

const config = window.OPPORTUNITY_AGENT_CONFIG;
const find = (selector) => document.querySelector(selector);
const elements = {
  message: find("#message"),
  jobsElement: find("#jobs"),
  moreButton: find("#show-more"),
  queryFilter: find("#query"),
  typeFilter: find("#type-filter"),
  locationFilter: find("#location-filter"),
  languageFilter: find("#language-filter"),
  sourceFilter: find("#source-filter"),
  remoteFilter: find("#remote-filter"),
  olderFilter: find("#older-filter"),
  sortFilter: find("#sort-filter"),
};

if (!config?.supabaseUrl) console.error("web/config.js has no Supabase project values.");

const feed = createPublicJobFeed({
  // The client is only needed when jobs.json is missing or old, so the page works without it.
  client: config?.supabaseUrl && window.supabase
    ? window.supabase.createClient(config.supabaseUrl, config.supabasePublishableKey)
    : null,
  elements,
  search: window.location.search,
  contactAddress: find('footer a[href^="mailto:"]').href.slice("mailto:".length),
  onSearchChange(search) {
    const { pathname, hash } = window.location;
    window.history.replaceState(null, "", `${pathname}${search ? `?${search}` : ""}${hash}`);
  },
});

let searchTimer;
function applyNow() {
  clearTimeout(searchTimer);
  feed.applyFilters();
}

for (const input of [elements.queryFilter, elements.locationFilter]) {
  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(applyNow, SEARCH_DELAY_MS);
  });
}
for (const control of [
  elements.typeFilter, elements.languageFilter, elements.sourceFilter,
  elements.remoteFilter, elements.olderFilter, elements.sortFilter,
]) {
  control.addEventListener("change", applyNow);
}
find("#filters").addEventListener("submit", (event) => {
  event.preventDefault();
  applyNow();
});
find("#clear-filters").addEventListener("click", () => {
  clearTimeout(searchTimer);
  feed.clearFilters();
});

// On a phone, only the main filters show until this is pressed.
const moreFilters = find("#more-filters");
function expandFilters(open) {
  find("#filters").classList.toggle("expanded", open);
  moreFilters.setAttribute("aria-expanded", String(open));
  moreFilters.textContent = open ? "Fewer filters" : "More filters";
}
moreFilters.addEventListener("click", () => expandFilters(moreFilters.getAttribute("aria-expanded") === "false"));
// A shared link must not use a filter that the visitor cannot see.
const shared = new URLSearchParams(window.location.search);
if (["location", "type", "source", "sort", "older"].some((name) => shared.has(name))) expandFilters(true);

elements.moreButton.addEventListener("click", feed.showMore);

// Public jobs are readable anonymously; do not block this on session restoration.
void feed.loadJobs();
