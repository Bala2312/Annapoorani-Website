// Pay page linked from the WhatsApp bot's bill: /pay.html?o=<order>&t=<pay token>.
(function () {
  const params = new URLSearchParams(window.location.search);
  const orderId = params.get('o');
  const token = params.get('t');
  const $ = (id) => document.getElementById(id);
  const money = (value) => `₹${Number(value || 0).toFixed(Number(value) % 1 ? 2 : 0)}`;

  function fail(message) {
    $('payLoading').classList.add('d-none');
    $('payError').textContent = message;
    $('payError').classList.remove('d-none');
  }

  if (!/^\d+$/.test(orderId || '') || !token) {
    fail('This payment link is incomplete. Please open it again from WhatsApp.');
    return;
  }

  fetch(`/api/whatsapp/pay/${encodeURIComponent(orderId)}?t=${encodeURIComponent(token)}`, { headers: { Accept: 'application/json' } })
    .then(async (response) => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'This payment link is not valid.');
      return data;
    })
    .then((bill) => {
      $('payLoading').classList.add('d-none');
      $('payBill').classList.remove('d-none');
      $('payOrderId').textContent = `#${bill.order_id}`;
      const body = $('payItems');
      (bill.items || []).forEach((item) => {
        const row = document.createElement('tr');
        const name = document.createElement('td');
        name.textContent = `${item.dish_name} × ${item.quantity}`;
        const amount = document.createElement('td');
        amount.textContent = money(item.unit_price * item.quantity);
        row.append(name, amount);
        body.append(row);
      });
      [['GST', bill.gst], ['Delivery', bill.delivery_fee], ['Packing / service', bill.other_fees]].forEach(([label, value]) => {
        if (!Number(value)) return;
        const row = document.createElement('tr');
        const name = document.createElement('td');
        name.textContent = label;
        const amount = document.createElement('td');
        amount.textContent = money(value);
        row.append(name, amount);
        body.append(row);
      });
      $('payTotal').textContent = money(bill.total_amount);
      if (bill.payment_status === 'paid') {
        $('payDone').classList.remove('d-none');
        $('payActions').classList.add('d-none');
        return;
      }
      if (bill.status === 'cancelled') {
        $('payActions').classList.add('d-none');
        fail('This order was cancelled. No payment is needed.');
        return;
      }
      if (/^upi:\/\/pay\?/.test(bill.upi_link)) $('payUpiButton').href = bill.upi_link;
      $('payUpiButton').textContent = `Pay ${money(bill.total_amount)} with UPI app`;
      $('payUpiId').textContent = bill.upi_id;
      $('payNote').textContent = `Order ${bill.order_id}`;
      $('payCopy').addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(bill.upi_id);
          $('payCopy').textContent = 'Copied';
        } catch (error) {
          $('payCopy').textContent = 'Select and copy';
        }
      });
    })
    .catch((error) => fail(error.message || 'Could not load the bill. Please try again.'));
})();
