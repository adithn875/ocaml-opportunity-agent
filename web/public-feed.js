import { externalHttpUrl } from "./external-url.js";

export const INITIAL_PAGE_SIZE = 100;
export const JOB_LIST_FIELDS = [
  "id", "source_url", "title", "company", "description", "location", "source",
  "posted_date", "last_seen_at", "deadline", "tags", "employment_type", "remote",
  "deterministic_score", "llm_score", "final_score", "first_seen",
].join(", ");

export function createPublicJobFeed({
  client,
  elements,
  matchJob,
  createElement = (tag) => document.createElement(tag),
  createOption = (text, value) => new Option(text, value),
  previousVisit = () => null,
  recordVisit = () => {},
  now = () => performance.now(),
}) {
  const { message, jobsElement, sourceFilter, queryFilter, scoreFilter } = elements;
  let jobs = [];
  let newJobIds = new Set();

  function formatDate(value) {
    if (!value) return null;
    const date = new Date(value);
    if (Number.isNaN(date.valueOf())) return value;
    return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  }

  function jobScore(job) {
    return matchJob(job, null).score;
  }

  function filteredJobs() {
    const query = queryFilter.value.trim().toLowerCase();
    const source = sourceFilter.value;
    const minimumScore = Number(scoreFilter.value) || 0;
    return jobs.filter((job) => {
      const searchable = [job.title, job.company, job.description, job.location, ...(job.tags || [])]
        .filter(Boolean).join(" ").toLowerCase();
      return (!query || searchable.includes(query)) && (!source || job.source === source) && jobScore(job) >= minimumScore;
    });
  }

  function renderJobs() {
    const matches = filteredJobs();
    jobsElement.replaceChildren();
    if (!matches.length) {
      jobsElement.textContent = "No jobs match these filters.";
      return;
    }
    for (const job of matches) {
      const article = createElement("article");
      article.className = "job-card";
      const company = createElement("p");
      company.className = "job-company";
      company.textContent = job.company || job.source || "Opportunity";
      const title = createElement("h2");
      const url = externalHttpUrl(job.source_url);
      if (url) {
        const link = createElement("a");
        link.href = url;
        link.target = "_blank";
        link.rel = "noreferrer";
        link.textContent = job.title;
        title.append(link);
      } else {
        title.textContent = job.title;
      }
      const details = createElement("p");
      details.className = "job-meta";
      details.textContent = [job.company, job.location, job.source].filter(Boolean).join(" · ");
      const freshness = createElement("p");
      freshness.className = "job-meta";
      freshness.textContent = [
        job.posted_date && `Posted ${formatDate(job.posted_date)}`,
        job.last_seen_at && `Last seen ${formatDate(job.last_seen_at)}`,
        job.deadline && `Deadline ${formatDate(job.deadline)}`,
      ].filter(Boolean).join(" · ");
      const tags = createElement("div");
      tags.className = "job-tags";
      for (const tag of [...(job.tags || []), job.employment_type, job.remote, job.source].filter(Boolean)) {
        const tagElement = createElement("span");
        tagElement.textContent = tag;
        tags.append(tagElement);
      }
      if (newJobIds.has(job.id)) {
        const freshTag = createElement("span");
        freshTag.textContent = "New";
        tags.append(freshTag);
      }
      const score = createElement("p");
      score.className = "score";
      score.textContent = `Technical match: ${jobScore(job).toFixed(0)}`;
      article.append(company, title, details, freshness, tags, score);
      jobsElement.append(article);
    }
  }

  function populateSources() {
    const selectedSource = sourceFilter.value;
    const sources = [...new Set(jobs.map((job) => job.source).filter(Boolean))].sort();
    sourceFilter.replaceChildren(createOption("All sources", ""));
    for (const source of sources) sourceFilter.append(createOption(source, source));
    sourceFilter.value = selectedSource;
  }

  async function loadJobs() {
    const startedAt = now();
    let result;
    try {
      result = await client
        .from("jobs")
        .select(JOB_LIST_FIELDS)
        .order("final_score", { ascending: false, nullsFirst: false })
        .range(0, INITIAL_PAGE_SIZE - 1);
    } catch (requestError) {
      const responseAt = now();
      message.textContent = `Could not load jobs: ${requestError.message || "network error"}`;
      return { error: requestError, supabaseResponseMs: responseAt - startedAt };
    }
    const { data, error } = result;
    const responseAt = now();
    if (error) {
      message.textContent = `Could not load jobs: ${error.message}`;
      return { error, supabaseResponseMs: responseAt - startedAt };
    }
    jobs = data;
    const lastVisit = previousVisit();
    newJobIds = new Set(lastVisit ? jobs.filter((job) => job.first_seen && job.first_seen > lastVisit).map((job) => job.id) : []);
    populateSources();
    renderJobs();
    const renderedAt = now();
    recordVisit();
    return {
      count: jobs.length,
      newCount: newJobIds.size,
      supabaseResponseMs: responseAt - startedAt,
      javascriptProcessingMs: renderedAt - responseAt,
      requestToRenderMs: renderedAt - startedAt,
    };
  }

  return { filteredJobs, loadJobs, renderJobs };
}
