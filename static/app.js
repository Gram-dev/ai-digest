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

// Кнопка «Копировать» у примеров запросов.
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".copy");
  if (!btn) return;
  const code = btn.closest(".code")?.querySelector("code")?.textContent || "";
  try {
    await navigator.clipboard.writeText(code);
    btn.textContent = "Скопировано";
  } catch {
    btn.textContent = "Выделите и скопируйте";
  }
  setTimeout(() => (btn.textContent = "Копировать"), 1800);
});

// Поиск по базе знаний.
const kbInput = document.getElementById("kb-q");
if (kbInput) {
  const items = [...document.querySelectorAll(".kb-item")];
  const groups = [...document.querySelectorAll(".kb-group")];
  const empty = document.querySelector(".kb-empty");
  kbInput.addEventListener("input", () => {
    const q = kbInput.value.trim().toLowerCase();
    let shown = 0;
    for (const it of items) {
      const hit = !q || it.textContent.toLowerCase().includes(q);
      it.hidden = !hit;
      if (hit) shown++;
      if (q && hit && it.tagName === "DETAILS") it.open = true;
    }
    for (const g of groups) g.hidden = ![...g.querySelectorAll(".kb-item")].some((i) => !i.hidden);
    if (empty) empty.hidden = shown > 0;
  });
}
