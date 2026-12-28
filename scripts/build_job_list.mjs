// Save the public job list as web/jobs.json, so visitors load it from Cloudflare.
import { writeFile } from "node:fs/promises";

import { JOB_LIST_FIELDS, MAX_JOBS } from "../web/public-feed.js";

const { SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } = process.env;
const query = new URLSearchParams({
  select: JOB_LIST_FIELDS.replaceAll(" ", ""),
  final_score: "not.is.null",
  order: "final_score.desc,id", // The id keeps equal scores in a steady order.
  limit: MAX_JOBS,
});
const response = await fetch(`${SUPABASE_URL}/rest/v1/jobs?${query}`, {
  headers: { apikey: SUPABASE_PUBLISHABLE_KEY },
  signal: AbortSignal.timeout(30_000),
});
if (!response.ok) throw new Error(`Supabase returned HTTP ${response.status}`);
const jobs = await response.json();
if (!jobs.length) throw new Error("Supabase returned no jobs");
await writeFile(new URL("../web/jobs.json", import.meta.url), JSON.stringify(jobs));
console.log(`Saved ${jobs.length} jobs to web/jobs.json`);
