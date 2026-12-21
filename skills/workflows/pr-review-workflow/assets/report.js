(() => {
  const viewer = document.querySelector("dialog.viewer");
  const shots = [...document.querySelectorAll("ol.checks a.shot")];
  if (!viewer || !shots.length || !viewer.showModal) return;
  const part = (name) => viewer.querySelector(`.viewer-${name}`);
  const [stage, missing, closer, check, criterion, observed, covered, steps, previous, next] = [
    "stage", "missing", "close", "check", "criterion", "observed", "covered", "steps", "previous", "next",
  ].map(part);
  const fullSize = part("open").querySelector("a");
  const image = stage.insertBefore(document.createElement("img"), missing);
  image.alt = "";
  const home = () => (shots.length > 1 ? next : closer);
  let current = 0;
  let request = 0;
  let leaving = false;
  image.hidden = true;
  steps.hidden = shots.length < 2;

  const copy = (target, source) => target.replaceChildren(...(source ? source.cloneNode(true).childNodes : []));
  const setTall = (tall) => {
    stage.classList.toggle("tall", tall);
    if (tall) stage.tabIndex = 0;
    else {
      if (document.activeElement === stage) home().focus();
      stage.removeAttribute("tabindex");
    }
    stage.scrollTop = 0;
  };
  const load = (shot) => {
    const ticket = ++request;
    const loaded = new Image();
    loaded.onload = () => {
      if (ticket !== request) return;
      image.src = loaded.src;
      image.alt = shot.querySelector("img").alt;
      image.hidden = false;
      missing.hidden = true;
      setTall(loaded.naturalHeight > 2.5 * loaded.naturalWidth);
    };
    loaded.onerror = () => {
      if (ticket !== request) return;
      image.hidden = true;
      missing.hidden = false;
      missing.textContent = `Image not found: ${decodeURIComponent(shot.getAttribute("href").split("/").pop())}`;
      setTall(false);
    };
    loaded.src = shot.href;
  };
  const show = (index) => {
    current = (index + shots.length) % shots.length;
    const shot = shots[current];
    const entry = shot.closest("li");
    const result = entry.querySelector(".label");
    const name = `Check ${entry.id.replace("check-", "")}`;
    check.replaceChildren(...(result ? [`${name} · `, result.cloneNode(true)] : [name]));
    copy(criterion, entry.querySelector(".criterion"));
    copy(observed, entry.querySelector(".observed"));
    copy(covered, entry.querySelector(".covered"));
    covered.hidden = !entry.querySelector(".covered");
    fullSize.href = shot.href;
    load(shot);
  };

  shots.forEach((shot, index) => shot.addEventListener("click", (event) => {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    show(index);
    viewer.showModal();
    home().focus();
  }));
  previous.addEventListener("click", () => show(current - 1));
  next.addEventListener("click", () => show(current + 1));
  closer.addEventListener("click", () => viewer.close());
  viewer.addEventListener("click", (event) => {
    if (event.target === viewer) viewer.close();
    if (event.target.closest(".viewer-evidence a[href^='#']")) {
      leaving = true;
      viewer.close();
    }
  });
  viewer.addEventListener("keydown", (event) => {
    if (event.target.closest("pre")) return;
    if (event.key === "ArrowLeft") show(current - 1);
    if (event.key === "ArrowRight") show(current + 1);
    const vertical = event.key === "ArrowUp" || event.key === "ArrowDown";
    if (vertical && stage.classList.contains("tall") && !event.target.closest(".viewer-stage, .viewer-evidence")) {
      event.preventDefault();
      stage.scrollBy(0, event.key === "ArrowUp" ? -48 : 48);
    }
  });
  viewer.addEventListener("close", () => {
    if (!leaving) {
      shots[current].closest("li").scrollIntoView({ block: "nearest" });
      shots[current].focus({ preventScroll: true });
    }
    leaving = false;
  });
})();

(() => {
  const form = document.querySelector("form.editors");
  if (!form) return;
  const STORED = "pr-review.editors";
  const target = (href) => {
    const vscode = href.match(/^vscode:\/\/file(.+):(\d+)$/);
    if (vscode) return { path: decodeURIComponent(vscode[1]), line: vscode[2] };
    if (!href.startsWith("idea://open?")) return null;
    const query = new URLSearchParams(href.slice(href.indexOf("?") + 1));
    return query.get("file") ? { path: query.get("file"), line: query.get("line") || "1" } : null;
  };
  const urls = {
    vscode: ({ path, line }) => `vscode://file${encodeURI(path).replace(/[#?]/g, encodeURIComponent)}:${line}`,
    idea: ({ path, line }) => `idea://open?file=${encodeURIComponent(path)}&line=${line}`,
  };
  const links = [...document.querySelectorAll("a[href^='vscode://file'], a[href^='idea://open?']")]
    .map((anchor) => ({ anchor, to: target(anchor.getAttribute("href")) }))
    .filter((link) => link.to);
  const apply = () => links.forEach(({ anchor, to }) => {
    const editor = form.elements[to.path.endsWith(".java") ? "java" : "other"].value;
    anchor.href = urls[editor](to);
  });
  try {
    const stored = JSON.parse(localStorage.getItem(STORED) || "{}");
    ["java", "other"].forEach((name) => {
      if (stored[name] in urls) form.elements[name].value = stored[name];
    });
  } catch (error) { /* the defaults stand when storage is unavailable */ }
  form.addEventListener("change", () => {
    apply();
    try {
      localStorage.setItem(STORED, JSON.stringify({ java: form.elements.java.value, other: form.elements.other.value }));
    } catch (error) { /* the choice lasts for this page only */ }
  });
  form.addEventListener("submit", (event) => event.preventDefault());
  form.hidden = false;
  apply();
})();
