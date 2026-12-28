import { createAdminDashboard } from "./admin-dashboard.js";
import { externalHttpUrl } from "./external-url.js";

const { createClient } = window.supabase;
const config = window.OPPORTUNITY_AGENT_CONFIG;
const message = document.querySelector("#message");
const authStatus = document.querySelector("#auth-status");
const authForm = document.querySelector("#auth-form");
const signOutButton = document.querySelector("#sign-out");
const adminSection = document.querySelector("#admin");
const pendingSubmissions = document.querySelector("#pending-submissions");
const sourceHealth = document.querySelector("#source-health");
const jobReports = document.querySelector("#job-reports");
let client;
let dashboard;

function setMessage(text) { message.textContent = text; }

function actionButton(text, onClick) {
  const button = document.createElement("button");
  button.textContent = text;
  button.addEventListener("click", onClick);
  return button;
}

function externalLink(text, value) {
  const url = externalHttpUrl(value);
  if (!url) return document.createTextNode(text);
  const link = document.createElement("a");
  link.href = url;
  link.target = "_blank";
  link.rel = "noreferrer";
  link.textContent = text;
  return link;
}

function renderAdminRows(container, rows, emptyText, renderRow) {
  container.replaceChildren();
  if (!rows.length) { container.textContent = emptyText; return; }
  for (const row of rows) container.append(renderRow(row));
}

async function updateSubmission(id, status) {
  let error;
  try {
    ({ error } = await client.from("employer_submissions").update({ status }).eq("id", id));
  } catch (requestError) {
    return setMessage(`Could not review submission: ${requestError.message || "network error"}`);
  }
  if (error) return setMessage(`Could not review submission: ${error.message}`);
  await dashboard.loadDashboard();
}

async function updateJobReport(id, status) {
  let error;
  try {
    ({ error } = await client.from("job_reports").update({ status, reviewed_at: new Date().toISOString() }).eq("id", id));
  } catch (requestError) {
    return setMessage(`Could not review report: ${requestError.message || "network error"}`);
  }
  if (error) return setMessage(`Could not review report: ${error.message}`);
  await dashboard.loadDashboard();
}

function renderDashboard({ submissions, runs, reports }) {
  renderAdminRows(pendingSubmissions, submissions, "No pending submissions.", (submission) => {
    const row = document.createElement("div"); row.className = "admin-row";
    row.append(externalLink(`${submission.title} — ${submission.company}`, submission.source_url), document.createTextNode(` · ${submission.location || "No location"} `));
    if (submission.description) {
      const details = document.createElement("details");
      const summary = document.createElement("summary"); summary.textContent = "Description";
      details.append(summary, document.createTextNode(submission.description));
      row.append(details);
    }
    row.append(actionButton("Approve", () => updateSubmission(submission.id, "approved")), actionButton("Reject", () => updateSubmission(submission.id, "rejected")));
    return row;
  });
  renderAdminRows(sourceHealth, runs, "No source runs yet.", (run) => {
    const row = document.createElement("div"); row.className = "admin-row";
    row.textContent = `${run.source}: ${run.status.toUpperCase()} · ${run.new_items} new · ${run.started_at}${run.error ? ` · ${run.error}` : ""}`;
    return row;
  });
  renderAdminRows(jobReports, reports, "No pending community reports.", (report) => {
    const row = document.createElement("div"); row.className = "admin-row";
    const label = report.job ? `${report.job.title} — ${report.job.company || "Unknown company"}` : "Deleted job";
    row.append(externalLink(label, report.job?.source_url), document.createTextNode(` · ${report.report_type.replaceAll("_", " ")} `));
    row.append(actionButton("Resolve", () => updateJobReport(report.id, "resolved")), actionButton("Dismiss", () => updateJobReport(report.id, "dismissed")));
    return row;
  });
}

async function updateSession(session) {
  await dashboard.updateSession(session);
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = document.querySelector("#email").value;
  const password = document.querySelector("#password").value;
  setMessage("Signed in. Verifying administrator access…");
  let error;
  try {
    ({ error } = await client.auth.signInWithPassword({ email, password }));
  } catch (requestError) {
    return setMessage(`Could not sign in: ${requestError.message || "network error"}`);
  }
  if (error) setMessage(error.message);
});
signOutButton.addEventListener("click", async () => {
  // Invalidate any in-flight authorization or dashboard response before the
  // network sign-out completes, so stale data cannot flash back into view.
  void dashboard.updateSession(null);
  let error;
  try {
    ({ error } = await client.auth.signOut());
  } catch (requestError) {
    return setMessage(`Could not sign out: ${requestError.message || "network error"}`);
  }
  setMessage(error ? error.message : "Signed out.");
});

if (!config?.supabaseUrl || !config?.supabasePublishableKey) {
  authForm.hidden = true;
  setMessage("Configure web/config.js with Supabase project values to sign in.");
} else {
  client = createClient(config.supabaseUrl, config.supabasePublishableKey);
  dashboard = createAdminDashboard({
    client,
    ui: {
      setMessage,
      setSession(user) {
        authStatus.textContent = user ? `Signed in as ${user.email}` : "Administrator sign in required";
        authForm.hidden = Boolean(user);
        signOutButton.hidden = !user;
      },
      hideDashboard() { adminSection.hidden = true; },
      showDashboard() { adminSection.hidden = false; },
      clearDashboard() {
        pendingSubmissions.replaceChildren();
        sourceHealth.replaceChildren();
        jobReports.replaceChildren();
      },
    },
    renderDashboard,
  });
  client.auth.onAuthStateChange((_, session) => {
    // Supabase holds an auth lock while invoking this callback. Defer the RPC
    // and dashboard requests until after it returns.
    setTimeout(() => { void updateSession(session); }, 0);
  });
}
