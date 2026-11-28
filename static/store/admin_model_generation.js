document.addEventListener("DOMContentLoaded", () => {
  const generateButton = document.querySelector('[name="_generate_3d_model"]');
  if (generateButton) {
    generateButton.addEventListener("click", (event) => {
      const confirmed = window.confirm(
        "This sends the reference images to Meshy and may use paid credits. Generate the 3D model?",
      );
      if (!confirmed) event.preventDefault();
    });
  }

  const statusPanel = document.querySelector("#model-generation-status");
  if (!statusPanel) return;

  const progressText = statusPanel.querySelector("[data-generation-progress]");
  const errorText = statusPanel.querySelector("[data-generation-error]");
  const csrfToken = document.querySelector('[name="csrfmiddlewaretoken"]')?.value;
  const poll = async () => {
    try {
      const response = await fetch(statusPanel.dataset.statusUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          "X-CSRFToken": csrfToken,
        },
      });
      if (response.redirected) {
        progressText.textContent = "Sign in again to continue checking generation.";
        return;
      }
      const result = await response.json();
      if (!response.ok) {
        progressText.textContent = "Could not check generation status.";
        errorText.textContent = result.error || "Refresh this page to try again.";
        return;
      }

      statusPanel.dataset.status = result.status;
      progressText.textContent =
        result.status === "IN_PROGRESS"
          ? `${result.status} - ${result.progress}%`
          : result.status;
      errorText.textContent = result.error || "";

      if (result.status === "SUCCEEDED") {
        window.location.reload();
        return;
      }
      if (result.status === "FAILED") return;

      window.setTimeout(poll, Math.max(1, result.retry_after || 5) * 1000);
    } catch {
      progressText.textContent = "Could not check status; retrying.";
      window.setTimeout(poll, 10000);
    }
  };

  if (["PENDING", "IN_PROGRESS"].includes(statusPanel.dataset.status)) {
    poll();
  }
});
