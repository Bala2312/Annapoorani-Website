// Orders page: people who messaged the WhatsApp bot while the kitchen was closed.
// Telling them "we're live" is free for anyone who wrote in the last 24 hours;
// older ones need a paid WhatsApp template (about ₹1 each), sent only on a second tap.
(function () {
  const box = document.getElementById('waWaitlist');
  if (!box || !window.api) return;

  function render(summary) {
    if (!summary || !summary.whatsapp_configured || !summary.waiting) {
      box.classList.add('d-none');
      box.textContent = '';
      return;
    }
    box.classList.remove('d-none');
    box.textContent = '';
    const label = document.createElement('div');
    const strong = document.createElement('strong');
    strong.textContent = `WhatsApp: ${summary.waiting} waiting for "we're live"`;
    const detail = document.createElement('div');
    detail.className = 'small text-muted';
    detail.textContent = `${summary.free_now} can be told for free` + (summary.paid_needed
      ? ` · ${summary.paid_needed} need a paid message (about ₹${summary.approx_cost_inr})${summary.template_configured ? '' : ', template not set up'}`
      : '');
    label.append(strong, detail);
    box.append(label);

    const free = document.createElement('button');
    free.type = 'button';
    free.className = 'btn btn-sm btn-success';
    free.textContent = 'Notify for free';
    free.disabled = !summary.free_now;
    free.addEventListener('click', () => send(false, free));
    box.append(free);

    if (summary.paid_needed && summary.template_configured) {
      const paid = document.createElement('button');
      paid.type = 'button';
      paid.className = 'btn btn-sm btn-outline-warning';
      paid.textContent = `Notify all (≈ ₹${summary.approx_cost_inr})`;
      paid.addEventListener('click', () => {
        if (paid.dataset.armed !== '1') {
          paid.dataset.armed = '1';
          paid.textContent = `Tap again to spend ≈ ₹${summary.approx_cost_inr}`;
          return;
        }
        send(true, paid);
      });
      box.append(paid);
    }
  }

  async function send(includePaid, button) {
    button.disabled = true;
    try {
      const result = await window.api.apiRequest('/whatsapp/waitlist/notify', {
        method: 'POST',
        body: JSON.stringify({ include_paid: includePaid }),
      });
      window.ui.showToast(`Told ${result.sent_free + result.sent_paid} customer(s) we're live.`, 'success');
      render(result);
    } catch (error) {
      window.ui.showToast(window.ui.sanitizeUserError(error, 'Unable to send WhatsApp messages.'), 'error');
      button.disabled = false;
    }
  }

  async function load() {
    try {
      render(await window.api.apiRequest('/whatsapp/waitlist'));
    } catch (error) {
      box.classList.add('d-none');
    }
  }

  load();
  setInterval(() => { if (!document.hidden) load(); }, 60000);
})();
