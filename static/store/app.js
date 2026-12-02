document.addEventListener("DOMContentLoaded", () => {
  const checkoutSummary = document.querySelector("[data-checkout-summary]");
  const checkoutForm = document.querySelector("[data-checkout-form]");
  if (checkoutSummary && checkoutForm) {
    const deliverySelect = checkoutForm.querySelector("#id_delivery_option");
    const zoneSelect = checkoutForm.querySelector("#id_delivery_zone");
    const accessCheckbox = checkoutForm.querySelector("#id_difficult_access");
    const installationLine = checkoutSummary.querySelector(
      "[data-checkout-installation-line]",
    );
    const packagingLine = checkoutSummary.querySelector(
      "[data-checkout-packaging-line]",
    );
    const deliveryLabel = checkoutSummary.querySelector("[data-checkout-delivery]");
    const installationLabel = checkoutSummary.querySelector(
      "[data-checkout-installation]",
    );
    const packagingLabel = checkoutSummary.querySelector(
      "[data-checkout-packaging]",
    );
    const promotionLine = checkoutSummary.querySelector(
      "[data-checkout-promotion-line]",
    );
    const loyaltyLine = checkoutSummary.querySelector(
      "[data-checkout-loyalty-line]",
    );
    const installationAmount = BigInt(
      checkoutSummary.dataset.installationFee || "0",
    );
    const packagingAmount = BigInt(
      checkoutSummary.dataset.packagingFee || "0",
    );
    const baseTotal = BigInt(checkoutForm.dataset.baseTotal || "0");
    const promotionAmount = BigInt(
      checkoutForm.dataset.promotionDiscount || "0",
    );
    const pointsInput = checkoutForm.querySelector("#id_points_to_redeem");
    const zoneFeesElement = document.querySelector("#checkout-zone-fees");
    const zoneFees = zoneFeesElement
      ? JSON.parse(zoneFeesElement.textContent || "{}")
      : {};
    const zonePricing = checkoutSummary.dataset.zonePricing === "true";
    const formatUgx = (amount) => new Intl.NumberFormat("en-US").format(amount);
    const updateCheckoutTotal = () => {
      const option = deliverySelect?.value;
      const includesInstallation = [
        "delivery_installation",
        "delivery_installation_packaging",
      ].includes(option);
      const includesPackaging =
        option === "delivery_installation_packaging";
      if (installationLine) installationLine.hidden = !includesInstallation;
      if (packagingLine) packagingLine.hidden = !includesPackaging;

      const selectedZoneFees = zoneFees[zoneSelect?.value];
      let deliveryAmount = BigInt(checkoutSummary.dataset.deliveryFee || "0");
      if (zonePricing) {
        deliveryAmount = selectedZoneFees
          ? BigInt(
              accessCheckbox?.checked
                ? selectedZoneFees.difficult
                : selectedZoneFees.standard,
            )
          : BigInt(0);
      }
      const requestedPoints = /^\d+$/.test(pointsInput?.value || "")
        ? BigInt(pointsInput.value)
        : BigInt(0);
      const loyaltyAmount =
        requestedPoints > baseTotal - promotionAmount
          ? baseTotal - promotionAmount
          : requestedPoints;
      const total =
        baseTotal +
        deliveryAmount +
        (includesInstallation ? installationAmount : BigInt(0)) +
        (includesPackaging ? packagingAmount : BigInt(0)) -
        promotionAmount -
        loyaltyAmount;
      if (deliveryLabel) {
        deliveryLabel.textContent = `UGX ${formatUgx(deliveryAmount)}`;
      }
      if (installationLabel) {
        installationLabel.textContent = `UGX ${formatUgx(installationAmount)}`;
      }
      if (packagingLabel) {
        packagingLabel.textContent = `UGX ${formatUgx(packagingAmount)}`;
      }
      if (promotionLine) promotionLine.classList.toggle("d-none", !promotionAmount);
      if (loyaltyLine) {
        loyaltyLine.classList.toggle("d-none", !loyaltyAmount);
        const label = loyaltyLine.querySelector("[data-checkout-loyalty]");
        if (label) label.textContent = `- UGX ${formatUgx(loyaltyAmount)}`;
      }
      const totalElement = checkoutSummary.querySelector("[data-checkout-total]");
      if (totalElement) totalElement.textContent = `UGX ${formatUgx(total)}`;
    };
    deliverySelect?.addEventListener("change", updateCheckoutTotal);
    zoneSelect?.addEventListener("change", updateCheckoutTotal);
    accessCheckbox?.addEventListener("change", updateCheckoutTotal);
    pointsInput?.addEventListener("input", updateCheckoutTotal);
    updateCheckoutTotal();
  }

  const compareButtons = [...document.querySelectorAll("[data-compare-toggle]")];
  const compareBar = document.querySelector("[data-compare-bar]");
  const compareStorageKey = "modern-furniture-compare";
  let compareIds = [];
  try {
    const saved = JSON.parse(localStorage.getItem(compareStorageKey) || "[]");
    if (Array.isArray(saved)) {
      compareIds = [
        ...new Set(
          saved
            .map((id) => String(id))
            .filter((id) => /^\d+$/.test(id)),
        ),
      ].slice(0, 3);
    }
  } catch {
    compareIds = [];
  }

  const saveCompareIds = () => {
    try {
      localStorage.setItem(compareStorageKey, JSON.stringify(compareIds));
    } catch {
      // Product comparison remains available for the current page view.
    }
  };
  const compareUrl = () => {
    const link = compareBar?.querySelector("[data-compare-link]");
    if (!link) return "";
    const url = new URL(link.href, window.location.origin);
    url.searchParams.set("products", compareIds.join(","));
    return url.toString();
  };
  const updateCompareUi = () => {
    compareButtons.forEach((button) => {
      const selected = compareIds.includes(button.dataset.compareToggle);
      button.setAttribute("aria-pressed", String(selected));
      button.textContent = selected
        ? "Remove from compare"
        : compareIds.length >= 3
          ? "Compare list full"
          : "Add to compare";
      button.disabled = !selected && compareIds.length >= 3;
    });
    if (!compareBar) return;
    compareBar.hidden = compareIds.length < 2;
    const count = compareBar.querySelector("[data-compare-count]");
    const link = compareBar.querySelector("[data-compare-link]");
    if (count) count.textContent = `${compareIds.length} products selected`;
    if (link) link.href = compareUrl();
  };

  compareButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const productId = button.dataset.compareToggle;
      if (compareIds.includes(productId)) {
        compareIds = compareIds.filter((id) => id !== productId);
      } else if (compareIds.length < 3) {
        compareIds = [...compareIds, productId];
      }
      saveCompareIds();
      updateCompareUi();
    });
  });
  document.querySelector("[data-compare-clear]")?.addEventListener("click", () => {
    compareIds = [];
    saveCompareIds();
    updateCompareUi();
    if (document.querySelector("[data-compare-page]")) {
      window.location.assign("/");
    }
  });
  document.querySelectorAll("[data-compare-remove]").forEach((button) => {
    button.addEventListener("click", () => {
      compareIds = compareIds.filter((id) => id !== button.dataset.compareRemove);
      saveCompareIds();
      if (!compareIds.length) {
        window.location.assign("/");
        return;
      }
      const destination = compareUrl();
      if (destination) window.location.assign(destination);
    });
  });
  updateCompareUi();

  const revealTargets = document.querySelectorAll(
    ".feature-section, .offer-band, .collection-section, .search-results-heading, .page-heading, .detail-layout, .cart-layout, .checkout-layout, .confirmation, .empty-state, .messages, .product-grid > *",
  );
  if ("IntersectionObserver" in window) {
    const revealObserver = new IntersectionObserver(
      (entries, observer) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        });
      },
      { threshold: 0.1, rootMargin: "0px 0px -40px 0px" },
    );
    revealTargets.forEach((target) => {
      target.classList.add("scroll-reveal");
      revealObserver.observe(target);
    });
  }

  const cartRows = [...document.querySelectorAll("[data-cart-item]")];
  if (cartRows.length) {
    const subtotal = document.querySelector("[data-cart-subtotal]");
    const cartStatus = document.querySelector("[data-cart-status]");
    const checkoutLink = document.querySelector("[data-cart-checkout]");
    const cartCount = document.querySelector("[data-cart-count]");
    const formatUgx = (amount) =>
      new Intl.NumberFormat("en-US").format(BigInt(amount));
    const getQuantity = (input) => {
      if (!/^\d+$/.test(input.value)) return null;
      const quantity = Number(input.value);
      const max = Number(input.max);
      return Number.isSafeInteger(quantity) &&
        quantity >= 1 &&
        (!input.max || quantity <= max)
        ? quantity
        : null;
    };
    const updateDisplayedTotals = () => {
      let total = BigInt(subtotal?.dataset.fixedTotal || "0");
      cartRows.forEach((row) => {
        const input = row.querySelector("[data-cart-quantity]");
        const quantity = getQuantity(input) || Number(input.dataset.savedQuantity);
        const lineTotal = BigInt(row.dataset.unitPrice) * BigInt(quantity);
        row.querySelector("[data-cart-line-total]").textContent =
          `UGX ${formatUgx(lineTotal)}`;
        total += lineTotal;
      });
      if (subtotal) subtotal.textContent = `UGX ${formatUgx(total)}`;
    };

    let cartSaveQueue = Promise.resolve();
    const saveQuantity = (row, input) => {
      const form = input.closest("form");
      const save = cartSaveQueue.then(async () => {
        const quantity = getQuantity(input);
        if (!quantity) {
          if (cartStatus) {
            cartStatus.textContent = "Enter a quantity within the available stock.";
            cartStatus.classList.add("cart-update-error");
          }
          input.value = input.dataset.savedQuantity;
          updateDisplayedTotals();
          return false;
        }
        if (String(quantity) === input.dataset.savedQuantity) return true;

        if (cartStatus) {
          cartStatus.textContent = "Updating your cart…";
          cartStatus.classList.remove("cart-update-error");
        }
        try {
          const response = await fetch(form.action, {
            method: "POST",
            body: new FormData(form),
            headers: { "X-Requested-With": "XMLHttpRequest" },
          });
          let result;
          try {
            result = await response.json();
          } catch {
            throw new Error("Could not read the cart update. Please try again.");
          }
          if (!response.ok) {
            throw new Error(result.error || "Could not update your cart.");
          }
          if (result.removed) {
            window.location.reload();
            return true;
          }

          input.dataset.savedQuantity = String(result.quantity);
          input.value = String(result.quantity);
          row.querySelector("[data-cart-line-total]").textContent =
            `UGX ${formatUgx(result.line_total)}`;
          if (subtotal) {
            subtotal.textContent = `UGX ${formatUgx(result.cart_total)}`;
          }
          if (cartCount) cartCount.textContent = String(result.cart_count);
          if (cartStatus) cartStatus.textContent = "Cart updated.";
          updateDisplayedTotals();
          return true;
        } catch (error) {
          input.value = input.dataset.savedQuantity;
          updateDisplayedTotals();
          if (cartStatus) {
            cartStatus.textContent = error.message;
            cartStatus.classList.add("cart-update-error");
          }
          return false;
        }
      });
      cartSaveQueue = save.then(() => undefined);
      return save;
    };

    cartRows.forEach((row) => {
      const input = row.querySelector("[data-cart-quantity]");
      const form = input.closest("form");
      input.addEventListener("input", updateDisplayedTotals);
      input.addEventListener("change", () => {
        saveQuantity(row, input);
      });
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        saveQuantity(row, input);
      });
    });

    if (checkoutLink) {
      checkoutLink.addEventListener("click", async (event) => {
        const hasUnsavedChanges = cartRows.some((row) => {
          const input = row.querySelector("[data-cart-quantity]");
          const quantity = getQuantity(input);
          return !quantity || String(quantity) !== input.dataset.savedQuantity;
        });
        if (!hasUnsavedChanges) return;

        event.preventDefault();
        checkoutLink.setAttribute("aria-disabled", "true");
        const saved = await Promise.all(
          cartRows.map((row) =>
            saveQuantity(row, row.querySelector("[data-cart-quantity]")),
          ),
        );
        if (saved.every(Boolean)) {
          window.location.assign(checkoutLink.href);
        } else {
          checkoutLink.removeAttribute("aria-disabled");
        }
      });
    }
  }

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

  document.querySelectorAll("[data-product-gallery]").forEach((gallery) => {
    const mainImage = gallery.querySelector("[data-gallery-main]");
    const model = gallery.querySelector("[data-product-model]");
    const modelButton = gallery.querySelector("[data-gallery-model]");
    if (!mainImage && !model) return;

    const setActiveThumbnail = (selectedButton) => {
      gallery.querySelectorAll("[data-gallery-image], [data-gallery-model]").forEach((button) => {
        const active = button === selectedButton;
        button.classList.toggle("is-active", active);
        button.setAttribute("aria-pressed", String(active));
      });
    };

    gallery.querySelectorAll("[data-gallery-image]").forEach((button) => {
      button.addEventListener("click", () => {
        if (!mainImage) return;
        mainImage.src = button.dataset.galleryImage;
        mainImage.alt = button.dataset.galleryAlt || "";
        mainImage.hidden = false;
        if (model) model.hidden = true;
        setActiveThumbnail(button);
      });
    });

    if (model && modelButton) {
      modelButton.addEventListener("click", () => {
        if (mainImage) mainImage.hidden = true;
        model.hidden = false;
        setActiveThumbnail(modelButton);
      });
    }
  });

  document.querySelectorAll("[data-custom-select]").forEach((select) => {
    const wrapper = select
      .closest(".customization-field")
      ?.querySelector("[data-custom-wrap]");
    const input = wrapper?.querySelector("input");
    if (!wrapper || !input) return;
    const updateCustomField = () => {
      const needsCustomValue = select.value === "__custom__";
      wrapper.hidden = !needsCustomValue;
      input.disabled = !needsCustomValue;
      input.required = needsCustomValue;
    };
    select.addEventListener("change", updateCustomField);
    updateCustomField();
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
