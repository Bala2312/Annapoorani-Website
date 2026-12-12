document.addEventListener('DOMContentLoaded', async () => {
  const pendingList = document.querySelector('#pendingLogList');
  const statusAlert = document.querySelector('#chefLogStatus');

  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  })[character]);

  function setStatus(message, variant = 'info') {
    if (!statusAlert) return;
    statusAlert.textContent = message;
    statusAlert.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
  }

  async function loadPending() {
    if (!pendingList) return;
    try {
      const data = await window.api.apiRequest('/chef-log/pending');
      const logs = data.logs || [];

      if (!logs.length) {
        pendingList.innerHTML = '<div class="empty-state">All services have been logged. Excellent work!</div>';
        return;
      }

      pendingList.innerHTML = logs.map(log => {
        const batchId = Number(log.batch_id);
        const plannedQuantity = Number(log.planned_quantity);
        return `
        <div class="card mb-3">
          <div class="card-header d-flex justify-content-between align-items-center">
            <h5 class="mb-0">Batch ${batchId}</h5>
            <span class="badge bg-secondary">${escapeHtml(log.status || 'Pending')}</span>
          </div>
          <div class="card-body">
            <p class="mb-3"><strong>Planned Quantity:</strong> ${plannedQuantity.toFixed(1)} units</p>
            <form class="yield-form" data-batch-id="${batchId}" data-planned="${plannedQuantity}">
              <div class="row mb-3">
                <div class="col-md-6">
                  <label class="form-label fw-bold">Actual Yield *</label>
                  <input type="number" class="form-control" name="actual_yield" step="any" min="0" required />
                  <small class="form-text text-muted">Record the actual yield. Yield history is evaluated separately; measured ingredient quantities drive ingredient recommendations.</small>
                </div>
              </div>

              <h6>Measured ingredient quantities</h6>
              <p class="text-muted">Use the stock unit shown. Record consumed, returned, and wasted quantities for each ingredient. These entries update inventory.</p>
              ${(log.ingredients || []).length ? `
                <div class="table-responsive mb-3">
                  <table class="table table-sm align-middle">
                    <thead><tr><th>Ingredient</th><th>Allocated</th><th>Consumed *</th><th>Returned *</th><th>Wasted *</th></tr></thead>
                    <tbody>
                      ${log.ingredients.map((item) => `
                        <tr class="usage-row" data-ingredient-id="${Number(item.ingredient_id)}">
                          <td>${escapeHtml(item.ingredient_name)} <small>(${escapeHtml(item.unit)})</small></td>
                          <td>${Number(item.quantity_allocated).toFixed(3)} / ${Number(item.quantity_required).toFixed(3)} ${escapeHtml(item.unit)}</td>
                          <td><input type="number" class="form-control form-control-sm quantity-used" min="0" step="any" required aria-label="Consumed ${escapeHtml(item.ingredient_name)}" /></td>
                          <td><input type="number" class="form-control form-control-sm quantity-returned" min="0" step="any" required aria-label="Returned ${escapeHtml(item.ingredient_name)}" /></td>
                          <td><input type="number" class="form-control form-control-sm quantity-wasted" min="0" step="any" required aria-label="Wasted ${escapeHtml(item.ingredient_name)}" /></td>
                        </tr>
                      `).join('')}
                    </tbody>
                  </table>
                </div>
              ` : '<div class="alert alert-warning">No stock allocation was recorded for this batch. Verify production allocation before logging ingredient usage.</div>'}

              <div class="mb-3">
                <label class="form-label fw-bold">Additional Remarks</label>
                <textarea class="form-control" name="remarks" rows="4" maxlength="500" placeholder="Describe yield, quality, process issues, or other observations."></textarea>
                <small class="form-text text-muted">Remarks are retained for review; only structured quantities affect inventory or model training.</small>
              </div>

              <button type="submit" class="btn btn-primary">Submit Yield Log</button>
            </form>
          </div>
        </div>
      `;
      }).join('');

      document.querySelectorAll('.yield-form').forEach(form => {
        form.addEventListener('submit', async (e) => {
          e.preventDefault();
          const batchId = Number(form.dataset.batchId);
          const actualYield = Number(form.querySelector('[name="actual_yield"]').value);
          const remarks = form.querySelector('[name="remarks"]').value.trim();

          const structuredUsage = [];
          form.querySelectorAll('.usage-row').forEach(row => {
            structuredUsage.push({
              ingredient_id: Number(row.dataset.ingredientId),
              quantity_used: Number(row.querySelector('.quantity-used').value),
              quantity_returned: Number(row.querySelector('.quantity-returned').value),
              quantity_wasted: Number(row.querySelector('.quantity-wasted').value)
            });
          });

          const submitBtn = form.querySelector('button[type="submit"]');
          submitBtn.disabled = true;
          submitBtn.textContent = 'Submitting...';

          try {
            const response = await window.api.apiRequest('/chef-log/submit', {
              method: 'POST',
              body: JSON.stringify({
                production_batch_id: batchId,
                actual_yield: actualYield,
                remarks,
                structured_usage: structuredUsage
              })
            });

            const variance = Number(response.variance || 0).toFixed(2);
            const varianceText = variance > 0 ? `+${variance}` : variance;
            setStatus(`✓ Yield logged successfully. Variance: ${varianceText} units`, 'success');
            window.ui.showToast('Yield recorded', 'success');

            setTimeout(() => loadPending(), 1000);
          } catch (error) {
            const message = window.ui.sanitizeUserError(error, 'Unable to submit yield log.');
            setStatus(message, 'danger');
            window.ui.showToast(message, 'error');
            submitBtn.disabled = false;
            submitBtn.textContent = 'Submit Yield Log';
          }
        });
      });
    } catch (error) {
      setStatus(window.ui.sanitizeUserError(error, 'Unable to load pending logs.'), 'danger');
    }
  }

  await loadPending();
});
