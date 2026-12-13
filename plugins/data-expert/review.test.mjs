import test from "node:test";
import assert from "node:assert/strict";
import { review, parseAnswer, rowProblem, classifyReviewError } from "./index.js";

const packet = {
  fingerprint: "fp",
  forward: { goals: { question: "q", "objectives.0": "o" }, calculation: { results: { E01: {}, E02: {} } } },
  claims: ["kpis.0"],
  report: { kpis: [] }
};

const rows = (ids) => ids.map((id) => ({ id, result: "supported", basis: "b", evidence: ["E01"] }));

test("parseAnswer rejects empty and wraps invalid JSON", () => {
  assert.throws(() => parseAnswer("   ", "assessment"), /assessment: EMPTY_REVIEW_ANSWER/);
  assert.throws(() => parseAnswer("{oops", "checks"), /checks: BAD_REVIEW_ANSWER/);
  assert.deepEqual(parseAnswer("```json\n{\"ok\":1}\n```", "checks"), { ok: 1 });
});

test("rowProblem mirrors the engine rules", () => {
  assert.equal(rowProblem(rows(["question"]), ["question"], ["E01"]), "");
  assert.match(rowProblem(rows(["question"]), ["question", "objectives.0"], ["E01"]), /ID_MISMATCH/);
  assert.match(rowProblem([{ id: "question", result: "supported", basis: "b", evidence: [] }], ["question"], ["E01"]), /SUPPORTED_WITHOUT_EVIDENCE/);
  assert.match(rowProblem([{ id: "question", result: "issue", basis: "b", evidence: ["E01"] }], ["question"], ["E01"]), /INCOMPLETE_ISSUE question missing=\["stage","impact","kind"\]/);
  assert.match(rowProblem([{ id: "question", result: "issue", stage: "G4", kind: "unsupported", basis: "b", evidence: ["E01"] }], ["question"], ["E01"]), /INCOMPLETE_ISSUE question missing=\["impact"\]/);
  assert.match(rowProblem([{ id: "question", result: "supported", basis: "b", evidence: ["E99"] }], ["question"], ["E01"]), /BAD_EVIDENCE/);
});

test("review retries an empty answer, then surfaces EMPTY_REVIEW_ANSWER", async () => {
  let calls = 0;
  const ask = async () => { calls += 1; return ""; };
  await assert.rejects(review(packet, ask), /assessment: EMPTY_REVIEW_ANSWER/);
  assert.equal(calls, 2);
});

test("review retries an incomplete answer and keeps the id diff", async () => {
  let calls = 0;
  const ask = async () => { calls += 1; return JSON.stringify({ assessment: rows(["question"]) }); };
  await assert.rejects(review(packet, ask), /ID_MISMATCH.*objectives\.0/);
  assert.equal(calls, 2);
});

test("review returns the assembled answer on a happy path", async () => {
  const ask = async (system) => system.includes("{assessment")
    ? JSON.stringify({ assessment: rows(["question", "objectives.0"]) })
    : JSON.stringify({ checks: rows(["kpis.0"]), coverage: rows(["question", "objectives.0"]) });
  const out = await review(packet, ask);
  assert.equal(out.fingerprint, "fp");
  assert.equal(out.assessment.length, 2);
  assert.equal(out.checks.length, 1);
  assert.equal(out.coverage.length, 2);
});

test("classifyReviewError separates incomplete answers from transport unavailability", async () => {
  let errIncomplete;
  try {
    await review(packet, async () => JSON.stringify({
      assessment: [
        { id: "question", result: "issue", basis: "b", evidence: ["E01"] },
        { id: "objectives.0", result: "supported", basis: "b", evidence: ["E01"] }
      ]
    }));
  } catch (err) {
    errIncomplete = err;
  }
  assert.equal(classifyReviewError(errIncomplete).error_code, "REVIEW_ANSWER_INCOMPLETE");

  let errEmpty;
  try {
    parseAnswer("  ", "assessment");
  } catch (err) {
    errEmpty = err;
  }
  assert.equal(classifyReviewError(errEmpty).error_code, "REVIEW_ANSWER_INCOMPLETE");

  const unavailable = classifyReviewError(new Error("review unavailable: error"));
  assert.equal(unavailable.error_code, "REVIEW_PENDING");
  const incidentalText = classifyReviewError(new Error("upstream 502 mentioned EMPTY_REVIEW_ANSWER in body"));
  assert.equal(incidentalText.error_code, "REVIEW_PENDING");
});
