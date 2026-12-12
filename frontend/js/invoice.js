document.addEventListener('DOMContentLoaded', () => {
  const printButton = document.querySelector('#printInvoice');
  if (printButton) printButton.addEventListener('click', () => window.print());
});
