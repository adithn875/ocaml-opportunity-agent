const SENT = "Thank you. We will check it, and it will appear on the site if we approve it.";
const FAILED = "Your suggestion was not sent. Please try again later.";

/** Send one suggestion. Returns the message to show and whether it was saved. */
export async function sendSuggestion(fields, config, fetchImpl = fetch) {
  const suggestion = {};
  for (const [name, value] of Object.entries(fields)) suggestion[name] = value.trim() || null;
  try {
    const response = await fetchImpl(`${config.supabaseUrl}/rest/v1/employer_submissions`, {
      method: "POST",
      headers: {
        apikey: config.supabasePublishableKey,
        "Content-Type": "application/json",
        Prefer: "return=minimal", // Visitors may add a suggestion but not read one.
      },
      body: JSON.stringify(suggestion),
      signal: AbortSignal.timeout(15_000),
    });
    return { sent: response.ok, message: response.ok ? SENT : FAILED };
  } catch {
    return { sent: false, message: FAILED };
  }
}

const form = globalThis.document?.querySelector("#suggest-form");
form?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button");
  const message = document.querySelector("#message");
  button.disabled = true;
  message.textContent = "Sending…";
  const result = await sendSuggestion(
    Object.fromEntries(new FormData(form)), window.OPPORTUNITY_AGENT_CONFIG || {},
  );
  message.textContent = result.message;
  if (result.sent) form.reset();
  button.disabled = false;
});
