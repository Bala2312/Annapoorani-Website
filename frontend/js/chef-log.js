document.addEventListener('DOMContentLoaded', async () => {
  const pendingList = document.querySelector('#pendingLogList');
  const statusAlert = document.querySelector('#chefLogStatus');
  let ingredients = [];

  function setStatus(message, variant = 'info') {
    if (!statusAlert) return;
    statusAlert.textContent = message;
    statusAlert.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
  }

  async function loadIngredients() {
    try {
      const data = await window.api.apiRequest('/inventory/stock');
      ingredients = (data.stock || []).map(item => ({
        id: item.id,
        name: item.name,
        unit: item.unit
      }));
    } catch (error) {
      console.error('Failed to load ingredients', error);
    }
  }

  function addWasteRow(container, batchId) {
    const row = document.createElement('div');
    row.className = 'row mb-2 waste-row';
    row.innerHTML = `
      <div class="col-md-5">
        <select class="form-select form-select-sm waste-ingredient" required>
          <option value="">Select ingredient</option>
          ${ingredients.map(ing => `<option value="${ing.id}">${ing.name}</option>`).join('')}
        </select>
      </div>
      <div class="col-md-4">
        <input type="number" class="form-control form-control-sm waste-quantity" placeholder="Quantity" step="0.01" min="0" required />
      </div>
      <div class="col-md-2">
        <input type="text" class="form-control form-control-sm waste-unit" placeholder="Unit" readonly />
      </div>
      <div class="col-md-1">
        <button type="button" class="btn btn-sm btn-outline-danger remove-waste">×</button>
      </div>
    `;

    row.querySelector('.waste-ingredient').addEventListener('change', (e) => {
      const ing = ingredients.find(i => i.id == e.target.value);
      if (ing) {
        row.querySelector('.waste-unit').value = ing.unit;
      }
    });

    row.querySelector('.remove-waste').addEventListener('click', () => row.remove());
    container.appendChild(row);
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

      pendingList.innerHTML = logs.map(log => `
        <div class="card mb-3">
          <div class="card-header d-flex justify-content-between align-items-center">
            <h5 class="mb-0">Batch ${log.batch_id}</h5>
            <span class="badge bg-secondary">${log.status || 'Pending'}</span>
          </div>
          <div class="card-body">
            <p class="mb-3"><strong>Planned Quantity:</strong> ${Number(log.planned_quantity).toFixed(1)} units</p>
            <form class="yield-form" data-batch-id="${log.batch_id}" data-planned="${log.planned_quantity}">
              <div class="row mb-3">
                <div class="col-md-6">
                  <label class="form-label fw-bold">Actual Yield *</label>
                  <input type="number" class="form-control" name="actual_yield" step="0.1" min="0" required />
                  <small class="form-text text-muted">Enter the actual quantity produced, including any extra plates. This helps refine future ingredient estimates.</small>
                </div>
                <div class="col-md-6">
                  <label class="form-label fw-bold">Waste Category</label>
                  <select class="form-select" name="waste_category">
                    <option value="">No waste</option>
                    <option value="overproduction">Overproduction</option>
                    <option value="spillage">Spillage</option>
                    <option value="quality">Quality Issue</option>
                    <option value="ingredient_quality">Ingredient Quality</option>
                    <option value="cooking_loss">Cooking Loss</option>
                    <option value="other">Other</option>
                  </select>
                </div>
              </div>

              <div class="mb-3">
                <label class="form-label fw-bold">Structured Waste Entry</label>
                <div class="waste-container" data-batch-id="${log.batch_id}"></div>
                <button type="button" class="btn btn-sm btn-outline-primary mt-2 add-waste-btn" data-batch-id="${log.batch_id}">+ Add Waste Item</button>
              </div>

              <div class="mb-3">
                <label class="form-label fw-bold">Additional Remarks</label>
                <textarea class="form-control" name="remarks" rows="4" placeholder="Example: 400ml sambhar wasted due to spillage. Quality was excellent otherwise."></textarea>
                <small class="form-text text-muted">You can also describe waste in text (e.g., "Tomato 2kg, Onion 500g")</small>
              </div>

              <button type="submit" class="btn btn-primary">Submit Yield Log</button>
            </form>
          </div>
        </div>
      `).join('');

      document.querySelectorAll('.add-waste-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
          const batchId = e.target.dataset.batchId;
          const container = document.querySelector(`.waste-container[data-batch-id="${batchId}"]`);
          addWasteRow(container, batchId);
        });
      });

      document.querySelectorAll('.yield-form').forEach(form => {
        form.addEventListener('submit', async (e) => {
          e.preventDefault();
          const batchId = Number(form.dataset.batchId);
          const actualYield = Number(form.querySelector('[name="actual_yield"]').value);
          const remarks = form.querySelector('[name="remarks"]').value.trim();
          const wasteCategory = form.querySelector('[name="waste_category"]').value;

          const wasteContainer = form.querySelector('.waste-container');
          const structuredWaste = [];
          wasteContainer.querySelectorAll('.waste-row').forEach(row => {
            const ingredientId = row.querySelector('.waste-ingredient').value;
            const quantity = row.querySelector('.waste-quantity').value;
            if (ingredientId && quantity) {
              structuredWaste.push({
                ingredient_id: Number(ingredientId),
                wasted_quantity: Number(quantity)
              });
            }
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
                remarks: `[${wasteCategory || 'general'}] ${remarks}`,
                structured_waste: structuredWaste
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

  await loadIngredients();
  await loadPending();
});
