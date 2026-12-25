import { createClient } from "https://esm.sh/@supabase/supabase-js@2";
import { matchJob } from "./matching.js";
import { createPublicJobFeed } from "./public-feed.js";

const config = window.OPPORTUNITY_AGENT_CONFIG;
const message = document.querySelector("#message");
const jobsElement = document.querySelector("#jobs");
const sourceFilter = document.querySelector("#source-filter");
const queryFilter = document.querySelector("#query");
const scoreFilter = document.querySelector("#score-filter");
const LAST_VISIT_KEY = "ocaml-jobs-last-visit";
let client;

function previousVisit() {
  try { return window.localStorage.getItem(LAST_VISIT_KEY); } catch { return null; }
}

function recordVisit() {
  try { window.localStorage.setItem(LAST_VISIT_KEY, new Date().toISOString()); } catch {
    // Browsing without local storage still supports the full job feed.
  }
}

let feed;

for (const element of [queryFilter, sourceFilter, scoreFilter]) {
  element.addEventListener("input", () => feed?.renderJobs());
  element.addEventListener("change", () => feed?.renderJobs());
}

if (!config?.supabaseUrl || !config?.supabasePublishableKey) {
  message.textContent = "Configure web/config.js with Supabase project values to load jobs.";
} else {
  client = createClient(config.supabaseUrl, config.supabasePublishableKey);
  feed = createPublicJobFeed({
    client,
    elements: { message, jobsElement, sourceFilter, queryFilter, scoreFilter },
    matchJob,
    previousVisit,
    recordVisit,
  });
  message.textContent = "Loading opportunities…";
  // Public jobs are readable anonymously; do not block this on session restoration.
  void feed.loadJobs().then((timing) => {
    if (timing?.error) return;
    message.textContent = `${timing.count} opportunities loaded in ${Math.round(timing.requestToRenderMs)} ms.`
      + (timing.newCount ? ` ${timing.newCount} new since your last visit.` : "");
  }).catch((error) => {
    message.textContent = `Could not load jobs: ${error.message || "unexpected error"}`;
  });
}
