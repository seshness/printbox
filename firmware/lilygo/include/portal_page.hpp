#pragma once

namespace printbox {

constexpr char kPage[] = R"HTML(<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Printer Wi-Fi setup</title>
<style>
:root{font:18px/1.5 system-ui,sans-serif;color:#152b32;background:#eef4f4;color-scheme:light}
body{margin:0} main{max-width:32rem;margin:auto;padding:1.2rem}
h1{font-size:1.7rem;line-height:1.2;margin:0 0 1rem}
p{margin:.5rem 0 1rem} fieldset{border:0;margin:0;padding:0}
label{display:block;font-weight:600;margin:.9rem 0 .2rem}
input:not([type=checkbox]),select,button{box-sizing:border-box;font:inherit;min-height:2.5rem;
  max-width:100%;border-radius:.35rem;border:1px solid #55727a;padding:.4rem .55rem}
input:not([type=checkbox]),select{width:100%;background:white;color:inherit}
input[type=checkbox]{width:1.1rem;height:1.1rem;vertical-align:middle}
button{background:#fff;color:#164650;cursor:pointer;margin-top:.65rem}
button[type=submit]{display:block;width:100%;background:#164650;color:white;margin-top:1rem}
button:disabled,input:disabled,select:disabled{opacity:.65;cursor:default}
.primary{border-left:.25rem solid #277568;padding:.6rem .8rem;background:white}
small{display:block;font-size:.87rem}
</style>
<script src="/app.js" defer></script>
</head>
<body>
<main>
<h1>Printer Wi-Fi setup</h1>
<p>Stay connected to the setup network if your phone reports no internet.</p>
<p id="host">Checking the computer…</p>
<p id="state" class="primary" role="status" aria-live="polite">Opening setup…</p>
<noscript><p>Open http://192.168.4.1/ in a browser with JavaScript enabled.</p></noscript>
<form id="setup" action="/">
<fieldset id="fields" disabled>
<label for="networks">Nearby networks</label>
<select id="networks"><option value="">Enter a network manually</option></select>
<button type="button" id="scan" disabled>Scan again</button>
<small id="scan-state" role="status"></small>
<label for="ssid">Wi-Fi name</label>
<input id="ssid" dir="auto" maxlength="32" autocomplete="off" autocapitalize="none" spellcheck="false" required>
<label for="security">Security</label>
<select id="security"><option value="wpa2-personal">WPA2 Personal</option><option value="wpa3-personal">WPA3 Personal</option></select>
<label><input id="hidden" type="checkbox"> Hidden network</label>
<label for="password">Wi-Fi password</label>
<input id="password" type="password" minlength="8" maxlength="64" autocomplete="new-password" autocapitalize="none" spellcheck="false" required>
<label><input id="reveal" type="checkbox"> Show Wi-Fi password</label>
<button type="submit">Connect printer computer</button>
</fieldset>
</form>
<p id="error" role="alert"></p>
<button type="button" id="cancel" disabled>Close setup</button>
</main>
</body>
</html>)HTML";

constexpr char kScript[] = R"JS(
'use strict';
const byId = id => document.getElementById(id);
const wifi = {
  unknown: 'Checking Wi-Fi', disconnected: 'Wi-Fi is disconnected',
  activating: 'Trying saved Wi-Fi', associated: 'Connected to Wi-Fi, waiting for an IP address',
  ip_ready: 'Wi-Fi connected'
};
const security = {
  'wpa2-personal': 'WPA2 Personal', 'wpa3-personal': 'WPA3 Personal',
  open: 'Open', enterprise: 'Enterprise', unsupported: 'Unsupported'
};
const retry = {
  credentials: 'Check the Wi-Fi name and password, then try again.',
  association: 'The computer could not join the network. Check the name and password and try again.',
  dhcp: 'The computer joined Wi-Fi but did not get an IP address. Check the router and try again.',
  timeout: 'The check timed out. Check the router and try again.',
  busy: 'The computer is busy. Wait a moment and try again.',
  host: 'The computer could not complete the check. Wait a moment and try again.',
  connection: 'The computer could not connect. Check your settings and try again.'
};
let csrf = '', current = null, scanSnapshot = '', polling = false, sending = false, closed = false;
let networks = [], generation = 0;

function show(id, text) {
  const el = byId(id);
  if (el.textContent !== text) el.textContent = text;
}

function render() {
  const ready = !!(current && current.can_submit && !sending && !closed);
  byId('fields').disabled = !ready;
  byId('scan').disabled = !ready || current.scan === 'pending';
  byId('cancel').disabled = !current || !csrf || sending || closed;
  if (closed || !current) return;
  let host = current.fresh ? wifi[current.wifi] : 'Computer not responding. Check its power.';
  if (current.fresh && current.ssid) host += ' · ' + current.ssid;
  show('host', host);
  byId('host').dir = 'auto';

  let message = 'Choose a nearby network or enter its name.';
  if (current.phase === 'submitting') message = 'Checking Wi-Fi. Please wait and leave the computer plugged in.';
  else if (current.phase === 'succeeded') {
    message = current.internet === 'degraded' ? 'Wi-Fi saved. Internet access is limited.' : 'Wi-Fi saved.';
    message += ' This setup network will close shortly.';
  } else if (!current.fresh) message = 'Setup needs a connection to the computer. If the problem continues, restart the computer and reopen setup.';
  else if (current.phase === 'failed') message = retry[current.rejection] || retry.connection;
  show('state', message);

  const snapshot = JSON.stringify(current.networks);
  if (snapshot !== scanSnapshot) {
    const select = byId('networks');
    const previous = networks[Number(select.value) - 1];
    select.length = 1;
    networks = current.networks;
    networks.forEach((network, i) => {
      const option = document.createElement('option');
      option.value = String(i + 1);
      option.textContent = network.ssid + ' · ' + security[network.security] + ' · ' + network.signal + '%';
      option.dir = 'auto';
      option.disabled = !network.security.endsWith('-personal');
      select.append(option);
      if (previous && previous.ssid === network.ssid && previous.security === network.security) {
        select.value = option.value;
      }
    });
    scanSnapshot = snapshot;
  }
  const scanMessage = current.scan === 'pending' ? 'Scanning…' :
    current.scan === 'timeout' ? 'The scan timed out. You can enter the Wi-Fi name.' :
    current.scan === 'complete' && networks.length === 0 ? 'No networks found. You can enter the Wi-Fi name.' : '';
  show('scan-state', scanMessage);
}

async function poll() {
  if (polling || closed || sending) return;
  polling = true;
  const epoch = generation;
  try {
    const response = await fetch('/api/state', {cache: 'no-store'});
    if (!response.ok) throw Error();
    const next = await response.json();
    if (epoch !== generation || closed) return;
    current = next;
    csrf = current.csrf;
    render();
  } catch (_) {
    if (closed || epoch !== generation) return;
    if (current && current.phase === 'succeeded') {
      closed = true;
      show('state', 'Wi-Fi saved. The setup network has closed.');
    } else {
      current = null;
      show('state', 'Setup connection lost. Rejoin the setup network or hold SETUP on the display to reopen it.');
    }
    render();
  } finally {
    polling = false;
  }
}

async function post(path, body = '') {
  if (sending || !csrf) return;
  ++generation;
  sending = true;
  show('error', '');
  render();
  try {
    const response = await fetch(path, { method: 'POST', body, cache: 'no-store',
      headers: {'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRF-Token': csrf} });
    if (!response.ok) {
      const error = await response.json();
      show('error', error.message);
      return;
    }
    if (path === '/api/credentials') {
      byId('password').value = '';
      byId('password').type = 'password';
      byId('reveal').checked = false;
      current.can_submit = false;
      current.phase = 'submitting';
    } else if (path === '/api/scan') {
      current.scan = 'pending';
    } else if (path === '/api/cancel') {
      closed = true;
      csrf = '';
      byId('password').value = '';
      show('state', 'Setup closed.');
    }
  } catch (_) {
    show('error', 'Setup connection lost. Check the status before submitting again.');
  } finally {
    sending = false;
    render();
    poll();
  }
}

byId('networks').addEventListener('change', event => {
  const network = networks[Number(event.target.value) - 1];
  if (!network) {
    byId('ssid').focus();
    return;
  }
  byId('ssid').value = network.ssid;
  byId('security').value = network.security;
  byId('hidden').checked = false;
  byId('password').focus();
});
byId('ssid').addEventListener('input', () => { byId('networks').value = ''; });
byId('reveal').addEventListener('change', event => {
  byId('password').type = event.target.checked ? 'text' : 'password';
});
byId('scan').addEventListener('click', () => post('/api/scan'));
byId('cancel').addEventListener('click', () => post('/api/cancel'));
byId('setup').addEventListener('submit', event => {
  event.preventDefault();
  const body = new URLSearchParams({
    ssid: byId('ssid').value, password: byId('password').value,
    security: byId('security').value, hidden: byId('hidden').checked ? '1' : '0'
  });
  post('/api/credentials', body.toString());
});
poll();
setInterval(poll, 2000);
)JS";

}  // namespace printbox
