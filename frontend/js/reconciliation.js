document.addEventListener('DOMContentLoaded', async () => {
  const tableBody = document.querySelector('#reconciliationTableBody');
  const detailPanel = document.querySelector('#detailPanel');
  const detailContent = document.querySelector('#detailContent');

  async function loadReconciliations() {
    try {
      const menuData = await window.api.apiRequest('/menu/today');
      const menus = menuData.menu || [];

      if (!menus.length) {
        tableBody.innerHTML = '<tr><td colspan="8" class="text-center">No services found</td></tr>';
        return;
      }

      const rows = [];
      for (const menu of menus) {
        try {
          const recon = await window.api.apiRequest(`/reconciliation/service/${menu.menu_id}`);
          if (recon && recon.id) {
            const actualCost = Number(recon.total_cost || 0);
            const marketCost = Number(recon.market_cost || 0);
            const variance = actualCost - marketCost;
            const variancePercent = marketCost > 0 ? ((variance / marketCost) * 100).toFixed(1) : 0;
            const varianceClass = variance > 0 ? 'text-danger' : variance < 0 ? 'text-success' : 'text-secondary';

            rows.push({
              ...recon,
              service_date: menu.service_date,
              meal_service: menu.meal_service,
              variance,
              variancePercent,
              varianceClass
            });
          }
        } catch (error) {
          console.log(`Service ${menu.menu_id} not reconciled yet`);
        }
      }

      if (!rows.length) {
        tableBody.innerHTML = '<tr><td colspan="8" class="text-center">No reconciliations available yet</td></tr>';
        return;
      }

      tableBody.innerHTML = rows.map(recon => `
        <tr>
          <td>${recon.service_date}</td>
          <td>${recon.meal_service}</td>
          <td>${Number(recon.total_raw_material_used || 0).toFixed(2)} kg</td>
          <td>₹${Number(recon.total_cost || 0).toFixed(2)}</td>
          <td>₹${Number(recon.market_cost || 0).toFixed(2)}</td>
          <td class="${recon.varianceClass}">
            ${recon.variance > 0 ? '+' : ''}₹${recon.variance.toFixed(2)}
            <small>(${recon.variancePercent > 0 ? '+' : ''}${recon.variancePercent}%)</small>
          </td>
          <td><span class="status-badge status-success">${recon.status}</span></td>
          <td><button class="btn btn-sm btn-outline-primary view-detail" data-menu-id="${recon.daily_menu_id}">View</button></td>
        </tr>
      `).join('');

      document.querySelectorAll('.view-detail').forEach(btn => {
        btn.addEventListener('click', () => showDetail(btn.dataset.menuId));
      });
    } catch (error) {
      tableBody.innerHTML = `<tr><td colspan="8" class="text-center text-danger">${window.ui.sanitizeUserError(error)}</td></tr>`;
    }
  }

  async function showDetail(menuId) {
    try {
      const recon = await window.api.apiRequest(`/reconciliation/service/${menuId}`);

      detailContent.innerHTML = `
        <div class="row">
          <div class="col-md-6">
            <h6>Cost Summary</h6>
            <table class="table table-sm">
              <tr>
                <td>Total Raw Material Used:</td>
                <td class="text-end fw-bold">${Number(recon.total_raw_material_used || 0).toFixed(2)} kg</td>
              </tr>
              <tr>
                <td>Actual Cost (Purchase Price):</td>
                <td class="text-end fw-bold">₹${Number(recon.total_cost || 0).toFixed(2)}</td>
              </tr>
              <tr>
                <td>Market Reference Cost:</td>
                <td class="text-end fw-bold">₹${Number(recon.market_cost || 0).toFixed(2)}</td>
              </tr>
              <tr class="${(recon.total_cost - recon.market_cost) > 0 ? 'table-danger' : 'table-success'}">
                <td>Cost Variance:</td>
                <td class="text-end fw-bold">
                  ${(recon.total_cost - recon.market_cost) > 0 ? '+' : ''}₹${(recon.total_cost - recon.market_cost).toFixed(2)}
                </td>
              </tr>
            </table>
          </div>
          <div class="col-md-6">
            <h6>Service Information</h6>
            <table class="table table-sm">
              <tr>
                <td>Status:</td>
                <td class="text-end"><span class="status-badge status-success">${recon.status}</span></td>
              </tr>
              <tr>
                <td>Reconciled At:</td>
                <td class="text-end">${recon.reconciled_at ? new Date(recon.reconciled_at).toLocaleString() : 'N/A'}</td>
              </tr>
            </table>
            <div class="alert alert-info mt-3">
              <small><strong>Note:</strong> Market cost is for reference only. Actual purchase cost is used for accounting.</small>
            </div>
          </div>
        </div>
      `;

      detailPanel.classList.remove('d-none');
      detailPanel.scrollIntoView({ behavior: 'smooth' });
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to load reconciliation details'), 'error');
    }
  }

  await loadReconciliations();
});
