(function () {
  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function navigateSmooth(url) {
    window.location.assign(url);
  }

  function initThemeToggle() {
    const btn = document.getElementById("themeToggleBtn");
    if (!btn) return;
    btn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") ||
        (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        localStorage.setItem("monalisa_theme", next);
      } catch (e) {}
    });
  }

  function animateCounter(el, targetValue, options = {}) {
    if (!el) return;
    if (el._animFrame) {
      cancelAnimationFrame(el._animFrame);
      el._animFrame = null;
    }
    const { prefix = "", decimals = 0, duration = 2000 } = options;
    const startValue = parseFloat(el.dataset.currentValue || "0") || 0;
    const endValue = Number(targetValue) || 0;
    el.dataset.currentValue = String(endValue);

    if (Math.abs(endValue - startValue) < 0.001) {
      el.textContent = `${prefix}${endValue.toFixed(decimals)}`;
      return;
    }

    let startTime = null;
    function tick(now) {
      if (startTime === null) startTime = now;
      const elapsed = Math.max(0, now - startTime);
      const t = Math.max(0, Math.min(elapsed / duration, 1));
      const eased = 1 - Math.pow(1 - t, 4);
      const current = startValue + (endValue - startValue) * eased;
      el.textContent = `${prefix}${current.toFixed(decimals)}`;
      if (t < 1) {
        el._animFrame = requestAnimationFrame(tick);
      } else {
        el._animFrame = null;
        el.textContent = `${prefix}${endValue.toFixed(decimals)}`;
      }
    }
    el._animFrame = requestAnimationFrame(tick);
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      credentials: "same-origin",
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      let msg = "Request failed";
      if (typeof data.detail === "string") msg = data.detail;
      else if (Array.isArray(data.detail) && data.detail[0]?.msg) msg = data.detail[0].msg;
      throw new Error(msg);
    }
    return data;
  }

  function bindLogout() {
    const btn = document.getElementById("logoutBtn");
    if (!btn) return;
    btn.addEventListener("click", async () => {
      await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
      navigateSmooth("/login");
    });
  }

  function initLogin() {
    initThemeToggle();
    const form = document.getElementById("loginForm");
    const errBox = document.getElementById("loginError");
    if (!form) return;

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errBox.hidden = true;
      try {
        await apiFetch("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            email: form.email.value.trim(),
            password: form.password.value,
          }),
        });
        navigateSmooth("/dashboard");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });
  }

  function initRegister() {
    initThemeToggle();
    const form = document.getElementById("registerForm");
    const errBox = document.getElementById("registerError");
    const okBox = document.getElementById("registerSuccess");
    if (!form) return;

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errBox.hidden = true;
      if (okBox) okBox.hidden = true;
      try {
        const res = await apiFetch("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            full_name: form.full_name.value.trim(),
            email: form.email.value.trim(),
            password: form.password.value,
            invite_code: form.invite_code ? form.invite_code.value.trim() : "",
          }),
        });
        form.reset();
        if (okBox) {
          okBox.textContent = res.message || "Registration submitted! Please wait for Admin approval before signing in.";
          okBox.hidden = false;
        }
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });
  }

  function initAdminLogin() {
    initThemeToggle();
    const form = document.getElementById("adminLoginForm");
    const errBox = document.getElementById("adminLoginError");
    if (!form) return;

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errBox.hidden = true;
      try {
        await apiFetch("/api/admin/login", {
          method: "POST",
          body: JSON.stringify({
            email: form.email.value.trim(),
            password: form.password.value,
          }),
        });
        navigateSmooth("/admin");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });
  }

  function initAdminPanel() {
    initThemeToggle();
    bindLogout();
    const usersBody = document.getElementById("adminUsersBody");
    const historyBody = document.getElementById("adminHistoryBody");
    const searchInput = document.getElementById("adminHistorySearch");
    let allHistory = [];

    function renderUsers(users) {
      if (!users.length) {
        usersBody.innerHTML = '<tr><td colspan="8" class="muted center">No registered users yet.</td></tr>';
        return;
      }
      usersBody.innerHTML = users
        .map(
          (u) => `
          <tr>
            <td><strong>${esc(u.full_name)}</strong></td>
            <td>${esc(u.email)}</td>
            <td><span class="badge ${u.is_active ? "badge-paid" : "badge-partial"}">${u.is_active ? "Active" : "Pending / Disabled"}</span></td>
            <td class="num"><strong>${u.login_count}</strong></td>
            <td>${u.last_login ? esc(u.last_login) : "Never"}</td>
            <td>${esc(u.last_ip || "-")}</td>
            <td>${esc((u.created_at || "").slice(0, 10))}</td>
            <td class="actions-cell">
              ${
                u.is_active
                  ? `<button type="button" class="btn btn-danger-outline btn-xs toggle-user-btn" data-id="${u.id}" data-active="false">Disable</button>`
                  : `<button type="button" class="btn btn-primary btn-xs toggle-user-btn" data-id="${u.id}" data-active="true">Approve</button>`
              }
            </td>
          </tr>`
        )
        .join("");

      usersBody.querySelectorAll(".toggle-user-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await apiFetch(`/api/admin/users/${btn.dataset.id}/status`, {
            method: "PATCH",
            body: JSON.stringify({ is_active: btn.dataset.active === "true" }),
          });
          loadOverview();
        });
      });
    }

    function renderHistory(rows) {
      const q = (searchInput.value || "").trim().toLowerCase();
      const filtered = q
        ? rows.filter(
            (r) =>
              (r.actor_name || "").toLowerCase().includes(q) ||
              (r.actor_email || "").toLowerCase().includes(q) ||
              (r.action || "").toLowerCase().includes(q) ||
              (r.bill_number || "").toLowerCase().includes(q) ||
              (r.details || "").toLowerCase().includes(q)
          )
        : rows;

      if (!filtered.length) {
        historyBody.innerHTML = '<tr><td colspan="7" class="muted center">No activity records match.</td></tr>';
        return;
      }
      historyBody.innerHTML = filtered
        .map(
          (r) => `
          <tr>
            <td>${esc(r.created_at || "")}</td>
            <td><strong>${esc(r.actor_name)}</strong><div class="sub-text">${esc(r.actor_email)} (${esc(r.actor_role)})</div></td>
            <td><span class="badge badge-partial">${esc(r.category)}</span></td>
            <td>${esc(r.bill_number || "-")}</td>
            <td><strong>${esc(r.action)}</strong></td>
            <td>${esc(r.details)}</td>
            <td>${esc(r.ip_address || "-")}</td>
          </tr>`
        )
        .join("");
    }

    searchInput.addEventListener("input", () => renderHistory(allHistory));

    function loadOverview() {
      apiFetch("/api/admin/overview")
        .then((data) => {
          renderUsers(data.users || []);
          allHistory = data.history || [];
          renderHistory(allHistory);
        })
        .catch((err) => {
          usersBody.innerHTML = `<tr><td colspan="8" class="muted center">${esc(err.message)}</td></tr>`;
        });
    }
    loadOverview();
  }

  function initDashboard(currency) {
    initThemeToggle();
    bindLogout();
    const form = document.getElementById("billForm");
    const combosContainer = document.getElementById("combosContainer");
    const addComboBtn = document.getElementById("addComboBtn");
    const saveAndPrintBtn = document.getElementById("saveAndPrintBtn");
    const errBox = document.getElementById("billFormError");

    let catalog = Array.isArray(window.__INVENTORY_CATALOG__) ? window.__INVENTORY_CATALOG__ : [];
    let catalogByModel = new Map(catalog.map((it) => [String(it.model_no || "").toUpperCase(), it]));

    async function refreshInventoryCatalog() {
      try {
        const data = await apiFetch("/api/inventory");
        catalog = data.items || [];
        catalogByModel = new Map(catalog.map((it) => [String(it.model_no || "").toUpperCase(), it]));
        const frameList = document.getElementById("inventoryFrameModels");
        const lensList = document.getElementById("inventoryLensModels");
        if (frameList) {
          frameList.innerHTML = catalog
            .filter((i) => i.category !== "Lens")
            .map((i) => `<option value="${esc(i.model_no)}">${esc(i.item_name)} (${currency}${Number(i.unit_price).toFixed(2)} &middot; Stock: ${i.stock_qty})</option>`)
            .join("");
        }
        if (lensList) {
          lensList.innerHTML = catalog
            .filter((i) => i.category === "Lens")
            .map((i) => `<option value="${esc(i.model_no)}">${esc(i.item_name)} (${currency}${Number(i.unit_price).toFixed(2)} &middot; Stock: ${i.stock_qty})</option>`)
            .join("");
        }
      } catch (e) {}
    }

    const today = new Date().toISOString().slice(0, 10);
    document.getElementById("order_date").value = today;
    document.getElementById("delivery_date").value = today;

    function createComboCard() {
      const idx = combosContainer.children.length + 1;
      const card = document.createElement("div");
      card.className = "combo-card";
      card.innerHTML = `
        <div class="combo-card-top">
          <span class="combo-title">Combo #${idx}</span>
          <div style="display:flex;gap:8px;align-items:center;">
            <label style="font-size:0.8rem;color:var(--muted);">Qty
              <input type="number" class="item-qty" min="1" value="1" style="width:68px;padding:5px 8px;margin-left:4px;" />
            </label>
            <button type="button" class="btn btn-danger-outline btn-xs remove-combo-btn">Remove</button>
          </div>
        </div>
        <div class="combo-sections">
          <div class="combo-box">
            <h4>Lens Details (Optional)</h4>
            <div class="field-row-2">
              <div class="field"><label>Lens Model No.</label><input type="text" class="lens-model-no" list="inventoryLensModels" placeholder="Optional SKU / Model #" /></div>
              <div class="field"><label>Lens Price (${currency})</label><input type="number" step="0.01" min="0" class="lens-price" value="0" /></div>
            </div>
            <div class="field-row-2">
              <div class="field"><label>Lens Company</label><input type="text" class="lens-company" placeholder="e.g. Essilor / Zeiss" /></div>
              <div class="field"><label>Lens Description</label><input type="text" class="lens-desc" placeholder="e.g. Blue-Cut Anti-Glare" /></div>
            </div>
            <div class="field-row-2">
              <div class="field"><label>Right Eye Power (RE / OD)</label><input type="text" class="lens-re" placeholder="e.g. -1.25 / -0.50 x 90" /></div>
              <div class="field"><label>Left Eye Power (LE / OS)</label><input type="text" class="lens-le" placeholder="e.g. -1.00 / -0.25 x 85" /></div>
            </div>
          </div>
          <div class="combo-box">
            <h4>Frame / Sunglasses Details (Optional)</h4>
            <div class="field-row-2">
              <div class="field"><label>Frame Model No.</label><input type="text" class="frame-model-no" list="inventoryFrameModels" placeholder="Optional SKU / Model #" /></div>
              <div class="field"><label>Frame Price (${currency})</label><input type="number" step="0.01" min="0" class="frame-price" value="0" /></div>
            </div>
            <div class="field"><label>Frame / Sunglasses Name</label><input type="text" class="frame-name" placeholder="e.g. Ray-Ban Clubmaster" /></div>
            <div class="field"><label>Frame Description</label><input type="text" class="frame-desc" placeholder="e.g. Black Full-Rim Acetate" /></div>
          </div>
        </div>
      `;

      card.querySelector(".remove-combo-btn").addEventListener("click", () => {
        if (combosContainer.children.length > 1) {
          card.remove();
          renumberCombos();
          recalcLive();
        }
      });

      const lensModelInput = card.querySelector(".lens-model-no");
      lensModelInput.addEventListener("change", () => {
        const match = catalogByModel.get(lensModelInput.value.trim().toUpperCase());
        if (match) {
          if (!card.querySelector(".lens-company").value.trim()) {
            card.querySelector(".lens-company").value = match.brand || match.item_name;
          }
          if (!card.querySelector(".lens-desc").value.trim()) {
            card.querySelector(".lens-desc").value = match.description || match.item_name;
          }
          card.querySelector(".lens-price").value = match.unit_price;
          recalcLive();
        }
      });

      const frameModelInput = card.querySelector(".frame-model-no");
      frameModelInput.addEventListener("change", () => {
        const match = catalogByModel.get(frameModelInput.value.trim().toUpperCase());
        if (match) {
          if (!card.querySelector(".frame-name").value.trim()) {
            card.querySelector(".frame-name").value = match.item_name;
          }
          if (!card.querySelector(".frame-desc").value.trim()) {
            card.querySelector(".frame-desc").value = match.description || match.brand;
          }
          card.querySelector(".frame-price").value = match.unit_price;
          recalcLive();
        }
      });

      card.querySelectorAll("input").forEach((inp) => inp.addEventListener("input", recalcLive));
      combosContainer.appendChild(card);
      recalcLive();
    }

    function renumberCombos() {
      Array.from(combosContainer.children).forEach((card, i) => {
        card.querySelector(".combo-title").textContent = `Combo #${i + 1}`;
      });
    }

    function collectItems() {
      return Array.from(combosContainer.children).map((card) => ({
        quantity: Math.max(1, parseInt(card.querySelector(".item-qty").value || "1", 10)),
        lens_model_no: card.querySelector(".lens-model-no").value.trim() || null,
        lens_company: card.querySelector(".lens-company").value.trim() || null,
        lens_description: card.querySelector(".lens-desc").value.trim() || null,
        lens_power_re: card.querySelector(".lens-re").value.trim() || null,
        lens_power_le: card.querySelector(".lens-le").value.trim() || null,
        lens_price: parseFloat(card.querySelector(".lens-price").value || "0") || 0,
        frame_model_no: card.querySelector(".frame-model-no").value.trim() || null,
        frame_name: card.querySelector(".frame-name").value.trim() || null,
        frame_description: card.querySelector(".frame-desc").value.trim() || null,
        frame_price: parseFloat(card.querySelector(".frame-price").value || "0") || 0,
      }));
    }

    const frameCheck = document.getElementById("enable_frame_discount");
    const frameDiscInput = document.getElementById("frame_discount");
    const frameDiscType = document.getElementById("frame_discount_type");
    const lensCheck = document.getElementById("enable_lens_discount");
    const lensDiscInput = document.getElementById("lens_discount");
    const lensDiscType = document.getElementById("lens_discount_type");

    function syncDiscountInputs() {
      if (frameCheck && frameDiscInput && frameDiscType) {
        frameDiscInput.disabled = !frameCheck.checked;
        frameDiscType.disabled = !frameCheck.checked;
        if (!frameCheck.checked) frameDiscInput.value = "0";
      }
      if (lensCheck && lensDiscInput && lensDiscType) {
        lensDiscInput.disabled = !lensCheck.checked;
        lensDiscType.disabled = !lensCheck.checked;
        if (!lensCheck.checked) lensDiscInput.value = "0";
      }
      recalcLive();
    }

    function recalcLive() {
      const items = collectItems();
      const framePrice = items.reduce((acc, it) => acc + it.frame_price * it.quantity, 0);
      const lensPrice = items.reduce((acc, it) => acc + it.lens_price * it.quantity, 0);
      const subtotal = framePrice + lensPrice;

      const rawFrameDisc = frameCheck && frameCheck.checked ? Math.max(0, parseFloat(frameDiscInput.value || "0") || 0) : 0;
      const frameType = frameDiscType ? frameDiscType.value : "percent";
      const frameDiscount =
        frameType === "percent"
          ? framePrice * (Math.min(rawFrameDisc, 100) / 100)
          : Math.min(rawFrameDisc, framePrice);

      const rawLensDisc = lensCheck && lensCheck.checked ? Math.max(0, parseFloat(lensDiscInput.value || "0") || 0) : 0;
      const lensType = lensDiscType ? lensDiscType.value : "percent";
      const lensDiscount =
        lensType === "percent"
          ? lensPrice * (Math.min(rawLensDisc, 100) / 100)
          : Math.min(rawLensDisc, lensPrice);

      const totalDiscount = Math.min(frameDiscount + lensDiscount, subtotal);
      const taxRate = parseFloat(form.tax_rate.value || "0") || 0;
      const taxable = Math.max(0, subtotal - totalDiscount);
      const taxAmount = taxable * (taxRate / 100);
      const total = taxable + taxAmount;
      const advance = Math.min(parseFloat(form.advance_amount.value || "0") || 0, total);
      const balance = Math.max(0, total - advance);

      document.getElementById("liveFramePrice").textContent = `${currency}${framePrice.toFixed(2)}`;
      document.getElementById("liveFrameDiscount").textContent = `-${currency}${frameDiscount.toFixed(2)}`;
      document.getElementById("liveLensPrice").textContent = `${currency}${lensPrice.toFixed(2)}`;
      document.getElementById("liveLensDiscount").textContent = `-${currency}${lensDiscount.toFixed(2)}`;
      document.getElementById("liveTaxAmount").textContent = `+${currency}${taxAmount.toFixed(2)}`;
      document.getElementById("liveTotal").textContent = `${currency}${total.toFixed(2)}`;
      document.getElementById("liveAdvance").textContent = `${currency}${advance.toFixed(2)}`;
      document.getElementById("liveBalance").textContent = `${currency}${balance.toFixed(2)}`;
    }

    async function submitBill(openPrint) {
      errBox.hidden = true;
      const frameDiscVal = frameCheck && frameCheck.checked ? Math.max(0, parseFloat(frameDiscInput.value || "0") || 0) : 0;
      const lensDiscVal = lensCheck && lensCheck.checked ? Math.max(0, parseFloat(lensDiscInput.value || "0") || 0) : 0;

      const payload = {
        customer_name: form.customer_name.value.trim(),
        customer_contact: form.customer_contact.value.trim(),
        customer_gender: form.customer_gender.value,
        customer_age: parseInt(form.customer_age.value, 10),
        order_date: form.order_date.value,
        delivery_date: form.delivery_date.value,
        discount: 0,
        discount_type: "amount",
        frame_discount: frameDiscVal,
        frame_discount_type: frameDiscType ? frameDiscType.value : "percent",
        lens_discount: lensDiscVal,
        lens_discount_type: lensDiscType ? lensDiscType.value : "percent",
        tax_rate: parseFloat(form.tax_rate.value || "0") || 0,
        advance_amount: parseFloat(form.advance_amount.value || "0") || 0,
        payment_method: form.payment_method.value,
        notes: form.notes.value.trim(),
        items: collectItems(),
      };

      try {
        const created = await apiFetch("/api/bills", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        form.reset();
        if (frameCheck) frameCheck.checked = false;
        if (lensCheck) lensCheck.checked = false;
        syncDiscountInputs();
        document.getElementById("order_date").value = today;
        document.getElementById("delivery_date").value = today;
        combosContainer.innerHTML = "";
        createComboCard();
        refreshInventoryCatalog();
        if (openPrint) {
          window.open(`/bill/${created.id}`, "_blank");
        }
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    }

    addComboBtn.addEventListener("click", createComboCard);
    if (frameCheck) frameCheck.addEventListener("change", syncDiscountInputs);
    if (lensCheck) lensCheck.addEventListener("change", syncDiscountInputs);
    if (frameDiscInput) frameDiscInput.addEventListener("input", recalcLive);
    if (frameDiscType) frameDiscType.addEventListener("change", recalcLive);
    if (lensDiscInput) lensDiscInput.addEventListener("input", recalcLive);
    if (lensDiscType) lensDiscType.addEventListener("change", recalcLive);
    form.tax_rate.addEventListener("input", recalcLive);
    form.advance_amount.addEventListener("input", recalcLive);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      submitBill(false);
    });
    saveAndPrintBtn.addEventListener("click", () => submitBill(true));

    createComboCard();
  }

  function initHistory(currency) {
    initThemeToggle();
    bindLogout();
    const tbody = document.getElementById("billsTableBody");
    const searchInput = document.getElementById("searchInput");
    const statusFilter = document.getElementById("statusFilter");
    const paymentFilter = document.getElementById("paymentFilter");
    const dateFrom = document.getElementById("dateFrom");
    const dateTo = document.getElementById("dateTo");
    const sortOrder = document.getElementById("sortOrder");
    const exportCsvBtn = document.getElementById("exportCsvBtn");

    function badgeClass(status) {
      if (status === "Paid") return "badge badge-paid";
      if (status === "Partial") return "badge badge-partial";
      return "badge badge-pending";
    }

    function buildFilterParams() {
      const params = new URLSearchParams();
      if (searchInput.value.trim()) params.set("q", searchInput.value.trim());
      if (statusFilter.value) params.set("status_filter", statusFilter.value);
      if (paymentFilter && paymentFilter.value) params.set("payment_method", paymentFilter.value);
      if (dateFrom.value) params.set("date_from", dateFrom.value);
      if (dateTo.value) params.set("date_to", dateTo.value);
      if (sortOrder.value) params.set("sort_order", sortOrder.value);
      return params.toString();
    }

    function renderStats(stats) {
      animateCounter(document.getElementById("statBills"), stats.total_bills, { decimals: 0 });
      animateCounter(document.getElementById("statRevenue"), stats.total_revenue, { prefix: currency, decimals: 2 });
      animateCounter(document.getElementById("statAdvance"), stats.total_advance, { prefix: currency, decimals: 2 });
      animateCounter(document.getElementById("statBalance"), stats.total_balance, { prefix: currency, decimals: 2 });
    }

    function renderBills(bills) {
      if (!bills.length) {
        tbody.innerHTML = '<tr><td colspan="9" class="muted center">No matching bills found.</td></tr>';
        return;
      }
      tbody.innerHTML = bills
        .map((b) => {
          const comboSummary = (b.items || [])
            .map((it) => {
              const parts = [];
              if (it.lens_company || it.lens_model_no) parts.push(`Lens: ${it.lens_company || it.lens_model_no}`);
              if (it.frame_name || it.frame_model_no) parts.push(`Frame: ${it.frame_name || it.frame_model_no}`);
              return `${it.quantity}x (${parts.join(" + ") || "Item"})`;
            })
            .join("<br/>");
          return `
          <tr>
            <td><strong>${esc(b.bill_number)}</strong><div class="sub-text">${esc(b.payment_method)}</div></td>
            <td><strong>${esc(b.customer_name)}</strong><div class="sub-text">${esc(b.customer_contact)} &middot; ${esc(b.customer_gender)}, ${b.customer_age}y</div></td>
            <td>Ord: ${esc(b.order_date)}<div class="sub-text">Del: ${esc(b.delivery_date)}</div></td>
            <td>${comboSummary}</td>
            <td class="num">${currency}${Number(b.total_payable).toFixed(2)}</td>
            <td class="num">${currency}${Number(b.advance_amount).toFixed(2)}</td>
            <td class="num"><strong>${currency}${Number(b.balance_payable).toFixed(2)}</strong></td>
            <td><span class="${badgeClass(b.status)}">${esc(b.status)}</span></td>
            <td class="actions-cell">
              <a href="/bill/${b.id}" target="_blank" class="btn btn-outline btn-xs">Print 80mm</a>
              ${b.balance_payable > 0 ? `<button type="button" class="btn btn-primary btn-xs mark-paid-btn" data-id="${b.id}" data-total="${b.total_payable}">Mark Paid</button>` : ""}
              <button type="button" class="btn btn-danger-outline btn-xs delete-bill-btn" data-id="${b.id}">Delete</button>
            </td>
          </tr>`;
        })
        .join("");

      tbody.querySelectorAll(".mark-paid-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await apiFetch(`/api/bills/${btn.dataset.id}`, {
            method: "PATCH",
            body: JSON.stringify({ advance_amount: parseFloat(btn.dataset.total), status: "Paid" }),
          });
          loadData();
        });
      });

      tbody.querySelectorAll(".delete-bill-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (!confirm("Delete this bill? Linked inventory stock will be restored.")) return;
          await apiFetch(`/api/bills/${btn.dataset.id}`, { method: "DELETE" });
          loadData();
        });
      });
    }

    async function loadData() {
      const qs = buildFilterParams();
      const [stats, bills] = await Promise.all([
        apiFetch("/api/stats"),
        apiFetch(`/api/bills${qs ? `?${qs}` : ""}`),
      ]);
      renderStats(stats);
      renderBills(bills);
    }

    let searchTimer;
    searchInput.addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadData, 220);
    });
    statusFilter.addEventListener("change", loadData);
    if (paymentFilter) paymentFilter.addEventListener("change", loadData);
    dateFrom.addEventListener("change", loadData);
    dateTo.addEventListener("change", loadData);
    sortOrder.addEventListener("change", loadData);

    exportCsvBtn.addEventListener("click", () => {
      const qs = buildFilterParams();
      window.location.href = `/api/bills/export${qs ? `?${qs}` : ""}`;
    });

    if (window.__INITIAL_HISTORY__) {
      const { stats, bills } = window.__INITIAL_HISTORY__;
      delete window.__INITIAL_HISTORY__;
      renderStats(stats);
      renderBills(bills);
    } else {
      loadData();
    }
  }

  function initInventory(currency, isAdmin = false) {
    initThemeToggle();
    bindLogout();
    const form = document.getElementById("inventoryForm");
    const errBox = document.getElementById("inventoryFormError");
    const tbody = document.getElementById("inventoryTableBody");
    const searchInput = document.getElementById("inventorySearch");
    const catFilter = document.getElementById("inventoryCategoryFilter");
    const lowStockCheck = document.getElementById("lowStockOnlyFilter");
    const banner = document.getElementById("lowStockBanner");
    const bannerText = document.getElementById("lowStockBannerText");
    const filterLowStockBtn = document.getElementById("filterLowStockBtn");
    const navBadge = document.getElementById("navLowStockBadge");

    function renderSummary(summary, items) {
      animateCounter(document.getElementById("invStatModels"), summary.total_items, { decimals: 0 });
      animateCounter(document.getElementById("invStatUnits"), summary.total_units, { decimals: 0 });
      animateCounter(document.getElementById("invStatLow"), summary.low_stock_count, { decimals: 0 });
      animateCounter(document.getElementById("invStatOut"), summary.out_of_stock_count, { decimals: 0 });

      if (navBadge) {
        navBadge.textContent = String(summary.low_stock_count || 0);
        navBadge.hidden = !summary.low_stock_count;
      }

      const lowItems = (items || []).filter((i) => i.stock_qty <= i.low_stock_threshold);
      if (banner) {
        if (summary.low_stock_count > 0) {
          const preview = lowItems
            .slice(0, 4)
            .map((i) => `${i.model_no} (${i.stock_qty} left)`)
            .join(", ");
          bannerText.textContent = `${summary.low_stock_count} item(s) at or below alert threshold${preview ? `: ${preview}` : "."}`;
          banner.hidden = false;
        } else {
          banner.hidden = true;
        }
      }
    }

    function renderItems(items) {
      const cols = isAdmin ? 8 : 7;
      if (!items.length) {
        tbody.innerHTML = `<tr><td colspan="${cols}" class="muted center">No inventory items match.</td></tr>`;
        return;
      }
      tbody.innerHTML = items
        .map((it) => {
          const isOut = it.stock_qty <= 0;
          const isLow = it.stock_qty <= it.low_stock_threshold;
          const badge = isOut
            ? '<span class="badge badge-pending">Out of Stock</span>'
            : isLow
            ? '<span class="badge badge-partial">Low Stock</span>'
            : '<span class="badge badge-paid">In Stock</span>';

          return `
          <tr>
            <td><strong>${esc(it.model_no)}</strong></td>
            <td><strong>${esc(it.item_name)}</strong><div class="sub-text">${esc(it.brand || "-")}${it.description ? ` &middot; ${esc(it.description)}` : ""}</div></td>
            <td>${esc(it.category)}</td>
            <td class="num">${currency}${Number(it.unit_price).toFixed(2)}</td>
            <td class="num">
              ${isAdmin ? `
              <div class="stock-controls">
                <button type="button" class="btn btn-outline btn-xs stock-step-btn" data-id="${it.id}" data-qty="${Math.max(0, it.stock_qty - 1)}">-</button>
                <span class="stock-qty-num">${it.stock_qty}</span>
                <button type="button" class="btn btn-outline btn-xs stock-step-btn" data-id="${it.id}" data-qty="${it.stock_qty + 1}">+</button>
              </div>` : `<strong>${it.stock_qty}</strong>`}
            </td>
            <td class="num">&le; ${it.low_stock_threshold}</td>
            <td>${badge}</td>
            ${isAdmin ? `<td class="actions-cell">
              <button type="button" class="btn btn-danger-outline btn-xs delete-inv-btn" data-id="${it.id}">Delete</button>
            </td>` : ""}
          </tr>`;
        })
        .join("");

      tbody.querySelectorAll(".stock-step-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await apiFetch(`/api/inventory/${btn.dataset.id}`, {
            method: "PATCH",
            body: JSON.stringify({ stock_qty: parseInt(btn.dataset.qty, 10) }),
          });
          loadInventory();
        });
      });

      tbody.querySelectorAll(".delete-inv-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (!confirm("Remove this model from inventory?")) return;
          await apiFetch(`/api/inventory/${btn.dataset.id}`, { method: "DELETE" });
          loadInventory();
        });
      });
    }

    async function loadInventory() {
      const params = new URLSearchParams();
      if (searchInput.value.trim()) params.set("q", searchInput.value.trim());
      if (catFilter.value) params.set("category", catFilter.value);
      if (lowStockCheck.checked) params.set("low_stock_only", "true");
      const qs = params.toString();
      const data = await apiFetch(`/api/inventory${qs ? `?${qs}` : ""}`);
      renderSummary(data.summary, data.items);
      renderItems(data.items);
    }

    if (form && isAdmin) form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errBox.hidden = true;
      try {
        await apiFetch("/api/inventory", {
          method: "POST",
          body: JSON.stringify({
            model_no: form.model_no.value.trim(),
            item_name: form.item_name.value.trim(),
            category: form.category.value,
            brand: form.brand.value.trim(),
            unit_price: parseFloat(form.unit_price.value || "0") || 0,
            stock_qty: parseInt(form.stock_qty.value || "0", 10) || 0,
            low_stock_threshold: parseInt(form.low_stock_threshold.value || "5", 10) || 0,
            description: form.description.value.trim(),
          }),
        });
        form.reset();
        form.stock_qty.value = "10";
        form.low_stock_threshold.value = "5";
        form.unit_price.value = "0";
        loadInventory();
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });

    let invTimer;
    searchInput.addEventListener("input", () => {
      clearTimeout(invTimer);
      invTimer = setTimeout(loadInventory, 200);
    });
    catFilter.addEventListener("change", loadInventory);
    lowStockCheck.addEventListener("change", loadInventory);
    if (filterLowStockBtn) {
      filterLowStockBtn.addEventListener("click", () => {
        lowStockCheck.checked = true;
        loadInventory();
      });
    }

    if (window.__INITIAL_INVENTORY__) {
      const data = window.__INITIAL_INVENTORY__;
      delete window.__INITIAL_INVENTORY__;
      renderSummary(data.summary, data.items);
      renderItems(data.items);
    } else {
      loadInventory();
    }
  }


  function initProfile() {
    initThemeToggle();
    bindLogout();
    const profileForm = document.getElementById("profileForm");
    const profileErr = document.getElementById("profileError");
    const profileOk = document.getElementById("profileSuccess");

    if (profileForm) {
      profileForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        profileErr.hidden = true;
        profileOk.hidden = true;
        try {
          const res = await apiFetch("/api/auth/profile", {
            method: "PATCH",
            body: JSON.stringify({ full_name: profileForm.full_name.value.trim() }),
          });
          profileOk.textContent = res.message || "Name updated.";
          profileOk.hidden = false;
        } catch (err) {
          profileErr.textContent = err.message;
          profileErr.hidden = false;
        }
      });
    }

    const pwForm = document.getElementById("passwordForm");
    const pwErr = document.getElementById("passwordError");
    const pwOk = document.getElementById("passwordSuccess");

    if (pwForm) {
      pwForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        pwErr.hidden = true;
        pwOk.hidden = true;
        if (pwForm.new_password.value !== pwForm.confirm_password.value) {
          pwErr.textContent = "New password and confirm password do not match.";
          pwErr.hidden = false;
          return;
        }
        try {
          const res = await apiFetch("/api/auth/change-password", {
            method: "POST",
            body: JSON.stringify({
              current_password: pwForm.current_password.value,
              new_password: pwForm.new_password.value,
            }),
          });
          pwForm.reset();
          pwOk.textContent = res.message || "Password updated.";
          pwOk.hidden = false;
        } catch (err) {
          pwErr.textContent = err.message;
          pwErr.hidden = false;
        }
      });
    }
  }

  window.MonalisaApp = {
    initLogin,
    initRegister,
    initAdminLogin,
    initAdminPanel,
    initDashboard,
    initHistory,
    initInventory,
    initProfile,
  };
})();
