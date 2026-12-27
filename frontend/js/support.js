document.addEventListener('DOMContentLoaded', async () => {
  const statusEl = document.querySelector('#supportStatus');
  const ticketsEl = document.querySelector('#customerTickets');
  const form = document.querySelector('#supportForm');
  const status = (message, variant = 'info') => {
    statusEl.textContent = message;
    statusEl.className = `alert alert-${variant}`;
  };
  const esc = window.ui.escapeHtml;
  const prettyDate = (value) => value ? new Date(value).toLocaleString() : '—';

  async function loadTickets() {
    try {
      const { tickets = [] } = await window.api.apiRequest('/support/tickets/mine');
      ticketsEl.innerHTML = tickets.length ? tickets.map((ticket) => `
        <article class="border rounded p-3 mb-3">
          <div class="d-flex justify-content-between flex-wrap gap-2">
            <div><strong>Ticket #${ticket.id} · ${esc(ticket.subject)}</strong><div class="small text-muted">${prettyDate(ticket.created_at)}${ticket.order_id ? ` · Order #${ticket.order_id}` : ''}</div></div>
            <span class="badge text-bg-${ticket.status === 'closed' ? 'success' : ticket.status === 'awaiting_feedback' ? 'warning' : 'primary'}">${esc(ticket.status.replaceAll('_', ' '))}</span>
          </div>
          <div class="mt-3">${ticket.messages.map((message) => `
            <div class="border-start border-3 ps-3 mb-3">
              <div class="small text-muted">${esc(message.sender_name)} · ${prettyDate(message.created_at)}</div>
              <div class="text-break">${esc(message.message).replaceAll('\n', '<br>')}</div>
              ${message.attachments.map((file) => `<a href="${esc(file.url)}" target="_blank" rel="noopener"><img src="${esc(file.url)}" alt="${esc(file.file_name)}" class="img-thumbnail mt-2" style="max-width:180px;max-height:140px" /></a>`).join('')}
            </div>
          `).join('')}</div>
          ${ticket.status === 'awaiting_feedback' ? `
            <form class="ticket-feedback border-top pt-3" data-ticket-feedback="${ticket.id}">
              <div class="row g-2">
                <div class="col-md-3"><label class="form-label" for="rating${ticket.id}">Rate support</label><select class="form-select" id="rating${ticket.id}" name="rating" required><option value="">Choose 1–5</option><option value="5">5 · Excellent</option><option value="4">4 · Good</option><option value="3">3 · Okay</option><option value="2">2 · Poor</option><option value="1">1 · Bad</option></select></div>
                <div class="col-md-9"><label class="form-label" for="feedback${ticket.id}">Your feedback</label><input class="form-control" id="feedback${ticket.id}" name="feedback" minlength="3" maxlength="3000" required /></div>
              </div>
              <button class="btn btn-success btn-sm mt-2" type="submit">Submit feedback and close ticket</button>
            </form>` : ''}
          ${['open', 'in_progress'].includes(ticket.status) ? `
            <form class="ticket-customer-reply border-top pt-3" data-ticket-reply="${ticket.id}">
              <label class="form-label" for="reply${ticket.id}">Reply to support</label>
              <textarea class="form-control" id="reply${ticket.id}" name="message" rows="2" minlength="1" maxlength="5000" required></textarea>
              <button class="btn btn-outline-primary btn-sm mt-2" type="submit">Send reply</button>
            </form>` : ''}
          ${ticket.status === 'closed' ? `<p class="small text-success mb-0">Your feedback: ${ticket.feedback_rating}/5 · ${esc(ticket.feedback || '')}</p>` : ''}
        </article>
      `).join('') : '<p class="text-muted mb-0">You have not raised a support ticket yet.</p>';
    } catch (error) {
      status(window.ui.sanitizeUserError(error, 'Unable to load your tickets.'), 'danger');
      ticketsEl.replaceChildren();
    }
  }

  ticketsEl.addEventListener('submit', async (event) => {
    const replyForm = event.target.closest('[data-ticket-reply]');
    const feedbackForm = event.target.closest('[data-ticket-feedback]');
    if (!replyForm && !feedbackForm) return;
    event.preventDefault();

    const form = replyForm || feedbackForm;
    const button = form.querySelector('button');
    button.disabled = true;
    try {
      if (replyForm) {
        const body = new FormData();
        body.append('message', replyForm.elements.message.value.trim());
        await window.api.apiRequest(`/support/tickets/${encodeURIComponent(replyForm.dataset.ticketReply)}/messages`, {
          method: 'POST',
          body,
        });
        status('Your reply was sent.', 'success');
      } else {
        await window.api.apiRequest(`/support/tickets/${encodeURIComponent(feedbackForm.dataset.ticketFeedback)}/feedback`, {
          method: 'POST',
          body: JSON.stringify({
            rating: Number(feedbackForm.elements.rating.value),
            feedback: feedbackForm.elements.feedback.value.trim(),
          }),
        });
        status('Thank you. Your feedback was saved and the ticket is closed.', 'success');
      }
      await loadTickets();
    } catch (error) {
      const message = replyForm ? 'Unable to send your reply.' : 'Unable to submit feedback.';
      status(window.ui.sanitizeUserError(error, message), 'danger');
      button.disabled = false;
    }
  });

  try {
    const { orders = [] } = await window.api.apiRequest('/orders/mine');
    const orderSelect = document.querySelector('#ticketOrder');
    orderSelect.innerHTML += orders.map((order) => `<option value="${Number(order.id)}">#${Number(order.id)} · ${esc(window.ui.orderStatusText(order.status))} · ${prettyDate(order.placed_at)}</option>`).join('');
  } catch (error) {
    status(window.ui.sanitizeUserError(error, 'Unable to load order list.'), 'warning');
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = document.querySelector('#submitTicket');
    const files = Array.from(document.querySelector('#ticketImages').files || []);
    if (files.length > 4 || files.some((file) => file.size > 5 * 1024 * 1024)) {
      status('Choose up to four images, each 5 MB or less.', 'warning');
      return;
    }
    const body = new FormData();
    body.append('subject', document.querySelector('#ticketSubject').value.trim());
    body.append('category', document.querySelector('#ticketCategory').value);
    body.append('message', document.querySelector('#ticketMessage').value.trim());
    const orderId = document.querySelector('#ticketOrder').value;
    if (orderId) body.append('order_id', orderId);
    files.forEach((file) => body.append('files', file));
    button.disabled = true;
    try {
      await window.api.apiRequest('/support/tickets', { method: 'POST', body });
      form.reset();
      status('Your ticket has been submitted. We will reply here.', 'success');
      await loadTickets();
    } catch (error) {
      status(window.ui.sanitizeUserError(error, 'Unable to submit your ticket.'), 'danger');
    } finally {
      button.disabled = false;
    }
  });

  await loadTickets();
});