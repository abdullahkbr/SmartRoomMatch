export function initTestimonialSlider(selector = "#testi-slider", opts = {}) {
  const root =
    typeof selector === "string" ? document.querySelector(selector) : selector;
  if (!root) return;

  const track = root.querySelector(".testi-slider__track");
  const slides = Array.from(root.querySelectorAll(".testi-slider__slide"));
  if (!track || slides.length < 2) return;

  const interval = opts.interval ?? 6000;
  let current = 0;
  let timer = null;

  let dotsWrap = root.querySelector(".carousel-dots");
  if (!dotsWrap) {
    dotsWrap = document.createElement("div");
    dotsWrap.className = "carousel-dots";
    root.appendChild(dotsWrap);
  }
  dotsWrap.innerHTML = slides
    .map(
      (_, i) =>
        `<button class="carousel-dot${i === 0 ? " active" : ""}" type="button" aria-label="Show testimonial ${i + 1}"></button>`,
    )
    .join("");
  const dots = Array.from(dotsWrap.children);
  dots.forEach((dot, i) => dot.addEventListener("click", () => goTo(i)));

  function render() {
    track.style.transform = `translateX(-${current * 100}%)`;
    dots.forEach((d, i) => d.classList.toggle("active", i === current));
  }
  function goTo(i) {
    current = (i + slides.length) % slides.length;
    render();
    restart();
  }
  function next() {
    goTo(current + 1);
  }

  function restart() {
    if (timer) clearInterval(timer);
    timer = setInterval(next, interval);
  }

  root.addEventListener("mouseenter", () => timer && clearInterval(timer));
  root.addEventListener("mouseleave", restart);

  render();
  restart();
}
