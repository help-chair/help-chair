import http from "k6/http";
import { check } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE_URL = (__ENV.BASE_URL || "http://127.0.0.1:8001/api/v1").replace(/\/+$/, "");
const AUTH_TOKEN = __ENV.AUTH_TOKEN || "";
const RUN_ID = __ENV.RUN_ID || "";
const SUMMARY_FILE = __ENV.SUMMARY_FILE || `load-summary-${RUN_ID}.json`;
const SERVICE_CODE = __ENV.SERVICE_CODE || "demo-platform-core";
const SOURCE_NAME = __ENV.SOURCE_NAME || "Demo Events Seed - Platform";

if (!/^[A-Za-z0-9-]{1,48}$/.test(RUN_ID)) {
  throw new Error("Set RUN_ID to a unique 1-48 character alphanumeric/hyphen value.");
}

const registrationLatency = new Trend("registration_latency_ms");
const listingLatency = new Trend("listing_latency_ms");
const registrationErrors = new Rate("registration_errors");
const listingErrors = new Rate("listing_errors");
const acceptedRegistrations = new Counter("accepted_registration_posts");

const headers = {
  Accept: "application/json",
  "Content-Type": "application/json",
};
if (AUTH_TOKEN) {
  headers.Authorization = `Bearer ${AUTH_TOKEN}`;
}

export const options = {
  scenarios: {
    events_mixed_load: {
      executor: "constant-vus",
      vus: 50,
      duration: "2m",
      gracefulStop: "30s",
    },
  },
  thresholds: {
    registration_latency_ms: ["p(95)<300"],
    registration_errors: ["rate<0.01"],
    listing_latency_ms: ["p(95)<300"],
    listing_errors: ["rate<0.01"],
  },
};

function payload(ingestionKey) {
  return {
    origin: "SYSTEM",
    event_type: "WARNING",
    category: "GENERAL",
    title: `Events load ${RUN_ID} repeated registration`,
    message: `Repeated synthetic warning for load run ${RUN_ID}.`,
    service_code: SERVICE_CODE,
    source_name: SOURCE_NAME,
    impact: "MEDIUM",
    urgency: "MEDIUM",
    action_required: true,
    payload: { load_test: true, run_id: RUN_ID },
    ingestion_key: ingestionKey,
  };
}

function parseJson(response) {
  if (!response || (response.status !== 200 && response.status !== 201)) {
    return null;
  }
  return response.json();
}

export function setup() {
  const setupKey = `events-load:${RUN_ID}:setup`;
  const response = http.post(
    `${BASE_URL}/events`,
    JSON.stringify(payload(setupKey)),
    { headers, tags: { operation: "registration_setup" } },
  );
  const body = parseJson(response);
  const created = check(response, {
    "setup creates a new event (201)": (res) => res && res.status === 201,
  });
  const hasBaseline = check(body, {
    "setup event has one baseline occurrence": (event) =>
      event && event.occurrence_count === 1 && Boolean(event.id),
  });
  if (!created || !hasBaseline) {
    throw new Error("Could not create a unique baseline event; use a new RUN_ID.");
  }
  console.log(
    `LOAD_SETUP run_id=${RUN_ID} event_id=${body.id} baseline_occurrences=${body.occurrence_count}`,
  );
  return { eventId: body.id };
}

export default function (data) {
  if (__ITER % 5 < 4) {
    const ingestionKey = `events-load:${RUN_ID}:${__VU}:${__ITER}`;
    const response = http.post(
      `${BASE_URL}/events`,
      JSON.stringify(payload(ingestionKey)),
      { headers, tags: { operation: "registration" } },
    );
    if (response) {
      registrationLatency.add(response.timings.duration);
    }

    const body = parseJson(response);
    const accepted =
      response !== null && response.status === 200 && body && body.id === data.eventId;
    registrationErrors.add(!accepted);
    acceptedRegistrations.add(accepted ? 1 : 0);
    check(response, {
      "duplicate registration returns 200 for the same event": () => accepted,
    });
    return;
  }

  const url =
    `${BASE_URL}/events?service_code=${encodeURIComponent(SERVICE_CODE)}` +
    "&open=true&limit=50&offset=0&ordering=-created_at";
  const response = http.get(url, { headers, tags: { operation: "listing" } });
  if (response) {
    listingLatency.add(response.timings.duration);
  }
  const successful = response !== null && response.status === 200;
  listingErrors.add(!successful);
  check(response, {
    "event listing returns 200": () => successful,
  });
}

export function handleSummary(data) {
  const metrics = data.metrics || {};
  const values = (name) => (metrics[name] ? metrics[name].values : {});
  const registration = values("registration_latency_ms");
  const listing = values("listing_latency_ms");
  const summary = {
    run_id: RUN_ID,
    setup_occurrences: 1,
    accepted_registration_posts: values("accepted_registration_posts").count || 0,
    registration_p95_ms: registration["p(95)"] || null,
    registration_error_rate: values("registration_errors").rate || 0,
    listing_p95_ms: listing["p(95)"] || null,
    listing_error_rate: values("listing_errors").rate || 0,
    k6_iterations: values("iterations").count || 0,
    note:
      "The setup POST is the one baseline occurrence; compare persisted total with " +
      "1 + accepted_registration_posts using the reconciliation SQL.",
  };
  const output = `${JSON.stringify(summary, null, 2)}\n`;
  return {
    stdout: output,
    [SUMMARY_FILE]: output,
  };
}
