/**
 * La Jefatura Suite — Self-Hosted WhatsApp Multi-Device Bridge (@whiskeysockets/baileys)
 * 100% Independent of Meta Cloud API — Standard Linked Device (QR or 8-Char Pairing Code).
 *
 * Features:
 *   - Connects via `useMultiFileAuthState` in persistent `data/wa_multidevice_auth/`.
 *   - Automatically clears stale auth folder if WhatsApp emits `DisconnectReason.loggedOut`
 *     so subsequent pairing requests generate a fresh code/QR cleanly.
 *   - Forwards incoming text AND voice-note audio (`audioMessage` -> base64) to
 *     `POST http://127.0.0.1:${MC_PORT}/api/whatsapp/webhook`.
 *   - Flushes `data/wa_outbound_queue.jsonl` with Anti-Ban Human Pacing
 *     (typing presence 2.2-4.5s + 18s min cooldown + max 12 msgs/hr).
 */

const fs = require('fs');
const path = require('path');
const http = require('http');
const pino = require('pino');
const QRCode = require('qrcode');

let _baileysMod = null;
async function loadBaileys() {
  if (!_baileysMod) {
    _baileysMod = await import('@whiskeysockets/baileys');
  }
  return _baileysMod;
}

const ROOT = path.resolve(__dirname, '..');
const AUTH_DIR = path.join(ROOT, 'data', 'wa_multidevice_auth');
const STATE_FILE = path.join(ROOT, 'data', 'wa_multidevice_state.json');
const CFG_FILE = path.join(ROOT, 'data', 'wa_bridge_config.json');
const LOCK_FILE = path.join(ROOT, 'data', 'wa_bridge.pid');
const MC_PORT = parseInt(process.env.MC_PORT || process.env.PORT || '8931', 10);

function resolveTargetPhone() {
  if (process.env.JUAN_WA_PHONE) return process.env.JUAN_WA_PHONE.replace(/\D/g, '');
  try {
    if (fs.existsSync(CFG_FILE)) {
      const c = JSON.parse(fs.readFileSync(CFG_FILE, 'utf8'));
      if (c.target_phone) return String(c.target_phone).replace(/\D/g, '');
    }
  } catch (_) {}
  return '17866575441';
}

// Single-instance guard so multiple pairing clicks don't fight over the same socket
try {
  if (fs.existsSync(LOCK_FILE)) {
    const oldPid = parseInt(fs.readFileSync(LOCK_FILE, 'utf8').trim(), 10);
    if (oldPid && oldPid !== process.pid) {
      try { process.kill(oldPid, 'SIGTERM'); } catch (_) {}
    }
  }
  fs.mkdirSync(path.dirname(LOCK_FILE), { recursive: true });
  fs.writeFileSync(LOCK_FILE, String(process.pid), 'utf8');
} catch (_) {}

fs.mkdirSync(AUTH_DIR, { recursive: true });

let bridgeState = {
  ok: true,
  mode: 'WhatsApp Multi-Device Companion (@whiskeysockets/baileys)',
  target_phone: `+${resolveTargetPhone()}`,
  target_phone_digits: resolveTargetPhone(),
  connection: 'connecting',
  pairing_code: null,
  qr_data_url: null,
  connected_user: null,
  groups_discovered: [],
  chats_discovered: [],
  last_error: null,
  updated_at: new Date().toISOString()
};

function saveState(patch = {}) {
  bridgeState = { ...bridgeState, ...patch, updated_at: new Date().toISOString() };
  try {
    fs.writeFileSync(STATE_FILE, JSON.stringify(bridgeState, null, 2), 'utf8');
  } catch (_) {}
}

function forwardToMissionControl(payload) {
  const data = Buffer.from(JSON.stringify(payload), 'utf8');
  const bridgeSecret = (process.env.META_WA_BRIDGE_SECRET || process.env.META_WA_VERIFY_TOKEN || '').trim();
  const headers = {
    'Content-Type': 'application/json',
    'Content-Length': data.length
  };
  if (bridgeSecret) {
    headers['X-Bridge-Secret'] = bridgeSecret;
  }
  const req = http.request({
    hostname: '127.0.0.1',
    port: MC_PORT,
    path: '/api/whatsapp/webhook',
    method: 'POST',
    headers
  }, (res) => { res.resume(); });
  req.on('error', () => {});
  req.write(data);
  req.end();
}

let pairingRequested = false;
let outboxTimer = null;
let groupSyncTimer = null;

async function startBridge() {
  const {
    default: makeWASocket,
    useMultiFileAuthState,
    DisconnectReason,
    fetchLatestBaileysVersion,
    downloadMediaMessage
  } = await loadBaileys();
  const targetPhone = resolveTargetPhone();
  fs.mkdirSync(AUTH_DIR, { recursive: true });
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  let version = [2, 3000, 1015901307];
  try {
    const v = await fetchLatestBaileysVersion();
    if (v && v.version) version = v.version;
  } catch (_) {}

  const sock = makeWASocket({
    version,
    logger: pino({ level: 'silent' }),
    printQRInTerminal: false,
    auth: state,
    browser: ['Ubuntu', 'Chrome', '20.0.04']
  });

  sock.ev.on('creds.update', saveCreds);

  const discoveredChatsMap = new Map();
  const discoveredGroupsMap = new Map();
  try {
    if (fs.existsSync(STATE_FILE)) {
      const prev = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8'));
      (prev.groups_discovered || []).forEach(g => {
        if (g && g.chat_id) discoveredGroupsMap.set(g.chat_id, g);
      });
      (prev.chats_discovered || []).forEach(c => {
        if (c && c.chat_id) discoveredChatsMap.set(c.chat_id, c);
      });
    }
  } catch (_) {}

  function flushDiscoveredGroups() {
    const arr = Array.from(discoveredGroupsMap.values())
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'es'))
      .slice(0, 250);
    saveState({ groups_discovered: arr });
  }

  function recordDiscoveredGroup(jid, subject, participantsCount) {
    if (!jid || !jid.endsWith('@g.us')) return;
    const prev = discoveredGroupsMap.get(jid) || {};
    discoveredGroupsMap.set(jid, {
      chat_id: jid,
      name: (subject && String(subject).trim()) || prev.name || jid,
      participants_count: typeof participantsCount === 'number' ? participantsCount : (prev.participants_count || 0),
    });
    flushDiscoveredGroups();
  }

  async function refreshParticipatingGroups() {
    try {
      const groups = await sock.groupFetchAllParticipating();
      Object.values(groups || {}).forEach(g => {
        if (g && g.id) {
          discoveredGroupsMap.set(g.id, {
            chat_id: g.id,
            name: g.subject || g.id,
            participants_count: (g.participants || []).length
          });
        }
      });
      flushDiscoveredGroups();
    } catch (_) {}
  }

  function recordDiscoveredChat(jid, name) {
    if (!jid || jid === 'status@broadcast' || jid.endsWith('@newsletter')) return;
    if (jid.endsWith('@g.us')) {
      if (name) recordDiscoveredGroup(jid, name);
      return;
    }
    const digits = jid.replace(/@.*/, '');
    if (!digits || digits.length < 7) return;
    discoveredChatsMap.set(jid, {
      chat_id: jid,
      name: (name && String(name).trim()) || `+${digits}`,
      phone: `+${digits}`,
      kind: 'direct'
    });
    saveState({ chats_discovered: Array.from(discoveredChatsMap.values()).slice(0, 100) });
  }
  sock.ev.on('messaging-history.set', ({ chats, contacts }) => {
    (contacts || []).forEach(c => {
      if (c && c.id) recordDiscoveredChat(c.id, c.name || c.notify || c.verifiedName);
    });
    (chats || []).forEach(c => {
      if (c && c.id) recordDiscoveredChat(c.id, c.name || c.subject);
    });
  });
  sock.ev.on('chats.upsert', (chats) => {
    (chats || []).forEach(c => {
      if (c && c.id) recordDiscoveredChat(c.id, c.name || c.subject);
    });
  });
  sock.ev.on('groups.upsert', (groups) => {
    (groups || []).forEach(g => {
      if (g && g.id) recordDiscoveredGroup(g.id, g.subject, (g.participants || []).length);
    });
  });
  sock.ev.on('groups.update', (updates) => {
    (updates || []).forEach(g => {
      if (g && g.id) recordDiscoveredGroup(g.id, g.subject, Array.isArray(g.participants) ? g.participants.length : undefined);
    });
  });

  sock.ev.on('connection.update', async (update) => {
    const { connection, lastDisconnect, qr } = update;
    if (qr) {
      try {
        const qrUrl = await QRCode.toDataURL(qr, { margin: 1, width: 280 });
        saveState({
          target_phone: `+${targetPhone}`,
          target_phone_digits: targetPhone,
          connection: 'awaiting_scan_or_code',
          qr_data_url: qrUrl
        });
      } catch (_) {}

      if (!sock.authState.creds.registered && !pairingRequested && targetPhone) {
        pairingRequested = true;
        setTimeout(async () => {
          try {
            const code = await sock.requestPairingCode(targetPhone);
            const formatted = code && code.length === 8 ? `${code.slice(0, 4)}-${code.slice(4)}` : code;
            console.log(`PAIRING_CODE_FOR_${targetPhone}: ${formatted}`);
            saveState({ pairing_code: formatted, connection: 'awaiting_pairing_code' });
          } catch (err) {
            console.error('Pairing code error:', err.message);
          }
        }, 2000);
      }
    }

    if (connection === 'open') {
      pairingRequested = false;
      saveState({
        connection: 'connected',
        pairing_code: null,
        qr_data_url: null,
        connected_user: sock.user || { id: targetPhone },
        anti_ban: {
          mode: 'strict_watchlist_human_pacing',
          min_cooldown_ms: 18000,
          max_per_hour: 12,
          sent_last_hour: 0
        }
      });
      console.log('CONNECTED_TO_WHATSAPP:', JSON.stringify(sock.user));
      await refreshParticipatingGroups();
      if (groupSyncTimer) clearInterval(groupSyncTimer);
      groupSyncTimer = setInterval(refreshParticipatingGroups, 90000);

      if (outboxTimer) clearInterval(outboxTimer);
      const OUTBOX_FILE = path.join(ROOT, 'data', 'wa_outbound_queue.jsonl');
      let lastSentAt = 0;
      const sentTimestamps = [];
      let flushing = false;
      outboxTimer = setInterval(async () => {
        if (flushing || !fs.existsSync(OUTBOX_FILE)) return;
        flushing = true;
        try {
          const raw = fs.readFileSync(OUTBOX_FILE, 'utf8').trim();
          if (!raw) { flushing = false; return; }
          const lines = raw.split('\n').filter(Boolean);
          const item = JSON.parse(lines[0]);
          const now = Date.now();
          while (sentTimestamps.length && now - sentTimestamps[0] > 3600000) sentTimestamps.shift();
          if (now - lastSentAt < 18000 || sentTimestamps.length >= 12) {
            flushing = false;
            return;
          }
          const rest = lines.slice(1).join('\n');
          fs.writeFileSync(OUTBOX_FILE, rest ? rest + '\n' : '', 'utf8');
          if (item && item.chat_id && item.text) {
            try { await sock.presenceSubscribe(item.chat_id); } catch (_) {}
            try { await sock.sendPresenceUpdate('composing', item.chat_id); } catch (_) {}
            const jitterMs = 2200 + Math.floor(Math.random() * 2300);
            await new Promise(r => setTimeout(r, jitterMs));
            await sock.sendMessage(item.chat_id, { text: item.text });
            try { await sock.sendPresenceUpdate('paused', item.chat_id); } catch (_) {}
            lastSentAt = Date.now();
            sentTimestamps.push(lastSentAt);
            saveState({
              anti_ban: {
                mode: 'strict_watchlist_human_pacing',
                min_cooldown_ms: 18000,
                max_per_hour: 12,
                sent_last_hour: sentTimestamps.length,
                last_sent_at: new Date(lastSentAt).toISOString()
              }
            });
          }
        } catch (err) {
          console.error('Anti-ban outbox error:', err.message);
        }
        flushing = false;
      }, 2500);
    }

    if (connection === 'close') {
      if (outboxTimer) { clearInterval(outboxTimer); outboxTimer = null; }
      if (groupSyncTimer) { clearInterval(groupSyncTimer); groupSyncTimer = null; }
      const code = lastDisconnect?.error?.output?.statusCode;
      const isLoggedOut = code === DisconnectReason.loggedOut;
      if (isLoggedOut) {
        try { fs.rmSync(AUTH_DIR, { recursive: true, force: true }); } catch (_) {}
        saveState({ connection: 'logged_out', connected_user: null, pairing_code: null, qr_data_url: null });
      } else {
        saveState({ connection: 'reconnecting' });
        pairingRequested = false;
        setTimeout(startBridge, 4500);
      }
    }
  });

  sock.ev.on('messages.upsert', async ({ messages, type }) => {
    if (type !== 'notify') return;
    for (const m of messages) {
      if (!m.message || m.key.fromMe) continue;
      const chatId = m.key.remoteJid || '';
      const isGroup = chatId.endsWith('@g.us');
      const sender = m.pushName || m.key.participant || chatId;
      const senderLabel = isGroup ? `${sender} (${chatId})` : `${sender} (${chatId.replace('@s.whatsapp.net', '')})`;

      const audioMsg = m.message.audioMessage || m.message.ephemeralMessage?.message?.audioMessage;
      if (audioMsg) {
        try {
          const { downloadMediaMessage: dlMedia } = await loadBaileys();
          const buf = await dlMedia(m, 'buffer', {}, { logger: pino({ level: 'silent' }), reuploadRequest: sock.updateMediaMessage });
          if (buf && buf.length) {
            forwardToMissionControl({
              chat_id: chatId,
              sender: senderLabel,
              audio_base64: Buffer.from(buf).toString('base64'),
              mime_type: audioMsg.mimetype || 'audio/ogg',
              kind: isGroup ? 'group' : 'direct',
              company: 'all'
            });
            continue;
          }
        } catch (_) {}
      }

      const text =
        m.message.conversation ||
        m.message.extendedTextMessage?.text ||
        m.message.imageMessage?.caption ||
        m.message.documentMessage?.caption ||
        '';
      if (isGroup && chatId && !discoveredGroupsMap.has(chatId)) {
        sock.groupMetadata(chatId).then(meta => {
          if (meta && meta.id) recordDiscoveredGroup(meta.id, meta.subject, (meta.participants || []).length);
        }).catch(() => {});
      }
      if (!isGroup && chatId) recordDiscoveredChat(chatId, m.pushName);
      if (!text.trim()) continue;
      forwardToMissionControl({
        chat_id: chatId,
        sender: senderLabel,
        text: text.trim(),
        kind: isGroup ? 'group' : 'direct',
        company: 'all'
      });
    }
  });
}

startBridge().catch((e) => {
  console.error('WA_BRIDGE_FATAL:', e && e.stack ? e.stack : e);
  saveState({ connection: 'error', error: String(e && e.message || e), last_error: String(e && e.message || e) });
});
