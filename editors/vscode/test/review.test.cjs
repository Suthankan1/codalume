const assert = require("node:assert/strict");
const test = require("node:test");
const { applied, parsePreview } = require("../out/improvement.js");

const data = {
  schema_version: 1, operation: "fix", guarded_writes: true, state: "preview",
  path: "a é.py", token: "a".repeat(64), before: Buffer.from("import os\r\n").toString("base64"), after: "",
};
const result = (data, code = 1) => ({ stdout: JSON.stringify(data), stderr: "", code });

test("preserve exact bytes in both UTF-8 snapshots and honor write availability", () => {
  const preview = parsePreview(result(data), "fix", data.path);
  assert.deepEqual(preview, { state: "preview", writable: true, token: data.token, before: "import os\r\n", after: "" });
  assert.equal(parsePreview(result({ ...data, guarded_writes: false }), "fix", data.path).writable, false);
  assert.deepEqual(parsePreview(result({ ...data, state: "clean" }, 0), "fix", data.path), { state: "clean" });
});

test("reject malformed bytes and ambiguous or mismatched preview and apply responses", () => {
  for (const bad of [{ path: "elsewhere.py" }, { operation: "format" }, { token: "different" },
    { before: "..../" }, { before: "/w==" }, { before: "AA==" }]) {
    assert.throws(() => parsePreview(result({ ...data, ...bad }), "fix", data.path));
  }
  assert.equal(applied(result({ ...data, state: "applied" }, 0), "fix", data.path), true);
  assert.equal(applied(result({ ...data, state: "applied" }, 2), "fix", data.path), false);
  assert.equal(applied(result({ ...data, state: "applied", path: "other.py" }, 0), "fix", data.path), false);
});
