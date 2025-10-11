// THEO CLOTHING Inventory PWA JavaScript
console.log('PWA JavaScript loaded');

// PWA Installation
let deferredPrompt;
const installBanner = document.getElementById('pwa-install-banner');

// Check if PWA is installable
function checkPWAInstallability() {
  // PWA requires HTTPS or localhost
  const isSecure = location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1';
  
  if (!isSecure) {
    console.log('PWA requires HTTPS or localhost');
    return false;
  }
  
  return true;
}

// Detect iOS devices
function isIOS() {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) && !window.MSStream;
}

// Detect Safari
function isSafari() {
  return /^((?!chrome|android).)*safari/i.test(navigator.userAgent);
}

// Show iOS install instructions
function showIOSInstructions() {
  const iosInstructions = document.getElementById('ios-install-instructions');
  if (iosInstructions && isIOS()) {
    iosInstructions.style.display = 'block';
    console.log('iOS install instructions shown');
  }
}

// Hide iOS install instructions
function hideIOSInstructions() {
  const iosInstructions = document.getElementById('ios-install-instructions');
  if (iosInstructions) {
    iosInstructions.style.display = 'none';
  }
}

// Listen for the beforeinstallprompt event
window.addEventListener('beforeinstallprompt', (e) => {
  console.log('PWA install prompt available');
  // Prevent the mini-infobar from appearing on mobile
  e.preventDefault();
  // Stash the event so it can be triggered later
  deferredPrompt = e;
  // Show install banner
  showInstallBanner();
});

// Show install banner
function showInstallBanner() {
  if (installBanner && checkPWAInstallability()) {
    installBanner.classList.add('show');
    console.log('PWA install banner shown');
  }
}

// Hide install banner
function hideInstallBanner() {
  if (installBanner) {
    installBanner.classList.remove('show');
  }
}

// Install PWA
function installPWA() {
  if (deferredPrompt) {
    // Show the install prompt
    deferredPrompt.prompt();
    // Wait for the user to respond to the prompt
    deferredPrompt.userChoice.then((choiceResult) => {
      if (choiceResult.outcome === 'accepted') {
        console.log('User accepted PWA installation');
      } else {
        console.log('User dismissed PWA installation');
      }
      // Clear the deferredPrompt
      deferredPrompt = null;
      hideInstallBanner();
    });
  }
}

// Service Worker Registration
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/static/sw.js')
      .then((registration) => {
        console.log('SW registered: ', registration);
      })
      .catch((registrationError) => {
        console.log('SW registration failed: ', registrationError);
      });
  });
}

// Mobile Navigation
function toggleMobileSidebar() {
  const sidebar = document.getElementById('mobile-sidebar');
  const overlay = document.getElementById('mobile-overlay');
  
  if (sidebar && overlay) {
    sidebar.classList.toggle('open');
    overlay.classList.toggle('open');
  }
}

function closeMobileSidebar() {
  const sidebar = document.getElementById('mobile-sidebar');
  const overlay = document.getElementById('mobile-overlay');
  
  if (sidebar && overlay) {
    sidebar.classList.remove('open');
    overlay.classList.remove('open');
  }
}

// Mobile-friendly form handling
function setupMobileForms() {
  // Prevent zoom on input focus (iOS)
  const inputs = document.querySelectorAll('input, select, textarea');
  inputs.forEach(input => {
    if (input.style.fontSize !== '16px') {
      input.style.fontSize = '16px';
    }
  });
}

// Touch feedback for buttons
function setupTouchFeedback() {
  const buttons = document.querySelectorAll('button, .btn, a');
  buttons.forEach(button => {
    button.classList.add('touch-feedback');
  });
}

// Mobile table handling
function setupMobileTables() {
  const tables = document.querySelectorAll('table');
  tables.forEach(table => {
    const wrapper = document.createElement('div');
    wrapper.className = 'mobile-table';
    table.parentNode.insertBefore(wrapper, table);
    wrapper.appendChild(table);
  });
}

// Initialize PWA features
document.addEventListener('DOMContentLoaded', function() {
  console.log('PWA initializing...');
  
  // Check PWA status
  console.log('PWA Status Check:');
  console.log('- HTTPS:', location.protocol === 'https:');
  console.log('- Localhost:', location.hostname === 'localhost' || location.hostname === '127.0.0.1');
  console.log('- Service Worker:', 'serviceWorker' in navigator);
  console.log('- Installable:', checkPWAInstallability());
  console.log('- iOS Device:', isIOS());
  console.log('- Safari Browser:', isSafari());
  console.log('- Already Installed:', PWAUtils.isInstalled());
  
  // Show appropriate install options
  if (checkPWAInstallability() && !PWAUtils.isInstalled()) {
    setTimeout(() => {
      if (isIOS()) {
        // Show iOS-specific instructions
        showIOSInstructions();
      } else {
        // Show manual install button for other browsers
        const manualBtn = document.getElementById('manual-install-btn');
        if (manualBtn) {
          manualBtn.style.display = 'block';
          console.log('Manual install button shown');
        }
      }
    }, 3000);
  }
  
  // Setup mobile features
  setupMobileForms();
  setupTouchFeedback();
  setupMobileTables();
  
  // Close mobile sidebar when clicking outside
  document.addEventListener('click', function(e) {
    const sidebar = document.getElementById('mobile-sidebar');
    const hamburger = document.getElementById('mobile-menu-btn');
    
    if (sidebar && sidebar.classList.contains('open')) {
      if (!sidebar.contains(e.target) && !hamburger.contains(e.target)) {
        closeMobileSidebar();
      }
    }
  });
  
  // Handle mobile navigation
  const mobileMenuBtn = document.getElementById('mobile-menu-btn');
  const mobileOverlay = document.getElementById('mobile-overlay');
  
  if (mobileMenuBtn) {
    mobileMenuBtn.addEventListener('click', toggleMobileSidebar);
  }
  
  if (mobileOverlay) {
    mobileOverlay.addEventListener('click', closeMobileSidebar);
  }
  
  // Install button event
  const installBtn = document.getElementById('pwa-install-btn');
  if (installBtn) {
    installBtn.addEventListener('click', installPWA);
  }
  
  // Dismiss install banner
  const dismissBtn = document.getElementById('pwa-dismiss-btn');
  if (dismissBtn) {
    dismissBtn.addEventListener('click', hideInstallBanner);
  }
  
  console.log('PWA initialized successfully');
  
  // Check offline status
  checkOfflineStatus();
});

// Handle online/offline status
window.addEventListener('online', () => {
  console.log('App is online');
  // Hide offline indicator if exists
  const offlineIndicator = document.getElementById('offline-indicator');
  if (offlineIndicator) {
    offlineIndicator.style.display = 'none';
  }
  
  // Show online notification
  showNotification('Connection restored!', 'success');
});

window.addEventListener('offline', () => {
  console.log('App is offline');
  // Show offline indicator if exists
  const offlineIndicator = document.getElementById('offline-indicator');
  if (offlineIndicator) {
    offlineIndicator.style.display = 'block';
  }
  
  // Show offline notification
  showNotification('You are offline. Some features may not work.', 'warning');
});

// Show notification function
function showNotification(message, type = 'info') {
  const notification = document.createElement('div');
  notification.className = `fixed top-4 right-4 px-4 py-2 rounded-lg shadow-lg z-50 text-white ${
    type === 'success' ? 'bg-green-500' : 
    type === 'warning' ? 'bg-yellow-500' : 
    type === 'error' ? 'bg-red-500' : 'bg-blue-500'
  }`;
  notification.textContent = message;
  
  document.body.appendChild(notification);
  
  // Remove notification after 3 seconds
  setTimeout(() => {
    notification.remove();
  }, 3000);
}

// Check offline status on page load
function checkOfflineStatus() {
  if (!navigator.onLine) {
    console.log('App started offline');
    showNotification('You are offline. Cached content is available.', 'info');
  }
}

// PWA specific utilities
const PWAUtils = {
  // Check if app is installed
  isInstalled: () => {
    return window.matchMedia('(display-mode: standalone)').matches ||
           window.navigator.standalone === true;
  },
  
  // Get app version
  getVersion: () => {
    return '1.0.0';
  },
  
  // Show loading state
  showLoading: (element) => {
    if (element) {
      element.innerHTML = '<div class="loading-spinner"></div>';
    }
  },
  
  // Hide loading state
  hideLoading: (element, originalContent) => {
    if (element && originalContent) {
      element.innerHTML = originalContent;
    }
  }
};

// Export for global use
window.PWAUtils = PWAUtils;
