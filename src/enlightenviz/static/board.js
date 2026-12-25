// A board may not open a window: in Firefox, that window could then replace this page. So the
// board asks, and this page opens the link, only just after a click, and with "noopener", which
// leaves the new page no way back to this one.
addEventListener("message", (event) => {
  const frames = [...document.querySelectorAll(".board iframe")];
  if (!frames.some((frame) => frame.contentWindow === event.source)) return;
  if (!navigator.userActivation?.isActive) return;
  const link = String(event.data?.link);
  const found = /^https?:\/\//i.test(link) ? link : page(link);
  if (found) open(found, "_blank", "noopener");
});

// The page of the board that dbt Charts would open: `/sales/revenue` from the root of the boards,
// or `revenue.yml` from the directory of this one. Only a board of this site is found, and
// what comes after a "?" is dropped, because a drawing cannot be filtered.
function page(link) {
  const { address, boards } = document.querySelector(".board").dataset;
  const root = "http://boards.invalid/";
  if (link.startsWith("?") || !URL.canParse(link, root + address)) return undefined;
  const url = new URL(link, root + address);
  if (url.origin !== new URL(root).origin) return undefined;
  const name = decodeURI(url.pathname.slice(1)).replace(/(\.ya?ml|\.md|\.markdown|\/)$/, "");
  const pages = new Map(Object.entries(JSON.parse(boards)));
  return pages.get(name) ?? pages.get(name ? `${name}/index` : "index");
}
