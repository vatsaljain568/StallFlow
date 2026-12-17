// Task 3 controls: zones and the venue layout. Uses call(), on() and value() from events.js.
const box = document.getElementById("layout");
const eventPath = (tail) => `/events/${value("event-id")}${tail}`;
let draftRevision = 0;

box.value = JSON.stringify(
  {
    width_m: 36,
    height_m: 24,
    elements: [
      {
        kind: "STALL", code: "S01", x_m: 2, y_m: 2, width_m: 3, height_m: 3,
        properties: { electricity: true },
      },
      {
        kind: "LOADING_BAY", code: "B01", x_m: 20, y_m: 15, width_m: 5, height_m: 3,
        properties: { allowed_vehicle_types: ["CAR", "VAN"] },
      },
    ],
  },
  null,
  2,
);

on("create-zone", () => call("POST", eventPath("/zones"), { name: value("zone-name") }));
on("load-draft", async () => {
  const draft = await call("GET", eventPath("/venue/draft"));
  if (!draft) return;
  draftRevision = draft.draft_revision;
  if (draft.layout) box.value = JSON.stringify(draft.layout, null, 2);
});
on("save-draft", async () => {
  const saved = await call("PUT", eventPath("/venue/draft"), {
    ...JSON.parse(box.value),
    expected_draft_revision: draftRevision,
  });
  if (!saved) return;
  draftRevision = saved.draft_revision;
  box.value = JSON.stringify(saved.layout, null, 2);
});
on("publish", async () => {
  const draft = await call("GET", eventPath("/venue/draft"));
  if (draft) {
    await call("POST", eventPath("/venue/publish"), {
      expected_draft_revision: draftRevision,
      expected_revision: draft.planning_revision,
    });
  }
});
on("view-venue", () => call("GET", eventPath("/venue")));
