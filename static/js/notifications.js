function loadNotifications() {
  
  fetch('/notifications/')
    .then(response => {
      return response.json();
    })
    .then(data => {
      const notifList = document.getElementById('notif-list');
      const notifDot = document.getElementById('notifDot');
      const sidebarNotifBadge = document.getElementById('sidebarNotifBadge');
      let hasUnread = false;
      let unreadCount = 0;
      
      if (notifList) {
        notifList.innerHTML = '';
        
        if (data.notifications && data.notifications.length > 0) {
          data.notifications.forEach(notif => {
            if (!notif.is_read) {
              hasUnread = true;
              unreadCount++;
            }
            
            // Ensure link is valid, default to notification page if not
            const notifLink = notif.link && notif.link.trim() !== '' ? notif.link : '/notif/';
            
            // Get notification type label
            const typeLabel = (notif.notification_type || notif.type) === 'task' ? 'Task' : 
                             (notif.notification_type || notif.type) === 'document' ? 'Document' : 
                             (notif.notification_type || notif.type) === 'reminder' ? 'Reminder' : 'Notification';
            
            const notifHtml = `
              <a href="${notifLink}" class="dropdown-item ${!notif.is_read ? 'unread-notif' : ''}" data-notif-id="${notif.id}">
                <div class="notification-content">
                  <div class="notification-icon">
                    <i class="zmdi ${getNotificationIcon(notif.notification_type || notif.type)}"></i>
                  </div>
                  <div class="notification-body">
                    <div class="notification-type-badge">${typeLabel}</div>
                    <div class="notification-title">${notif.title}</div>
                    <div class="notification-message">${notif.message}</div>
                    <div class="notification-time">${formatTimeAgo(notif.created_at)}</div>
                  </div>
                </div>
              </a>
            `;
            notifList.innerHTML += notifHtml;
          });
        } else {
          // Show a styled message when there are no notifications
          notifList.innerHTML = `
            <div class="dropdown-item empty-notif">
              <i class="zmdi zmdi-notifications-none"></i>
              <h6>No new notifications</h6>
              <p>You're all caught up!</p>
            </div>
          `;
        }
      }
      
      // Update notification indicators
      if (notifDot) {
        notifDot.style.display = hasUnread ? 'block' : 'none';
      }
      
      // Update sidebar badge (but not if we're on the notifications page)
      if (sidebarNotifBadge && !window.onNotificationsPage) {
        if (unreadCount > 0) {
          sidebarNotifBadge.textContent = unreadCount;
          sidebarNotifBadge.style.display = 'inline-flex';
        } else {
          sidebarNotifBadge.style.display = 'none';
        }
      } else if (sidebarNotifBadge && window.onNotificationsPage) {
        // Force hide on notifications page
        sidebarNotifBadge.style.display = 'none';
      }
    })
    .catch(error => {
      console.error('Error loading notifications:', error);
      
      // Show error message in notification list
      const notifList = document.getElementById('notif-list');
      if (notifList) {
        notifList.innerHTML = `
          <div class="dropdown-item empty-notif">
            <i class="zmdi zmdi-alert-circle-o" style="color: #ff3b3b;"></i>
            <p style="color: #ff3b3b;">Could not load notifications</p>
          </div>
        `;
      }
    });
}

function getNotificationIcon(type) {
  // Handle both type and notification_type fields for backward compatibility
  const notifType = type || 'default';
  
  switch(notifType) {
    case 'task': return 'zmdi-assignment text-primary';
    case 'document': return 'zmdi-file-text text-info';
    case 'reminder': return 'zmdi-time-restore text-danger';
    default: return 'zmdi-notifications text-warning';
  }
}

function formatTimeAgo(timestamp) {
  const now = new Date();
  const date = new Date(timestamp);
  
  // Calculate time difference (no manual timezone adjustment needed)
  // Django already outputs the correct timezone in ISO 8601 format
  const diffMs = now - date;
  const diffSec = Math.round(diffMs / 1000);
  const diffMin = Math.round(diffSec / 60);
  const diffHour = Math.round(diffMin / 60);
  const diffDay = Math.round(diffHour / 24);
  
  // Format the time based on how recent it is
  if (diffSec < 60) return 'Just now';
  if (diffMin < 60) return `${diffMin} minute${diffMin > 1 ? 's' : ''} ago`;
  if (diffHour < 24) return `${diffHour} hour${diffHour > 1 ? 's' : ''} ago`;
  if (diffDay < 7) return `${diffDay} day${diffDay > 1 ? 's' : ''} ago`;

  // For older dates, show the actual date and time
  const options = {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true
  };
  return date.toLocaleDateString(undefined, options);
}

function getCookie(name) {
  // First check if we have the token in the window object (from notification-dropdown.html)
  if (window.csrfToken) {
    return window.csrfToken;
  }
  
  // Then try to get the token from the meta tag
  const metaTag = document.querySelector('meta[name="csrf-token"]');
  if (metaTag) {
    return metaTag.getAttribute('content');
  }

  // Fallback to cookie parsing
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

// Note: Initialization is handled in notification-dropdown.html inline script
// This file provides helper functions that can be used by both scripts
// To prevent conflicts, we only initialize if not already initialized
if (!window.notificationsInitialized) {
  window.notificationsInitialized = true;
  
  // Initialize notifications when document is ready (only if not already done)
  document.addEventListener('DOMContentLoaded', function() {
    // Check if notification-dropdown.html script has already initialized
    if (window.notificationDropdownInitialized) {
      return; // Skip initialization, let the inline script handle it
    }
    
    
    // Load notifications initially
    loadNotifications();
    
    // Refresh notifications every minute
    setInterval(loadNotifications, 60000);
  });
} 