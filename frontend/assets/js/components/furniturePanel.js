/** furniturePanel.js — catalog side panel for adding furniture to the 3D room. */

const MAX_ROWS = 60;

/** Whether a product is in the shopper's preferred colour ("" = any colour).
 *  An exact match on the catalogue's colour bucket, as the backend filters. */
export function matchesColour(product, colour) {
  return !colour || product.color === colour;
}

/** ("" = any); only products of that colour are listed */
export function createFurniturePanel(
  root,
  {
    products,
    categories,
    category = "",
    onAdd,
    fitsSelectedZone,
    thumbUrl,
    getColor = () => "",
  },
) {
  root.innerHTML = `
    <div class="fpanel__filters">
      <label class="fpanel__field">
        <span>Category</span>
        <select class="fpanel__category">
          <option value="">All rooms</option>
          ${categories.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}
        </select>
      </label>
      <label class="fpanel__field">
        <span>Search</span>
        <input class="fpanel__search" type="search" placeholder="Sofa, oak, bed…" />
      </label>
      <label class="fpanel__check">
        <input class="fpanel__fits" type="checkbox" />
        <span>Only what fits the selected zone</span>
      </label>
    </div>
    <p class="fpanel__count" role="status"></p>
    <ul class="fpanel__list"></ul>`;

  const sel = root.querySelector(".fpanel__category");
  const search = root.querySelector(".fpanel__search");
  const fits = root.querySelector(".fpanel__fits");
  const list = root.querySelector(".fpanel__list");
  const count = root.querySelector(".fpanel__count");
  sel.value = categories.includes(category) ? category : "";

  const usable = products.filter(
    (p) => p.width_cm > 0 && p.depth_cm > 0 && p.height_cm > 0,
  );

  function render() {
    const q = search.value.trim().toLowerCase();
    const colour = getColor() || "";
    const rows = usable
      .filter((p) => !sel.value || p.category === sel.value)
      .filter((p) => matchesColour(p, colour))
      .filter(
        (p) =>
          !q ||
          `${p.name} ${p.subcategory} ${p.color || ""}`
            .toLowerCase()
            .includes(q),
      )
      .filter((p) => !fits.checked || fitsSelectedZone(p));
    count.textContent = rows.length
      ? `${rows.length} ${colour ? `${colour} ` : ""}product${rows.length === 1 ? "" : "s"}${rows.length > MAX_ROWS ? ` — showing ${MAX_ROWS}` : ""}`
      : colour
        ? `No ${colour} products match these filters. Choose “Any colour” to see other colours.`
        : "Nothing matches these filters.";
    list.innerHTML = rows
      .slice(0, MAX_ROWS)
      .map(
        (p) => `
      <li class="fpanel__item">
        <img src="${esc(thumbUrl(p))}" alt="" loading="lazy" />
        <div class="fpanel__meta">
          <strong>${esc(p.name)}</strong>
          <span>${dims(p)}</span>
          <span class="fpanel__price">Rs ${Math.round(p.price).toLocaleString("en-PK")}</span>
        </div>
        <button type="button" class="btn btn--outline btn--sm" data-add="${p.id}" aria-label="Add ${esc(p.name)} to the room">Add</button>
      </li>`,
      )
      .join("");
  }

  list.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-add]");
    if (!btn) return;
    const product = usable.find((p) => String(p.id) === btn.dataset.add);
    if (product) onAdd(product);
  });
  sel.addEventListener("change", render);
  search.addEventListener("input", render);
  fits.addEventListener("change", render);
  render();

  return {
    /** Re-run the filters, e.g. after a different zone is selected. */
    refresh: render,
    get category() {
      return sel.value;
    },
  };
}

function dims(p) {
  const m = (cm) => (cm / 100).toFixed(2);
  return `${m(p.width_cm)} × ${m(p.depth_cm)} × ${m(p.height_cm)} m`;
}

function esc(s) {
  return String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
