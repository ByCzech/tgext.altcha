// Test harness for the actual vendored ALTCHA worker, not a custom solver.
// Node >= 18 supplies Web Crypto and the browser's btoa() encoding.
import { readFileSync } from "node:fs";
import { webcrypto } from "node:crypto";
import { runInThisContext } from "node:vm";

if (!globalThis.crypto) {
    globalThis.crypto = webcrypto;
}
globalThis.self = {};
runInThisContext(readFileSync(process.argv[2], "utf8"), { filename: process.argv[2] });

const challenges = JSON.parse(readFileSync(0, "utf8"));
const payloads = [];
for (const challenge of challenges) {
    let solution;
    self.postMessage = (result) => {
        if (!result || result.error) {
            throw new Error("Vendored worker failed to solve a test challenge");
        }
        solution = result;
    };
    await self.onmessage({
        data: {
            type: "work",
            challenge,
            counterMode: "uint32",
            counterStart: 0,
            counterStep: 1,
            timeout: 5000,
        },
    });
    // Same wire encoding as the upstream widget.
    payloads.push(btoa(JSON.stringify({ challenge, solution })));
}
process.stdout.write(JSON.stringify(payloads));
