document.addEventListener('DOMContentLoaded', async () => {
  const dailySummary = document.querySelector('#dailySummaryCard');
  const weeklyReport = document.querySelector('#weeklyReportCard');
  const forecastCard = document.querySelector('#forecastCard');
  const recommendationList = document.querySelector('#recommendationList');
  const forecastValidationBody = document.querySelector('#forecastValidationBody');
  const marketPricesBody = document.querySelector('#marketPricesBody');
  const refreshMarketPricesButton = document.querySelector('#refreshMandiPrices');
  const status = document.querySelector('#reportsStatus');
  const money = (value) => value == null ? 'Unavailable' : `₹${Number(value).toFixed(2)}`;

  function renderMarketPrices(data) {
    if (!marketPricesBody) return;
    const syncStatus = data.status || {};
    const rows = data.items || [];
    if (!rows.length) {
      marketPricesBody.innerHTML = `
        <div class="alert alert-warning">No cached Tamil Nadu market prices are available.</div>
        <p class="small text-muted mb-0">${window.ui.escapeHtml(syncStatus.error || 'Refresh the provider or check the scheduled sync job.')}</p>
      `;
      return;
    }
    const staleMessage = syncStatus.status === 'failed' || syncStatus.status === 'stale'
      ? `<div class="alert alert-warning">Latest refresh failed; showing stored prices from ${window.ui.escapeHtml(data.reporting_date || 'an earlier reporting date')}. ${window.ui.escapeHtml(syncStatus.error || '')}</div>`
      : '';
    marketPricesBody.innerHTML = `
      ${staleMessage}
      <p class="small text-muted">
        Reporting date: <strong>${window.ui.escapeHtml(data.reporting_date || 'unknown')}</strong>.
        Values are the average of reported market modal prices, converted from ₹/quintal to ₹/kg.
        Source: AGMARKNET via data.gov.in / Dharun Mandi API.
      </p>
      <div class="table-responsive" style="max-height: 420px; overflow:auto;">
        <table class="table table-sm">
          <thead><tr><th>Commodity</th><th>Avg ₹/kg</th><th>Markets</th><th>Range ₹/kg</th></tr></thead>
          <tbody>${rows.map((item) => `
            <tr>
              <td>${window.ui.escapeHtml(item.commodity)}</td>
              <td>${item.average_modal_price_per_kg == null ? '—' : money(item.average_modal_price_per_kg)}</td>
              <td>${Number(item.market_count || 0)}</td>
              <td>${item.minimum_price_per_kg == null ? '—' : `${money(item.minimum_price_per_kg)}–${money(item.maximum_price_per_kg)}`}</td>
            </tr>
          `).join('')}</tbody>
        </table>
      </div>
      <p class="small text-muted mb-0">Last sync attempt: ${window.ui.escapeHtml(syncStatus.last_attempt_at || 'not recorded')} · records stored: ${Number(syncStatus.record_count || 0)}.</p>
    `;
  }

  function renderEmpty(target, message) {
    if (target) {
      target.innerHTML = `<div class="empty-state">${window.ui.escapeHtml(message)}</div>`;
    }
  }

  function renderLoading(target, label) {
    if (target) {
      target.innerHTML = `<div class="loading-state">${label}</div>`;
    }
  }

  renderLoading(dailySummary, 'Loading daily summary…');
  renderLoading(weeklyReport, 'Loading weekly insights…');
  renderLoading(forecastCard, 'Checking forecast readiness…');
  renderLoading(forecastValidationBody, 'Checking measured cooking results…');
  renderLoading(marketPricesBody, 'Loading dated wholesale prices…');
  if (recommendationList) {
    recommendationList.innerHTML = '<li class="list-group-item"><div class="loading-state">Loading purchase guidance…</div></li>';
  }

  try {
    const eod = await window.api.apiRequest('/reports/eod');
    const weekly = await window.api.apiRequest('/reports/weekly');
    const recommendations = await window.api.apiRequest('/reports/purchase-recommendations');
    const forecast = await window.api.apiRequest('/reports/forecast');
    const marketPrices = await window.api.apiRequest('/reports/market-prices');
    const forecastValidation = await window.api.apiRequest('/reports/forecast-validation');

    if (dailySummary) {
      const hasGeneratedSummary = Boolean(eod.summaries && eod.summaries.length);
      if (!hasGeneratedSummary) {
        renderEmpty(dailySummary, 'No EOD summary has been generated yet. Use Generate EOD on the Dashboard after opening a service.');
      } else {
        const summary = eod.summaries[0];
        const costs = summary.cost_analysis || {};
        dailySummary.innerHTML = `
          <h5>Daily Summary</h5>
          <ul class="list-group list-group-flush">
            <li class="list-group-item"><span>Date</span><strong>${window.ui.escapeHtml(summary.business_date || summary.date || 'N/A')}</strong></li>
            <li class="list-group-item"><span>Total orders</span><strong>${Number(summary.total_orders || 0)}</strong></li>
            <li class="list-group-item"><span>Status</span><strong>${window.ui.escapeHtml(summary.service_reconciliation_status || 'pending')}</strong></li>
            <li class="list-group-item"><span>Ready</span><strong>${summary.ready ? 'Yes' : 'No'}</strong></li>
            <li class="list-group-item"><span>Revenue before GST</span><strong>${money(costs.revenue_subtotal_excluding_gst)}</strong></li>
            <li class="list-group-item"><span>GST${costs.gst_rate_percent == null ? '' : ` (${Number(costs.gst_rate_percent)}%)`}</span><strong>${money(costs.gst_amount)}</strong></li>
            <li class="list-group-item"><span>Ingredient market cost</span><strong>${money(costs.ingredient_market_cost)}</strong></li>
            <li class="list-group-item"><span>Rough result</span><strong>${costs.rough_profit_or_loss_excluding_gst == null ? 'Unavailable' : `${window.ui.escapeHtml(costs.profit_label)} ${money(costs.rough_profit_or_loss_excluding_gst)}`}</strong></li>
          </ul>
          <p class="small text-muted mt-2">Market price reporting dates: ${window.ui.escapeHtml((costs.price_reporting_dates || []).join(', ') || 'none')}. Usage source: ${window.ui.escapeHtml(costs.usage_source || 'not recorded')}.</p>
          ${costs.missing_market_price_ingredients && costs.missing_market_price_ingredients.length
            ? `<p class="small text-warning">Unpriced ingredients/items: ${window.ui.escapeHtml(costs.missing_market_price_ingredients.join(', '))}. Partial costs are not treated as profit.</p>`
            : ''}
          <p class="small text-muted mt-2">${window.ui.escapeHtml(costs.overhead_excluded_note || '')}</p>
        `;
      }
    }

    if (weeklyReport) {
      const data = weekly || {};
      const hasWeekData = data.available || (data.orders_by_day && Object.keys(data.orders_by_day).length) || (data.top_consumed_ingredients && Object.keys(data.top_consumed_ingredients).length);
      if (!hasWeekData) {
        renderEmpty(weeklyReport, 'No historical data available yet. Continue recording kitchen services to unlock this insight.');
      } else {
        weeklyReport.innerHTML = `
          <h5>Weekly Report</h5>
          <ul class="list-group list-group-flush">
            <li class="list-group-item"><span>Available</span><strong>${data.available ? 'Yes' : 'No'}</strong></li>
            <li class="list-group-item"><span>Orders by day</span><strong>${window.ui.escapeHtml(JSON.stringify(data.orders_by_day || {}))}</strong></li>
            <li class="list-group-item"><span>Top ingredients</span><strong>${window.ui.escapeHtml(JSON.stringify(data.top_consumed_ingredients || {}))}</strong></li>
          </ul>
        `;
      }
    }

    if (forecastCard) {
      const forecastMessage = forecast && forecast.message ? forecast.message : 'No historical data available yet. Forecasting will unlock as usage grows.';
      forecastCard.innerHTML = `
        <h5>Forecast</h5>
        <div class="alert ${forecast && forecast.available ? 'alert-success' : 'alert-info'} mb-0">
          ${window.ui.escapeHtml(forecastMessage)}
        </div>
      `;
    }

    if (forecastValidationBody) {
      const validationRows = forecastValidation.comparisons || [];
      forecastValidationBody.innerHTML = `
        <p><strong>Status:</strong> ${window.ui.escapeHtml(forecastValidation.status || 'pending')}</p>
        <p><strong>Measured ingredients:</strong> ${Number(forecastValidation.measured_ingredient_count || 0)}
          · <strong>Measured batches:</strong> ${Number(forecastValidation.measured_batch_count || 0)} / ${Number(forecastValidation.production_batch_count || 0)}</p>
        <p><strong>Mean absolute percentage error:</strong> ${forecastValidation.mean_absolute_percentage_error == null ? 'Pending measured results' : `${Number(forecastValidation.mean_absolute_percentage_error).toFixed(1)}%`}</p>
        <p class="small text-muted">${window.ui.escapeHtml(forecastValidation.message || '')}</p>
        <div class="table-responsive"><table class="table table-sm">
          <thead><tr><th>Ingredient</th><th>Saved forecast</th><th>Measured used + waste</th><th>Absolute error</th></tr></thead>
          <tbody>${validationRows.map((item) => `
            <tr>
              <td>${window.ui.escapeHtml(item.ingredient_name)}</td>
              <td>${Number(item.predicted_quantity).toFixed(3)} ${window.ui.escapeHtml(item.unit || '')}</td>
              <td>${Number(item.actual_quantity).toFixed(3)} ${window.ui.escapeHtml(item.unit || '')}</td>
              <td>${Number(item.absolute_error).toFixed(3)} ${window.ui.escapeHtml(item.unit || '')}</td>
            </tr>
          `).join('') || '<tr><td colspan="4">No measured cooking results for this date.</td></tr>'}</tbody>
        </table></div>
      `;
    }

    renderMarketPrices(marketPrices);

    if (recommendationList) {
      const rows = recommendations && recommendations.recommendations ? recommendations.recommendations : [];
      if (!rows.length) {
        recommendationList.innerHTML = '<li class="list-group-item"><div class="empty-state small">No purchase recommendations right now. Inventory levels are within the current target range.</div></li>';
      } else {
        recommendationList.innerHTML = rows.map((item) => `
          <li class="list-group-item d-flex justify-content-between align-items-center">
            <span>${window.ui.escapeHtml(item.ingredient_name)}</span>
            <span class="status-badge status-secondary">${Number(item.recommended_order_quantity).toFixed(2)} ${window.ui.escapeHtml(item.unit || '')}</span>
          </li>
        `).join('');
      }
    }

    if (status) {
      status.textContent = 'Reports loaded successfully.';
      status.className = 'alert alert-success mt-3';
    }
  } catch (error) {
    const message = window.ui.sanitizeUserError(error, 'Unable to load reports. Please try again.');
    renderEmpty(dailySummary, 'No daily summary is available yet.');
    renderEmpty(weeklyReport, 'No weekly report data is available yet.');
    renderEmpty(forecastCard, 'Forecasting is not enabled for the current dataset.');
    if (recommendationList) {
      recommendationList.innerHTML = `<li class="list-group-item"><div class="empty-state small text-warning">${window.ui.escapeHtml(message)}</div></li>`;
    }
    renderEmpty(forecastValidationBody, 'Daily forecast validation is unavailable.');
    renderEmpty(marketPricesBody, message);
    if (status) {
      status.textContent = message;
      status.className = 'alert alert-warning mt-3';
    }
  }

  if (refreshMarketPricesButton) {
    refreshMarketPricesButton.addEventListener('click', async () => {
      refreshMarketPricesButton.disabled = true;
      refreshMarketPricesButton.textContent = 'Refreshing…';
      try {
        const result = await window.api.apiRequest('/reports/market-prices/refresh', { method: 'POST' });
        const latest = await window.api.apiRequest('/reports/market-prices');
        renderMarketPrices(latest);
        window.ui.showToast(
          result.status === 'stale' ? 'Refresh failed; stored market prices remain available.' : 'Tamil Nadu market prices refreshed.',
          result.status === 'stale' ? 'warning' : 'success',
        );
      } catch (error) {
        const message = window.ui.sanitizeUserError(error, 'Unable to refresh mandi prices.');
        window.ui.showToast(message, 'error');
      } finally {
        refreshMarketPricesButton.disabled = false;
        refreshMarketPricesButton.textContent = 'Refresh prices';
      }
    });
  }
});
