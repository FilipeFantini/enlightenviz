// A board may not open a window: in Firefox, that window could then replace this page. So the
// board asks, and this page opens the link, only just after a click, and with "noopener", which
// leaves the new page no way back to this one.
addEventListener("message", (event) => {
  const frames = [...document.querySelectorAll(".board iframe")];
  if (!frames.some((frame) => frame.contentWindow === event.source)) return;
  if (!navigator.userActivation?.isActive) return;
  const link = String(event.data?.link);
  if (/^https?:\/\//i.test(link)) open(link, "_blank", "noopener");
});
