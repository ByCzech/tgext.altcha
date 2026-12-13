// Preliminary single-lane measurement in Node, not a browser/device result.
// Execute the unchanged shipped worker with Node Web Crypto, without a
// custom solver or browser worker startup/parallelism.
import { readFileSync } from "node:fs";
import { availableParallelism, cpus, platform, arch } from "node:os";
import { webcrypto } from "node:crypto";
import { runInThisContext } from "node:vm";
import { validateManifest } from "./runner.mjs";

if (process.argv.length !== 3) {
    console.error("Usage: node benchmarks/node_worker.mjs path/to/manifest.json");
    process.exit(2);
}
const manifest = JSON.parse(readFileSync(process.argv[2], "utf8"));
validateManifest(manifest);
const worker = new URL("../tgext/altcha/public/js/altcha/workers/pbkdf2.js", import.meta.url);

if (!globalThis.crypto) globalThis.crypto = webcrypto;
globalThis.self = {};
runInThisContext(readFileSync(worker, "utf8"), { filename: worker.pathname });

async function run(entry) {
    const start = performance.now();
    let result;
    self.postMessage = value => { result = value; };
    await self.onmessage({ data: {
        type: "work", challenge: entry.challenge,
        counterMode: "uint32", counterStart: 0, counterStep: 1,
        timeout: 90000,
    } });
    const wall_ms = performance.now() - start;
    const record = {
        id: entry.id, cost: entry.cost, counter: entry.counter,
        sample: entry.sample ?? null, work_target: entry.work_target ?? null,
        nominal_iterations: entry.cost * (entry.counter + 1), wall_ms,
        status: "failed",
    };
    if (result?.counter === entry.counter &&
        result.derivedKey?.startsWith(entry.challenge.parameters.keyPrefix)) {
        record.status = "ok";
        record.worker_ms = result.time;
    } else if (result?.error) {
        record.error = String(result.error);
    }
    return record;
}

const warmup = await run(manifest.warmup);
if (warmup.status !== "ok") throw new Error("Warm-up failed.");
const records = [];
for (const entry of manifest.cases) {
    const record = await run(entry);
    records.push(record);
    console.error(`${record.id}: ${record.status}; ${record.wall_ms.toFixed(1)} ms`);
}
process.stdout.write(JSON.stringify({
    schema: 1, kind: "tgext.altcha-node-worker-results",
    manifest_generated_at: manifest.generated_at, algorithm: manifest.algorithm,
    widget: manifest.widget, workers: 1,
    node: { version: process.version, cpu: cpus()[0]?.model, platform: platform(),
            arch: arch(), available_parallelism: availableParallelism() },
    warmup, records,
}, null, 2) + "\n");
if (records.some(record => record.status !== "ok")) process.exitCode = 1;
