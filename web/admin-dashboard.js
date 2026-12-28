// This module owns the authorization lifecycle. UI code provides the renderer so
// it can be exercised with mocked Supabase responses without loading the page.
export function createAdminDashboard({ client, ui, renderDashboard }) {
  let user = null;
  let userId = null;
  let generation = 0;
  let activeLoad = null;

  function current(requestGeneration, requestUserId) {
    return generation === requestGeneration && user?.id === requestUserId;
  }

  async function loadDashboard() {
    const requestGeneration = generation;
    const requestUserId = user?.id;
    ui.hideDashboard();
    if (!requestUserId) return;

    if (activeLoad?.generation === requestGeneration) return activeLoad.promise;

    let promise;
    promise = (async () => {
      let authorization;
      try {
        authorization = await client.rpc("is_admin");
      } catch (error) {
        if (current(requestGeneration, requestUserId)) {
          ui.setMessage(`Could not verify administrator access: ${error.message || "network error"}`);
        }
        return;
      }
      const { data: admin, error: adminError } = authorization;
      if (!current(requestGeneration, requestUserId)) return;
      if (adminError) {
        ui.setMessage(`Could not verify administrator access: ${adminError.message}`);
        return;
      }
      if (!admin) {
        ui.setMessage("This account is not authorized to access the administrator dashboard.");
        return;
      }

      let submissions;
      let runs;
      let reports;
      try {
        [submissions, runs, reports] = await Promise.all([
          client.from("employer_submissions").select("id, title, company, source_url, location, description, created_at").eq("status", "pending").order("created_at"),
          client.from("source_runs").select("source, started_at, status, new_items, error").order("started_at", { ascending: false }).limit(50),
          client.from("job_reports").select("id, report_type, created_at, job:jobs(title, company, source_url)").eq("status", "pending").order("created_at"),
        ]);
      } catch (error) {
        if (current(requestGeneration, requestUserId)) {
          ui.setMessage(`Could not load admin data: ${error.message || "network error"}`);
        }
        return;
      }
      if (!current(requestGeneration, requestUserId)) return;

      const failed = [submissions, runs, reports].find((result) => result.error);
      if (failed) {
        ui.setMessage(`Could not load admin data: ${failed.error.message}`);
        return;
      }

      try {
        renderDashboard({
          submissions: submissions.data,
          runs: runs.data,
          reports: reports.data,
        });
      } catch (error) {
        if (current(requestGeneration, requestUserId)) {
          ui.setMessage(`Could not display admin data: ${error.message || "unexpected error"}`);
        }
        return;
      }
      if (!current(requestGeneration, requestUserId)) return;
      ui.showDashboard();
      ui.setMessage("Administrator dashboard loaded.");
    })().finally(() => {
      if (activeLoad?.promise === promise) activeLoad = null;
    });
    activeLoad = { generation: requestGeneration, promise };
    return promise;
  }

  async function updateSession(session) {
    const nextUser = session?.user ?? null;
    const nextUserId = nextUser?.id ?? null;
    ui.setSession(nextUser);

    // Supabase can emit repeated events for the same session. They must neither
    // trigger another RPC nor invalidate the in-flight request for that account.
    if (nextUserId === userId) return activeLoad?.promise;

    user = nextUser;
    userId = nextUserId;
    generation += 1;
    activeLoad = null;
    ui.hideDashboard();
    ui.clearDashboard();

    if (!user) return;
    return loadDashboard();
  }

  return { loadDashboard, updateSession };
}
