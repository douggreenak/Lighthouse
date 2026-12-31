/* Lighthouse companion page.
   Written in plain ES5 with XMLHttpRequest and touch events so that it runs in Safari 12, the newest browser an
   iPad Air (1st generation) has: no arrow functions, let/const, fetch, Promise, template strings or pointer events.
   tests/test_remote_page.py checks that. The slider table is sliders.js, made from the apps' own table. */
(function () {
  'use strict';

  var COLORS = ['red', 'yellow', 'green', 'blue', 'purple'];
  var COLOR_CSS = { red: '#e5534b', yellow: '#e3b341', green: '#3fb950', blue: '#4a86c5', purple: '#a371f7' };
  var COMMIT_MS = 700;
  var RETRY_MS = 1500;       // after a question the computer could not answer

  // kept in the browser: an installed web app signs itself in again after Lighthouse was restarted
  function saved(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } }
  function save(key, value) {
    try { if (value === null) { window.localStorage.removeItem(key); } else { window.localStorage.setItem(key, value); } } catch (e) { /* private mode */ }
  }
  var token = saved('lh_token');

  // browsers that treat touch listeners as passive unless told otherwise (newer ones) need {passive:false} for preventDefault;
  // Safari 12 does not know the option and takes the old boolean
  var passiveOption = false;
  try {
    var probe = Object.defineProperty({}, 'passive', { get: function () { passiveOption = true; return false; } });
    window.addEventListener('lh-probe', null, probe);
  } catch (e) { passiveOption = false; }
  function onTouch(node, type, fn) { node.addEventListener(type, fn, passiveOption ? { passive: false } : false); }

  function $(id) { return document.getElementById(id); }
  function show(id, on) { var e = $(id); if (e) { if (on) { e.className = e.className.replace(/\bhidden\b/g, '').replace(/\s+$/, ''); } else if (!/\bhidden\b/.test(e.className)) { e.className += ' hidden'; } } }
  function has(el, cls) { return (' ' + el.className + ' ').indexOf(' ' + cls + ' ') >= 0; }
  function setClass(el, cls, on) {
    var now = has(el, cls);
    if (on && !now) { el.className = (el.className + ' ' + cls).replace(/^\s+/, ''); }
    if (!on && now) { el.className = (' ' + el.className + ' ').replace(' ' + cls + ' ', ' ').replace(/^\s+|\s+$/g, ''); }
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (text !== undefined) { e.appendChild(document.createTextNode(text)); }
    return e;
  }
  function clear(e) { while (e.firstChild) { e.removeChild(e.firstChild); } }

  // ---------------------------------------------------------------- talking to the engine
  function request(method, url, body, type, done) {
    var x = new XMLHttpRequest();
    x.open(method, url, true);
    if (token) { x.setRequestHeader('X-Token', token); }
    if (body !== null) { x.setRequestHeader('Content-Type', 'application/json'); }
    if (type) { x.responseType = type; }
    x.timeout = 60000;
    x.onload = function () {
      if (x.status === 401 && url.indexOf('/api/login') < 0) { signedOut(); }
      done(x.status, x.response, x);
    };
    x.onerror = function () { done(0, null, x); };
    x.ontimeout = function () { done(0, null, x); };
    x.send(body === null ? null : JSON.stringify(body));
    return x;
  }

  // call(name, args, cb): cb(error text or null, data)
  var NO_CONNECTION = 'No connection to the computer';

  // the page is being closed or left: what still waits to be saved goes out in a way that survives that
  function lastSaves() {
    flushCommit();
    if (!navigator.sendBeacon || !token) { return; }
    // the one under way too: leaving may cut it off, and saving the same twice does no harm
    var left = (inFlight ? [inFlight] : []).concat(writes);
    for (var i = 0; i < left.length; i++) {
      if (left[i].name === 'commit_edit') {
        navigator.sendBeacon('/api/call?t=' + token, JSON.stringify({ name: left[i].name, arguments: left[i].args }));
      }
    }
  }

  function call(name, args, cb) {
    request('POST', '/api/call', { name: name, arguments: args || {} }, 'text', function (status, text) {
      if (status !== 200) { cb(status ? String(text) : NO_CONNECTION, null); return; }
      var r;
      try { r = JSON.parse(text); } catch (e) { cb('Bad answer', null); return; }
      if (r.isError) { cb(typeof r.data === 'string' ? r.data : 'Error', null); return; }
      cb(null, r.data);
    });
  }

  // changes to a photo are sent one at a time, in the order they were made: sent together, a save still on its way
  // could land after the reset or preset that was meant to replace it
  var writes = [], writing = false, inFlight = null;
  function write(name, args, cb) { writes.push({ name: name, args: args, cb: cb }); nextWrite(); }
  function nextWrite() {
    if (writing || !writes.length) { return; }
    writing = true;
    var w = writes.shift();
    inFlight = w;
    call(w.name, w.args, function (err, data) {
      // a save that never reached the computer stays first in line, so nothing made after it can overtake it
      if (err === NO_CONNECTION && w.name === 'commit_edit') {
        writes.unshift(w);
        if (cur) { $('v-msg').textContent = NO_CONNECTION + '. The change is sent when it answers again.'; }
        window.setTimeout(function () { writing = false; nextWrite(); }, 2000);
        return;
      }
      writing = false;
      inFlight = null;
      w.cb(err, data);
      nextWrite();
    });
  }
  function saving() { return writing || writes.length > 0 || !!commitTimer; }

  function showLogin(message) {
    stopPolling();
    show('library', false); show('viewer', false); show('login', true);
    $('login-msg').textContent = message || '';
  }
  // the computer no longer knows this browser: Lighthouse was restarted, or a new PIN was made
  function signedOut() {
    token = null;
    save('lh_token', null);
    stopPolling();
    var pin = saved('lh_pin');
    if (pin) { signIn(pin); } else if (!signingIn) { showLogin(''); }
  }

  // ---------------------------------------------------------------- sign in
  var signingIn = false, retryTimer = 0;
  function signIn(pin) {
    if (signingIn) { return; }
    signingIn = true;
    if (retryTimer) { window.clearTimeout(retryTimer); retryTimer = 0; }
    request('POST', '/api/login', { pin: pin }, 'text', function (status, text) {
      signingIn = false;
      if (status === 200) {
        token = JSON.parse(text).token;
        save('lh_token', token);
        save('lh_pin', pin);
        $('pin').value = '';
        start();
      } else if (status === 401) {
        save('lh_pin', null);
        showLogin('That is not the PIN.');
      } else if (status === 429) {
        showLogin('Too many wrong PINs. Wait half a minute.');
      } else {
        showLogin('Cannot reach the computer. Is Lighthouse open?');
        if (saved('lh_pin')) { retryTimer = window.setTimeout(function () { retryTimer = 0; signIn(pin); }, RETRY_MS); }
      }
    });
  }
  function login() {
    var pin = $('pin').value.replace(/\s/g, '');
    $('login-msg').textContent = '';
    if (pin) { signIn(pin); }
  }

  // ---------------------------------------------------------------- library
  var rolls = [];
  var images = [];          // everything the library lists
  var shown = [];           // after the filters
  var dbVersion = -1;
  var pollTimer = 0;
  var editing = false;      // a slider is moving: do not rebuild anything under the finger
  var jumpToOpen = false;   // go to the photo open on the computer, once the list is here
  var resumeId = 0;

  function start() {
    show('login', false);
    show('library', true);
    show('viewer', false);
    resumeId = cur ? idOf(cur) : 0;          // signed in again: stay on the photo
    cur = null;
    jumpToOpen = true;
    loadLibrary(true);
    startPolling();
    loadPresets();
  }

  function loadLibrary(rebuildRolls) {
    call('list_film_rolls', {}, function (err, data) {
      if (err) { $('lib-msg').textContent = err; return; }
      rolls = data.film_rolls || data;
      if (rebuildRolls) { fillRolls(); }
      loadImages();
    });
  }

  function fillRolls() {
    var sel = $('roll');
    var keep = sel.value;
    clear(sel);
    var all = el('option', null, 'All folders');
    all.value = '0';
    sel.appendChild(all);
    for (var i = 0; i < rolls.length; i++) {
      var r = rolls[i];
      var o = el('option', null, (r.name || r.folder) + ' (' + (r.count !== undefined ? r.count : (r.images || 0)) + ')');
      o.value = String(r.film_roll !== undefined ? r.film_roll : r.id);
      sel.appendChild(o);
    }
    if (keep) { sel.value = keep; }
  }

  function loadImages() {
    var args = {};
    var roll = parseInt($('roll').value, 10) || 0;
    if (roll) { args.film_roll = roll; }
    call('list_images', args, function (err, data) {
      if (err) { $('lib-msg').textContent = err; return; }
      images = data.images || data;
      applyFilter();
      if (jumpToOpen) { jumpToOpen = false; openFromComputer(); }
    });
  }

  // the sliders are what this page is for: start on the photo the computer is working on, if it has said
  function openFromComputer() {
    var go = function (id) {
      for (var i = 0; i < shown.length; i++) { if (idOf(shown[i]) === id) { openPhoto(i, true); return true; } }
      return false;
    };
    if (resumeId && go(resumeId)) { return; }
    request('GET', '/api/live?since=0&db=-1', null, 'text', function (status, text) {
      if (status === 200 && !cur) { go(JSON.parse(text).imgid); }
    });
  }

  function applyFilter() {
    var min = parseInt($('minstars').value, 10) || 0;
    shown = [];
    for (var i = 0; i < images.length; i++) {
      var im = images[i];
      if (min && (im.rejected || (im.rating || 0) < min)) { continue; }
      shown.push(im);
    }
    buildGrid();
  }

  function baseName(p) { return String(p || '').replace(/^.*[\/\\]/, ''); }
  function nameOf(im) { return im.filename || baseName(im.path) || ('Photo ' + im.id); }
  function idOf(im) { return im.id !== undefined ? im.id : im.imgid; }

  function stars(n) { var s = ''; for (var i = 0; i < n; i++) { s += '★'; } return s; }

  function buildGrid() {
    var grid = $('grid');
    clear(grid);
    $('lib-msg').textContent = shown.length ? '' : 'No photos here. Import some in the Lighthouse app on the computer.';
    for (var i = 0; i < shown.length; i++) { grid.appendChild(makeTile(i)); }
    loadVisible();
  }

  function makeTile(i) {
    var im = shown[i];
    var t = el('div', 'tile' + (im.rejected ? ' rej' : ''));
    t.setAttribute('data-i', String(i));
    var img = el('img');
    img.setAttribute('data-id', String(idOf(im)));
    img.alt = '';
    t.appendChild(img);
    var meta = el('div', 'meta', stars(im.rating || 0));
    var labels = im.color_labels || im.labels || im.colors || [];
    for (var k = 0; k < labels.length; k++) {
      var d = el('span', 'dot'); d.style.background = COLOR_CSS[labels[k]] || '#999'; meta.appendChild(d);
    }
    t.appendChild(meta);
    // a tap opens the photo; a drag scrolls the grid
    var sx = 0, sy = 0, moved = false;
    onTouch(t, 'touchstart', function (ev) { var p = ev.touches[0]; sx = p.clientX; sy = p.clientY; moved = false; });
    onTouch(t, 'touchmove', function (ev) { var p = ev.touches[0]; if (Math.abs(p.clientX - sx) + Math.abs(p.clientY - sy) > 8) { moved = true; } });
    onTouch(t, 'touchend', function (ev) { if (!moved) { ev.preventDefault(); openPhoto(i); } });
    t.addEventListener('click', function () { openPhoto(i); }, false);
    return t;
  }

  var thumbVersion = {};
  function thumbUrl(id, size) {
    return '/api/thumb?id=' + id + '&size=' + size + '&v=' + (thumbVersion[id] || 0) + '&t=' + encodeURIComponent(token || '');
  }

  // only the thumbnails on screen are asked for: a library of thousands must not start thousands of requests
  var loadTimer = 0;
  function loadVisible() {
    loadTimer = 0;
    var grid = $('grid');
    var top = grid.scrollTop - 400, bottom = grid.scrollTop + grid.clientHeight + 600;
    var tiles = grid.childNodes;
    // a sharp screen with big tiles shows more than 256 pixels; an old iPad's memory is better off without them
    var size = tiles.length && tiles[0].offsetWidth * (window.devicePixelRatio || 1) > 400 ? 512 : 256;
    for (var i = 0; i < tiles.length; i++) {
      var t = tiles[i];
      if (t.offsetTop + t.offsetHeight < top) { continue; }
      if (t.offsetTop > bottom) { break; }
      var img = t.firstChild;
      if (!img.getAttribute('src')) { img.src = thumbUrl(img.getAttribute('data-id'), size); }
    }
  }
  function scheduleVisible() { if (!loadTimer) { loadTimer = window.setTimeout(loadVisible, 120); } }

  // ---------------------------------------------------------------- live: what is happening on the computer
  // The page always has one question waiting at the computer, answered the moment a slider moves there, a photo is
  // opened or the library changes. What moves here is sent the other way as it moves.
  var liveXhr = null, liveTimer = 0, liveSince = 0, stale = false, liveAt = 0;
  var sent = {};             // slider values the computer knows about
  var pushing = false, pushOpen = false;
  var dragKey = null;        // the slider under the finger: the computer's idea of it waits

  function startPolling() { stopPolling(); liveSince = 0; listen(); }
  function stopPolling() {
    if (liveTimer) { window.clearTimeout(liveTimer); liveTimer = 0; }
    if (liveXhr) { var x = liveXhr; liveXhr = null; x.abort(); }
  }
  function listen() {
    liveTimer = 0;
    var x = request('GET', '/api/live?since=' + liveSince + '&db=' + dbVersion, null, 'text', function (status, text) {
      if (liveXhr !== x) { return; }
      liveXhr = null;
      if (status !== 200) { if (status !== 401) { liveTimer = window.setTimeout(listen, RETRY_MS); } return; }
      var j = JSON.parse(text);
      liveSince = j.serial;
      // the next question is asked whatever becomes of this answer, or the page would go deaf
      liveTimer = window.setTimeout(listen, j.busy ? RETRY_MS : 0);
      heard(j);
    });
    liveXhr = x;
  }
  function heard(j) {
    if (dbVersion >= 0 && j.db_version !== dbVersion) { stale = true; }
    dbVersion = j.db_version;
    var viewing = !!cur && !has($('viewer'), 'hidden');
    if (j.state !== undefined) { computerState = { imgid: j.imgid, mask: j.state && j.state.mask ? j.state.mask : null }; }
    if (viewing && j.open && j.imgid !== idOf(cur)) {
      for (var i = 0; i < shown.length; i++) { if (idOf(shown[i]) === j.imgid) { openPhoto(i, true); break; } }
    } else if (viewing && j.imgid === idOf(cur) && loaded) {
      var t = table(), k, moved = false, before = copyValues(values);
      for (k in j.values) {
        if (!j.values.hasOwnProperty(k) || !t[k] || k === dragKey) { continue; }
        sent[k] = j.values[k];
        if (Math.abs(values[k] - j.values[k]) > t[k].step / 2) { moved = true; }
        if (values[k] !== j.values[k]) { values[k] = j.values[k]; paint(k); }
      }
      if (moved) {
        // a change made on the computer is a step of Undo here too: one per movement, not one per message
        var now = new Date().getTime();
        if (!openStep && now - liveAt > 1200) { remember({ values: globalValues(before) }); }
        liveAt = now; updateTabs();
      }
    }
    if (viewing && loaded) { showMask(); }
    catchUp();
  }
  // read the library again, but not while a slider is moving here or there
  var catchTimer = 0;
  function catchUp() {
    if (catchTimer) { window.clearTimeout(catchTimer); catchTimer = 0; }
    if (!stale) { return; }
    if (editing || saving() || new Date().getTime() - liveAt < 2000) { catchTimer = window.setTimeout(catchUp, 500); return; }
    stale = false;
    refreshQuietly();
  }

  var pushFailed = 0;
  function sendLive(open) {
    if (!cur) { return; }
    pushOpen = pushOpen || !!open;
    if (pushing || !token) { return; }          // what moves meanwhile goes together in the next one
    var changed = {}, mask = {}, k, any = false, anyMask = false, t = table();
    if (loaded) {
      for (k in values) {
        if (!values.hasOwnProperty(k) || sent[k] === values[k]) { continue; }
        if (t[k].mask) { mask[t[k].mask] = values[k]; anyMask = true; } else { changed[k] = values[k]; any = true; }
        sent[k] = values[k];
      }
    }
    if (!any && !anyMask && !pushOpen) { return; }
    var id = idOf(cur), body = { imgid: id, values: changed }, note = stepNote;
    if (anyMask) { body.mask = mask; }
    if (pushOpen) { body.open = true; pushOpen = false; }
    // the first values of a change say what they were before, so the computer's Undo has a step for it
    if ((any || anyMask) && note) { if (note.undo) { body.undo = true; } else { body.before = note.before; } stepNote = null; }
    pushing = true;
    request('POST', '/api/live', body, 'text', function (status) {
      pushing = false;
      if (status === 200) { pushFailed = 0; sendLive(false); return; }
      if (!cur || idOf(cur) !== id) { sendLive(false); return; }
      // not delivered (a kept connection can close just as it is used): send the same again, once at once
      for (var key in changed) { if (changed.hasOwnProperty(key)) { delete sent[key]; } }
      for (var mkey in mask) { if (mask.hasOwnProperty(mkey)) { delete sent['m:' + mkey]; } }
      if (note && !stepNote) { stepNote = note; }
      if (body.open) { pushOpen = true; }
      pushFailed++;
      if (pushFailed === 1) { sendLive(false); } else { window.setTimeout(function () { sendLive(false); }, RETRY_MS); }
    });
  }

  // the stars and labels may have changed in the app: update them in place, so nothing jumps while someone browses
  function refreshQuietly() {
    var args = {};
    var roll = parseInt($('roll').value, 10) || 0;
    if (roll) { args.film_roll = roll; }
    call('list_images', args, function (err, data) {
      if (err || editing) { return; }
      var fresh = data.images || data, byId = {}, i;
      for (i = 0; i < fresh.length; i++) { byId[idOf(fresh[i])] = fresh[i]; }
      for (i = 0; i < images.length; i++) {
        var f = byId[idOf(images[i])];
        if (f) { images[i].rating = f.rating; images[i].rejected = f.rejected; images[i].color_labels = f.color_labels || f.labels || f.colors || []; images[i].flagged = f.flagged; }
      }
      applyFilterKeepScroll();
      if (cur) { findCurrent(); showRating(); rereadCurrent(); }
    });
  }
  // where the open photo is in the list now. A photo the filter no longer shows sits between its old neighbors
  function findCurrent() {
    var i, at = -1;
    for (i = 0; i < shown.length; i++) { if (idOf(shown[i]) === idOf(cur)) { at = i; break; } }
    if (at >= 0) { curIndex = at; cur = shown[at]; } else { curIndex = Math.min(Math.ceil(curIndex), shown.length) - 0.5; }
    syncArrows();
  }
  function syncArrows() { $('v-prev').disabled = curIndex <= 0; $('v-next').disabled = curIndex >= shown.length - 1; }

  // the open photo may have been edited on the computer: show those values, or the next move here would undo them
  function rereadCurrent() {
    if (!loaded || saving() || openStep) { return; }
    var id = idOf(cur);
    call('get_history', { imgid: id }, function (err, data) {
      if (err || !cur || idOf(cur) !== id || saving() || openStep || editing) { return; }
      var history = data.history || data, fresh = valuesFromHistory(history), t = table(), k, differs = false;
      for (k in t) { if (t.hasOwnProperty(k) && !t[k].mask && Math.abs(fresh[k] - values[k]) > t[k].step / 2) { differs = true; } }
      if (!differs) { return; }
      remember({ values: globalValues(values) });
      for (k in t) { if (t.hasOwnProperty(k) && !t[k].mask) { values[k] = fresh[k]; sent[k] = fresh[k]; } }
      readActive(history);
      updateSliders(); thumbVersion[id] = (thumbVersion[id] || 0) + 1;
    });
  }
  function readActive(history) {
    activeOps = {};
    for (var j = 0; j < history.length; j++) { if (history[j].enabled && (history[j].multi_priority || 0) === 0) { activeOps[history[j].operation] = true; } }
  }
  function applyFilterKeepScroll() { var g = $('grid'), s = g.scrollTop; applyFilter(); g.scrollTop = s; loadVisible(); }

  // ---------------------------------------------------------------- the editor
  var cur = null;            // the photo being edited: the object from `shown`
  var curIndex = -1;
  var values = {};           // slider key -> value
  var activeOps = {};        // modules the photo's history has switched on
  var sliderEls = {};        // key -> { row, val, knob, fill, def }
  var undoStack = [], redoStack = [];
  var commitTimer = 0;
  var section = 'basic';
  var loaded = false;
  var sliderTable = null;    // key -> definition

  function table() {
    if (sliderTable) { return sliderTable; }
    sliderTable = {};
    for (var a = 0; a < LH_SECTIONS.length; a++) {
      for (var g = 0; g < LH_SECTIONS[a].groups.length; g++) {
        var sl = LH_SECTIONS[a].groups[g].sliders;
        for (var i = 0; i < sl.length; i++) { sliderTable[sl[i].key] = sl[i]; }
      }
    }
    // the sliders of the mask being worked on at the computer, under keys of their own
    for (var m = 0; m < LH_MASK.length; m++) {
      var d = LH_MASK[m], s = { mask: d.key, key: 'm:' + d.key };
      for (var f in d) { if (d.hasOwnProperty(f) && f !== 'key') { s[f] = d[f]; } }
      sliderTable[s.key] = s;
    }
    return sliderTable;
  }
  function globalValues(v) { var o = {}, k, t = table(); for (k in v) { if (v.hasOwnProperty(k) && !t[k].mask) { o[k] = v[k]; } } return o; }

  function neutralValues() { var t = table(), v = {}, k; for (k in t) { if (t.hasOwnProperty(k)) { v[k] = t[k].neutral; } } return v; }
  function isNeutral(s, v) { return Math.abs(v - s.neutral) <= (s.hi - s.lo) * 1e-6; }
  function copyValues(v) { var o = {}, k; for (k in v) { if (v.hasOwnProperty(k)) { o[k] = v[k]; } } return o; }

  // the sliders' values from the engine's get_history (the same reading as the apps)
  function valuesFromHistory(history) {
    var v = neutralValues(), state = {}, i, k;
    for (i = 0; i < history.length; i++) {
      if ((history[i].multi_priority || 0) === 0) { state[history[i].operation] = history[i]; }
    }
    var t = table();
    for (k in t) {
      if (!t.hasOwnProperty(k) || t[k].mask) { continue; }
      var s = t[k], item = state[s.op];
      if (!item || !item.enabled) { continue; }
      var fields = item.fields || {}, fixed = LH_FIXED[s.op], bad = false, f;
      if (fixed) { for (f in fixed) { if (fixed.hasOwnProperty(f) && fields[f] !== fixed[f]) { bad = true; } } }
      if (bad) { continue; }
      var x = fields[s.field];
      if (typeof x === 'number') { v[k] = (x - s.offset) / s.factor; }
    }
    return v;
  }

  // the stack that makes the picture match the values; a module back at neutral is switched off if it was on
  function stackFor(v) {
    var t = table(), ops = [], byOp = {}, k, i;
    for (k in t) { if (t.hasOwnProperty(k) && !t[k].mask) { if (!byOp[t[k].op]) { byOp[t[k].op] = []; ops.push(t[k].op); } byOp[t[k].op].push(t[k]); } }
    var stack = [];
    for (i = 0; i < ops.length; i++) {
      var op = ops[i], mine = byOp[op], any = false, j;
      for (j = 0; j < mine.length; j++) { var x = v[mine[j].key]; if (x === undefined) { x = mine[j].neutral; } if (!isNeutral(mine[j], x)) { any = true; } }
      if (any) {
        var params = {}, fx = LH_FIXED[op], f;
        if (fx) { for (f in fx) { if (fx.hasOwnProperty(f)) { params[f] = fx[f]; } } }
        var ex = LH_EXTRA[op];
        if (ex) { for (f in ex) { if (ex.hasOwnProperty(f)) { params[f] = ex[f]; } } }
        for (j = 0; j < mine.length; j++) {
          var val = v[mine[j].key]; if (val === undefined) { val = mine[j].neutral; }
          var out = val * mine[j].factor + mine[j].offset;
          params[mine[j].field] = mine[j].minimum === undefined ? out : Math.max(mine[j].minimum, out);
        }
        stack.push({ operation: op, params: params });
      } else if (activeOps[op]) {
        stack.push({ operation: op, enabled: false });
      }
    }
    return stack;
  }

  function openPhoto(i, fromComputer) {
    if (i < 0 || i >= shown.length) { return; }
    flushCommit();
    curIndex = i; cur = shown[i];
    show('library', false); show('viewer', true);
    $('v-name').textContent = nameOf(cur);
    syncArrows();
    syncUndo();
    loaded = false;
    values = neutralValues(); activeOps = {}; sent = {}; pushOpen = false; stepNote = null; openStep = false; globalDirty = false;
    maskShown = null;
    if (!fromComputer) { sendLive(true); }       // the app's editor, when open, goes to the same photo
    buildSliders();
    showRating();
    $('v-msg').textContent = '';
    setBusy(true);
    var id = idOf(cur);
    call('get_history', { imgid: id }, function (err, data) {
      if (!cur || idOf(cur) !== id) { return; }
      if (err) { $('v-msg').textContent = err; setBusy(false); return; }
      var history = data.history || data;
      values = valuesFromHistory(history);
      readActive(history);
      sent = copyValues(values);
      loaded = true;
      updateSliders();
      showMask();
      setBusy(false);
      if (afterOpen) { var then = afterOpen; afterOpen = null; then(); }
    });
  }

  // ---- the mask being worked on at the computer takes the place of the photo's sliders while it is
  var computerState = null, maskShown = null;
  function showMask() {
    var m = computerState && cur && computerState.imgid === idOf(cur) ? computerState.mask : null;
    var title = m ? m.title : null, k, t = table();
    if (title !== maskShown) {
      maskShown = title;
      setClass($('viewer'), 'masking', !!m);
      $('mask-name').textContent = m ? 'Mask: ' + m.title : '';
      buildSliders();
    }
    if (!m || dragKey) { updateSliders(); return; }
    if (new Date().getTime() - editedAt < 1500) { return; }        // what was just set here has not come back yet
    for (k in t) {
      if (t.hasOwnProperty(k) && t[k].mask) {
        var v = m.values[t[k].mask];
        values[k] = v === undefined ? t[k].neutral : v; sent[k] = values[k];
      }
    }
    updateSliders();
  }

  function step(delta) {
    var n = delta > 0 ? Math.floor(curIndex) + 1 : Math.ceil(curIndex) - 1;
    if (n < 0 || n >= shown.length) { return; }
    openPhoto(n);
  }

  function backToLibrary() {
    flushCommit();
    cur = null;
    show('viewer', false); show('library', true);
    window.setTimeout(loadVisible, 0);
  }

  // ---- sliders
  function fmt(s, v) {
    var x = (Math.round(v / Math.pow(10, -s.dec)) * Math.pow(10, -s.dec)).toFixed(s.dec);
    if (s.signed && v > 0) { x = '+' + x; }
    return x + s.unit;
  }

  function buildSliders() {
    var box = $('sliders'), tabs = $('tabs');
    clear(box); clear(tabs);
    sliderEls = {};
    var i;
    // a click, not touchend: a swipe along the tabs must not choose the one under the finger
    var addTab = function (id, title, cls) {
      var t = el('div', cls, title);
      t.setAttribute('data-id', id);
      t.addEventListener('click', function () { section = id; showSection(); }, false);
      tabs.appendChild(t);
    };
    if (maskShown !== null) {
      var only = el('div', 'pane');
      var t = table();
      for (i = 0; i < LH_MASK.length; i++) { only.appendChild(makeRow(t['m:' + LH_MASK[i].key])); }
      box.appendChild(only);
      setClass($('side'), 'rating', false);
      return;
    }
    for (i = 0; i < LH_SECTIONS.length; i++) { addTab(LH_SECTIONS[i].id, LH_SECTIONS[i].title, 'tab'); }
    // only a phone shows this one: the stars and buttons get a tab of their own there, so the sliders keep their room
    addTab('rate', 'Rate', 'tab phone-tab');
    for (i = 0; i < LH_SECTIONS.length; i++) {
      var sec = LH_SECTIONS[i], pane = el('div', 'pane');
      pane.id = 'pane-' + sec.id;
      for (var g = 0; g < sec.groups.length; g++) {
        var grp = sec.groups[g];
        if (grp.title) { pane.appendChild(el('div', 'group-title', grp.title)); }
        for (var j = 0; j < grp.sliders.length; j++) {
          pane.appendChild(makeRow(grp.sliders[j]));
        }
      }
      box.appendChild(pane);
    }
    showSection();
  }

  function showSection() {
    var tabs = $('tabs').childNodes, i;
    for (i = 0; i < tabs.length; i++) { setClass(tabs[i], 'on', tabs[i].getAttribute('data-id') === section); }
    for (i = 0; i < LH_SECTIONS.length; i++) { var p = $('pane-' + LH_SECTIONS[i].id); if (p) { p.style.display = LH_SECTIONS[i].id === section ? 'block' : 'none'; } }
    setClass($('side'), 'rating', section === 'rate');
    $('side').scrollTop = 0;
  }

  function makeRow(s) {
    var row = el('div', 'row');
    var head = el('div', 'head');
    var name = el('div', 'name', s.label);
    var val = el('div', 'val', fmt(s, s.neutral));
    var back = el('button', 'reset', '\u21BA');
    back.setAttribute('aria-label', 'Reset ' + s.label);
    back.disabled = true;
    back.addEventListener('click', function () { resetOne(s); }, false);
    head.appendChild(name); head.appendChild(val); head.appendChild(back);
    var ctl = el('div', 'ctl');
    var minus = el('div', 'step', '−'), plus = el('div', 'step', '+');
    var track = el('div', 'track');
    var rail = el('div', 'rail'), fill = el('div', 'fill'), mid = el('div', 'mid'), knob = el('div', 'knob');
    if (s.track) {          // a slider about color shows the colors; the fill would hide them
      rail.style.background = 'linear-gradient(to right, ' + s.track.join(', ') + ')';
      fill.style.display = 'none';
    }
    track.appendChild(rail); track.appendChild(fill); track.appendChild(mid); track.appendChild(knob);
    ctl.appendChild(minus); ctl.appendChild(track); ctl.appendChild(plus);
    row.appendChild(head); row.appendChild(ctl);
    var frac = function (v) { return (v - s.lo) / (s.hi - s.lo); };
    mid.style.left = (frac(s.neutral) * 100) + '%';
    sliderEls[s.key] = { row: row, val: val, knob: knob, fill: fill, back: back, s: s, frac: frac };

    // double tap on the name puts the slider back
    var last = 0;
    var resetTap = function (ev) {
      ev.preventDefault();
      var now = new Date().getTime();
      if (now - last < 450) { resetOne(s); }
      last = now;
    };
    onTouch(name, 'touchend', resetTap);
    onTouch(val, 'touchend', resetTap);
    name.addEventListener('dblclick', function () { resetOne(s); }, false);

    var nudge = function (dir) { var v = Math.max(s.lo, Math.min(s.hi, (values[s.key] === undefined ? s.neutral : values[s.key]) + dir * s.step)); setValue(s, v, true); };
    attachRepeat(minus, function () { nudge(-1); });
    attachRepeat(plus, function () { nudge(1); });

    // dragging: one finger on the track, anywhere on it
    var dragging = false;
    var fromX = function (clientX) {
      var r = track.getBoundingClientRect();
      var f = (clientX - r.left - 15) / Math.max(1, r.width - 30);
      return snap(s.lo + Math.max(0, Math.min(1, f)) * (s.hi - s.lo));
    };
    var snap = function (v) {
      v = Math.round(v / s.step) * s.step;
      if (s.key !== "ashift.rotation" && Math.abs(v - s.neutral) < (s.hi - s.lo) * 0.012) { v = s.neutral; }      // a small magnet at "no edit"
      return Math.max(s.lo, Math.min(s.hi, v));
    };
    // a finger on a slider only ever moves that slider, never the page. It drags from the value the slider has,
    // wherever on the track it lands, so there is no knob to aim for and a stray tap changes nothing
    var sx = 0, from = 0;
    var release = function () { if (dragging) { dragging = false; editing = false; dragKey = null; endStep(); } };
    onTouch(track, 'touchstart', function (ev) {
      ev.preventDefault();
      sx = ev.touches[0].clientX;
      from = values[s.key] === undefined ? s.neutral : values[s.key];
    });
    onTouch(track, 'touchmove', function (ev) {
      ev.preventDefault();
      var dx = ev.touches[0].clientX - sx;
      if (!dragging) {
        if (!loaded || Math.abs(dx) < 4) { return; }
        dragging = true; editing = true; dragKey = s.key;
        beginChange();
        setClass(row, 'held', true);
      }
      var width = Math.max(1, track.getBoundingClientRect().width - 30);
      setValue(s, snap(from + dx / width * (s.hi - s.lo)), false);
    });
    var lift = function (ev) { if (ev.cancelable) { ev.preventDefault(); } setClass(row, 'held', false); release(); };
    onTouch(track, 'touchend', lift);
    onTouch(track, 'touchcancel', lift);
    // a mouse, for a computer browser
    track.addEventListener('mousedown', function (ev) {
      dragging = true; editing = true; dragKey = s.key; beginChange();
      setValue(s, fromX(ev.clientX), false);
      var move = function (e2) { setValue(s, fromX(e2.clientX), false); };
      var up = function () { document.removeEventListener('mousemove', move, false); document.removeEventListener('mouseup', up, false); release(); };
      document.addEventListener('mousemove', move, false);
      document.addEventListener('mouseup', up, false);
    }, false);
    return row;
  }

  function scrolls(n) { return n.scrollHeight > n.clientHeight + 1 || n.scrollWidth > n.clientWidth + 1; }

  // a button that repeats while it is held
  function attachRepeat(node, fn) {
    var timer = 0, rep = 0;
    var stop = function () { if (timer) { window.clearTimeout(timer); timer = 0; } if (rep) { window.clearInterval(rep); rep = 0; } };
    var go = function (ev) {
      ev.preventDefault();
      fn();
      stop();
      timer = window.setTimeout(function () { rep = window.setInterval(fn, 90); }, 450);
    };
    onTouch(node, 'touchstart', go);
    onTouch(node, 'touchend', function (ev) { ev.preventDefault(); stop(); });
    onTouch(node, 'touchcancel', stop);
    node.addEventListener('mousedown', go, false);
    node.addEventListener('mouseup', stop, false);
    node.addEventListener('mouseleave', stop, false);
  }

  function paint(key) {
    var e = sliderEls[key];
    if (!e) { return; }
    var v = values[key] === undefined ? e.s.neutral : values[key];
    e.val.textContent = fmt(e.s, v);
    var a = e.frac(e.s.neutral), b = e.frac(v);
    e.knob.style.left = 'calc(15px + (100% - 30px) * ' + b + ')';
    var lo = Math.min(a, b), hi = Math.max(a, b);
    e.fill.style.left = 'calc(15px + (100% - 30px) * ' + lo + ')';
    e.fill.style.width = 'calc((100% - 30px) * ' + (hi - lo) + ')';
    var edited = !isNeutral(e.s, v);
    setClass(e.row, 'edited', edited);
    e.back.disabled = !edited;
  }
  function resetOne(s) {
    if (!loaded) { return; }
    beginChange();
    values[s.key] = s.neutral;
    if (!s.mask) { globalDirty = true; }
    paint(s.key); updateTabs(); endStep(); changed();
  }

  function updateSliders() {
    for (var k in sliderEls) { if (sliderEls.hasOwnProperty(k)) { paint(k); } }
    updateTabs();
  }
  function updateTabs() {
    var tabs = $('tabs').childNodes;
    if (!tabs.length) { return; }           // a mask's sliders have none
    for (var i = 0; i < LH_SECTIONS.length; i++) {
      var edited = false;
      for (var g = 0; g < LH_SECTIONS[i].groups.length && !edited; g++) {
        var sl = LH_SECTIONS[i].groups[g].sliders;
        for (var j = 0; j < sl.length; j++) { var v = values[sl[j].key]; if (v !== undefined && !isNeutral(sl[j], v)) { edited = true; break; } }
      }
      setClass(tabs[i], 'edited', edited);
    }
  }

  // one undo step per drag (or tap, or button): the values as they were just before
  var openStep = false, stepNote = null, editedAt = 0, globalDirty = false, afterOpen = null;
  // a step of Undo: {id, values} the sliders, {id, kept} all of the photo's edits as the engine remembers them,
  // {id, mark} its stars, reject and labels. The list is one for all photos: Undo takes back the last thing done here
  function remember(step, redoing) {
    step.id = step.id || idOf(cur);
    undoStack.push(step); if (undoStack.length > 60) { undoStack.shift(); }
    if (!redoing) { redoStack = []; }
    syncUndo();
  }
  function beginChange() {
    if (!loaded) { return; }
    if (!openStep) {
      remember({ values: copyValues(values) }); openStep = true;
      stepNote = { before: globalValues(values) };
      pushOpen = true;          // the photo is watched on the computer: a change brings it up there, if it was closed
    }
  }
  function endStep() { openStep = false; }

  function setValue(s, v, single) {
    if (!loaded) { return; }
    if (!s.mask) { globalDirty = true; }
    if (single) { beginChange(); }
    values[s.key] = v;
    paint(s.key); updateTabs();
    if (single) { endStep(); }
    changed();
  }

  function changed() {
    $('v-msg').textContent = '';
    editedAt = new Date().getTime();
    sendLive(false);          // the computer draws the photo as the values arrive
    if (commitTimer) { window.clearTimeout(commitTimer); }
    commitTimer = window.setTimeout(commit, COMMIT_MS);
  }

  function setBusy(on) { show('busy', on); }

  function commit() {
    commitTimer = 0;
    if (!cur || !loaded) { return; }
    if (!globalDirty) { return; }          // a mask is saved by the computer, which holds its shape
    globalDirty = false;
    var stack = stackFor(values), i;
    if (!stack.length) { return; }
    var id = idOf(cur);
    for (i = 0; i < stack.length; i++) { if (stack[i].enabled === false) { delete activeOps[stack[i].operation]; } else { activeOps[stack[i].operation] = true; } }
    write('commit_edit', { imgid: id, stack: stack }, function (err, data) {
      if (err) { $('v-msg').textContent = err; return; }
      // the photo's share or drive is away: the computer holds the change, and nothing can be drawn until it is back
      if (data && data.deferred && cur && idOf(cur) === id) {
        $('v-msg').textContent = 'This photo\'s drive or network share is disconnected. The change is saved and applied when it is back.';
      }
      thumbVersion[id] = (thumbVersion[id] || 0) + 1;
      // everything once more: an editor that was only just opened for this change may have read the photo before it
      if (cur && idOf(cur) === id && !editing) { sent = {}; sendLive(false); }
    });
  }
  function flushCommit() { if (commitTimer) { window.clearTimeout(commitTimer); commit(); } }

  // ---- undo and redo
  function syncUndo() { $('v-undo').disabled = !undoStack.length; $('v-redo').disabled = !redoStack.length; }
  function applySnapshot(snap) {
    var k, t = table();
    for (k in snap) { if (snap.hasOwnProperty(k) && (!t[k].mask || maskShown !== null)) { values[k] = snap[k]; } }
    globalDirty = true; updateSliders(); changed();
  }
  function undo() { takeBack(undoStack, redoStack); }
  function redo() { takeBack(redoStack, undoStack); }
  function takeBack(from, to) {
    if (!from.length || (cur && !loaded)) { return; }
    var s = from[from.length - 1];
    if (s.id !== idOf(cur)) {
      // the last change was to another photo: go back to it first, so that what is taken back can be seen
      var again = function () { takeBack(from, to); };
      if (openById(s.id, again)) { return; }
      // the filter no longer shows it: all of its folder, then all folders
      $('minstars').value = '0'; applyFilter();
      if (openById(s.id, again)) { return; }
      $('roll').value = '0';
      call('list_images', {}, function (err, data) {
        if (err) { $('v-msg').textContent = err; return; }       // the step is kept for another try
        images = data.images || data;
        applyFilter();
        if (!openById(s.id, again)) { from.pop(); syncUndo(); $('v-msg').textContent = 'That photo is no longer in the library'; }
      });
      return;
    }
    from.pop();
    if (s.mark) { to.push({ id: s.id, mark: markOf(cur) }); setMark(s.mark); syncUndo(); return; }
    if (s.kept) { replaceEdits('reset_history', s.kept, to, to === undoStack); return; }
    var now = { id: s.id, values: copyValues(values) };
    to.push(now);
    // the computer takes its own last step back for an undo, and makes a new one for a redo
    stepNote = from === undoStack ? { undo: true } : { before: globalValues(values) };
    pushOpen = true;
    applySnapshot(s.values); syncUndo();
  }
  function openById(id, then) {
    for (var i = 0; i < shown.length; i++) {
      if (idOf(shown[i]) === id) { afterOpen = then; openPhoto(i); return true; }
    }
    return false;
  }
  // run a tool that replaces the photo's edits, having kept the ones it has now on `steps`
  function replaceEdits(tool, args, steps, redoing) {
    var id = idOf(cur);
    function failed(err) { if (cur && idOf(cur) === id) { loaded = true; $('v-msg').textContent = err; setBusy(false); syncUndo(); } }
    flushCommit();
    sendLive(true);             // up on the computer, to see what this does
    loaded = false;             // no slider moves until the new edits are read
    setBusy(true);
    write('keep_history', { imgids: [id] }, function (err, kept) {
      if (err || !kept || !kept.length) { failed(err || 'Could not do that'); return; }
      write(tool, args, function (e2) {
        if (e2) { failed(e2); return; }
        thumbVersion[id] = (thumbVersion[id] || 0) + 1;
        // the computer's Undo gets back everything that was there, not only the sliders
        if (steps === undoStack && !redoing) { request('POST', '/api/live', { imgid: id, kept: kept[0] }, 'text', function () {}); }
        call('get_history', { imgid: id }, function (e3, data) {
          if (!cur || idOf(cur) !== id) { return; }
          if (e3) { failed(e3); return; }
          var history = data.history || data;
          steps.push({ id: id, kept: kept[0] });
          values = valuesFromHistory(history); sent = copyValues(values); readActive(history);
          loaded = true;
          showMask(); updateSliders(); syncUndo(); setBusy(false);
        });
      });
    });
  }

  // ---- buttons of the editor
  function resetAll() {
    if (!cur || !loaded) { return; }
    redoStack = [];
    openStep = false;
    replaceEdits('reset_history', { imgid: idOf(cur) }, undoStack);
  }

  function auto() {
    if (!cur || !loaded) { return; }
    var id = idOf(cur);
    setBusy(true);
    call('auto_settings', { imgid: id }, function (err, data) {
      setBusy(false);
      if (!cur || idOf(cur) !== id) { return; }
      if (err || !data || !data.values) { $('v-msg').textContent = err || 'Auto could not read this photo'; return; }
      if (data.good) { $('v-msg').textContent = 'This photo already looks good, so Auto left it alone'; return; }
      beginChange(); endStep();
      globalDirty = true;
      var k, t = table();
      for (k in data.values) { if (data.values.hasOwnProperty(k) && t[k]) { values[k] = data.values[k]; } }
      updateSliders(); changed();
    });
  }

  function loadPresets() {
    call('list_styles', { limit: 2000 }, function (err, data) {
      var sel = $('v-preset');
      clear(sel);
      var first = el('option', null, 'Presets'); first.value = ''; sel.appendChild(first);
      if (err) { return; }
      var list = data.styles || data;
      var groups = {}, order = [], mine = 'My presets';
      for (var i = 0; i < list.length; i++) {
        var parts = list[i].name.replace(/_l10n_/g, '').split('|');
        var own = list[i].name.indexOf('_l10n_') !== 0;
        if (!own && parts[0] === 'darktable') { parts.shift(); }
        if (!own && parts[0] === 'camera styles') { continue; }      // hundreds, and not for a tablet
        var title = parts.pop();
        if (!own) { title = title.charAt(0).toUpperCase() + title.slice(1); if (parts[0] === 'examples') { parts.shift(); } }
        var group = parts.join(' / ') || (own ? mine : 'Built in');
        group = group.charAt(0).toUpperCase() + group.slice(1);
        if (!groups[group]) {
          groups[group] = el('optgroup');
          groups[group].label = group;
          if (own) { order.unshift(group); } else { order.push(group); }
        }
        var o = el('option', null, title); o.value = list[i].name; groups[group].appendChild(o);
      }
      for (var k = 0; k < order.length; k++) { sel.appendChild(groups[order[k]]); }
    });
  }
  function applyPreset() {
    var name = $('v-preset').value;
    $('v-preset').value = '';
    if (!name || !cur || !loaded) { return; }
    redoStack = [];
    replaceEdits('apply_style', { name: name, imgid: idOf(cur) }, undoStack);
  }

  // ---- rating and labels
  function showRating() {
    if (!cur) { return; }
    var box = $('stars'), i;
    clear(box);
    for (i = 1; i <= 5; i++) {
      (function (n) {
        var s = el('span', 'star' + ((cur.rating || 0) >= n && !cur.rejected ? ' on' : ''), '★');
        var tap = function (ev) { ev.preventDefault(); rate(n); };
        onTouch(s, 'touchend', tap);
        s.addEventListener('click', function () { rate(n); }, false);
        box.appendChild(s);
      })(i);
    }
    setClass($('v-reject'), 'on', !!cur.rejected);
    var lab = $('labels');
    clear(lab);
    var have = cur.color_labels || cur.labels || cur.colors || [];
    for (i = 0; i < COLORS.length; i++) {
      (function (c) {
        var d = el('span', 'lab' + (have.indexOf(c) >= 0 ? ' on' : ''));
        d.style.background = COLOR_CSS[c];
        var tap = function (ev) { ev.preventDefault(); toggleLabel(c); };
        onTouch(d, 'touchend', tap);
        d.addEventListener('click', function () { toggleLabel(c); }, false);
        lab.appendChild(d);
      })(COLORS[i]);
    }
  }

  function markOf(p) { return { rating: p.rating || 0, rejected: !!p.rejected, labels: (p.color_labels || p.labels || p.colors || []).slice(0) }; }
  // put the stars, reject and labels back as they were
  function setMark(m) {
    var id = idOf(cur), had = markOf(cur), i;
    var said = function (err) { if (err) { $('v-msg').textContent = err; } };
    cur.rating = m.rating; cur.rejected = m.rejected; cur.color_labels = m.labels.slice(0);
    showRating();
    if (had.rating !== m.rating || had.rejected !== m.rejected) {
      call('set_rating', m.rejected ? { imgids: [id], reject: true } : { imgids: [id], rating: m.rating }, said);
    }
    for (i = 0; i < COLORS.length; i++) {
      if ((had.labels.indexOf(COLORS[i]) >= 0) !== (m.labels.indexOf(COLORS[i]) >= 0)) {
        call('set_color_label', { imgids: [id], color: COLORS[i], toggle: true }, said);
      }
    }
  }

  function rate(n) {
    if (!cur) { return; }
    remember({ mark: markOf(cur) });
    var id = idOf(cur), next = (cur.rating === n && !cur.rejected) ? 0 : n;
    cur.rating = next; cur.rejected = false;
    showRating();
    call('set_rating', { imgids: [id], rating: next }, function (err) { if (err) { $('v-msg').textContent = err; } });
  }
  function toggleReject() {
    if (!cur) { return; }
    remember({ mark: markOf(cur) });
    var id = idOf(cur), on = !cur.rejected;
    cur.rejected = on;
    showRating();
    if (on) { call('set_rating', { imgids: [id], reject: true }, function (err) { if (err) { $('v-msg').textContent = err; } }); }
    else { call('set_rating', { imgids: [id], rating: cur.rating || 0 }, function (err) { if (err) { $('v-msg').textContent = err; } }); }
  }
  function toggleLabel(c) {
    if (!cur) { return; }
    remember({ mark: markOf(cur) });
    var have = (cur.color_labels || cur.labels || cur.colors || []).slice(0), at = have.indexOf(c);
    if (at >= 0) { have.splice(at, 1); } else { have.push(c); }
    cur.color_labels = have; showRating();
    call('set_color_label', { imgids: [idOf(cur)], color: c, toggle: true }, function (err) { if (err) { $('v-msg').textContent = err; } });
  }

  // ---------------------------------------------------------------- wiring
  function tapOrClick(id, fn) {
    var node = $(id), fired = 0;
    onTouch(node, 'touchend', function (ev) { ev.preventDefault(); fired = new Date().getTime(); if (!node.disabled) { fn(); } });
    node.addEventListener('click', function () { if (new Date().getTime() - fired > 600 && !node.disabled) { fn(); } }, false);
  }

  // a scanned QR code carries the PIN after '#': take it from there, and out of the address bar
  function loginFromLink() {
    var m = /^#pin=([0-9A-Za-z]+)$/.exec(window.location.hash || '');
    if (!m) { return false; }
    if (window.history && window.history.replaceState) { window.history.replaceState(null, '', window.location.pathname); }
    show('login', true);
    $('pin').value = m[1];
    login();
    return true;
  }

  function init() {
    $('pin-go').addEventListener('click', login, false);
    $('pin').addEventListener('keydown', function (ev) { if (ev.keyCode === 13) { login(); } }, false);
    $('roll').addEventListener('change', loadImages, false);
    $('minstars').addEventListener('change', applyFilter, false);
    window.addEventListener('pagehide', lastSaves, false);
    document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') { lastSaves(); } }, false);
    $('grid').addEventListener('scroll', scheduleVisible, false);
    tapOrClick('lib-refresh', function () { loadLibrary(true); });
    tapOrClick('v-back', backToLibrary);
    tapOrClick('v-prev', function () { step(-1); });
    tapOrClick('v-next', function () { step(1); });
    tapOrClick('v-undo', undo);
    tapOrClick('v-redo', redo);
    tapOrClick('v-reject', toggleReject);
    tapOrClick('v-auto', auto);
    tapOrClick('v-reset', resetAll);
    $('v-preset').addEventListener('change', applyPreset, false);
    document.addEventListener('keydown', function (ev) {
      if (has($('viewer'), 'hidden')) { return; }
      if (ev.keyCode === 37) { step(-1); } else if (ev.keyCode === 39) { step(1); } else if (ev.keyCode === 27) { backToLibrary(); }
    }, false);
    // a drag on the page must not scroll or zoom it, except where something is meant to scroll
    onTouch(document, 'touchmove', function (ev) {
      var n = ev.target;
      // only what has more than fits may be scrolled: otherwise iOS drags the whole page about under the finger
      while (n && n !== document.body) { if ((n.id === 'grid' || n.id === 'side' || n.id === 'tabs') && scrolls(n)) { return; } n = n.parentNode; }
      ev.preventDefault();
    });
    syncUndo();
    // only where the browser allows it (https, or this computer itself); the page works without
    if (navigator.serviceWorker && window.isSecureContext) { navigator.serviceWorker.register('/sw.js'); }
    if (loginFromLink()) { return; }
    if (token) {
      // is the saved sign-in still good? (the engine may have been restarted)
      request('GET', '/api/status', null, 'text', function (status) {
        if (status === 200) { start(); }
        else if (status === 401) { signedOut(); }
        else { showLogin('Cannot reach the computer. Is Lighthouse open?'); window.setTimeout(waitForComputer, RETRY_MS); }
      });
    } else {
      signedOut();
    }
  }
  // asked again until the computer answers
  function waitForComputer() {
    if (!token) { return; }
    request('GET', '/api/status', null, 'text', function (status) {
      if (status === 200) { start(); }
      else if (status !== 401) { window.setTimeout(waitForComputer, RETRY_MS); }
    });
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init, false); } else { init(); }
})();
