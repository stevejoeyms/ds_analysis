import test from "node:test";
import assert from "node:assert/strict";
import { review, parseAnswer } from "./index.js";

const packet = { fingerprint: "fp", forward: { question: "q" }, claims: ["kpis.0"], report: { kpis: [] } };

test("parseAnswer rejects empty and wraps invalid JSON", () => {
  assert.throws(() => parseAnswer("   ", "assessment"), /assessment: EMPTY_REVIEW_ANSWER/);
  assert.throws(() => parseAnswer("{oops", "checks"), /checks: BAD_REVIEW_ANSWER/);
  assert.deepEqual(parseAnswer("```json\n{\"ok\":1}\n```", "checks"), { ok: 1 });
});

test("review retries an empty answer, then surfaces EMPTY_REVIEW_ANSWER", async () => {
  let calls = 0;
  const ask = async () => { calls += 1; return ""; };
  await assert.rejects(review(packet, ask), /assessment: EMPTY_REVIEW_ANSWER/);
  assert.equal(calls, 2);
});

test("review retries a wrong shape, then surfaces BAD_REVIEW_SHAPE", async () => {
  let calls = 0;
  const ask = async () => { calls += 1; return "{}"; };
  await assert.rejects(review(packet, ask), /assessment: BAD_REVIEW_SHAPE/);
  assert.equal(calls, 2);
});

test("review returns the assembled answer on a happy path", async () => {
  const ask = async (system) => system.includes("{assessment")
    ? JSON.stringify({ assessment: [{ id: "question", result: "supported", basis: "b", evidence: ["E01"] }] })
    : JSON.stringify({ checks: [], coverage: [] });
  const out = await review(packet, ask);
  assert.equal(out.fingerprint, "fp");
  assert.equal(out.assessment.length, 1);
  assert.deepEqual(out.coverage, []);
});
