// YouTube грузится только по клику: страница с десятком роликов остаётся лёгкой.
document.addEventListener("click", (e) => {
  const fig = e.target.closest(".media.yt");
  if (!fig || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  const id = fig.dataset.id;
  const frame = document.createElement("iframe");
  frame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&rel=0`;
  frame.allow = "accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture; fullscreen";
  frame.allowFullscreen = true;
  frame.title = "Видео";
  fig.classList.add("video");
  fig.replaceChildren(frame);
});

// Картинка с сайта-источника не открылась — убираем пустую рамку.
document.querySelectorAll(".media.img img").forEach((img) => {
  const drop = () => img.closest("figure")?.remove();
  if (img.complete && img.naturalWidth === 0) drop();
  else img.addEventListener("error", drop, { once: true });
});
