import { expect, test } from "@playwright/test";

const ID = "req-1";
const VIEW = {
  id: ID,
  status: "needs_approval",
  request: "small postgres in staging",
  question: null,
  resource_type: "postgres",
  resource: { name: "payments-db" },
  plan: {
    add: 1,
    change: 0,
    destroy: 0,
    resources: [{ address: "aws_db_instance.this", actions: ["create"] }],
  },
  summary: "Creates one **small** Postgres instance.",
  cost_usd_month: 15.0,
  violations: [],
  outcome: null,
  reason: null,
  approval: null,
};

const sse = (events: [string, unknown][]) =>
  events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");

const headers = { "content-type": "text/event-stream", "access-control-allow-origin": "*" };

test("request, review the plan, approve", async ({ page }) => {
  await page.route("**/requests/stream", (route) =>
    route.fulfill({
      headers,
      body: sse([
        ["node_started", { id: ID, node: "classify" }],
        ["node_finished", { id: ID, node: "classify" }],
        ["node_started", { id: ID, node: "terraform_plan" }],
        ["node_finished", { id: ID, node: "terraform_plan" }],
        ["plan_ready", VIEW],
      ]),
    }),
  );
  await page.route(`**/requests/${ID}/approve/stream`, (route) => {
    expect(route.request().postDataJSON()).toEqual({ approved: true });
    return route.fulfill({
      headers,
      body: sse([
        ["node_started", { id: ID, node: "apply" }],
        ["node_finished", { id: ID, node: "apply" }],
        ["done", { ...VIEW, status: "done", outcome: "applied", approval: "approved" }],
      ]),
    });
  });

  await page.goto("/");
  await page.getByLabel("What infrastructure do you need?").fill("small postgres in staging");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByTestId("steps")).toContainText("terraform_plan");
  await expect(page.getByTestId("plan-counts")).toHaveText("1 to add, 0 to change, 0 to destroy");
  await expect(page.getByTestId("plan-cost")).toContainText("$15.00");
  await expect(page.getByTestId("plan-summary").locator("strong")).toHaveText("small");

  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByTestId("outcome")).toContainText("applied");
});

test("a failed request can be retried from the last checkpoint", async ({ page }) => {
  await page.route("**/requests/stream", (route) =>
    route.fulfill({
      headers,
      body: sse([
        ["node_started", { id: ID, node: "terraform_plan" }],
        ["error", { id: ID, message: "The request failed." }],
      ]),
    }),
  );
  await page.route(`**/requests/${ID}/retry`, (route) => {
    expect(route.request().method()).toBe("POST");
    return route.fulfill({
      headers: { "content-type": "application/json", "access-control-allow-origin": "*" },
      body: JSON.stringify(VIEW),
    });
  });

  await page.goto("/");
  await page.getByLabel("What infrastructure do you need?").fill("small postgres in staging");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByTestId("problem")).toContainText("The request failed.");
  await page.getByRole("button", { name: "Retry" }).click();

  await expect(page.getByTestId("plan-counts")).toHaveText("1 to add, 0 to change, 0 to destroy");
  await expect(page.getByTestId("problem")).toHaveCount(0);
});
