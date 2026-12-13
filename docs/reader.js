(() => {
  const sidebar = document.querySelector("#sidebar");
  const menu = document.querySelector("#menu-button");
  const setMenu = (open) => {
    if (!sidebar || !menu) return;
    sidebar.classList.toggle("is-open", open);
    menu.setAttribute("aria-expanded", String(open));
  };
  menu?.addEventListener("click", () => setMenu(menu.getAttribute("aria-expanded") !== "true"));
  sidebar?.addEventListener("click", (event) => {
    if (event.target.closest("a")) setMenu(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu?.getAttribute("aria-expanded") === "true") {
      setMenu(false);
      menu.focus();
    }
  });
  document.addEventListener("click", (event) => {
    if (sidebar && menu && !sidebar.contains(event.target) && !menu.contains(event.target)) {
      setMenu(false);
    }
  });

  const solutions = Array.from(document.querySelectorAll("details.solution"));
  const toggle = document.querySelector("#toggle-solutions");
  const syncToggle = () => {
    if (toggle && solutions.length) {
      toggle.textContent = solutions.every((solution) => solution.open) ? "收起全部解析" : "展开全部解析";
    }
  };
  toggle?.addEventListener("click", () => {
    const open = !solutions.every((solution) => solution.open);
    solutions.forEach((solution) => { solution.open = open; });
    syncToggle();
  });
  solutions.forEach((solution) => solution.addEventListener("toggle", syncToggle));

  function revealAnchor() {
    const link = window.location.hash.slice(1);
    if (!link) return;
    let target;
    try {
      target = document.getElementById(decodeURIComponent(link));
    } catch {
      return;
    }
    if (!target) return;
    const solution = target.closest("details.solution");
    if (solution && !solution.open) {
      solution.open = true;
      syncToggle();
    }
    requestAnimationFrame(() => target.scrollIntoView({ block: "start" }));
  }
  revealAnchor();
  window.addEventListener("hashchange", revealAnchor);

  if (!document.querySelector(".math, .display-math")) return;
  window.MathJax = {
    loader: { load: ["[tex]/color", "[tex]/mathtools", "[tex]/extpfeil", "[tex]/textmacros"] },
    tex: {
      packages: { "[+]": ["color", "mathtools", "extpfeil", "textmacros"] },
      macros: {
        dm: ["{\\displaystyle #1}", 1],
        gsqangle: ["\\overset{\\frown}{#1}", 1],
        gsqrefnumcircle: ["\\text{(#1)}", 1],
        symbfit: ["\\boldsymbol{#1}", 1],
        gsqred: ["{\\color{#166970}{#1}}", 1],
        gsqblue: ["{\\color{#166970}{#1}}", 1],
        gsqbblue: ["{\\color{#166970}{#1}}", 1],
        gsqgreen: ["{\\color{#166970}{#1}}", 1],
        gsqteal: ["{\\color{#166970}{#1}}", 1],
        gsqorange: ["{\\color{#A45B2A}{#1}}", 1],
        gsqpurple: ["{\\color{#1E2B34}{#1}}", 1],
        gsqgrayA: ["{\\color{#BFBFBF}{#1}}", 1],
        gsqgrayB: ["{\\color{#A6A6A6}{#1}}", 1],
        gsqgrayC: ["{\\color{#D9D9D9}{#1}}", 1],
        gsqgrayD: ["{\\color{#7F807F}{#1}}", 1],
      },
    },
    startup: {
      ready() {
        MathJax.startup.defaultReady();
        MathJax.startup.promise.then(revealAnchor);
      },
    },
  };
  const mathjs = document.createElement("script");
  mathjs.src = "vendor/mathjax/es5/tex-chtml.js";
  mathjs.async = true;
  document.head.append(mathjs);
})();
