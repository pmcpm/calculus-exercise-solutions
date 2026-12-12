const canvas = document.querySelector("#pdf-page");
const stage = document.querySelector("#pdf-stage");
const status = document.querySelector("#pdf-status");
const pageInput = document.querySelector("#page-number");
const previous = document.querySelector("#prev-page");
const next = document.querySelector("#next-page");
const zoomIn = document.querySelector("#zoom-in");
const zoomOut = document.querySelector("#zoom-out");
const count = document.querySelector("#page-count");

let pdf;
let pageNumber = 1;
let zoom = 1;
let request = 0;
let currentRender;
const library = new URL("./vendor/pdfjs", import.meta.url).href;

function reportFailure() {
  status.hidden = false;
  status.textContent = "页面渲染失败，请用上方链接在浏览器中直接打开 PDF。";
}

async function render() {
  if (!pdf) return;
  const event = ++request;
  currentRender?.cancel();
  previous.disabled = pageNumber <= 1;
  next.disabled = pageNumber >= pdf.numPages;
  zoomOut.disabled = zoom <= 0.75;
  zoomIn.disabled = zoom >= 3;
  pageInput.value = pageNumber;
  try {
    const page = await pdf.getPage(pageNumber);
    if (event !== request) return;
    const base = page.getViewport({ scale: 1 });
    const width = Math.min(1100, Math.max(200, stage.clientWidth - 24));
    const view = page.getViewport({ scale: (width / base.width) * zoom });
    const density = Math.min(window.devicePixelRatio || 1, 2, 2400 / view.width);
    const buffer = document.createElement("canvas");
    buffer.width = Math.round(view.width * density);
    buffer.height = Math.round(view.height * density);
    currentRender = page.render({
      canvasContext: buffer.getContext("2d"),
      viewport: view,
      transform: [density, 0, 0, density, 0, 0],
    });
    await currentRender.promise;
    if (event !== request) return;
    canvas.width = buffer.width;
    canvas.height = buffer.height;
    canvas.style.width = Math.round(view.width) + "px";
    canvas.style.height = Math.round(view.height) + "px";
    canvas.getContext("2d").drawImage(buffer, 0, 0);
    canvas.setAttribute("aria-label", "PDF 第 " + pageNumber + " 页");
    status.hidden = true;
    canvas.hidden = false;
  } catch (error) {
    if (error.name !== "RenderingCancelledException" && event === request) reportFailure();
  }
}

function go(target, updateHash = true) {
  if (!pdf) return;
  pageNumber = Math.min(pdf.numPages, Math.max(1, Math.floor(Number(target)) || 1));
  if (updateHash) window.history.replaceState(null, "", "#page=" + pageNumber);
  render();
}
function hashPage() {
  return new URLSearchParams(window.location.hash.slice(1)).get("page") || 1;
}

previous.addEventListener("click", () => go(pageNumber - 1));
next.addEventListener("click", () => go(pageNumber + 1));
pageInput.addEventListener("change", () => go(pageInput.value));
zoomIn.addEventListener("click", () => { zoom = Math.min(3, zoom + 0.25); render(); });
zoomOut.addEventListener("click", () => { zoom = Math.max(0.75, zoom - 0.25); render(); });
window.addEventListener("hashchange", () => go(hashPage(), false));
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(render, 125);
});

try {
  const pdfjs = await import(library + "/build/pdf.js");
  pdfjs.GlobalWorkerOptions.workerSrc = library + "/build/pdf.worker.js";
  pdf = await pdfjs.getDocument({
    url: "calculus-exercises-a4.pdf",
    cMapUrl: library + "/cmaps/",
    cMapPacked: true,
    standardFontDataUrl: library + "/standard_fonts/",
    wasmUrl: library + "/wasm/",
  }).promise;
  count.textContent = "共 " + pdf.numPages + " 页";
  pageInput.max = pdf.numPages;
  pageInput.disabled = false;
  go(hashPage(), false);
} catch {
  reportFailure();
}
