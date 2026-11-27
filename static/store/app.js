document.addEventListener("DOMContentLoaded", () => {
  const favoriteButtons = document.querySelectorAll("[data-favorite]");
  const favoriteStorageKey = "modern-furniture-favorites";
  let favorites = [];

  try {
    favorites = JSON.parse(localStorage.getItem(favoriteStorageKey) || "[]");
    if (!Array.isArray(favorites)) favorites = [];
  } catch {
    favorites = [];
  }

  favoriteButtons.forEach((button) => {
    const productId = button.dataset.favorite;
    const favorite = favorites.includes(productId);
    button.setAttribute("aria-pressed", String(favorite));
    button.setAttribute(
      "aria-label",
      `${favorite ? "Remove" : "Add"} ${button.getAttribute("aria-label").replace(/^(Add|Remove) /, "")}`,
    );

    button.addEventListener("click", () => {
      favorites = favorites.includes(productId)
        ? favorites.filter((id) => id !== productId)
        : [...favorites, productId];
      try {
        localStorage.setItem(favoriteStorageKey, JSON.stringify(favorites));
      } catch {
        // Favorites still work for this page view if browser storage is unavailable.
      }
      const pressed = favorites.includes(productId);
      button.setAttribute("aria-pressed", String(pressed));
      button.setAttribute(
        "aria-label",
        `${pressed ? "Remove" : "Add"} ${button.getAttribute("aria-label").replace(/^(Add|Remove) /, "")}`,
      );
    });
  });

  const search = document.querySelector("#furniture-search");
  const categorySelect = document.querySelector("#category-search");
  const productCards = [...document.querySelectorAll("[data-product-card]")];
  const emptyMessage = document.querySelector("#live-search-empty");
  if ((search || categorySelect) && productCards.length) {
    const filterProducts = () => {
      const term = search ? search.value.trim().toLocaleLowerCase() : "";
      const category = categorySelect ? categorySelect.value : "";
      let visibleCount = 0;
      productCards.forEach((card) => {
        const matchesText =
          !term || card.dataset.searchText.toLocaleLowerCase().includes(term);
        const matchesCategory = !category || card.dataset.category === category;
        const matches = matchesText && matchesCategory;
        card.classList.toggle("d-none", !matches);
        if (matches) visibleCount += 1;
      });
      if (emptyMessage) emptyMessage.classList.toggle("d-none", visibleCount > 0);
    };
    if (search) search.addEventListener("input", filterProducts);
    if (categorySelect) categorySelect.addEventListener("change", filterProducts);
  }
});
