document.addEventListener('DOMContentLoaded', async () => {
  const bellIcon = document.querySelector('.icon-button[aria-label="Notifications"]');
  const notificationDropdown = createNotificationDropdown();
  let unreadCount = 0;

  function createNotificationDropdown() {
    const dropdown = document.createElement('div');
    dropdown.className = 'notification-dropdown d-none';
    dropdown.style.cssText = `
      position: absolute;
      top: 60px;
      right: 20px;
      width: 360px;
      max-height: 500px;
      background: white;
      border-radius: 8px;
      box-shadow: 0 8px 24px rgba(0,0,0,0.15);
      z-index: 1000;
      overflow: hidden;
    `;
    dropdown.innerHTML = `
      <div style="padding: 16px 20px; border-bottom: 1px solid #e0e0e0; display: flex; justify-content: space-between; align-items: center;">
        <h6 style="margin: 0; font-weight: 600;">Notifications</h6>
        <button class="btn btn-sm btn-link mark-all-read" style="padding: 0; text-decoration: none;">Mark all read</button>
      </div>
      <div class="notification-list" style="max-height: 400px; overflow-y: auto;"></div>
    `;
    document.body.appendChild(dropdown);
    return dropdown;
  }

  function updateBellBadge(count) {
    unreadCount = count;
    if (bellIcon) {
      const existing = bellIcon.querySelector('.notification-badge');
      if (existing) existing.remove();

      if (count > 0) {
        const badge = document.createElement('span');
        badge.className = 'notification-badge';
        badge.textContent = count > 9 ? '9+' : count;
        badge.style.cssText = `
          position: absolute;
          top: -4px;
          right: -4px;
          background: #b64d3b;
          color: white;
          border-radius: 10px;
          padding: 2px 6px;
          font-size: 11px;
          font-weight: 600;
          min-width: 18px;
          text-align: center;
        `;
        bellIcon.style.position = 'relative';
        bellIcon.appendChild(badge);
      }
    }
  }

  function renderNotifications(notifications) {
    const listContainer = notificationDropdown.querySelector('.notification-list');

    if (!notifications || notifications.length === 0) {
      listContainer.innerHTML = '<div style="padding: 40px 20px; text-align: center; color: #64716a;">No notifications</div>';
      return;
    }

    listContainer.innerHTML = notifications.map(notif => {
      const isUnread = notif.status === 'unread';
      return `
        <div class="notification-item ${isUnread ? 'unread' : ''}" data-id="${window.ui.escapeHtml(notif.id)}" style="
          padding: 16px 20px;
          border-bottom: 1px solid #f0f0f0;
          cursor: pointer;
          background: ${isUnread ? '#f8f9fa' : 'white'};
        ">
          <div style="display: flex; justify-content: space-between; align-items: start; margin-bottom: 4px;">
            <strong style="font-size: 14px; color: #1e2d29;">${window.ui.escapeHtml(notif.title || 'Notification')}</strong>
            ${isUnread ? '<span style="width: 8px; height: 8px; background: #2e7a5d; border-radius: 50%; display: inline-block;"></span>' : ''}
          </div>
          <p style="margin: 0; font-size: 13px; color: #64716a; line-height: 1.4;">${window.ui.escapeHtml(notif.message || '')}</p>
          <small style="color: #999; font-size: 11px;">${window.ui.escapeHtml(formatTime(notif.created_at))}</small>
        </div>
      `;
    }).join('');

    listContainer.querySelectorAll('.notification-item').forEach(item => {
      item.addEventListener('click', () => markAsRead(item.dataset.id));
    });
  }

  function formatTime(timestamp) {
    if (!timestamp) return '';
    const date = new Date(timestamp);
    const now = new Date();
    const diff = now - date;
    const minutes = Math.floor(diff / 60000);

    if (minutes < 1) return 'Just now';
    if (minutes < 60) return `${minutes}m ago`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h ago`;
    return date.toLocaleDateString();
  }

  async function loadNotifications() {
    try {
      const data = await window.api.apiRequest('/api/notifications/');
      const notifications = data.notifications || [];
      const unread = notifications.filter(n => n.status === 'unread').length;

      updateBellBadge(unread);
      renderNotifications(notifications);
    } catch (error) {
      console.error('Failed to load notifications:', error);
    }
  }

  async function markAsRead(notificationId) {
    try {
      await window.api.apiRequest(`/api/notifications/${encodeURIComponent(notificationId)}/read`, { method: 'POST' });
      await loadNotifications();
    } catch (error) {
      console.error('Failed to mark notification as read:', error);
    }
  }

  async function markAllAsRead() {
    try {
      const data = await window.api.apiRequest('/api/notifications/');
      const notifications = data.notifications || [];
      const unreadIds = notifications.filter(n => n.status === 'unread').map(n => n.id);

      for (const id of unreadIds) {
        await window.api.apiRequest(`/api/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' });
      }

      await loadNotifications();
      window.ui.showToast('All notifications marked as read', 'success');
    } catch (error) {
      window.ui.showToast('Failed to mark all as read', 'error');
    }
  }

  if (bellIcon) {
    bellIcon.addEventListener('click', (e) => {
      e.stopPropagation();
      notificationDropdown.classList.toggle('d-none');
    });
  }

  notificationDropdown.querySelector('.mark-all-read').addEventListener('click', markAllAsRead);

  document.addEventListener('click', (e) => {
    if (!notificationDropdown.contains(e.target) && e.target !== bellIcon) {
      notificationDropdown.classList.add('d-none');
    }
  });

  await loadNotifications();
  setInterval(loadNotifications, 30000);
});
