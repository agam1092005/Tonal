// Content script for Google Meet tabs: reports whether user is in an active Meet session.

function checkMeetCallStatus(): boolean {
  const path = window.location.pathname;
  // Active Meet rooms look like /abc-defg-hij
  return /^\/[a-z]{3}-[a-z]{4}-[a-z]{3}/.test(path);
}

function notifyBackground(): void {
  chrome.runtime
    .sendMessage({
      action: "meetStatus",
      inCall: checkMeetCallStatus(),
      url: window.location.href,
    })
    .catch(() => {
      // Extension context may be invalidated during reload
    });
}

notifyBackground();
const observer = new MutationObserver(() => notifyBackground());
observer.observe(document.body, { childList: true, subtree: true });
window.addEventListener("beforeunload", () => observer.disconnect());
