// Service Worker for THEO CLOTHING Inventory PWA
const CACHE_NAME = 'theo-inventory-v2';
const urlsToCache = [
  '/',
  '/dashboard',
  '/products',
  '/add_product',
  '/sales',
  '/sales_orders',
  '/customers',
  '/reports',
  '/categories',
  '/sizes',
  '/colors',
  '/admin_panel',
  '/static/manifest.json',
  '/static/css/pwa-mobile.css',
  '/static/js/pwa.js',
  '/static/icons/icon-192x192.png',
  '/static/icons/icon-512x512.png',
  'https://cdn.tailwindcss.com',
  'https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css',
  'https://code.jquery.com/jquery-3.6.0.min.js',
  'https://cdn.jsdelivr.net/npm/chart.js'
];

// API routes that should be cached
const API_CACHE_NAME = 'theo-inventory-api-v1';
const apiUrlsToCache = [
  '/api/categories',
  '/api/sizes',
  '/api/colors',
  '/api/daily_sales',
  '/api/monthly_sales',
  '/api/sales_analytics'
];

// Install event - cache resources
self.addEventListener('install', event => {
  console.log('Service Worker installing...');
  event.waitUntil(
    Promise.all([
      // Cache main app resources
      caches.open(CACHE_NAME).then(cache => {
        console.log('Caching app shell');
        return cache.addAll(urlsToCache.map(url => {
          try {
            return new Request(url, { mode: 'no-cors' });
          } catch (e) {
            return url;
          }
        }));
      }),
      // Cache API resources
      caches.open(API_CACHE_NAME).then(cache => {
        console.log('Caching API resources');
        return cache.addAll(apiUrlsToCache);
      })
    ]).then(() => {
      console.log('All resources cached successfully');
      // Skip waiting to activate immediately
      return self.skipWaiting();
    }).catch(error => {
      console.log('Cache failed:', error);
    })
  );
});

// Fetch event - serve from cache when offline
self.addEventListener('fetch', event => {
  // Skip non-GET requests
  if (event.request.method !== 'GET') {
    return;
  }

  event.respondWith(
    caches.match(event.request)
      .then(response => {
        // If cached version exists, return it
        if (response) {
          console.log('Serving from cache:', event.request.url);
          return response;
        }

        // Otherwise, try to fetch from network
        return fetch(event.request)
          .then(networkResponse => {
            // If successful, cache the response
            if (networkResponse && networkResponse.status === 200) {
              const responseClone = networkResponse.clone();
              const cacheToUse = event.request.url.includes('/api/') ? API_CACHE_NAME : CACHE_NAME;
              
              caches.open(cacheToUse).then(cache => {
                cache.put(event.request, responseClone);
              });
            }
            return networkResponse;
          })
          .catch(error => {
            console.log('Network failed, checking cache for:', event.request.url);
            
            // If it's a navigation request, return the homepage
            if (event.request.mode === 'navigate') {
              return caches.match('/');
            }
            
            // For other requests, try to find a similar cached resource
            if (event.request.destination === 'image') {
              return caches.match('/static/icons/icon-192x192.png');
            }
            
            // Return offline page for document requests
            if (event.request.destination === 'document') {
              return caches.match('/offline');
            }
            
            throw error;
          });
      })
  );
});

// Activate event - clean up old caches
self.addEventListener('activate', event => {
  console.log('Service Worker activating...');
  event.waitUntil(
    Promise.all([
      // Clean up old caches
      caches.keys().then(cacheNames => {
        return Promise.all(
          cacheNames.map(cacheName => {
            if (cacheName !== CACHE_NAME && cacheName !== API_CACHE_NAME) {
              console.log('Deleting old cache:', cacheName);
              return caches.delete(cacheName);
            }
          })
        );
      }),
      // Take control of all clients immediately
      self.clients.claim()
    ]).then(() => {
      console.log('Service Worker activated and ready');
    })
  );
});

console.log('Service Worker loaded successfully');
