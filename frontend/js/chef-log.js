document.addEventListener('DOMContentLoaded', async () => {
  const pendingList = document.querySelector('#pendingLogList');
  const status = document.querySelector('#chefLogStatus');

  function setStatus(message, variant = 'info') {
    if (!status) return;
    status.textContent = message;
    status.className = `alert alert-${variant} mt-3 ${message ? '' : 'd-none'}`;
    if (!message) {
      status.classList.add('d-none');
    }
  }

  async function loadPendingLogs() {
    if (!pendingList) return;
    pendingList.innerHTML = '<div class="loading-state">Loading pending kitchen logs…</div>';

    try {
      const data = await window.api.apiRequest('/chef-log/pending');
      const logs = data.logs || [];
      if (!logs.length) {
        pendingList.innerHTML = '<div class="empty-state">No production batches available for yield recording.</div>';
        setStatus('', 'info');
        return;
      }

      pendingList.innerHTML = logs.map((log) => `
        <div class="panel-shell mb-3">
          <div class="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
            <div>
              <strong>Production batch #${log.batch_id}</strong>
              <div class="small text-muted">Planned quantity: ${Number(log.planned_quantity || 0).toFixed(2)}</div>
            </div>
            <span class="status-badge status-secondary">Pending</span>
          </div>
          <form class="yield-form" data-batch-id="${log.batch_id}">
            <input type="hidden" name="production_batch_id" value="${log.batch_id}" />
            <div class="row g-3 align-items-end">
              <div class="col-md-4">
                <label class="form-label">Actual yield</label>
                <input type="number" class="form-control" name="actual_yield" min="0" step="0.1" placeholder="e.g. 12.5" required />
              </div>
              <div class="col-md-8">
                <label class="form-label">Chef observation / remarks</label>
                <textarea class="form-control" name="remarks" rows="2" placeholder="extra 4 idlis, short 200ml sambar, higher moisture today"></textarea>
              </div>
            </div>
            <button type="submit" class="btn btn-primary mt-3">Submit yield</button>
          </form>
        </div>
      `).join('');

      pendingList.querySelectorAll('.yield-form').forEach((form) => {
        form.addEventListener('submit', async (event) => {
          event.preventDefault();
          const formData = new FormData(form);
          const payload = {
            production_batch_id: Number(formData.get('production_batch_id')),
            actual_yield: Number(formData.get('actual_yield')),
            remarks: String(formData.get('remarks') || ''),
          };

          if (!payload.production_batch_id || !Number.isFinite(payload.actual_yield) || payload.actual_yield < 0) {
            setStatus('Please provide a valid actual yield before submitting.', 'warning');
            return;
          }

          const button = form.querySelector('button[type="submit"]');
          const originalText = button.textContent;
          button.disabled = true;
          button.classList.add('btn-spinner');
          button.textContent = '';

          try {
            const result = await window.api.apiRequest('/chef-log/submit', {
              method: 'POST',
              body: JSON.stringify(payload),
            });
            const variance = Number(result.variance || 0).toFixed(2);
            setStatus(`Yield recorded successfully. Variance: ${variance}`, 'success');
            window.ui.showToast('Yield recorded successfully', 'success');
            await loadPendingLogs();
          } catch (error) {
            const message = window.ui.sanitizeUserError(error, 'Unable to save the yield log. Please try again.');
            setStatus(message, 'danger');
            window.ui.showToast(message, 'error');
          } finally {
            button.disabled = false;
            button.classList.remove('btn-spinner');
            button.textContent = originalText;
          }
        });
      });
    } catch (error) {
      const message = window.ui.sanitizeUserError(error, 'Unable to load chef logs. Please try again.');
      pendingList.innerHTML = `<div class="empty-state text-warning">${message}</div>`;
      setStatus(message, 'warning');
    }
  }

  await loadPendingLogs();
});
