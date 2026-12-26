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

const subjectPanels = [...document.querySelectorAll("[data-subject-title]")];
if (subjectPanels.length) {
  const pageTitle = document.title;
  const search = document.querySelector("#subject-query");

  function syncSubject(scroll) {
    const subject = document.getElementById(location.hash.slice(1));
    if (subject?.hidden && search.value) {
      search.value = "";
      search.dispatchEvent(new Event("input"));
    }
    if (!subject?.matches("[data-subject-title]")) {
      document.title = pageTitle;
      return;
    }
    const elective = subject.closest("[data-elective]");
    if (elective) elective.open = true;
    subject.open = true;
    document.title = subject.dataset.subjectTitle;
    if (scroll) subject.scrollIntoView({ block: "start" });
  }

  for (const subject of subjectPanels) {
    subject.querySelector(":scope > summary").addEventListener("click", () => {
      requestAnimationFrame(() => {
        if (subject.open) {
          if (location.hash !== "#" + subject.id) history.pushState(null, "", "#" + subject.id);
          document.title = subject.dataset.subjectTitle;
        } else if (location.hash === "#" + subject.id) {
          history.replaceState(null, "", "#" + subject.closest("[data-semester]").id);
          document.title = pageTitle;
        }
      });
    });
  }

  search.addEventListener("input", () => {
    for (const group of document.querySelectorAll("[data-elective]")) {
      group.hidden = !group.querySelector(".filter-item:not([hidden])");
      if (search.value.trim() && !group.hidden) group.open = true;
    }
  });
  window.addEventListener("hashchange", () => syncSubject(true));
  if (location.hash) requestAnimationFrame(() => syncSubject(true));
}
