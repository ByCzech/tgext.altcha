// Unit-test the benchmark reporting/driver, not browser cryptography.
import assert from "node:assert/strict";
import { runCase, validateManifest } from "../benchmarks/runner.mjs";

const entry = {
    id: "case", cost: 100, counter: 4, work_target: 500, sample: 1,
    challenge: { parameters: {
        algorithm: "PBKDF2/SHA-256", cost: 100,
        keyPrefix: "12ab", expiresAt: 2000,
    }, signature: "test-signature" },
};
const manifest = {
    schema: 1, kind: "tgext.altcha-pow-benchmark",
    algorithm: "PBKDF2/SHA-256", cases: [entry], warmup: entry,
};
validateManifest(manifest, 1000);
assert.throws(() => validateManifest(manifest, 2000), /expired/);
assert.throws(() => validateManifest({ ...manifest, schema: 2 }, 1000), /Invalid/);

class MockWidget extends EventTarget {
    constructor(mode) { super(); this.mode = mode; this.resetCount = 0; }
    getConfiguration() { return { workers: 32 }; }
    configure(config) { this.challenge = JSON.parse(config.challenge); }
    getState() { return this.mode === "notverified" ? "error" : "verified"; }
    reset() { this.resetCount++; }
    async verify(options) {
        this.options = options;
        assert.equal(options.minDuration, 0);
        if (this.mode === "cancel") options.controller.abort();
        if (this.mode === "error") throw Error("test failure");
        if (this.mode === "null") return null;
        if (this.mode === "oom") this.dispatchEvent(new Event("outofmemory"));
        const solution = { counter: this.mode === "wrong" ? 3 : 4, derivedKey: "12ab0000", time: 10 };
        return { payload: btoa(JSON.stringify({ challenge: this.challenge, solution })) };
    }
}
for (const [mode, workers, status] of [
    ["ok", "default", "ok"], ["ok", "4", "ok"],
    ["wrong", "default", "failed"], ["null", "default", "failed"],
    ["notverified", "default", "failed"], ["error", "default", "failed"],
    ["cancel", "default", "cancelled"], ["oom", "default", "oom_retry"],
]) {
    const widget = new MockWidget(mode);
    const result = await runCase(widget, entry, workers);
    assert.equal(result.status, status, mode);
    assert.equal(widget.resetCount, 1);
    assert.equal(result.nominal_iterations, 500);
    assert.equal(result.configured_workers, workers === "default" ? 16 : 4);
    assert.equal(widget.options.concurrency, workers === "default" ? undefined : 4);
    if (status === "ok") assert.equal(result.worker_ms, 10);
}
