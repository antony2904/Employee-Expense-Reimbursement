/* Interactive frontend enhancements:
   - Theme toggle (light/dark persisted in localStorage)
   - KPI count-up animations
   - Animated SVG donut charts & horizontal bar charts
   - Drag-and-drop receipt upload dropzone
   - Instant table search & status chip filtering
   - Live monthly category limit checker
*/

(function initStoredTheme() {
  const saved = localStorage.getItem("expenseflow_theme");
  if (saved === "dark" || saved === "light") {
    document.documentElement.setAttribute("data-theme", saved);
  }
})();

document.addEventListener("DOMContentLoaded", () => {
  // 1. Theme Toggle
  const themeBtn = document.getElementById("theme-toggle-btn");
  const syncThemeLabel = () => {
    if (!themeBtn) return;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    themeBtn.textContent = isDark ? "Light Mode" : "Dark Mode";
  };
  syncThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      const next = isDark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("expenseflow_theme", next);
      syncThemeLabel();
    });
  }

  // 2. Animate KPI numbers smoothly
  document.querySelectorAll("[data-count-to]").forEach((el) => {
    const target = parseFloat(el.dataset.countTo || "0");
    const isCurrency = el.dataset.currency === "true";
    const duration = 600;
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

  // 3. Animate progress meters & horizontal bars
  requestAnimationFrame(() => {
    document.querySelectorAll(".meter-fill[data-percent], .hbar-fill[data-percent]").forEach((bar) => {
      const pct = Math.min(100, Math.max(0, parseFloat(bar.dataset.percent || "0")));
      bar.style.width = `${pct}%`;
    });
  });

  // 4. Interactive SVG Donut Charts
  document.querySelectorAll("[data-donut-chart]").forEach((container) => {
    let series = [];
    try {
      series = JSON.parse(container.dataset.donutChart || "[]");
    } catch (_err) {
      series = [];
    }

    const svg = container.querySelector(".donut-svg");
    const centerValue = container.querySelector(".donut-center-value");
    const centerLabel = container.querySelector(".donut-center-label");
    const legendEl = container.querySelector(".chart-legend");
    if (!svg || !legendEl) return;

    const total = series.reduce((acc, s) => acc + (Number(s.amount) || 0), 0);
    const radius = 64;
    const circumference = 2 * Math.PI * radius;
    const defaultTotalText = `$${total.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

    if (centerValue) centerValue.textContent = defaultTotalText;
    if (centerLabel) centerLabel.textContent = "Total Amount";

    if (total <= 0) {
      svg.innerHTML = `<circle cx="85" cy="85" r="${radius}" fill="none" stroke="var(--border)" stroke-width="20" />`;
      return;
    }

    let offset = 0;
    svg.innerHTML = "";
    legendEl.innerHTML = "";

    series.forEach((item) => {
      const amt = Number(item.amount) || 0;
      const pct = amt / total;
      const dash = pct * circumference;

      if (amt > 0) {
        const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        circle.setAttribute("cx", "85");
        circle.setAttribute("cy", "85");
        circle.setAttribute("r", String(radius));
        circle.setAttribute("fill", "none");
        circle.setAttribute("stroke", item.color);
        circle.setAttribute("stroke-width", "20");
        circle.setAttribute("stroke-dasharray", `${dash} ${circumference}`);
        circle.setAttribute("stroke-dashoffset", String(circumference));
        circle.classList.add("donut-segment");

        const targetOffset = -offset;
        requestAnimationFrame(() => {
          circle.setAttribute("stroke-dashoffset", String(targetOffset));
        });

        circle.addEventListener("mouseenter", () => {
          if (centerValue) centerValue.textContent = `$${amt.toFixed(2)}`;
          if (centerLabel) centerLabel.textContent = `${item.label} (${item.count})`;
        });
        circle.addEventListener("mouseleave", () => {
          if (centerValue) centerValue.textContent = defaultTotalText;
          if (centerLabel) centerLabel.textContent = "Total Amount";
        });

        svg.appendChild(circle);
        offset += dash;
      }

      const row = document.createElement("div");
      row.className = "legend-item";
      row.innerHTML = `
        <span class="legend-left">
          <span class="legend-dot" style="background:${item.color}"></span>
          <span>${item.label} <span class="field-hint">(${item.count})</span></span>
        </span>
        <strong>$${amt.toFixed(2)}</strong>
      `;
      legendEl.appendChild(row);
    });
  });

  // 5. Dismissible flash alerts
  document.querySelectorAll(".alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alert = btn.closest(".alert");
      if (alert) alert.remove();
    });
  });

  // 6. Demo account quick-fill buttons on Login page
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

  // 7. Drag-and-Drop Receipt Dropzone
  const dropzone = document.getElementById("receipt-dropzone");
  const fileInput = document.getElementById("receipt_file");
  const filePill = document.getElementById("dropzone-file-pill");
  const fileNameEl = document.getElementById("dropzone-file-name");
  const clearFileBtn = document.getElementById("dropzone-clear-btn");

  if (dropzone && fileInput) {
    const showSelectedFile = (file) => {
      if (!file || !filePill || !fileNameEl) return;
      const kb = Math.max(1, Math.round(file.size / 1024));
      fileNameEl.textContent = `${file.name} (${kb} KB)`;
      filePill.classList.add("visible");
    };

    ["dragenter", "dragover"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
    });

    ["dragleave", "drop"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.remove("dragover");
      });
    });

    dropzone.addEventListener("drop", (e) => {
      const files = e.dataTransfer?.files;
      if (files && files.length > 0) {
        try {
          const dt = new DataTransfer();
          dt.items.add(files[0]);
          fileInput.files = dt.files;
        } catch (_err) {
          // Fallback if DataTransfer constructor is restricted
        }
        showSelectedFile(files[0]);
      }
    });

    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files.length > 0) {
        showSelectedFile(fileInput.files[0]);
      }
    });

    if (clearFileBtn) {
      clearFileBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        fileInput.value = "";
        if (filePill) filePill.classList.remove("visible");
      });
    }
  }

  // 8. Instant Search & Status Chip Table Filter (Dashboard)
  const claimsTable = document.getElementById("my-claims-table");
  const searchInput = document.getElementById("my-claims-search");
  const statusChips = document.querySelectorAll("[data-status-filter]");
  if (claimsTable) {
    let activeStatus = "ALL";
    const applyTableFilter = () => {
      const q = (searchInput?.value || "").trim().toLowerCase();
      claimsTable.querySelectorAll("tbody tr[data-status]").forEach((row) => {
        const rowStatus = row.dataset.status || "";
        const text = row.textContent?.toLowerCase() || "";
        const statusOk = activeStatus === "ALL" || rowStatus === activeStatus;
        const searchOk = !q || text.includes(q);
        row.style.display = statusOk && searchOk ? "" : "none";
      });
    };

    if (searchInput) {
      searchInput.addEventListener("input", applyTableFilter);
    }
    statusChips.forEach((chip) => {
      chip.addEventListener("click", () => {
        statusChips.forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        activeStatus = chip.dataset.statusFilter || "ALL";
        applyTableFilter();
      });
    });
  }

  // 9. Live Monthly Category Limit checker on New/Edit Claim form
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
