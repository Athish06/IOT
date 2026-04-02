/* ════════════════════════════════════════════════════════════
   SmartPark — User Dashboard JavaScript
   Firebase realtime, Chart.js, booking, notifications
   ════════════════════════════════════════════════════════════ */

// ── State ──────────────────────────────────────────────────
let firebaseApp = null;
let db = null;
let slotsData = {};
let selectedSlotId = null;
let bookingSlotId = null;
let bookingDuration = 15;
let notifications = JSON.parse(localStorage.getItem('sp_notifications') || '[]');
let notifUnread = parseInt(localStorage.getItem('sp_notif_unread') || '0');

// ── Initialize ─────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
    await initFirebase();
    updateNotifBadge();
    renderNotifications();

    // Fallback polling if Firebase isn't connected
    if (!db) {
        pollSlots();
        setInterval(pollSlots, 5000);
    }
});

async function initFirebase() {
    try {
        const resp = await fetch('/api/firebase_config');
        const config = await resp.json();

        if (!config.apiKey || config.apiKey === '' || config.apiKey.startsWith('PASTE')) {
            console.warn('Firebase not configured, using polling mode');
            pollSlots();
            setInterval(pollSlots, 5000);
            return;
        }

        firebaseApp = firebase.initializeApp(config);
        db = firebase.database();

        // Listen to all slots in realtime
        db.ref('/slots').on('value', (snapshot) => {
            const data = snapshot.val() || {};
            const oldData = { ...slotsData };
            slotsData = data;
            renderSlots();
            updateStats();
            detectChanges(oldData, data);
        });

        console.log('✅ Firebase realtime connected');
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
        renderSlots();
        updateStats();
        detectChanges(oldData, data);
    } catch (err) {
        console.error('Poll error:', err);
    }
}

// ── Render Slots ───────────────────────────────────────────
function renderSlots() {
    const grid = document.getElementById('slotGrid');
    if (!grid) return;

    const sortedIds = Object.keys(slotsData).sort();

    grid.innerHTML = sortedIds.map(slotId => {
        const slot = slotsData[slotId];
        const live = slot.live || {};
        const booking = slot.booking || {};
        const distance = live.distance_cm || 0;
        const status = live.status || classifyStatus(distance);
        const lastUpdated = live.last_updated ? formatTime(live.last_updated) : '—';

        const isBooked = booking.booked_by && booking.expires_at &&
                         new Date(booking.expires_at) > new Date();
        // Filter out unapproved slots
        if (slot.approved !== true) {
            return '';
        }

        const isInactive = (slot.hardware && slot.hardware.status === 'inactive');
        const displayStatus = isInactive ? 'inactive' : (isBooked ? 'reserved' : status);
        const isSelected = slotId === selectedSlotId ? 'selected' : '';

        let bookingHtml = '';
        if (isBooked && !isInactive) {
            const expiresAt = formatTime(booking.expires_at);
            bookingHtml = `<div class="slot-booking-info">
                Reserved by <strong>${booking.booked_by}</strong> until ${expiresAt}
            </div>`;
        }

        const canBook = status === 'free' && !isBooked && !isInactive;

        return `
            <div class="card slot-card ${isSelected} ${isInactive ? 'inactive-card' : ''}" onclick="selectSlot('${slotId}')">
                <div class="slot-status-bar ${displayStatus}"></div>
                <div class="slot-body">
                    <div class="slot-header">
                        <h3>${formatSlotName(slotId)}</h3>
                        <span class="badge badge-${displayStatus}">${displayStatus.toUpperCase()}</span>
                    </div>
                    <div class="slot-distance">
                        ${isInactive ? 'OFFLINE' : `${Math.round(distance)}<span> cm</span>`}
                    </div>
                    <div class="slot-meta">
                        <span>Updated ${lastUpdated}</span>
                    </div>
                    ${bookingHtml}
                    ${canBook ? `<button class="btn btn-primary btn-sm slot-book-btn"
                                        onclick="openBookingModal(event, '${slotId}')">
                                    Book This Slot
                                </button>` : ''}
                </div>
            </div>
        `;
    }).join('');
}

function updateStats() {
    const slots = Object.values(slotsData).filter(s => s.approved === true);
    const total = slots.length;
    let free = 0, occupied = 0, blocked = 0;

    slots.forEach(s => {
        if (s.hardware && s.hardware.status === 'inactive') return; // Do not count offline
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

    setText('statTotal', total);
    setText('statFree', free);
    setText('statOccupied', occupied);
    // Replace ambiguous with blocked text
    const ambEl = document.getElementById('statAmbiguous');
    if (ambEl) ambEl.textContent = blocked;
    
    // Also change the label if possible
    const ambLabel = document.getElementById('statAmbiguousLabel');
    if (ambLabel) ambLabel.textContent = 'BLOCKED / CHECK';
}

// ── Slot Selection → Prediction + Chart ────────────────────
function selectSlot(slotId) {
    selectedSlotId = slotId;
    renderSlots();  // re-render to update 'selected' class

    const slot = slotsData[slotId] || {};
    const live = slot.live || {};
    const prediction = slot.prediction || {};
    const status = live.status || 'free';

    const isInactive = (slot.hardware && slot.hardware.status === 'inactive');
    const booking = slot.booking || {};
    const isBooked = booking.booked_by && booking.expires_at && new Date(booking.expires_at) > new Date();

    const predPanel = document.getElementById('predictionPanel');
    if (status === 'free' && !isBooked) {
        if (predPanel) predPanel.style.display = 'none';
    } else {
        if (predPanel) predPanel.style.display = 'block';
    }

    if (isInactive) {
        setText('predTitle', 'Device Offshore / Inactive');
        setText('predDetail', 'No signal received for 3 minutes. Disconnected.');
        document.getElementById('predConfBar').style.width = '0%';
        setText('predConfText', '');
        const icon = document.getElementById('predIcon');
        icon.className = 'prediction-icon low';
    }
    else if (status === 'occupied' || status === 'blocked' || status === 'ambiguous' || isBooked) {
        const predMin = prediction.predicted_free_minutes || '—';
        const predTime = prediction.predicted_free_time || '—';
        const confidence = prediction.confidence || 0;
        const confPct = Math.round(confidence * 100);

        const icon = document.getElementById('predIcon');
        icon.className = `prediction-icon ${confidence > 0.7 ? 'high' : confidence > 0.4 ? 'medium' : 'low'}`;

        setText('predTitle', `Predicted free by ${predTime}`);

        let detail = `Estimated ${Math.round(predMin)} minutes remaining (${confPct}% confidence)`;
        if (status === 'blocked' || status === 'ambiguous') {
            detail += ' · ⚠ Ambiguous reading — sensor may be partially blocked by waste/person';
        } else if (isBooked && status === 'free') {
            detail += ' · 🔒 Slot is reserved but car has not arrived yet';
        }
        setText('predDetail', detail);

        document.getElementById('predConfBar').style.width = confPct + '%';
        setText('predConfText', `${prediction.model_type || 'model'} · ${confPct}% confidence`);
    } else {
        setText('predTitle', 'Slot is currently Available');
        setText('predDetail', 'No prediction needed — slot is empty and available for booking');
        document.getElementById('predConfBar').style.width = '0%';
        setText('predConfText', '');
    }

}



// ── Booking Modal ──────────────────────────────────────────
function openBookingModal(event, slotId) {
    event.stopPropagation();
    bookingSlotId = slotId;
    bookingDuration = 15;

    document.getElementById('modalSlotName').textContent =
        `${formatSlotName(slotId)} — Currently free`;

    // Reset duration selection
    document.querySelectorAll('.duration-option').forEach(el => {
        el.classList.toggle('selected', el.dataset.duration === '15');
    });

    document.getElementById('bookingModal').classList.add('show');
}

function closeBookingModal() {
    document.getElementById('bookingModal').classList.remove('show');
}

function selectDuration(el) {
    document.querySelectorAll('.duration-option').forEach(e => e.classList.remove('selected'));
    el.classList.add('selected');
    bookingDuration = parseInt(el.dataset.duration);
}

async function confirmBooking() {
    const btn = document.getElementById('confirmBookBtn');
    btn.disabled = true;
    btn.textContent = 'Booking...';

    try {
        const resp = await fetch('/api/book', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                slot_id: bookingSlotId,
                duration: bookingDuration,
            })
        });
        const result = await resp.json();

        if (result.success) {
            showToast(`${formatSlotName(bookingSlotId)} booked for ${bookingDuration} min!`, 'success');
            addNotification(`Booked ${formatSlotName(bookingSlotId)} for ${bookingDuration} minutes`, 'blue');
            closeBookingModal();
        } else {
            showToast(`${result.message}`, 'error');
        }
    } catch (err) {
        showToast('Booking failed — network error', 'error');
    }

    btn.disabled = false;
    btn.textContent = 'Confirm Booking';
}

// Close modal on overlay click
document.getElementById('bookingModal')?.addEventListener('click', function(e) {
    if (e.target === this) closeBookingModal();
});

// ── Notifications ──────────────────────────────────────────
function addNotification(message, type = 'green') {
    const notif = {
        message,
        type,
        time: new Date().toISOString(),
    };
    notifications.unshift(notif);
    if (notifications.length > 50) notifications = notifications.slice(0, 50);
    notifUnread++;

    localStorage.setItem('sp_notifications', JSON.stringify(notifications));
    localStorage.setItem('sp_notif_unread', notifUnread.toString());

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
        localStorage.setItem('sp_notif_unread', '0');
        updateNotifBadge();
    }
}

function clearNotifications(event) {
    event.stopPropagation();
    notifications = [];
    notifUnread = 0;
    localStorage.setItem('sp_notifications', '[]');
    localStorage.setItem('sp_notif_unread', '0');
    updateNotifBadge();
    renderNotifications();
}

// Close dropdown on outside click
document.addEventListener('click', (e) => {
    const bell = document.getElementById('notifBell');
    if (bell && !bell.contains(e.target)) {
        document.getElementById('notifDropdown').classList.remove('show');
    }
});

// ── Detect Changes (for notifications + toasts) ───────────
function detectChanges(oldData, newData) {
    for (const slotId of Object.keys(newData)) {
        const oldLive = (oldData[slotId]?.live) || {};
        const newLive = (newData[slotId]?.live) || {};
        const oldSlot = oldData[slotId] || {};
        const newSlot = newData[slotId] || {};
        
        const oldStatus = oldLive.status;
        const newStatus = newLive.status;
        const oldHwStatus = (oldSlot.hardware || {}).status;
        const newHwStatus = (newSlot.hardware || {}).status;

        const booking = newSlot.booking || {};
        const isBooked = booking.booked_by && booking.expires_at && new Date(booking.expires_at) > new Date();
        const bookedByMe = isBooked && typeof CURRENT_USER !== 'undefined' && booking.booked_by === CURRENT_USER;
        const name = formatSlotName(slotId);

        // --- Hardware Status Changes (Offline) ---
        if (oldHwStatus && newHwStatus && oldHwStatus !== newHwStatus && newHwStatus === 'inactive') {
            if (!isBooked) {
                showToast(`${name} went offline!`, 'error');
                addNotification(`${name} sensor disconnected`, 'red');
            } else if (bookedByMe) {
                showToast(`Warning: Your booked slot (${name}) went offline!`, 'error');
                addNotification(`Your booked ${name} sensor disconnected`, 'red');
            }
        }

        // --- Live Status Changes ---
        if (oldStatus && newStatus && oldStatus !== newStatus) {
            
            if (newStatus === 'free') {
                if (!isBooked) {
                    showToast(`${name} is now free!`, 'success');
                    addNotification(`${name} is now free`, 'green');
                }
            } 
            else if (newStatus === 'occupied') {
                if (!isBooked) {
                    showToast(`${name} is now occupied`, 'warning');
                    addNotification(`${name} became occupied`, 'red');
                } else if (bookedByMe) {
                    showToast(`Your booked slot ${name} is now occupied`, 'info');
                    addNotification(`Your booked slot ${name} became occupied`, 'blue');
                }
            } 
            else if (newStatus === 'blocked' || newStatus === 'ambiguous') {
                if (!isBooked) {
                    showToast(`${name} has a blocked reading`, 'warning');
                    addNotification(`${name} — blocked/ambiguous reading`, 'yellow');
                } else if (bookedByMe) {
                    showToast(`Warning: Your booked slot ${name} has a blocked reading!`, 'warning');
                    addNotification(`Your booked slot ${name} — blocked reading`, 'yellow');
                }
            }
        }
    }
}



// ── Toast Notifications ────────────────────────────────────
function showToast(message, type = 'success') {
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    const typeClass = type === 'error' ? 'toast-error' :
                      type === 'warning' ? 'toast-warning' :
                      type === 'info' ? 'toast-info' : '';

    toast.className = `toast ${typeClass}`;
    toast.innerHTML = `
        <span>${message}</span>
        <span class="toast-close" onclick="this.parentElement.remove()">×</span>
    `;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(100px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ── Helpers ────────────────────────────────────────────────
function classifyStatus(distance) {
    if (distance < 30) return 'occupied';
    if (distance > 100) return 'free';
    return 'blocked';
}

function formatSlotName(slotId) {
    // slot1 → Slot 1, slot_2 → Slot 2
    const num = slotId.replace(/\D/g, '') || slotId;
    return `Slot ${num}`;
}

function formatTime(isoString) {
    if (!isoString) return '—';
    try {
        const d = new Date(typeof isoString === 'number' ? isoString : isoString);
        if (isNaN(d.getTime())) return 'Invalid Date';
        return d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
    } catch {
        return String(isoString);
    }
}

function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}
