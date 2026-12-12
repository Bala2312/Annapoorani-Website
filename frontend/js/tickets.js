document.addEventListener('DOMContentLoaded', () => {
  const rows = document.querySelector('#adminTicketRows');
  const detail = document.querySelector('#ticketDetail');
  const statusEl = document.querySelector('#ticketAdminStatus');
  const esc = window.ui.escapeHtml;
  let tickets = [];
  let page = 1;
  const pageSize = 20;
  let pages = 0;
  const showStatus = (message, variant = 'info') => {
    statusEl.textContent = message;
    statusEl.className = `alert alert-${variant}`;
  };

  async function loadTickets() {
    const selected = document.querySelector('#ticketStatusFilter').value;
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (selected) params.set('status', selected);
    try {
      const data = await window.api.apiRequest(`/support/tickets?${params}`);
      tickets = data.tickets || [];
      page = data.page || 1;
      pages = data.pages || 0;
      rows.innerHTML = tickets.length ? tickets.map((ticket) => `
        <tr class="ticket-row" data-ticket-id="${Number(ticket.id)}" tabindex="0" role="button">
          <td><strong>Ticket #${Number(ticket.id)} · ${esc(ticket.subject)}</strong><br><small class="text-muted">${new Date(ticket.created_at).toLocaleString()}</small></td>
          <td>${esc(ticket.customer.name)}<br><small>${esc(ticket.customer.email || ticket.customer.phone || 'No contact')}</small></td>
          <td>${ticket.order_id ? `#${Number(ticket.order_id)}` : '—'}</td>
          <td>${esc(ticket.status.replaceAll('_', ' '))}</td>
        </tr>`).join('') : '<tr><td colspan="4" class="text-muted">No tickets in this view.</td></tr>';
      rows.querySelectorAll('[data-ticket-id]').forEach((row) => {
        const open = () => openTicket(Number(row.dataset.ticketId));
        row.addEventListener('click', open);
        row.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); open(); }
        });
      });
      document.querySelector('#ticketPageStatus').textContent = pages
        ? `Page ${page} of ${pages} · ${data.total} tickets`
        : 'No tickets';
      document.querySelector('#ticketPreviousPage').disabled = page <= 1;
      document.querySelector('#ticketNextPage').disabled = page >= pages;
    } catch (error) {
      showStatus(window.ui.sanitizeUserError(error, 'Unable to load support tickets.'), 'danger');
      rows.innerHTML = '<tr><td colspan="4" class="text-danger">Ticket queue unavailable.</td></tr>';
    }
  }

  function renderDetail(ticket) {
    if (!ticket) return;
    detail.classList.remove('d-none');
    detail.innerHTML = `
      <div class="d-flex justify-content-between gap-3 flex-wrap"><div><p class="page-kicker mb-1">Ticket #${Number(ticket.id)} · ${esc(ticket.category)}</p><h2 class="h4">${esc(ticket.subject)}</h2></div><div class="text-end"><div>${esc(ticket.status.replaceAll('_', ' '))}</div><small>${new Date(ticket.created_at).toLocaleString()}</small></div></div>
      <div class="row g-3 my-2"><div class="col-md-6"><strong>Customer</strong><div>${esc(ticket.customer.name)} · ${esc(ticket.customer.email || '')} · ${esc(ticket.customer.phone || '')}</div></div><div class="col-md-6"><strong>Order ID</strong><div>${ticket.order_id ? `#${Number(ticket.order_id)}` : 'Not linked'}</div></div></div>
      <hr /><h3 class="h6">Conversation</h3>
      <div class="ticket-conversation">${ticket.messages.map((message) => `
        <article class="border-start border-3 ps-3 mb-3"><div class="small text-muted">${esc(message.sender_name)} · ${new Date(message.created_at).toLocaleString()}</div>
          <div class="text-break">${esc(message.message).replaceAll('\n', '<br>')}</div>
          ${message.attachments.map((file) => `<a href="${esc(file.url)}" target="_blank" rel="noopener"><img src="${esc(file.url)}" alt="${esc(file.file_name)}" class="img-thumbnail mt-2" style="max-width:220px;max-height:160px" /></a>`).join('')}
        </article>`).join('')}</div>
      ${ticket.status === 'closed' ? `<div class="alert alert-success"><strong>Customer feedback: ${ticket.feedback_rating}/5</strong><div>${esc(ticket.feedback || '')}</div></div>` : ''}
      ${ticket.status === 'awaiting_feedback' ? '<div class="alert alert-warning">Waiting for the customer to submit feedback before closure.</div>' : ''}
      ${ticket.status !== 'closed' && ticket.status !== 'awaiting_feedback' ? `
        <form id="adminReplyForm" class="border-top pt-3">
          <label class="form-label" for="adminTicketReply">Reply to customer</label><textarea id="adminTicketReply" class="form-control" rows="3" maxlength="5000" required></textarea>
          <label class="form-label mt-2" for="adminTicketFiles">Attach images (optional)</label><input id="adminTicketFiles" type="file" class="form-control" accept="image/jpeg,image/png,image/webp" multiple />
          <div class="d-flex gap-2 mt-3"><button class="btn btn-primary" type="submit">Send reply</button><button id="resolveTicket" class="btn btn-success" type="button">Mark resolved · request feedback</button></div>
        </form>` : ''}
    `;
    const replyForm = detail.querySelector('#adminReplyForm');
    if (replyForm) {
      replyForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const files = Array.from(detail.querySelector('#adminTicketFiles').files || []);
        if (files.length > 4 || files.some((file) => file.size > 5 * 1024 * 1024)) {
          showStatus('Choose up to four images, each 5 MB or less.', 'warning');
          return;
        }
        const body = new FormData();
        body.append('message', detail.querySelector('#adminTicketReply').value.trim());
        files.forEach((file) => body.append('files', file));
        try {
          await window.api.apiRequest(`/support/tickets/${ticket.id}/messages`, { method: 'POST', body });
          showStatus('Reply sent.', 'success');
          await loadTickets();
          await openTicket(ticket.id);
        } catch (error) {
          showStatus(window.ui.sanitizeUserError(error, 'Unable to send reply.'), 'danger');
        }
      });
      detail.querySelector('#resolveTicket').addEventListener('click', async (event) => {
        event.currentTarget.disabled = true;
        try {
          await window.api.apiRequest(`/support/tickets/${ticket.id}/resolve`, { method: 'POST' });
          showStatus('Ticket marked resolved. Customer feedback is required before it closes.', 'success');
          await loadTickets();
          await openTicket(ticket.id);
        } catch (error) {
          showStatus(window.ui.sanitizeUserError(error, 'Unable to resolve ticket.'), 'danger');
          event.currentTarget.disabled = false;
        }
      });
    }
  }

  async function openTicket(ticketId) {
    detail.classList.remove('d-none');
    detail.textContent = 'Loading ticket details…';
    try {
      const data = await window.api.apiRequest(`/support/tickets/${encodeURIComponent(ticketId)}`);
      renderDetail(data.ticket);
    } catch (error) {
      detail.textContent = window.ui.sanitizeUserError(error, 'Unable to load ticket details.');
      showStatus(detail.textContent, 'danger');
    }
  }

  document.querySelector('#ticketStatusFilter').addEventListener('change', () => {
    page = 1;
    loadTickets();
  });
  document.querySelector('#reloadTickets').addEventListener('click', loadTickets);
  document.querySelector('#ticketPreviousPage').addEventListener('click', () => {
    if (page > 1) {
      page -= 1;
      loadTickets();
    }
  });
  document.querySelector('#ticketNextPage').addEventListener('click', () => {
    if (page < pages) {
      page += 1;
      loadTickets();
    }
  });
  loadTickets();
});