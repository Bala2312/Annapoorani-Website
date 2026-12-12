document.addEventListener('DOMContentLoaded', async () => {
  const batchTableBody = document.querySelector('#batchTableBody');
  const serviceMeta = document.querySelector('#serviceMeta');
  const productionStatus = document.querySelector('#productionStatus');
  const startCookingBtn = document.querySelector('#startCookingBtn');
  const completeCookingBtn = document.querySelector('#completeCookingBtn');

  // serviceMeta is now in topbar, ensure it exists
  if (!serviceMeta) {
    console.warn('serviceMeta element not found');
  }

  let activeMenu = null;
  let batches = [];
  let dishes = {};

  async function loadDishes() {
    const data = await window.api.apiRequest('/sop/dishes');
    (data.dishes || []).forEach(dish => {
      dishes[dish.id] = dish;
    });
  }

  async function loadProduction() {
    try {
      const menuData = await window.api.apiRequest('/menu/today');
      activeMenu = (menuData.menu || [])[0];

      if (!activeMenu) {
        serviceMeta.textContent = 'No active service';
        productionStatus.textContent = 'Create a daily menu before viewing production.';
        productionStatus.className = 'alert alert-warning';
        batchTableBody.innerHTML = '<tr><td colspan="5" class="text-center">No active service</td></tr>';
        return;
      }

      serviceMeta.textContent = `${activeMenu.meal_service} • ${activeMenu.service_date}`;

      if (activeMenu.status !== 'locked') {
        productionStatus.textContent = 'Service must be locked before production begins.';
        productionStatus.className = 'alert alert-warning';
        batchTableBody.innerHTML = '<tr><td colspan="5" class="text-center">Lock the service first</td></tr>';
        return;
      }

      const batchData = await window.api.apiRequest(`/production/batches/${activeMenu.menu_id}`);
      batches = batchData.batches || [];

      if (!batches.length) {
        batchTableBody.innerHTML = '<tr><td colspan="5" class="text-center">No production batches found</td></tr>';
        return;
      }

      renderBatches();
      updateButtons();
    } catch (error) {
      productionStatus.textContent = window.ui.sanitizeUserError(error, 'Unable to load production data.');
      productionStatus.className = 'alert alert-danger';
    }
  }

  function renderBatches() {
    batchTableBody.innerHTML = batches.map(batch => {
      const dish = dishes[batch.dish_id] || { name: 'Unknown Dish' };
      const statusClass = {
        'planned': 'status-secondary',
        'allocated': 'status-info',
        'cooking': 'status-warning',
        'yield_recorded': 'status-success',
        'reconciled': 'status-success'
      }[batch.status] || 'status-secondary';

      const statusLabel = batch.status.replace(/_/g, ' ').toUpperCase();
      const batchId = Number(batch.batch_id);
      const actionButton = Number.isSafeInteger(batchId)
        ? batch.status === 'allocated'
          ? `<button class="btn btn-sm btn-success" data-action="start" data-batch-id="${batchId}">Start</button>`
          : batch.status === 'cooking'
            ? `<button class="btn btn-sm btn-primary" data-action="complete" data-batch-id="${batchId}">Complete</button>`
            : ''
        : '';

      return `
        <tr data-batch-id="${Number.isSafeInteger(batchId) ? batchId : ''}">
          <td>${window.ui.escapeHtml(dish.name)}</td>
          <td>${Number(batch.planned_quantity).toFixed(1)}</td>
          <td>${batch.actual_quantity ? Number(batch.actual_quantity).toFixed(1) : '—'}</td>
          <td><span class="status-badge ${statusClass}">${window.ui.escapeHtml(statusLabel)}</span></td>
          <td>${actionButton}</td>
        </tr>
      `;
    }).join('');
  }

  function updateButtons() {
    const hasAllocated = batches.some(b => b.status === 'allocated');
    const hasCooking = batches.some(b => b.status === 'cooking');
    const allCooking = batches.length > 0 && batches.every(b => b.status === 'cooking' || b.status === 'yield_recorded' || b.status === 'reconciled');

    startCookingBtn.disabled = !hasAllocated;
    completeCookingBtn.disabled = !hasCooking && !allCooking;

    if (batches.every(b => b.status === 'yield_recorded' || b.status === 'reconciled')) {
      productionStatus.textContent = 'All batches completed. Proceed to Chef Log for yield entry.';
      productionStatus.className = 'alert alert-success';
    } else if (allCooking) {
      productionStatus.textContent = 'Cooking in progress. Mark as completed when ready.';
      productionStatus.className = 'alert alert-info';
    } else if (hasAllocated) {
      productionStatus.textContent = 'Stock allocated. Start cooking when ready.';
      productionStatus.className = 'alert alert-info';
    } else {
      productionStatus.textContent = 'Production workflow in progress.';
      productionStatus.className = 'alert alert-info';
    }
  }

  async function updateBatchStatus(batchId, newStatus) {
    try {
      await window.api.apiRequest(`/production/batches/${batchId}/status`, {
        method: 'POST',
        body: JSON.stringify({ status: newStatus })
      });
      await loadProduction();
      window.ui.showToast(`Batch status updated to ${newStatus}`, 'success');
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to update batch status.'), 'error');
    }
  }

  batchTableBody.addEventListener('click', (event) => {
    if (!(event.target instanceof Element)) return;
    const button = event.target.closest('button[data-action][data-batch-id]');
    if (!button) return;
    const batchId = Number(button.dataset.batchId);
    if (!Number.isSafeInteger(batchId)) return;
    if (button.dataset.action === 'start') {
      updateBatchStatus(batchId, 'cooking');
    } else if (button.dataset.action === 'complete') {
      updateBatchStatus(batchId, 'yield_recorded');
    }
  });

  if (startCookingBtn) {
    startCookingBtn.addEventListener('click', async () => {
      const allocatedBatches = batches.filter(b => b.status === 'allocated');
      for (const batch of allocatedBatches) {
        await updateBatchStatus(batch.batch_id, 'cooking');
      }
    });
  }

  if (completeCookingBtn) {
    completeCookingBtn.addEventListener('click', async () => {
      const cookingBatches = batches.filter(b => b.status === 'cooking');
      for (const batch of cookingBatches) {
        await updateBatchStatus(batch.batch_id, 'yield_recorded');
      }
    });
  }

  await loadDishes();
  await loadProduction();
});
