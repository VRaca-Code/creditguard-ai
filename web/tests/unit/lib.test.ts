// Executed with node:test (no framework needed): the SSE parser, the live workflow reducer, layout and formatting.
import assert from "node:assert/strict";
import { test } from "node:test";
import { parseBlock, SseParser } from "../../lib/sse";
import { durationMs, initialLive, layout, reduceEvent } from "../../lib/workflow";
import { money, percent, ratio, validationLabel, NOT_PERFORMED } from "../../lib/format";
import { queryString } from "../../lib/api";

test("SSE frames split across chunks are reassembled; heartbeats ignored", () => {
  const p = new SseParser();
  assert.deepEqual(p.push('id: 1\nevent: started\ndata: {"type":"started","thread_id":"t1"}\n'), []);
  const evs = p.push("\n: heartbeat\n\nid: 2\nevent: node\ndata: {\"node\":\"risk_agent\",\"phase\":\"start\"}\n\n");
  assert.equal(evs.length, 2);
  assert.deepEqual(evs[0], { id: "1", event: "started", data: { type: "started", thread_id: "t1" } });
  assert.equal(evs[1].event, "node");
  assert.equal(parseBlock(": heartbeat"), null);
  assert.equal(parseBlock("data: not json")!.data, "not json");
});

test("frames from the Python server parse identically (creditguard/api/sse.py format)", () => {
  const py = 'id: 3\nevent: node\ndata: {"type":"progress","node":"call_uaas","phase":"end","validation":"not_performed"}\n\n';
  const [ev] = new SseParser().push(py.replace(/\n/g, "\r\n"));
  assert.equal(ev.event, "node");
  assert.equal((ev.data as any).validation, "not_performed");
});

test("the reducer reflects only what the server reported", () => {
  let s = initialLive();
  s = reduceEvent(s, { event: "started", data: { thread_id: "t1" } }, 1000);
  s = reduceEvent(s, { event: "node", data: { node: "document_agent", phase: "start", at: 10 } });
  assert.equal(s.nodes.document_agent, "running");
  s = reduceEvent(s, { event: "node", data: { node: "document_agent", phase: "end", at: 12.5 } });
  assert.equal(s.nodes.document_agent, "completed");
  assert.equal(durationMs(s.timings.document_agent), 2500);
  s = reduceEvent(s, { event: "node", data: { node: "call_uaas", phase: "end", validation: "not_performed" } });
  assert.equal(s.nodes.call_uaas, "not performed");
  s = reduceEvent(s, { event: "node", data: { node: "risk_agent", phase: "start" } });
  s = reduceEvent(s, { event: "error", data: { error: "LLMError", message: "rate limited" } });
  assert.equal(s.nodes.risk_agent, "failed");
  assert.equal(s.error, "rate limited");
  s = reduceEvent(s, { event: "status", data: { status: "awaiting_standalone_review", report_id: "rpt_1", interrupt: { action: "review" } } });
  assert.equal(s.nodes.human_review, "awaiting review");
  assert.equal(s.reportId, "rpt_1");
  assert.equal(initialLive().nodes.document_agent, undefined); // nothing is pre-filled
});

test("layout places nodes by graph depth", () => {
  const pos = layout({ nodes: [{ id: "__start__" }, { id: "a" }, { id: "b" }, { id: "c" }],
                       edges: [{ source: "__start__", target: "a" }, { source: "a", target: "b" }, { source: "a", target: "c" }] });
  assert.equal(pos.__start__.x, 0);
  assert.equal(pos.a.x, 210);
  assert.equal(pos.b.x, pos.c.x);
  assert.notEqual(pos.b.y, pos.c.y);
});

test("formatting and the validation label", () => {
  assert.equal(ratio("1.25"), "1.25x");
  assert.equal(ratio(null), "n/a");
  assert.equal(percent(19.23), "19.2%");
  assert.equal(money(26000000, "EUR"), "EUR 26,000,000");
  assert.equal(validationLabel("not_performed", false), NOT_PERFORMED);
  assert.match(validationLabel("mock", false), /Not performed/);
  assert.equal(queryString({ a: 1, b: undefined, c: "x y" }), "a=1&c=x%20y");
});

import { toTopology } from "../../lib/workflow";
import fixture from "./topology.fixture.json";

test("the real topology from the backend converts to graph nodes and edges", () => {
  // the committed copy of GET /api/v1/workflow/topology (tests/unit/test_web_fixtures.py keeps it current)
  const raw = fixture as any;
  const t = toTopology(raw);
  assert.ok(t.nodes.find((n) => n.id === "human_review"));
  assert.ok(t.nodes.find((n) => n.id === "call_uaas"));
  assert.equal(t.nodes.find((n) => n.id === "document_agent")!.agent, raw.agent_nodes.document_agent);
  assert.equal(t.edges.length, raw.case_workflow_edges.length);
  const pos = layout(t);
  assert.equal(Object.keys(pos).length, t.nodes.length);
});
