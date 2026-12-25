// Keep the entries that have every word of the search, the best first: a name before a column,
// and a column before a description.
const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const asked = new URLSearchParams(location.search).get("q")?.trim() ?? "";
const words = plain(asked).split(/\s+/).filter(Boolean);

function rank(entry, word) {
  const name = plain(entry.querySelector("a").textContent);
  if (name === word) return 0;
  if (name.startsWith(word)) return 1;
  if (name.includes(word)) return 2;
  if (plain(entry.dataset.columns).includes(word)) return 3;
  if (plain(entry.querySelector(".text")?.textContent ?? "").includes(word)) return 4;
  return Infinity;
}

if (words.length) {
  document.querySelector("input[type=search]").value = asked;
  const list = document.getElementById("results");
  const found = [];
  for (const entry of list.children) {
    const total = words.reduce((sum, word) => sum + rank(entry, word), 0);
    entry.hidden = total === Infinity;
    if (entry.hidden) continue;
    found.push([total, entry]);
    const columns = entry.dataset.columns.split(" ").filter((name) =>
      words.some((word) => plain(name).includes(word)));
    if (columns.length) {
      const line = document.createElement("div");
      line.className = "missing";
      line.textContent = `Columns: ${columns.join(", ")}`;
      entry.append(line);
    }
  }
  // Array.sort keeps the order of equals, which is by name.
  list.append(...found.sort((a, b) => a[0] - b[0]).map(([, entry]) => entry));
  document.getElementById("count").textContent =
    found.length ? `Found for \u201c${asked}\u201d: ${found.length}.` : `Nothing has \u201c${asked}\u201d.`;
}
