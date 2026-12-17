// Task 2 controls: organiser token, events, invitations and participant sign-in.
const api = "/api/v1";
let csrf = null;

const value = (id) => document.getElementById(id).value.trim();
const log = (text) => (document.getElementById("result").textContent = text);

async function call(method, path, body, asParticipant = false) {
  const headers = { "Content-Type": "application/json" };
  if (!asParticipant) headers.Authorization = `Bearer ${value("token")}`;
  if (asParticipant && csrf) headers["X-CSRF-Token"] = csrf;
  const response = await fetch(api + path, {
    method,
    headers,
    credentials: asParticipant ? "same-origin" : "omit",
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await response.text();
  log(`${method} ${api + path} -> ${response.status}\n${text}`);
  return response.ok && text ? JSON.parse(text) : null;
}

function on(id, action) {
  document.getElementById(id).addEventListener("click", () => action().catch((e) => log(e)));
}

on("me", () => call("GET", "/me"));
on("create-event", async () => {
  const hours = (n) => new Date(Date.now() + 86400000 + n * 3600000).toISOString();
  const event = await call("POST", "/events", {
    name: value("event-name"),
    location: "Demo venue",
    setup_start_at: hours(0),
    load_in_end_at: hours(3),
    opening_at: hours(4),
    end_at: hours(12),
    base_fee_paise: 500000,
    is_synthetic: true,
  });
  if (event) document.getElementById("event-id").value = event.id;
});
on("list-events", () => call("GET", "/events"));
on("start-onboarding", async () => {
  const event = await call("GET", `/events/${value("event-id")}`);
  if (event) {
    await call("POST", `/events/${event.id}/transition`, {
      target_stage: "ONBOARDING",
      expected_revision: event.planning_revision,
    });
  }
});
on("invite", async () => {
  const invite = await call("POST", `/events/${value("event-id")}/invitations`, {
    subject_type: value("subject-type"),
    subject_id: value("subject-id"),
  });
  if (invite) document.getElementById("invite-token").value = invite.token;
});
on("exchange", async () => {
  const session = await call(
    "POST", "/auth/invitations/exchange", { token: value("invite-token") }, true,
  );
  if (session) csrf = session.csrf_token;
});
on("participant-me", () => call("GET", "/me", null, true));
on("logout", () => call("POST", "/auth/logout", null, true));
