import assert from "node:assert/strict";
import test from "node:test";

import { createAdminDashboard } from "./admin-dashboard.js";

function deferred() {
  let resolve;
  return { promise: new Promise((done) => { resolve = done; }), resolve };
}

function query(result) {
  const chain = {
    select() { return chain; },
    eq() { return chain; },
    order() { return chain; },
    limit() { return result; },
    then(resolve, reject) { return result.then(resolve, reject); },
  };
  return chain;
}

function createHarness({ rpcResponses = [], queryResponses = [] } = {}) {
  const calls = [];
  const ui = { shown: false, messages: [], rendered: [], cleared: 0, sessions: [] };
  const client = {
    rpc(name) {
      calls.push(`rpc:${name}`);
      return rpcResponses.shift();
    },
    from(table) {
      calls.push(`from:${table}`);
      return query(queryResponses.shift() ?? Promise.resolve({ data: [], error: null }));
    },
  };
  const dashboard = createAdminDashboard({
    client,
    ui: {
      setMessage(text) { ui.messages.push(text); },
      setSession(user) { ui.sessions.push(user?.id ?? null); },
      hideDashboard() { ui.shown = false; },
      showDashboard() { ui.shown = true; },
      clearDashboard() { ui.cleared += 1; },
    },
    renderDashboard(data) { ui.rendered.push(data); },
  });
  return { calls, dashboard, ui };
}

const admin = { user: { id: "admin", email: "admin@example.test" } };
const other = { user: { id: "other", email: "other@example.test" } };
const successfulData = [
  Promise.resolve({ data: [{ id: "submission" }], error: null }),
  Promise.resolve({ data: [{ source: "test" }], error: null }),
  Promise.resolve({ data: [{ id: "report" }], error: null }),
];

test("admin login authorizes before loading and renders the dashboard", async () => {
  const { calls, dashboard, ui } = createHarness({
    rpcResponses: [Promise.resolve({ data: true, error: null })],
    queryResponses: successfulData,
  });

  await dashboard.updateSession(admin);

  assert.deepEqual(calls, [
    "rpc:is_admin",
    "from:employer_submissions",
    "from:source_runs",
    "from:job_reports",
  ]);
  assert.equal(ui.shown, true);
  assert.deepEqual(ui.rendered[0].submissions, [{ id: "submission" }]);
});

test("non-administrator login stays hidden and reports access denied", async () => {
  const { calls, dashboard, ui } = createHarness({
    rpcResponses: [Promise.resolve({ data: false, error: null })],
  });

  await dashboard.updateSession(other);

  assert.deepEqual(calls, ["rpc:is_admin"]);
  assert.equal(ui.shown, false);
  assert.match(ui.messages.at(-1), /not authorized/i);
});

test("administrator authorization failure stays hidden", async () => {
  const { calls, dashboard, ui } = createHarness({
    rpcResponses: [Promise.resolve({ data: null, error: { message: "RPC unavailable" } })],
  });

  await dashboard.updateSession(admin);

  assert.deepEqual(calls, ["rpc:is_admin"]);
  assert.equal(ui.shown, false);
  assert.match(ui.messages.at(-1), /Could not verify administrator access: RPC unavailable/);
});

test("rejected administrator authorization stays hidden", async () => {
  const { calls, dashboard, ui } = createHarness({
    rpcResponses: [Promise.reject(new Error("connection lost"))],
  });

  await dashboard.updateSession(admin);

  assert.deepEqual(calls, ["rpc:is_admin"]);
  assert.equal(ui.shown, false);
  assert.match(ui.messages.at(-1), /Could not verify administrator access: connection lost/);
});

test("rejected dashboard query stays hidden", async () => {
  const { dashboard, ui } = createHarness({
    rpcResponses: [Promise.resolve({ data: true, error: null })],
    queryResponses: [Promise.reject(new Error("connection lost"))],
  });

  await dashboard.updateSession(admin);

  assert.equal(ui.shown, false);
  assert.equal(ui.rendered.length, 0);
  assert.match(ui.messages.at(-1), /Could not load admin data: connection lost/);
});

test("sign-out invalidates an outstanding dashboard request", async () => {
  const submission = deferred();
  const runs = deferred();
  const reports = deferred();
  const { dashboard, ui } = createHarness({
    rpcResponses: [Promise.resolve({ data: true, error: null })],
    queryResponses: [submission.promise, runs.promise, reports.promise],
  });

  const login = dashboard.updateSession(admin);
  await Promise.resolve();
  await dashboard.updateSession(null);
  assert.equal(ui.shown, false);

  submission.resolve({ data: [], error: null });
  runs.resolve({ data: [], error: null });
  reports.resolve({ data: [], error: null });
  await login;

  assert.equal(ui.shown, false);
  assert.equal(ui.rendered.length, 0);
  assert.ok(ui.cleared >= 2);
});

test("switching accounts invalidates earlier authorization responses", async () => {
  const delayedAdminCheck = deferred();
  const { calls, dashboard, ui } = createHarness({
    rpcResponses: [delayedAdminCheck.promise, Promise.resolve({ data: false, error: null })],
  });

  const firstLogin = dashboard.updateSession(admin);
  await dashboard.updateSession(other);
  delayedAdminCheck.resolve({ data: true, error: null });
  await firstLogin;

  assert.deepEqual(calls, ["rpc:is_admin", "rpc:is_admin"]);
  assert.equal(ui.shown, false);
  assert.equal(ui.rendered.length, 0);
  assert.match(ui.messages.at(-1), /not authorized/i);
});

test("repeated authentication events reuse the active authorization request", async () => {
  const delayedAdminCheck = deferred();
  const { calls, dashboard, ui } = createHarness({
    rpcResponses: [delayedAdminCheck.promise],
    queryResponses: successfulData,
  });

  const first = dashboard.updateSession(admin);
  const duplicate = dashboard.updateSession(admin);
  assert.deepEqual(calls, ["rpc:is_admin"]);

  delayedAdminCheck.resolve({ data: true, error: null });
  await Promise.all([first, duplicate]);
  assert.equal(ui.shown, true);
  assert.equal(calls.filter((call) => call === "rpc:is_admin").length, 1);
});
