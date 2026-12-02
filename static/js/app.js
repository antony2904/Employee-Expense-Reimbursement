/* Interactive enhancements: KPI count-up, live monthly limit check, demo login fill, meters */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Animate KPI numbers smoothly
  document.querySelectorAll("[data-count-to]").forEach((el) => {
    const target = parseFloat(el.dataset.countTo || "0");
    const isCurrency = el.dataset.currency === "true";
    const duration = 550;
    const start = performance.now();

    const step = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = target * eased;
      el.textContent = isCurrency
        ? "$" + current.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
        : Math.round(current).toString();
      if (progress < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });

  // 2. Animate progress meters to their target width
  requestAnimationFrame(() => {
    document.querySelectorAll(".meter-fill[data-percent]").forEach((bar) => {
      const pct = Math.min(100, Math.max(0, parseFloat(bar.dataset.percent || "0")));
      bar.style.width = `${pct}%`;
    });
  });

  // 3. Dismissible flash alerts
  document.querySelectorAll(".alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alert = btn.closest(".alert");
      if (alert) alert.remove();
    });
  });

  // 4. Demo account quick-fill buttons on Login page
  document.querySelectorAll("[data-demo-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idInput = document.getElementById("identifier");
      const pwdInput = document.getElementById("password");
      if (idInput && pwdInput) {
        idInput.value = btn.dataset.demoId;
        pwdInput.value = btn.dataset.demoPassword || "password123";
        idInput.focus();
      }
    });
  });

  // 5. Live Monthly Category Limit checker on New/Edit Claim form
  const claimForm = document.getElementById("claim-form");
  const limitBanner = document.getElementById("limit-warning-banner");
  if (claimForm && limitBanner) {
    const categoryEl = claimForm.querySelector('[name="category"]');
    const dateEl = claimForm.querySelector('[name="expense_date"]');
    const amountEl = claimForm.querySelector('[name="amount"]');
    const excludeId = claimForm.dataset.claimId || null;

    const checkLimit = async () => {
      const category = categoryEl?.value || "";
      const expense_date = dateEl?.value || "";
      const amount = parseFloat(amountEl?.value || "0");
      if (!category || !expense_date || !(amount > 0)) {
        limitBanner.style.display = "none";
        return;
      }
      try {
        const res = await fetch("/api/claims/limit-check", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ category, expense_date, amount, exclude_claim_id: excludeId }),
        });
        if (!res.ok) return;
        const data = await res.json();
        if (data.has_limit && data.exceeded) {
          limitBanner.style.display = "flex";
          limitBanner.innerHTML = `
            <div>
              <strong>Monthly Limit Warning (${data.month} · ${category}):</strong>
              Existing spend $${data.existing_spend.toFixed(2)} + this claim ($${amount.toFixed(2)})
              = <strong>$${data.projected_spend.toFixed(2)}</strong>, exceeding the
              $${data.monthly_limit.toFixed(2)} monthly limit by $${data.excess_amount.toFixed(2)}.
              You may still submit, and managers will see this warning.
            </div>
          `;
        } else {
          limitBanner.style.display = "none";
        }
      } catch (_err) {
        // Non-blocking preview check
      }
    };

    [categoryEl, dateEl, amountEl].forEach((el) => {
      if (el) el.addEventListener("input", checkLimit);
      if (el) el.addEventListener("change", checkLimit);
    });
    checkLimit();
  }
});
