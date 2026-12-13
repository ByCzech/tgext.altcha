import "./widget.js";
import { runCase, validateManifest } from "./runner.mjs";

const byId = id => document.getElementById(id);
const status = byId("status");
const start = byId("start");
const stop = byId("stop");
const download = byId("download");
const widget = byId("benchmark-widget");
const results = byId("results");
const workers = byId("workers");
const label = byId("label");

let manifest, report, activeController;
let running = false;
let cancelled = false;

function cancel(reason) {
    if (!running) return;
    cancelled = true;
    report.stop_reason = reason;
    activeController?.abort();
    status.textContent = "Stopping current test…";
}

stop.addEventListener("click", () => cancel("user"));
document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancel("page_hidden");
});

download.addEventListener("click", () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.download = "altcha-benchmark-" + Date.now() + ".json";
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
});

async function measure(entry) {
    activeController = new AbortController();
    try {
        return await runCase(widget, entry, report.worker_mode, activeController);
    } finally {
        activeController = null;
    }
}

start.addEventListener("click", async () => {
    if (running) return;
    try {
        validateManifest(manifest);
    } catch (error) {
        status.textContent = String(error);
        return;
    }
    running = true;
    cancelled = false;
    start.disabled = workers.disabled = label.disabled = download.disabled = true;
    stop.disabled = false;
    report = {
        schema: 1, kind: "tgext.altcha-browser-results",
        started_at: new Date().toISOString(), manifest_generated_at: manifest.generated_at,
        algorithm: manifest.algorithm, widget: manifest.widget,
        worker_mode: workers.value, label: label.value,
        browser: {
            user_agent: navigator.userAgent,
            hardware_concurrency: navigator.hardwareConcurrency ?? null,
            device_memory_gib: navigator.deviceMemory ?? null,
            secure_context: isSecureContext,
        },
        server: manifest.server,
        min_duration_ms: 0,
        records: [],
    };
    results.textContent = "";
    try {
        status.textContent = "Warm-up";
        report.warmup = await measure(manifest.warmup);
        if (report.warmup.status !== "ok" && !cancelled) {
            throw new Error("Warm-up failed; check browser console and CSP.");
        }
        for (const entry of manifest.cases) {
            if (cancelled) break;
            status.textContent = `Test ${report.records.length + 1} of ${manifest.cases.length}`;
            const record = await measure(entry);
            report.records.push(record);
            results.textContent += `${record.id}: ${record.status}; ${record.wall_ms.toFixed(1)} ms\n`;
            // Give the browser time to render progress between tests.
            await new Promise(resolve => setTimeout(resolve, 50));
        }
        status.textContent = cancelled ? "Stopped: download partial results." :
            "Complete: download JSON results.";
    } catch (error) {
        report.error = String(error);
        status.textContent = report.error;
    } finally {
        report.finished_at = new Date().toISOString();
        report.complete = !cancelled && !report.error &&
            report.records.length === manifest.cases.length;
        running = false;
        start.disabled = workers.disabled = label.disabled = download.disabled = false;
        stop.disabled = true;
    }
});

try {
    if (!isSecureContext || !globalThis.crypto?.subtle) {
        throw new Error("A secure context is required: HTTPS or localhost.");
    }
    const response = await fetch("./manifest.json", { cache: "no-store" });
    if (!response.ok) throw new Error("Could not load manifest.");
    manifest = await response.json();
    validateManifest(manifest);
    await customElements.whenDefined("altcha-widget");
    // The element is defined before Svelte mounts its exported methods.
    for (let i = 0; typeof widget.verify !== "function" && i < 100; i++) {
        await new Promise(resolve => setTimeout(resolve, 20));
    }
    if (typeof widget.verify !== "function") throw new Error("Widget did not initialize.");
    status.textContent = `${manifest.cases.length} tests, ${manifest.algorithm}; ready.`;
    start.disabled = false;
} catch (error) {
    status.textContent = String(error);
}
