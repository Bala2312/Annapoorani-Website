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
      toUseBody.innerHTML = `<tr><td colspan="6"><div class="empty-state small">${window.ui.escapeHtml(message)}</div></td></tr>`;
    }
  }

  function renderEodCostSummary(report) {
    const root = document.querySelector('#eodCostSummary');
    const body = document.querySelector('#eodCostSummaryBody');
    if (!root || !body) return;
    const analysis = report.cost_analysis || {};
    const money = (value) => value == null ? 'Unavailable' : `₹${Number(value).toFixed(2)}`;
    const costMessage = analysis.market_cost_complete
      ? 'All reported ingredient costs were matched to real market prices.'
      : `Market cost is partial. Missing: ${(analysis.missing_market_price_ingredients || []).map(window.ui.escapeHtml).join(', ') || 'price data'}.`;
    const profitMessage = analysis.rough_profit_or_loss_excluding_gst == null
      ? 'Rough profit/loss is unavailable until every order and ingredient has a real price.'
      : `${window.ui.escapeHtml(analysis.profit_label)}: ${money(analysis.rough_profit_or_loss_excluding_gst)}`;

    body.innerHTML = `
      <div class="row g-3 mb-3">
        <div class="col-md-3"><strong>Orders</strong><div>${Number(analysis.orders_count || 0)}</div></div>
        <div class="col-md-3"><strong>Revenue before GST</strong><div>${money(analysis.revenue_subtotal_excluding_gst)}</div></div>
        <div class="col-md-3"><strong>GST${analysis.gst_rate_percent == null ? '' : ` (${Number(analysis.gst_rate_percent)}%)`}</strong><div>${money(analysis.gst_amount)}</div></div>
        <div class="col-md-3"><strong>Ingredient market cost</strong><div>${money(analysis.ingredient_market_cost)}</div></div>
      </div>
      <p class="mb-2"><strong>${profitMessage}</strong></p>
      <p class="small text-muted">${costMessage} Price reporting dates: ${window.ui.escapeHtml((analysis.price_reporting_dates || []).join(', ') || 'none')}.</p>
      <div class="table-responsive">
        <table class="table table-sm">
          <thead><tr><th>Ingredient</th><th>Used + waste</th><th>₹/kg</th><th>Markets</th><th>Cost</th><th>Source</th></tr></thead>
          <tbody>${(analysis.ingredients || []).map((item) => `
            <tr>
              <td>${window.ui.escapeHtml(item.ingredient_name)}</td>
              <td>${Number(item.quantity_costed || 0).toFixed(3)} ${window.ui.escapeHtml(item.unit || '')}</td>
              <td>${item.price_per_kg == null ? '—' : money(item.price_per_kg)}</td>
              <td>${Number(item.market_count || 0)}</td>
              <td>${money(item.ingredient_cost)}</td>
              <td>${window.ui.escapeHtml(item.usage_source || '')}</td>
            </tr>
          `).join('') || '<tr><td colspan="6">No ingredient usage was available.</td></tr>'}</tbody>
        </table>
      </div>
      <p class="small mb-0">${window.ui.escapeHtml(analysis.overhead_excluded_note || '')}</p>
    `;
    root.classList.remove('d-none');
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
      document.querySelector('#ordersCount').textContent = summary.order_count ?? summary.total_orders ?? 0;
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
        const predictionClass = predictionStatus === 'ok' ? 'success' : 'warning';
        const hasPrediction = predictionStatus !== 'unavailable' && predicted !== theoretical;

        return `
          <tr>
            <td>${window.ui.escapeHtml(row.ingredient_name)}</td>
            <td>${theoretical.toFixed(2)}${hasPrediction ? ` <small class="text-muted">(SOP)</small>` : ''}</td>
            <td>${predicted.toFixed(2)}${hasPrediction ? ` <small class="text-${predictionClass}">(${window.ui.escapeHtml(predictionSource)})</small>` : ''}</td>
            <td>${available.toFixed(2)}</td>
            <td>${shortage > 0 ? shortage.toFixed(2) : '0.00'}${predictedShortage > shortage ? ` <small class="text-warning">(pred: ${predictedShortage.toFixed(2)})</small>` : ''}</td>
            <td><span class="status-badge ${statusClass}">${statusTextLabel}</span></td>
          </tr>
        `;
      }).join('');
    }

    const shortItems = rows.filter((row) => Number(row.shortage_quantity || 0) > 0).length;
    if (document.querySelector('#stockAlertsValue')) {
      document.querySelector('#stockAlertsValue').textContent = String(shortItems);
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
      const reportDate = summary.service_date;
      const canGenerateEod = Boolean((eod.can_generate || eod.ready) && reportDate);
      eodButton.disabled = !canGenerateEod;
      eodButton.title = canGenerateEod
        ? `Generate the ${reportDate} summary using measured Chef Log data where available and SOP estimates otherwise`
        : 'Open a service before generating the daily summary';
      eodButton.onclick = async () => {
        if (!canGenerateEod) return;
        eodButton.disabled = true;
        try {
          const report = await window.api.apiRequest(`/reports/eod/${encodeURIComponent(reportDate)}`, { method: 'POST' });
          renderEodCostSummary(report);
          window.ui.showToast('End-of-day summary generated.', 'success');
        } catch (error) {
          window.ui.showToast(window.ui.sanitizeUserError(error), 'error');
          eodButton.disabled = !canGenerateEod;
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
      statusAlert.innerHTML = `<div class="alert alert-warning mb-0">${window.ui.escapeHtml(friendlyError)}</div>`;
    }
    window.ui.showToast(friendlyError, 'warning');
  }
});