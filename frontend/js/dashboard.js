document.addEventListener('DOMContentLoaded', async () => {
  const summaryRoot = document.querySelector('#dashboardSummary');
  const toUseBody = document.querySelector('#toUseBody');
  const statusAlert = document.querySelector('#statusAlert');
  const eodButton = document.querySelector('#generateEod');
  const eodProgress = document.querySelector('#eodProgress');
  const eodSummaryState = document.querySelector('#eodSummaryState');

  function renderLoadingState() {
    if (toUseBody) {
      toUseBody.innerHTML = '<tr><td colspan="6"><div class="loading-state">Loading service data…</div></td></tr>';
    }
    if (statusAlert) {
      statusAlert.innerHTML = '<div class="alert alert-info mb-0">Checking kitchen readiness…</div>';
    }
  }

  function renderEmptyState(message) {
    if (toUseBody) {
      toUseBody.innerHTML = `<tr><td colspan="6"><div class="empty-state small">${message}</div></td></tr>`;
    }
  }

  renderLoadingState();

  try {
    const summary = await window.api.apiRequest('/dashboard/summary');
    const dateLabel = new Date().toLocaleString();

    const service = summary.service || 'No active service';
    const statusText = summary.service_status || {};
    const eod = summary.eod_status || {};

    if (document.querySelector('#currentDate')) {
      document.querySelector('#currentDate').textContent = dateLabel;
    }
    if (document.querySelector('#activeService')) {
      document.querySelector('#activeService').textContent = service;
    }
    if (document.querySelector('#serviceStatusValue')) {
      document.querySelector('#serviceStatusValue').textContent = statusText.production_status || 'pending';
    }
    if (document.querySelector('#chefLogStatus')) {
      document.querySelector('#chefLogStatus').textContent = statusText.chef_log_status || 'missing';
    }
    if (document.querySelector('#ordersCount')) {
      document.querySelector('#ordersCount').textContent = summary.total_orders ?? 0;
    }

    const rows = summary.to_use || [];
    if (!rows.length) {
      renderEmptyState('No ingredients required for the current service yet. Continue recording kitchen services to unlock the pull list.');
    } else {
      toUseBody.innerHTML = rows.map((row) => {
        const theoretical = Number(row.theoretical_quantity || 0);
        const predicted = Number(row.predicted_quantity || 0);
        const available = Number(row.available_quantity || 0);
        const shortage = Number(row.shortage_quantity || 0);
        const predictedShortage = Number(row.predicted_shortage_quantity || 0);
        const statusClass = shortage > 0 ? 'status-danger' : 'status-success';
        const statusTextLabel = shortage > 0 ? 'Shortage' : 'Ready';
        const predictionStatus = row.prediction_status || 'unavailable';
        const predictionSource = row.prediction_source || 'none';
        const hasPrediction = predictionStatus !== 'unavailable' && predicted !== theoretical;

        return `
          <tr>
            <td>${row.ingredient_name}</td>
            <td>${theoretical.toFixed(2)}${hasPrediction ? ` <small class="text-muted">(SOP)</small>` : ''}</td>
            <td>${predicted.toFixed(2)}${hasPrediction ? ` <small class="text-${predictionStatus === 'ok' ? 'success' : 'warning'}">(${predictionSource})</small>` : ''}</td>
            <td>${available.toFixed(2)}</td>
            <td>${shortage > 0 ? shortage.toFixed(2) : '0.00'}${predictedShortage > shortage ? ` <small class="text-warning">(pred: ${predictedShortage.toFixed(2)})</small>` : ''}</td>
            <td><span class="status-badge ${statusClass}">${statusTextLabel}</span></td>
          </tr>
        `;
      }).join('');
    }

    const alerts = [];
    if (eod.missing_yield_entries && eod.missing_yield_entries.length) {
      alerts.push('Missing yield entries for one or more services.');
    }
    if (eod.unreconciled_services && eod.unreconciled_services.length) {
      alerts.push('One or more services remain unreconciled.');
    }
    if (rows.some((row) => Number(row.shortage_quantity || 0) > 0)) {
      alerts.push('Inventory shortage detected for the active service.');
    }

    if (alerts.length) {
      statusAlert.innerHTML = alerts.map((alertText) => `<div class="alert alert-warning mb-2">${alertText}</div>`).join('');
    } else {
      statusAlert.innerHTML = '<div class="alert alert-success mb-0">No active shortages or missing inputs.</div>';
    }

    const variance = summary.post_cooking_variance || [];
    if (variance.length && document.querySelector('#varianceText')) {
      const latest = variance[variance.length - 1];
      document.querySelector('#varianceText').textContent = `${Number(latest.variance || 0).toFixed(2)}%`;
    }

    if (document.querySelector('#latestReconciliation')) {
      document.querySelector('#latestReconciliation').textContent = summary.service_status && summary.service_status.reconciliation_status
        ? summary.service_status.reconciliation_status
        : 'pending';
    }

    // Update EOD progress
    if (eodProgress && eodSummaryState) {
      const progressPercent = eod.progress_percent || 0;
      eodProgress.style.width = `${progressPercent}%`;
      eodSummaryState.textContent = eod.ready ? 'Ready' : 'Pending';
    }

    if (eodButton) {
      eodButton.disabled = !eod.ready;
      eodButton.title = eod.ready ? 'Generate end-of-day summary' : 'Summary is unavailable until the day is reconciled';
      eodButton.onclick = async () => {
        if (!eod.ready) return;
        eodButton.disabled = true;
        try {
          await window.api.apiRequest(`/reports/eod/${new Date().toISOString().slice(0, 10)}`, { method: 'POST' });
          window.ui.showToast('End-of-day summary generated.', 'success');
        } catch (error) {
          window.ui.showToast(window.ui.sanitizeUserError(error), 'error');
          eodButton.disabled = false;
        }
      };
    }

    if (summaryRoot) {
      summaryRoot.classList.remove('d-none');
    }
  } catch (error) {
    const friendlyError = window.ui.sanitizeUserError(error, 'No service data is available yet. Set a daily menu and lock a service first.');
    renderEmptyState(friendlyError);
    if (statusAlert) {
      statusAlert.innerHTML = `<div class="alert alert-warning mb-0">${friendlyError}</div>`;
    }
    window.ui.showToast(friendlyError, 'warning');
  }
});