const CACHE='chronaura-controls-84';
const SHELL=[
 '/',
 '/index.html',
 '/manifest.webmanifest?v=chronaura-ui-20261210-16',
 '/icon.svg?v=chronaura-ui-20261210-16',
 '/assets/css/studio.css?v=chronaura-ui-20261214-20',
 '/assets/js/studio.js?v=chronaura-ui-20261214-24',
  '/assets/js/hud.js?v=chronaura-ui-20261210-18',
 '/assets/js/endpoint_model.js?v=chronaura-ui-20261210-15',
 '/assets/js/player_home.js?v=chronaura-ui-20261214-07',
 '/assets/css/multichannel.css?v=chronaura-ui-20261214-22',
 '/assets/js/channel_mapper.js?v=chronaura-ui-20261214-22',
 '/assets/js/multichannel/room_stage.js?v=chronaura-ui-20261214-21',
 '/assets/js/physical_patchbay.js?v=chronaura-ui-20261210-15'
];
self.addEventListener('install',event=>event.waitUntil(
 caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting())
));
self.addEventListener('activate',event=>event.waitUntil(
 caches.keys().then(keys=>Promise.all(keys.filter(key=>key!==CACHE).map(key=>caches.delete(key))))
 .then(()=>self.clients.claim())
));
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url);
 if(url.origin!==self.location.origin||url.pathname.startsWith('/api/'))return;
 if(event.request.method!=='GET')return;
 event.respondWith(
  fetch(event.request).then(response=>{
   if(response.ok){const copy=response.clone();caches.open(CACHE).then(cache=>cache.put(event.request,copy));}
   return response;
  }).catch(()=>caches.match(event.request).then(hit=>hit||Response.error()))
 );
});
