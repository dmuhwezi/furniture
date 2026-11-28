document.addEventListener("DOMContentLoaded", () => {
  const weekendDrop = document.querySelector("[data-weekend-drop]");
  const weekendDropClose = document.querySelector("[data-weekend-drop-close]");
  const weekendDropStorageKey = "modern-furniture-weekend-drop-dismissed";
  if (weekendDrop && weekendDropClose) {
    try {
      weekendDrop.hidden = sessionStorage.getItem(weekendDropStorageKey) === "true";
    } catch {
      // The announcement can still be dismissed for this page view.
    }
    weekendDropClose.addEventListener("click", () => {
      weekendDrop.hidden = true;
      try {
        sessionStorage.setItem(weekendDropStorageKey, "true");
      } catch {
        // The announcement remains dismissed until the page is reloaded.
      }
    });
  }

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

  document.querySelectorAll("[data-product-viewer]").forEach((container) => {
    const viewer = container.querySelector("[data-product-model]");
    if (!viewer) return;

    const getOrbit = () => {
      if (typeof viewer.getCameraOrbit !== "function") return null;
      const orbit = viewer.getCameraOrbit();
      return [orbit.theta, orbit.phi, orbit.radius].every(Number.isFinite)
        ? orbit
        : null;
    };

    container.querySelectorAll("[data-viewer-angle]").forEach((button) => {
      button.addEventListener("click", () => {
        const orbit = getOrbit();
        if (!orbit) return;
        const angles = {
          front: [0, 75],
          side: [90, 75],
          back: [180, 75],
          top: [0, 15],
        };
        const angle = angles[button.dataset.viewerAngle];
        if (!angle) return;
        viewer.cameraOrbit = `${angle[0]}deg ${angle[1]}deg ${orbit.radius}m`;
      });
    });

    container.querySelectorAll("[data-viewer-zoom]").forEach((button) => {
      button.addEventListener("click", () => {
        const orbit = getOrbit();
        if (!orbit) return;
        const factor = button.dataset.viewerZoom === "in" ? 0.8 : 1.25;
        viewer.cameraOrbit = `${orbit.theta}rad ${orbit.phi}rad ${Math.max(0.1, orbit.radius * factor)}m`;
      });
    });

    const resetButton = container.querySelector("[data-viewer-reset]");
    if (resetButton) {
      resetButton.addEventListener("click", () => {
        viewer.cameraOrbit = "auto auto auto";
        viewer.cameraTarget = "auto auto auto";
      });
    }

    const spinButton = container.querySelector("[data-viewer-spin]");
    if (spinButton) {
      spinButton.addEventListener("click", () => {
        const rotating = viewer.hasAttribute("auto-rotate");
        if (rotating) {
          viewer.removeAttribute("auto-rotate");
        } else {
          viewer.setAttribute("auto-rotate", "");
        }
        spinButton.setAttribute("aria-pressed", String(!rotating));
        spinButton.textContent = rotating ? "Start 360° spin" : "Pause spin";
      });
    }

    const finishControl = container.querySelector("[data-viewer-finish]");
    const variantSelect = container.querySelector("[data-viewer-variant]");
    if (finishControl && variantSelect) {
      const showVariants = () => {
        const variants = viewer.availableVariants || [];
        if (!variants.length) return;
        variantSelect.replaceChildren(
          new Option("Original finish", ""),
          ...variants.map((variant) => new Option(variant, variant)),
        );
        finishControl.hidden = false;
      };

      variantSelect.addEventListener("change", () => {
        viewer.variantName = variantSelect.value || null;
      });
      viewer.addEventListener("load", showVariants, { once: true });
      if (viewer.loaded) showVariants();
    }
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
