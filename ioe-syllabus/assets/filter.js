for (const directory of document.querySelectorAll("[data-directory]")) {
  const field = directory.querySelector("[data-filter]");
  const empty = directory.querySelector("[data-empty]");
  const items = [...directory.querySelectorAll(".filter-item")];
  const semesters = [...directory.querySelectorAll("[data-semester]")];
  if (!field || !empty) continue;

  field.closest(".search").hidden = false;
  const normalize = (text) => text.toLowerCase().replace(/[^a-z0-9]/g, "");
  field.addEventListener("input", () => {
    const terms = field.value.trim().split(/\s+/).map(normalize).filter(Boolean);
    let found = false;
    for (const item of items) {
      const text = normalize(item.dataset.search);
      const matches = terms.every((term) => text.includes(term));
      item.hidden = !matches;
      found ||= matches;
    }
    for (const semester of semesters) {
      semester.hidden = !semester.querySelector(".filter-item:not([hidden])");
      const shortcut = directory.querySelector(`.shortcuts a[href="#${semester.id}"]`);
      if (shortcut) shortcut.hidden = semester.hidden;
    }
    empty.hidden = found;
  });
  empty.setAttribute("role", "status");
}
