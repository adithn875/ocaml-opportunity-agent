// Save the public job list as web/jobs.json, so visitors load it from Cloudflare.
// Also write web/feed.xml and put the current roles into web/index.html.
// With --from-site, reuse the list on the live site, for when Supabase does not answer.
import { readFile, writeFile } from "node:fs/promises";

import { JOB_LIST_FIELDS, MAX_JOBS } from "../web/public-feed.js";
import { addRoles, currentRoles, feed, SITE } from "./job_pages.mjs";

const { SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } = process.env;
const query = new URLSearchParams({
  select: JOB_LIST_FIELDS.replaceAll(" ", ""),
  final_score: "not.is.null",
  order: "final_score.desc,id", // The id keeps equal scores in a steady order.
  limit: MAX_JOBS,
});
const [source, url, headers] = process.argv.includes("--from-site")
  ? ["The live site", `${SITE}jobs.json`, {}]
  : ["Supabase", `${SUPABASE_URL}/rest/v1/jobs?${query}`, { apikey: SUPABASE_PUBLISHABLE_KEY }];
const response = await fetch(url, { headers, signal: AbortSignal.timeout(30_000) });
if (!response.ok) throw new Error(`${source} returned HTTP ${response.status}`);
const jobs = await response.json();
if (!jobs.length) throw new Error(`${source} returned no jobs`);
await writeFile(new URL("../web/jobs.json", import.meta.url), JSON.stringify(jobs));
console.log(`Saved ${jobs.length} jobs to web/jobs.json`);

const now = Date.now();
const roles = currentRoles(jobs, now);
const index = new URL("../web/index.html", import.meta.url);
await writeFile(new URL("../web/feed.xml", import.meta.url), feed(roles, now));
await writeFile(index, addRoles(await readFile(index, "utf8"), roles));
console.log(`Added ${roles.length} current roles to web/feed.xml and web/index.html`);
