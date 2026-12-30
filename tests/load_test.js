import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  stages: [
    { duration: "10s", target: 5 },
    { duration: "20s", target: 10 },
    { duration: "10s", target: 0 },
  ],
  thresholds: {
    http_req_duration: ["p(95)<500"],
    http_req_failed: ["rate<0.01"],
  },
};

const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";
const PIPELINE_ID = __ENV.PIPELINE_ID || "1";

function buildBatch(size) {
  const categories = ["Electronics", "Apparel", "Home", "Beauty", "Sports"];
  const regions = ["NA", "EU", "APAC", "LATAM"];
  const methods = ["credit_card", "debit_card", "paypal", "apple_pay"];
  const records = [];
  for (let i = 0; i < size; i++) {
    records.push({
      order_id: `LOAD-${__VU}-${__ITER}-${i}`,
      amount_usd: Number((25 + Math.random() * 180).toFixed(2)),
      user_age: Math.floor(18 + Math.random() * 55),
      category: categories[i % categories.length],
      region: regions[i % regions.length],
      payment_method: methods[i % methods.length],
    });
  }
  return records;
}

export default function () {
  const payload = JSON.stringify({
    run_label: `k6-vu${__VU}-iter${__ITER}`,
    records: buildBatch(250),
  });

  const res = http.post(`${BASE_URL}/api/v1/ingest/${PIPELINE_ID}`, payload, {
    headers: { "Content-Type": "application/json" },
  });

  check(res, {
    "status is 200": (r) => r.status === 200,
    "latency field present": (r) => JSON.parse(r.body).latency_ms !== undefined,
  });

  sleep(0.2);
}
