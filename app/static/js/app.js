(function () {
  'use strict';
  document.addEventListener('DOMContentLoaded', function () {
    var menuButton = document.querySelector('.mobile-menu-toggle');
    if (menuButton) {
      menuButton.addEventListener('click', function () {
        document.body.classList.toggle('menu-open');
      });
    }
    document.querySelectorAll('form[data-confirm]').forEach(function (form) {
      form.addEventListener('submit', function (event) {
        var message = form.getAttribute('data-confirm');
        if (message && !window.confirm(message)) event.preventDefault();
      });
    });
    document.querySelectorAll('button[data-confirm]').forEach(function (button) {
      button.addEventListener('click', function (event) {
        var message = button.getAttribute('data-confirm');
        if (message && !window.confirm(message)) event.preventDefault();
      });
    });
    var chartCanvas = document.getElementById('walletChart');
    if (chartCanvas && window.Chart) {
      try {
        var labels = JSON.parse(chartCanvas.dataset.labels || '[]');
        var values = JSON.parse(chartCanvas.dataset.values || '[]');
        new window.Chart(chartCanvas, {
          type: 'line',
          data: { labels: labels, datasets: [{ label: 'Ledger amount (৳)', data: values, tension: 0.35, fill: true, borderWidth: 2 }] },
          options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: false, grid: { color: '#edf2f8' } }, x: { grid: { display: false } } } }
        });
      } catch (error) {
        console.error('Wallet chart could not be rendered.', error);
      }
    }
    document.querySelectorAll('.alert').forEach(function (alert) {
      window.setTimeout(function () {
        if (alert && alert.parentNode) alert.classList.add('fade-out');
      }, 7000);
    });
  });
}());
