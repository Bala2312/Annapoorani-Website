document.addEventListener('DOMContentLoaded', async () => {
  const dailySummary = document.querySelector('#dailySummaryCard');
  const weeklyReport = document.querySelector('#weeklyReportCard');
  const forecastCard = document.querySelector('#forecastCard');
  const recommendationList = document.querySelector('#recommendationList');
  const status = document.querySelector('#reportsStatus');

  function renderEmpty(target, message) {
    if (target) {
      target.innerHTML = `<div class="empty-state">${message}</div>`;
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
  if (recommendationList) {
    recommendationList.innerHTML = '<li class="list-group-item"><div class="loading-state">Loading purchase guidance…</div></li>';
  }

  try {
    const eod = await window.api.apiRequest('/reports/eod');
    const weekly = await window.api.apiRequest('/reports/weekly');
    const recommendations = await window.api.apiRequest('/reports/purchase-recommendations');
    const forecast = await window.api.apiRequest('/reports/forecast');

    if (dailySummary) {
      const summary = eod.summaries && eod.summaries.length ? eod.summaries[0] : eod;
      dailySummary.innerHTML = `
        <h5>Daily Summary</h5>
        <ul class="list-group list-group-flush">
          <li class="list-group-item"><span>Date</span><strong>${summary.business_date || summary.date || 'N/A'}</strong></li>
          <li class="list-group-item"><span>Total orders</span><strong>${summary.total_orders ?? 0}</strong></li>
          <li class="list-group-item"><span>Status</span><strong>${summary.service_reconciliation_status || 'pending'}</strong></li>
          <li class="list-group-item"><span>Ready</span><strong>${summary.ready ? 'Yes' : 'No'}</strong></li>
        </ul>
      `;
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
            <li class="list-group-item"><span>Orders by day</span><strong>${JSON.stringify(data.orders_by_day || {})}</strong></li>
            <li class="list-group-item"><span>Top ingredients</span><strong>${JSON.stringify(data.top_consumed_ingredients || {})}</strong></li>
          </ul>
        `;
      }
    }

    if (forecastCard) {
      const forecastMessage = forecast && forecast.message ? forecast.message : 'No historical data available yet. Forecasting will unlock as usage grows.';
      forecastCard.innerHTML = `
        <h5>Forecast</h5>
        <div class="alert ${forecast && forecast.available ? 'alert-success' : 'alert-info'} mb-0">
          ${forecastMessage}
        </div>
      `;
    }

    if (recommendationList) {
      const rows = recommendations && recommendations.recommendations ? recommendations.recommendations : [];
      if (!rows.length) {
        recommendationList.innerHTML = '<li class="list-group-item"><div class="empty-state small">No purchase recommendations right now. Inventory levels are within the current target range.</div></li>';
      } else {
        recommendationList.innerHTML = rows.map((item) => `
          <li class="list-group-item d-flex justify-content-between align-items-center">
            <span>${item.ingredient_name}</span>
            <span class="status-badge status-secondary">${Number(item.recommended_order_quantity).toFixed(2)} ${item.unit || ''}</span>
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
      recommendationList.innerHTML = `<li class="list-group-item"><div class="empty-state small text-warning">${message}</div></li>`;
    }
    if (status) {
      status.textContent = message;
      status.className = 'alert alert-warning mt-3';
    }
  }
});
