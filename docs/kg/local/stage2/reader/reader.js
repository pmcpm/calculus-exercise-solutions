(() => {
  const sidebar = document.querySelector("#sidebar");
  const menu = document.querySelector("#menu-button");
  const backdrop = document.querySelector("#sidebar-backdrop");
  const mobileMq = window.matchMedia("(max-width: 900px)");
  let lockedScrollY = 0;

  const unlockBody = (restoreScroll = true) => {
    if (!document.body.classList.contains("drawer-open")) return;
    document.body.classList.remove("drawer-open");
    document.body.style.top = "";
    if (restoreScroll) window.scrollTo(0, lockedScrollY);
  };

  const setMenu = (open, restoreScroll = true) => {
    if (!sidebar || !menu) return;
    const isMobile = mobileMq.matches;
    const shouldOpen = Boolean(open) && isMobile;
    const wasOpen = sidebar.classList.contains("is-open");
    sidebar.classList.toggle("is-open", shouldOpen);
    menu.setAttribute("aria-expanded", String(shouldOpen));
    if (backdrop) backdrop.hidden = !shouldOpen;
    if (shouldOpen && !wasOpen) {
      lockedScrollY = window.scrollY;
      document.body.style.top = `-${lockedScrollY}px`;
      document.body.classList.add("drawer-open");
    } else if (!shouldOpen && wasOpen) {
      unlockBody(restoreScroll);
    }
  };

  menu?.addEventListener("click", () => setMenu(menu.getAttribute("aria-expanded") !== "true"));
  backdrop?.addEventListener("click", () => setMenu(false));
  backdrop?.addEventListener("touchmove", (event) => event.preventDefault(), { passive: false });
  sidebar?.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (!link) return;
    const href = link.getAttribute("href") || "";
    const isSamePageHash = href.startsWith("#") || (href.includes("#") && href.split("#")[0] === window.location.pathname.split("/").pop());
    setMenu(false, !isSamePageHash);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu?.getAttribute("aria-expanded") === "true") {
      setMenu(false);
      menu.focus();
    }
  });
  document.addEventListener("click", (event) => {
    if (
      sidebar?.classList.contains("is-open") &&
      menu &&
      !sidebar.contains(event.target) &&
      !menu.contains(event.target)
    ) {
      setMenu(false);
    }
  });
  mobileMq.addEventListener?.("change", (event) => {
    if (!event.matches) setMenu(false);
  });

  const blockSelector =
    ".sub-content, .integral-expr, .question-text, .example-body, .callout-para, .callout, .para, .indentpara, .answer, .analysis, .proof, .conclusion-body, .loc-title, td, li, .book-paper";

  function syncScrollHint(el) {
    const canScrollMore = el.scrollWidth - el.clientWidth - el.scrollLeft > 4;
    el.classList.toggle("has-more-right", canScrollMore);
  }

  function bindScrollHint(el) {
    if (el.dataset.scrollBound) return;
    el.dataset.scrollBound = "1";
    el.addEventListener("scroll", () => syncScrollHint(el), { passive: true });
  }

  function updateMathOverflow(root = document) {
    // Inline formulas in main content: promote wide formulas to touch-scrollable blocks
    root.querySelectorAll(".math").forEach((el) => {
      if (el.offsetParent === null || el.closest(".sidebar")) return;
      const mjx = el.querySelector("mjx-container");
      if (!mjx) return;
      const block = el.closest(blockSelector) || el.parentElement;
      if (!block) return;
      const style = getComputedStyle(block);
      const pad = (parseFloat(style.paddingLeft) || 0) + (parseFloat(style.paddingRight) || 0);
      const avail = block.clientWidth - pad;
      if (avail <= 0) return;
      const inner = mjx.querySelector("mjx-math") || mjx;
      const mathWidth = Math.ceil(inner.getBoundingClientRect().width);
      const overflow = mathWidth > avail - 2;
      el.classList.toggle("is-overflow", overflow);
      if (overflow) {
        el.setAttribute("tabindex", "0");
        bindScrollHint(el);
        syncScrollHint(el);
      } else {
        el.removeAttribute("tabindex");
        el.classList.remove("has-more-right");
      }
    });

    // Display formulas, tables, and integral cells: mark overflow state and scroll hint
    root.querySelectorAll(".display-math, .table-scroll, .integral-expr").forEach((el) => {
      if (el.offsetParent === null) return;
      const overflow = el.scrollWidth > el.clientWidth + 2;
      el.classList.toggle("is-overflow", overflow);
      if (overflow) {
        bindScrollHint(el);
        syncScrollHint(el);
      } else {
        el.classList.remove("has-more-right");
      }
    });
  }

  let resizeTimer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => updateMathOverflow(document), 120);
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
    if (open) requestAnimationFrame(() => updateMathOverflow(document));
  });
  solutions.forEach((solution) => {
    solution.addEventListener("toggle", () => {
      syncToggle();
      if (solution.open) requestAnimationFrame(() => updateMathOverflow(solution));
    });
  });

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
    requestAnimationFrame(() => {
      updateMathOverflow(solution || document);
      target.scrollIntoView({ block: "start" });
    });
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
        MathJax.startup.promise.then(() => {
          updateMathOverflow(document);
          revealAnchor();
          document.fonts?.ready.then(() => updateMathOverflow(document));
        });
      },
    },
  };
  const mathjs = document.createElement("script");
  mathjs.src = "../../../../vendor/mathjax/es5/tex-chtml.js";
  mathjs.async = true;
  document.head.append(mathjs);
})();
