/* Shamba Yetu location picker. Each <div class="where" data-p="at"> holds hidden inputs
   <p>_lat, <p>_lng, <p>_acc, <p>_how and a text input <p>_place. GPS keeps listening for up to
   25 seconds and keeps the most accurate reading; the pin can then be dragged to the exact spot. */
(function () {
  if (!window.L) return;
  var SAT = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
  var OSM = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  var KENYA = [0.2, 37.9];

  function layers() {
    return {
      'Satellite': L.tileLayer(SAT, {maxZoom: 19, attribution: 'Tiles &copy; Esri'}),
      'Streets': L.tileLayer(OSM, {maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'})
    };
  }
  window.shambaLayers = layers;

  function pinIcon(colour, text) {
    return L.divIcon({className: 'sy-pin', iconSize: [34, 44], iconAnchor: [17, 42],
      html: '<span style="background:' + (colour || '#111') + '">' + (text || '') + '</span>'});
  }
  window.shambaPin = pinIcon;

  function setup(box) {
    var p = box.dataset.p, q = function (n) { return box.querySelector('[name="' + p + '_' + n + '"]'); };
    var lat = q('lat'), lng = q('lng'), acc = q('acc'), how = q('how'), place = q('place');
    var info = box.querySelector('.w-info'), coords = box.querySelector('.w-coords');
    var mapEl = box.querySelector('.w-map');
    var L1 = layers(), map = L.map(mapEl, {layers: [L1['Satellite']], zoomControl: true}).setView(KENYA, 6);
    L.control.layers(L1, null, {position: 'topright'}).addTo(map);
    // place labels over the satellite picture
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', {maxZoom: 19}).addTo(map);
    var marker = null, circle = null;

    function say(text, level) {
      info.textContent = text;
      info.className = 'w-info ' + (level || '');
    }
    function show(la, ln, accuracy, source, zoom) {
      lat.value = (+la).toFixed(6); lng.value = (+ln).toFixed(6);
      acc.value = accuracy ? Math.round(accuracy) : ''; how.value = source;
      if (!marker) {
        marker = L.marker([la, ln], {draggable: true, icon: pinIcon(box.dataset.colour)}).addTo(map);
        marker.on('dragend', function () {
          var ll = marker.getLatLng();
          if (circle) { map.removeLayer(circle); circle = null; }
          show(ll.lat, ll.lng, 0, 'pin');
          say('Pin moved by hand. Zoom in on the satellite picture and put it exactly on the spot.', 'ok');
        });
      } else marker.setLatLng([la, ln]);
      if (circle) { map.removeLayer(circle); circle = null; }
      if (accuracy) circle = L.circle([la, ln], {radius: accuracy, color: '#11823b', weight: 1, fillOpacity: .12}).addTo(map);
      map.setView([la, ln], zoom || Math.max(map.getZoom(), accuracy && accuracy > 200 ? 14 : 18));
      coords.innerHTML = (+la).toFixed(5) + ', ' + (+ln).toFixed(5) +
        ' · <a target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=' + la + ',' + ln + '">check on Google Maps</a>';
      box.classList.add('has');
      box.dispatchEvent(new CustomEvent('where', {bubbles: true}));
    }
    function nameIt(la, ln) {
      if (place.value) return;
      fetch('https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=16&accept-language=en&lat=' + la + '&lon=' + ln)
        .then(function (r) { return r.json(); }).then(function (d) {
          var a = d.address || {};
          var bits = [a.village || a.hamlet || a.suburb || a.neighbourhood || a.town, a.city || a.county || a.state_district];
          if (!place.value) place.value = bits.filter(Boolean).filter(function (v, i, s) { return s.indexOf(v) === i; }).join(', ');
        }).catch(function () {});
    }
    map.on('click', function (e) {
      show(e.latlng.lat, e.latlng.lng, 0, 'pin');
      say('Pin placed. Drag it if it is not exactly on the spot.', 'ok');
    });

    var gpsBtn = box.querySelector('.w-gps');
    if (gpsBtn) gpsBtn.onclick = function () {
      if (!navigator.geolocation) { say('This phone cannot share its location. Search for the place or tap the map.', 'bad'); return; }
      var best = null, id, stop = function () { navigator.geolocation.clearWatch(id); gpsBtn.disabled = false; gpsBtn.textContent = gpsBtn.dataset.label; };
      gpsBtn.disabled = true; gpsBtn.dataset.label = gpsBtn.dataset.label || gpsBtn.textContent; gpsBtn.textContent = 'Finding you…';
      say('Looking for satellites. Stand outside, away from roofs and trees, and wait a few seconds.', '');
      id = navigator.geolocation.watchPosition(function (pos) {
        var c = pos.coords;
        if (!best || c.accuracy < best.accuracy) {
          best = c;
          show(c.latitude, c.longitude, c.accuracy, 'gps');
          var m = Math.round(c.accuracy);
          say('Found you. Accurate to about ' + m + ' m' + (m <= 15 ? '. Very good.' : m <= 50 ? '. Good. Waiting for a better reading…' : '. Not exact yet: go outside and wait, or drag the pin.'),
              m <= 15 ? 'ok' : m <= 50 ? 'mid' : 'bad');
          if (c.accuracy <= 10) { stop(); nameIt(c.latitude, c.longitude); }
        }
      }, function (err) {
        stop();
        say(err.code === 1 ? 'Location is blocked. Allow location for this site in your browser, or search the place / tap the map.'
                           : 'Could not get GPS. Search the place or tap the map instead.', 'bad');
      }, {enableHighAccuracy: true, maximumAge: 0, timeout: 25000});
      setTimeout(function () { if (best) { stop(); nameIt(best.latitude, best.longitude); } }, 25000);
    };

    var sIn = box.querySelector('.w-search'), sBtn = box.querySelector('.w-go'), sOut = box.querySelector('.w-results');
    function search() {
      var t = (sIn.value || '').trim(); if (!t) return;
      sOut.innerHTML = '<li>Searching…</li>';
      fetch('https://nominatim.openstreetmap.org/search?format=jsonv2&countrycodes=ke&limit=6&accept-language=en&q=' + encodeURIComponent(t))
        .then(function (r) { return r.json(); }).then(function (rows) {
          sOut.innerHTML = '';
          if (!rows.length) { sOut.innerHTML = '<li>Not found. Try the nearest town, then drag the pin.</li>'; return; }
          rows.forEach(function (r) {
            var li = document.createElement('li'), b = document.createElement('button');
            b.type = 'button'; b.textContent = r.display_name.replace(/, Kenya$/, '');
            b.onclick = function () {
              sOut.innerHTML = ''; place.value = r.name || b.textContent.split(',')[0];
              show(r.lat, r.lon, 0, 'search', 15);
              say('Found the area. Now zoom in and drag the pin onto the exact spot.', 'mid');
            };
            li.appendChild(b); sOut.appendChild(li);
          });
        }).catch(function () { sOut.innerHTML = '<li>Search is not working right now. Tap the map instead.</li>'; });
    }
    if (sBtn) sBtn.onclick = search;
    if (sIn) sIn.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); search(); } });

    box.querySelectorAll('[data-quick]').forEach(function (b) {
      b.onclick = function () {
        var v = b.dataset.quick.split(',');
        place.value = b.dataset.name;
        show(+v[0], +v[1], 0, 'market', 14);
        say('Chosen: ' + b.dataset.name + '. Drag the pin if you mean a different spot.', 'ok');
      };
    });

    var county = box.dataset.countyFrom && document.querySelector('[name="' + box.dataset.countyFrom + '"]');
    if (county) county.addEventListener('change', function () {
      var c = (window.SY_COUNTIES || {})[county.value];
      if (c && !lat.value) map.setView(c, 10);
    });

    if (lat.value && lng.value) show(+lat.value, +lng.value, +acc.value || 0, how.value || 'pin', 16);
    setTimeout(function () { map.invalidateSize(); }, 200);
  }

  document.querySelectorAll('.where').forEach(setup);

  /* A map of results: <div class="sy-map" data-points='[{"lat":..,"lng":..,"label":"..","link":"..","c":"#hex","t":"🚚"}]' data-me="lat,lng" data-r="km"> */
  document.querySelectorAll('.sy-map').forEach(function (el) {
    var pts = JSON.parse(el.dataset.points || '[]'), L1 = layers();
    var map = L.map(el, {layers: [L1[el.dataset.base || 'Streets']], scrollWheelZoom: false}).setView(KENYA, 6);
    L.control.layers(L1, null, {position: 'topright'}).addTo(map);
    var group = [];
    if (el.dataset.me) {
      var me = el.dataset.me.split(',').map(Number);
      L.marker(me, {icon: pinIcon('#1565c0', '★')}).addTo(map).bindPopup('You are here');
      if (+el.dataset.r) group.push(L.circle(me, {radius: +el.dataset.r * 1000, color: '#1565c0', weight: 1, fillOpacity: .05}).addTo(map));
      group.push(L.marker(me, {icon: pinIcon('#1565c0', '★')}));
    }
    pts.forEach(function (p) {
      var m = L.marker([p.lat, p.lng], {icon: pinIcon(p.c, p.t)}).addTo(map);
      var a = document.createElement('a'); a.href = p.link || '#'; a.textContent = p.label;
      m.bindPopup(a); group.push(m);
      if (p.toLat) L.polyline([[p.lat, p.lng], [p.toLat, p.toLng]], {color: p.c || '#111', weight: 3, dashArray: '6 6'}).addTo(map);
    });
    if (group.length) map.fitBounds(L.featureGroup(group).getBounds().pad(0.2), {maxZoom: 15});
    else map.setView(KENYA, 6);
  });
})();
