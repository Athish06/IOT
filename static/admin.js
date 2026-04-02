/* ════════════════════════════════════════════════════════════
   SmartPark — Admin Dashboard JavaScript
   Firebase realtime, control panel, system status
   ════════════════════════════════════════════════════════════ */

// ── State ──────────────────────────────────────────────────
let firebaseApp = null;
let db = null;
let slotsData = {};
let notifications = JSON.parse(localStorage.getItem('sp_admin_notifications') || '[]');
let notifUnread = parseInt(localStorage.getItem('sp_admin_notif_unread') || '0');

// ── Initialize ─────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
    await initFirebase();
    updateNotifBadge();
    renderNotifications();
    loadSystemStatus();
    setInterval(loadSystemStatus, 15000);
});

async function initFirebase() {
    try {
        const resp = await fetch('/api/firebase_config');
        const config = await resp.json();

        if (!config.apiKey || config.apiKey === '' || config.apiKey.startsWith('PASTE')) {
            console.warn('Firebase not configured, using polling.');
            pollSlots();
            setInterval(pollSlots, 5000);
            return;
        }

        firebaseApp = firebase.initializeApp(config);
        db = firebase.database();

        db.ref('/slots').on('value', (snapshot) => {
            const data = snapshot.val() || {};
            const oldData = { ...slotsData };
            slotsData = data;
            renderTable();
            updateStats();
            updateDropdowns();
            detectChanges(oldData, data);
        });

        console.log('✅ Firebase realtime connected (admin)');
    } catch (err) {
        console.error('Firebase init failed:', err);
        pollSlots();
        setInterval(pollSlots, 5000);
    }
}

async function pollSlots() {
    try {
        const resp = await fetch('/api/slots');
        if (!resp.ok) return;
        const data = await resp.json();
        const oldData = { ...slotsData };
        slotsData = data;
        renderTable();
        updateStats();
        updateDropdowns();
        detectChanges(oldData, data);
    } catch (err) {
        console.error('Poll error:', err);
    }
}

// ── Render Table ───────────────────────────────────────────
function renderTable() {
    const tbody = document.getElementById('slotsTableBody');
    if (!tbody) return;

    const sortedIds = Object.keys(slotsData).sort();
    if (sortedIds.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:32px;color:var(--text-muted);">No slots found</td></tr>';
        return;
    }

    tbody.innerHTML = sortedIds.map(slotId => {
        const slot = slotsData[slotId];
        const live = slot.live || {};
        const booking = slot.booking || {};
        const prediction = slot.prediction || {};
        const distance = live.distance_cm || 0;
        const status = live.status || classifyStatus(distance);

        const isApproved = slot.approved === true;
        const isInactive = slot.hardware && slot.hardware.status === 'inactive';
        const isBooked = booking.booked_by && booking.expires_at &&
                         new Date(booking.expires_at) > new Date();

        let statusBadge = '';
        if (!isApproved) {
            statusBadge = `<span class="badge badge-warning">PENDING APPROVAL</span>`;
        } else if (isInactive) {
            statusBadge = `<span class="badge" style="background:#94a3b8;color:white;">OFFLINE</span>`;
        } else {
            statusBadge = `<span class="badge badge-${isBooked ? 'reserved' : status}">${(isBooked ? 'reserved' : status).toUpperCase()}</span>`;
        }

        let nameHtml = `<strong>${formatSlotName(slotId)}</strong>`;
        if (!isApproved) {
            nameHtml += `<br>
                <div style="margin-top:6px; display:flex; gap:4px;">
                    <button class="btn btn-primary btn-sm" style="padding:2px 8px; font-size:11px;" onclick="approveDevice('${slotId}')">Approve</button>
                    <button class="btn btn-sm" style="padding:2px 8px; font-size:11px; background:#ef4444; color:white; border:none;" onclick="deleteDevice('${slotId}')">Remove</button>
                </div>`;
        } else {
            nameHtml += `<br><span style="font-size:11px; color:#ef4444; cursor:pointer;" onclick="deleteDevice('${slotId}')">Remove Node</span>`;
        }

        const region = slot.region || 'Middle'; // Default region
        const bookedBy = isBooked ? booking.booked_by : '—';
        const expiresAt = isBooked ? formatTime(booking.expires_at) : '—';
        const predText = isInactive ? 'Offline/No Signal' : (prediction.predicted_free_time || '—');
        const confPct = (!isInactive && prediction.confidence) ? Math.round(prediction.confidence * 100) + '%' : '—';
        const lastUpdated = live.last_updated ? formatTime(live.last_updated) : '—';

        return `
            <tr style="${!isApproved ? 'background-color:#fef9c3;' : ''}">
                <td>${nameHtml}</td>
                <td><span class="badge" style="background:#e2e8f0; color:#475569;">${region.toUpperCase()}</span></td>
                <td>${statusBadge}</td>
                <td>${isInactive ? 'OFFLINE' : Math.round(distance) + ' cm'}</td>
                <td>${bookedBy}</td>
                <td>${expiresAt}</td>
                <td>${predText}</td>
                <td>${confPct}</td>
                <td>${lastUpdated}</td>
            </tr>
        `;
    }).join('');
}

function updateStats() {
    const slots = Object.values(slotsData);
    let free = 0, occupied = 0, blocked = 0;
    
    slots.forEach(s => {
        if (!s.approved) return;
        if (s.hardware && s.hardware.status === 'inactive') return;
        const status = (s.live || {}).status || 'free';
        const booking = s.booking || {};
        const isBooked = booking.booked_by && booking.expires_at && new Date(booking.expires_at) > new Date();

        if (status === 'blocked' || status === 'ambiguous' || isBooked) {
            blocked++;
        } else if (status === 'free') {
            free++;
        } else {
            occupied++;
        }
    });
    
    setText('statTotal', slots.length); // Total including offline/pending
    setText('statFree', free);
    setText('statOccupied', occupied);
    setText('statAmbiguous', blocked); // Using ambiguous ID but meaning Blocked
}

function renderSlotOptions(slots) {
    const pairSelect = document.getElementById('pairSlot');
    const clearSelect = document.getElementById('clearSlot');
    const regionSelect = document.getElementById('regionSlot');

    if (!pairSelect || !clearSelect || !regionSelect) return;

    let options = '';
    slots.forEach(s => {
        if (!s.approved) return; 
        options += `<option value="${s.id}">${formatSlotName(s.id)}</option>`;
    });

    if (pairSelect.innerHTML !== options) {
        pairSelect.innerHTML = options;
        clearSelect.innerHTML = options;
        regionSelect.innerHTML = options;
    }
}

function updateDropdowns() {
    const ids = Object.keys(slotsData).sort();
    const options = ids.map(id => {
        const s = slotsData[id];
        if (s && !s.approved) return '';
        return `<option value="${id}">${formatSlotName(id)}</option>`;
    }).join('');
    
    ['pairSlot', 'clearSlot', 'regionSlot'].forEach(selectId => {
        const el = document.getElementById(selectId);
        if (el && el.innerHTML !== options) {
            const prev = el.value;
            el.innerHTML = options;
            if (ids.includes(prev)) el.value = prev;
        }
    });
}

// ── Control Panel Actions ──────────────────────────────────
// --- Action: Pair Device ---
async function pairDevice() {
    const slotId = document.getElementById('pairSlot').value;
    const deviceMac = document.getElementById('deviceMac').value.trim();
    const btn = document.getElementById('btnPairDevice');

    if (!slotId) return;
    if (!deviceMac) {
        showToast('Please enter a Device MAC / ID', 'warning');
        return;
    }

    btn.disabled = true;
    btn.innerText = 'Pairing...';

    try {
        const resp = await fetch('/api/pair_device', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ slot_id: slotId, mac_address: deviceMac })
        });
        const result = await resp.json();
        if (result.success) {
            showToast(`${result.message}`, 'success');
            addNotification(`Paired device ${deviceMac} to ${formatSlotName(slotId)}`, 'blue');
            document.getElementById('deviceMac').value = '';
        } else {
            showToast(`${result.message}`, 'error');
        }
    } catch (err) {
        showToast('Pairing failed', 'error');
    }

    btn.disabled = false;
    btn.innerText = 'Pair Device';
}

async function clearBooking() {
    const slotId = document.getElementById('clearSlot').value;
    if (!slotId) return showToast('Select a slot first', 'warning');

    try {
        const resp = await fetch('/api/cancel_booking', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot_id: slotId }),
        });
        const result = await resp.json();
        if (result.success) {
            showToast(`Booking cleared for ${formatSlotName(slotId)}`, 'success');
            addNotification(`Cleared booking for ${formatSlotName(slotId)}`, 'green');
        } else {
            showToast(`${result.message}`, 'error');
        }
    } catch (err) {
        showToast('Clear failed', 'error');
    }
}

async function addNewSlot() {
    const input = document.getElementById('newSlotId');
    const slotId = input.value.trim();
    if (!slotId) return showToast('Enter a slot ID', 'warning');

    try {
        const resp = await fetch('/api/add_slot', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot_id: slotId }),
        });
        const result = await resp.json();
        if (result.success) {
            showToast(`${result.message}`, 'success');
            addNotification(`New slot added: ${slotId}`, 'green');
            input.value = '';
        } else {
            showToast(`${result.message}`, 'error');
        }
    } catch (err) {
        showToast('Add slot failed', 'error');
    }
}

async function approveDevice(slotId) {
    if (!confirm(`Approve hardware device for ${slotId}?`)) return;
    try {
        const resp = await fetch('/api/approve_device', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot_id: slotId })
        });
        const result = await resp.json();
        if (result.success) {
            showToast(`Approved ${slotId}`, 'success');
            addNotification(`Hardware device approved: ${slotId}`, 'green');
        } else {
            showToast(result.message, 'error');
        }
    } catch (err) {
        showToast('Approval failed', 'error');
    }
}

async function deleteDevice(slotId) {
    if (!confirm(`Warning: Are you sure you want to completely remove ${slotId} and all its data?`)) return;
    try {
        const resp = await fetch('/api/delete_device', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot_id: slotId })
        });
        const result = await resp.json();
        if (result.success) {
            showToast(`Removed ${slotId}`, 'success');
            addNotification(`Removed sensor node: ${slotId}`, 'yellow');
        } else {
            showToast(result.message, 'error');
        }
    } catch (err) {
        showToast('Removal failed', 'error');
    }
}

async function assignRegion() {
    const slotId = document.getElementById('regionSlot').value;
    const region = document.getElementById('regionArea').value;
    
    if (!slotId) return showToast('Select a slot first', 'warning');

    try {
        const resp = await fetch('/api/assign_region', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot_id: slotId, region: region })
        });
        const result = await resp.json();
        if (result.success) {
            showToast(`Mapped ${formatSlotName(slotId)} to ${region}`, 'success');
            addNotification(`Assigned ${slotId} to Region: ${region}`, 'blue');
        } else {
            showToast(result.message, 'error');
        }
    } catch (err) {
        showToast('Region mapping failed', 'error');
    }
}

// ── System Status ──────────────────────────────────────────
async function loadSystemStatus() {
    try {
        const resp = await fetch('/api/system_status');
        const data = await resp.json();

        setDot('dotFirebase', data.firebase_connected);
        setText('statusFirebase', data.firebase_connected ? 'Connected' : 'Offline');

        setDot('dotModel', data.model_loaded);
        setText('statusModel', data.model_loaded ? `Loaded (${data.model_type})` : 'Not loaded');

        const thread = data.prediction_thread || {};
        setDot('dotThread', thread.running);
        setText('statusThread', thread.running ? 'Running' : 'Stopped');
        setText('statusLastRun', thread.last_run ? formatTime(thread.last_run) : '—');
    } catch (err) {
        console.error('System status error:', err);
    }
}

function setDot(id, active) {
    const el = document.getElementById(id);
    if (el) {
        el.className = `status-dot ${active ? 'active' : 'inactive'}`;
    }
}

// ── Notifications (same pattern as user) ───────────────────
function addNotification(message, type = 'green') {
    const notif = { message, type, time: new Date().toISOString() };
    notifications.unshift(notif);
    if (notifications.length > 50) notifications = notifications.slice(0, 50);
    notifUnread++;
    localStorage.setItem('sp_admin_notifications', JSON.stringify(notifications));
    localStorage.setItem('sp_admin_notif_unread', notifUnread.toString());
    updateNotifBadge();
    renderNotifications();
}

function updateNotifBadge() {
    const badge = document.getElementById('notifCount');
    if (notifUnread > 0) {
        badge.textContent = notifUnread > 99 ? '99+' : notifUnread;
        badge.classList.remove('hidden');
    } else {
        badge.classList.add('hidden');
    }
}

function renderNotifications() {
    const list = document.getElementById('notifList');
    if (!list) return;
    if (notifications.length === 0) {
        list.innerHTML = '<div class="notif-empty">No notifications yet</div>';
        return;
    }
    list.innerHTML = notifications.slice(0, 20).map(n => `
        <div class="notif-item">
            <div class="notif-dot ${n.type}"></div>
            <div class="notif-content">
                <p>${n.message}</p>
                <time>${formatTime(n.time)}</time>
            </div>
        </div>
    `).join('');
}

function toggleNotifications() {
    const dropdown = document.getElementById('notifDropdown');
    dropdown.classList.toggle('show');
    if (dropdown.classList.contains('show')) {
        notifUnread = 0;
        localStorage.setItem('sp_admin_notif_unread', '0');
        updateNotifBadge();
    }
}

function clearNotifications(event) {
    event.stopPropagation();
    notifications = [];
    notifUnread = 0;
    localStorage.setItem('sp_admin_notifications', '[]');
    localStorage.setItem('sp_admin_notif_unread', '0');
    updateNotifBadge();
    renderNotifications();
}

document.addEventListener('click', (e) => {
    const bell = document.getElementById('notifBell');
    if (bell && !bell.contains(e.target)) {
        document.getElementById('notifDropdown').classList.remove('show');
    }
});

// ── Detect Changes ─────────────────────────────────────────
function detectChanges(oldData, newData) {
    for (const slotId of Object.keys(newData)) {
        const oldLive = (oldData[slotId]?.live) || {};
        const newLive = (newData[slotId]?.live) || {};
        if (oldLive.status && newLive.status && oldLive.status !== newLive.status) {
            const name = formatSlotName(slotId);
            showToast(`${name}: ${oldLive.status} → ${newLive.status}`, 'info');
            addNotification(`${name} changed: ${oldLive.status} → ${newLive.status}`,
                newLive.status === 'free' ? 'green' : newLive.status === 'occupied' ? 'red' : 'yellow');
        }
    }
}



// ── Toast ──────────────────────────────────────────────────
function showToast(message, type = 'success') {
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    const typeClass = type === 'error' ? 'toast-error' :
                      type === 'warning' ? 'toast-warning' :
                      type === 'info' ? 'toast-info' : '';
    toast.className = `toast ${typeClass}`;
    toast.innerHTML = `<span>${message}</span><span class="toast-close" onclick="this.parentElement.remove()">×</span>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(100px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ── Helpers ────────────────────────────────────────────────
function classifyStatus(d) {
    if (d < 30) return 'occupied';
    if (d > 100) return 'free';
    return 'blocked';
}

function formatSlotName(slotId) {
    const num = slotId.replace(/\D/g, '') || slotId;
    return `Slot ${num}`;
}

function formatTime(iso) {
    if (!iso) return '—';
    try {
        const d = new Date(typeof iso === 'number' ? iso : iso);
        if (isNaN(d.getTime())) return 'Invalid Date';
        return d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
    } catch { return String(iso); }
}

function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}
