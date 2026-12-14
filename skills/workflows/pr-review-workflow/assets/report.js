(() => {
  const viewer = document.querySelector("dialog.viewer");
  const shots = [...document.querySelectorAll(".carousel a.shot")];
  if (!viewer || !shots.length || !viewer.showModal) return;
  const caption = viewer.querySelector(".viewer-caption");
  const image = viewer.insertBefore(document.createElement("img"), caption);
  const count = viewer.querySelector(".viewer-count");
  let current = 0;
  const show = (index) => {
    current = (index + shots.length) % shots.length;
    const shot = shots[current];
    image.src = shot.href;
    image.alt = shot.querySelector("img").alt;
    caption.textContent = shot.dataset.caption;
    count.textContent = `${current + 1} of ${shots.length}`;
  };
  shots.forEach((shot, index) => shot.addEventListener("click", (event) => {
    event.preventDefault();
    show(index);
    viewer.showModal();
  }));
  viewer.querySelector(".viewer-previous").addEventListener("click", () => show(current - 1));
  viewer.querySelector(".viewer-next").addEventListener("click", () => show(current + 1));
  viewer.querySelector(".viewer-close").addEventListener("click", () => viewer.close());
  viewer.addEventListener("click", (event) => { if (event.target === viewer) viewer.close(); });
  viewer.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") show(current - 1);
    if (event.key === "ArrowRight") show(current + 1);
  });
  viewer.addEventListener("close", () => shots[current].focus());
})();
