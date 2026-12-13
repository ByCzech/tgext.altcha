// Benchmark only. The real widget performs all client-side proof solving.

export function validateManifest(manifest, nowSeconds = Date.now() / 1000) {
    if (manifest?.schema !== 1 || manifest.kind !== "tgext.altcha-pow-benchmark" ||
        !Array.isArray(manifest.cases) || !manifest.cases.length) {
        throw new Error("Invalid benchmark manifest.");
    }
    for (const entry of [manifest.warmup, ...manifest.cases]) {
        const p = entry?.challenge?.parameters;
        if (!p || p.algorithm !== manifest.algorithm || p.cost !== entry.cost ||
            !Number.isSafeInteger(entry.counter) || entry.counter < 1 ||
            !Number.isSafeInteger(p.expiresAt)) {
            throw new Error("Invalid benchmark challenge.");
        }
        if (p.expiresAt <= nowSeconds) {
            throw new Error("Benchmark challenges have expired; regenerate the directory.");
        }
    }
}

export async function runCase(widget, entry, workers, controller = new AbortController()) {
    const p = entry.challenge.parameters;
    const requested = workers === "default" ? widget.getConfiguration().workers : Number(workers);
    const record = {
        id: entry.id, cost: entry.cost, counter: entry.counter,
        work_target: entry.work_target ?? null, sample: entry.sample ?? null,
        nominal_iterations: entry.cost * (entry.counter + 1),
        requested_workers: requested,
        configured_workers: Math.min(16, Math.max(1, requested)),
    };
    widget.configure({ challenge: JSON.stringify(entry.challenge) });
    const options = { minDuration: 0, controller };
    if (workers !== "default") options.concurrency = requested;
    let retried = false;
    const onOOM = () => { retried = true; };
    widget.addEventListener("outofmemory", onOOM);
    const start = performance.now();
    try {
        const result = await widget.verify(options);
        record.wall_ms = performance.now() - start;
        if (controller.signal.aborted) {
            record.status = "cancelled";
        } else if (!result || widget.getState() !== "verified") {
            record.status = "failed";
        } else {
            const wire = JSON.parse(atob(result.payload));
            const solution = wire.solution;
            if (wire.challenge.signature !== entry.challenge.signature ||
                solution.counter !== entry.counter ||
                typeof solution.derivedKey !== "string" ||
                !solution.derivedKey.startsWith(p.keyPrefix) ||
                !Number.isFinite(solution.time)) {
                throw new Error("Widget returned an unexpected proof.");
            }
            record.worker_ms = solution.time;
            record.status = retried ? "oom_retry" : "ok";
        }
    } catch (error) {
        record.wall_ms = performance.now() - start;
        record.status = controller.signal.aborted ? "cancelled" : "failed";
        record.error = String(error);
    } finally {
        widget.removeEventListener("outofmemory", onOOM);
        widget.reset();
    }
    return record;
}
