// Exercise the integration handler independently of browser availability.
// The real widget and browser expiration flow are covered by a separate smoke test.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInThisContext } from "node:vm";

let handler;
globalThis.document = {
    addEventListener(type, callback, capture) {
        assert.equal(type, "expired");
        assert.equal(capture, true); // Upstream CustomEvent does not bubble.
        handler = callback;
    },
};
runInThisContext(readFileSync(process.argv[2], "utf8"), { filename: process.argv[2] });

let resets = 0;
const widget = {
    matches(selector) {
        assert.equal(selector, "altcha-widget[data-tgext-altcha]");
        return true;
    },
    getState() { return "expired"; },
    reset() { resets++; },
    verify() { throw new Error("Expiration must not start another PoW"); },
};
handler({ target: widget });
assert.equal(resets, 1);
handler({ target: { ...widget, getState: () => "verified" } });
handler({ target: { ...widget, matches: () => false } });
handler({ target: null });
assert.equal(resets, 1);
