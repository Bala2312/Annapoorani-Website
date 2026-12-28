// "Send HI to start / resume your order" button that opens WhatsApp with "Hi"
// typed in. Shown only once the WhatsApp bot is connected (the API sends the
// number only then).
(function () {
  if (document.querySelector('.wa-cta')) return;
  fetch('/api/settings/public', { headers: { Accept: 'application/json' } })
    .then((response) => (response.ok ? response.json() : {}))
    .then((settings) => {
      const number = String(settings.whatsapp_order_number || '').replace(/\D/g, '');
      if (number.length < 10) return;
      const link = document.createElement('a');
      link.className = 'wa-cta';
      link.href = `https://wa.me/${number}?text=${encodeURIComponent('Hi')}`;
      link.target = '_blank';
      link.rel = 'noopener';
      link.setAttribute('aria-label', 'Order on WhatsApp: send Hi to start or resume your order');
      const icon = document.createElement('span');
      icon.className = 'wa-cta-icon';
      icon.setAttribute('aria-hidden', 'true');
      icon.textContent = '💬';
      const label = document.createElement('span');
      label.className = 'wa-cta-text';
      const strong = document.createElement('strong');
      strong.textContent = 'Send HI on WhatsApp';
      const small = document.createElement('small');
      small.textContent = 'to start / resume your order';
      label.append(strong, small);
      link.append(icon, label);
      document.body.append(link);
    })
    .catch(() => {});
})();
