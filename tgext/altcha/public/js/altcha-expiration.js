// The upstream onsubmit handler starts verification only in UNVERIFIED.
// On expiry, clear the old proof and restore that state without solving
// another challenge. Only widgets opting into this integration are affected.
document.addEventListener("expired", (event) => {
    const widget = event.target;
    if (widget?.matches?.("altcha-widget[data-tgext-altcha]") &&
        widget.getState?.() === "expired") {
        widget.reset();
    }
}, true);
