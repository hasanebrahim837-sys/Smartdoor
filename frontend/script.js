/**
 * Smart Door Access Control System - Frontend JavaScript
 * ======================================================
 * Handles camera access, face capture, API communication,
 * admin dashboard, and QR session management.
 */

// ============================================================
// CONFIGURATION
// ============================================================
const API_BASE = window.location.origin;
let authToken = localStorage.getItem('adminToken') || null;
let currentStream = null; // MediaStream for camera
let registerStream = null; // MediaStream for registration camera
let autoScanActive = false;
let autoScanTimeout = null;
let isVerifying = false;
let resultCountdownTimer = null;

const ICONS = {
    lockLg: '<svg class="ui-icon-lg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
    unlockLg: '<svg class="ui-icon-lg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/></svg>',
    alertLg: '<svg class="ui-icon-lg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    checkCircleLg: '<svg class="ui-icon-lg" style="color: var(--success);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
    xCircleLg: '<svg class="ui-icon-lg" style="color: var(--danger);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>',
    scanSm: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3"/></svg>',
    checkSm: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    checkCircleSm: '<svg class="ui-icon" style="color: var(--success);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
    xCircleSm: '<svg class="ui-icon" style="color: var(--danger);" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>'
};

// ============================================================
// PAGE NAVIGATION
// ============================================================

/**
 * Show a specific page and hide all others.
 */
function showPage(pageId) {
    if (pageId !== 'access-page') {
        clearResultCountdown();
        stopAutoScan();
        stopCamera(currentStream);
        currentStream = null;
    }

    const appContainer = document.querySelector('.app-container');
    if (appContainer) {
        appContainer.classList.toggle('wide', pageId === 'admin-dashboard');
    }

    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    const page = document.getElementById(pageId);
    if (page) {
        page.classList.add('active');
    }

    if (pageId === 'admin-login' || pageId === 'admin-dashboard') {
        if (window.location.pathname !== '/admin') {
            window.history.replaceState(null, '', '/admin');
        }
    } else if (pageId === 'access-page') {
        if (window.location.pathname === '/admin') {
            window.history.replaceState(null, '', '/' + window.location.search);
        }
    }

    // Load data when switching to admin dashboard tabs
    if (pageId === 'admin-dashboard') {
        initAttendanceDate();
        loadUsers();
        loadAttendance();
        loadAccessLogs();
        checkDoorStatus();
    }
}

/**
 * Switch between admin dashboard tabs.
 */
function switchTab(tabId) {
    document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));

    const tab = document.getElementById(tabId);
    if (tab) tab.classList.add('active');

    // Highlight the clicked button
    event.target.classList.add('active');

    // Load data for the tab
    if (tabId === 'users-tab') loadUsers();
    if (tabId === 'attendance-tab') {
        initAttendanceDate();
        loadAttendance();
    }
    if (tabId === 'logs-tab') loadAccessLogs();
    if (tabId === 'status-tab') checkDoorStatus();
    if (tabId === 'qr-tab') generateDoorQR();
}

// ============================================================
// CAMERA HELPERS
// ============================================================

/**
 * Start the device camera and display preview.
 * @param {HTMLVideoElement} videoElement - Video element to display preview
 * @param {boolean} silent - If true, do not show alert popups on failure
 * @returns {MediaStream} The camera stream
 */
async function startCamera(videoElement, silent = false) {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({
            video: {
                facingMode: 'user', // Front camera on mobile
                width: { ideal: 640 },
                height: { ideal: 480 }
            },
            audio: false
        });
        videoElement.srcObject = stream;
        await videoElement.play();
        return stream;
    } catch (err) {
        console.error('Camera access error:', err);
        if (!silent) {
            if (err.name === 'NotAllowedError') {
                alert('Camera access denied. Please allow camera access in your browser settings.');
            } else if (err.name === 'NotFoundError') {
                alert('No camera found on this device.');
            } else {
                alert('Could not access camera: ' + err.message);
            }
        }
        throw err;
    }
}

/**
 * Stop a camera stream.
 */
function stopCamera(stream) {
    if (stream) {
        stream.getTracks().forEach(track => track.stop());
    }
}

/**
 * Capture a frame from the video element as a base64 JPEG.
 * @param {HTMLVideoElement} videoElement - Video element showing camera
 * @param {HTMLCanvasElement} canvasElement - Canvas for frame capture
 * @param {number|null} maxWidth - Optional max width to downscale for faster upload
 * @param {number} quality - JPEG quality (0 to 1)
 * @returns {string} Base64-encoded JPEG image (with data URI prefix)
 */
function captureFrame(videoElement, canvasElement, maxWidth = null, quality = 0.9) {
    const ctx = canvasElement.getContext('2d');
    let targetW = videoElement.videoWidth;
    let targetH = videoElement.videoHeight;

    if (maxWidth && targetW > maxWidth) {
        targetH = Math.round((targetH * maxWidth) / targetW);
        targetW = maxWidth;
    }

    canvasElement.width = targetW;
    canvasElement.height = targetH;
    
    // Mirror the image to match the preview
    ctx.save();
    ctx.translate(targetW, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(videoElement, 0, 0, targetW, targetH);
    ctx.restore();
    
    return canvasElement.toDataURL('image/jpeg', quality);
}

// ============================================================
// ACCESS PAGE - FACE SCANNING
// ============================================================

/**
 * Stop the automatic face detection loop.
 */
function stopAutoScan() {
    autoScanActive = false;
    if (autoScanTimeout) {
        clearTimeout(autoScanTimeout);
        autoScanTimeout = null;
    }
}

/**
 * Start the automatic face scanning process on the access page.
 * @param {boolean} silent - If true, fail silently when auto-starting on load
 */
async function startFaceScan(silent = false) {
    const cameraContainer = document.getElementById('camera-container');
    const videoElement = document.getElementById('camera-preview');
    const btnStart = document.getElementById('btn-start-scan');
    const btnCancel = document.getElementById('btn-cancel');
    const resultSection = document.getElementById('result-section');
    const scanStatus = document.getElementById('scan-status');
    const scanningIndicator = document.getElementById('scanning-indicator');
    const faceGuide = document.getElementById('face-guide');

    // Hide result from previous attempt
    resultSection.style.display = 'none';
    isVerifying = false;

    try {
        currentStream = await startCamera(videoElement, silent);
        
        // Show camera and live scanning status
        cameraContainer.style.display = 'block';
        scanningIndicator.style.display = 'block';
        scanStatus.style.display = 'block';
        scanStatus.className = 'scan-status';
        scanStatus.innerHTML = `${ICONS.scanSm} Looking for a face...`;
        if (faceGuide) faceGuide.classList.remove('detected');
        btnStart.style.display = 'none';
        btnCancel.style.display = 'flex';

        // Begin automatic face detection loop
        autoScanActive = true;
        scheduleNextDetection(350);
    } catch (err) {
        // Camera access failed - button stays visible for manual retry
    }
}

function scheduleNextDetection(delayMs = 500) {
    if (!autoScanActive || isVerifying) return;
    autoScanTimeout = setTimeout(autoDetectStep, delayMs);
}

/**
 * Periodically check if a face is in frame; verify automatically when found.
 */
async function autoDetectStep() {
    if (!autoScanActive || isVerifying) return;

    const videoElement = document.getElementById('camera-preview');
    const canvasElement = document.getElementById('camera-canvas');

    if (!videoElement || videoElement.readyState < 2 || videoElement.videoWidth === 0) {
        scheduleNextDetection(300);
        return;
    }

    try {
        const frameData = captureFrame(videoElement, canvasElement, 320, 0.65);
        const response = await fetch(`${API_BASE}/api/detect-face`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image: frameData })
        });

        if (!autoScanActive || isVerifying) return;

        if (response.ok) {
            const data = await response.json();
            if (data.face_detected) {
                const scanStatus = document.getElementById('scan-status');
                const faceGuide = document.getElementById('face-guide');
                if (faceGuide) faceGuide.classList.add('detected');
                if (scanStatus) {
                    scanStatus.className = 'scan-status detected';
                    scanStatus.innerHTML = '<span class="spinner" style="border-color: rgba(22,163,74,0.3); border-top-color: var(--success); width: 14px; height: 14px; vertical-align: middle; margin-right: 6px;"></span> Face detected! Verifying...';
                }
                stopAutoScan();
                await captureFace();
                return;
            }
        }
    } catch (err) {
        console.error('Auto-detect error:', err);
    }

    scheduleNextDetection(250);
}

/**
 * Capture the face and send it for verification.
 */
async function captureFace() {
    if (isVerifying) return;
    isVerifying = true;

    const videoElement = document.getElementById('camera-preview');
    const canvasElement = document.getElementById('camera-canvas');
    const scanningIndicator = document.getElementById('scanning-indicator');

    // Show scanning animation
    scanningIndicator.style.display = 'block';

    // Capture the frame
    const imageData = captureFrame(videoElement, canvasElement);

    try {
        // Get session token from URL if present
        const urlParams = new URLSearchParams(window.location.search);
        const sessionToken = urlParams.get('session');

        // Send to backend for verification
        const response = await fetch(`${API_BASE}/api/verify-face`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                image: imageData,
                session_token: sessionToken
            })
        });

        const result = await response.json();

        if (response.ok) {
            showAccessResult(result);
        } else {
            showAccessResult({
                access_granted: false,
                message: result.detail || 'Verification failed. Please try again.'
            });
        }
    } catch (err) {
        console.error('Verification error:', err);
        showAccessResult({
            access_granted: false,
            message: 'Network error. Please check your connection and try again.'
        });
    } finally {
        // Stop camera and reset UI
        stopAutoScan();
        stopCamera(currentStream);
        currentStream = null;
        isVerifying = false;
        scanningIndicator.style.display = 'none';
    }
}

function clearResultCountdown() {
    if (resultCountdownTimer) {
        clearInterval(resultCountdownTimer);
        resultCountdownTimer = null;
    }
    const countdownEl = document.getElementById('result-countdown');
    if (countdownEl) {
        countdownEl.textContent = '';
    }
}

/**
 * Display the access result (granted or denied) and auto-return after 7s.
 */
function showAccessResult(result) {
    const scanSection = document.getElementById('scan-section');
    const resultSection = document.getElementById('result-section');
    const resultIcon = document.getElementById('result-icon');
    const resultTitle = document.getElementById('result-title');
    const resultMessage = document.getElementById('result-message');
    const lockIcon = document.getElementById('lock-icon');
    const countdownEl = document.getElementById('result-countdown');

    clearResultCountdown();
    scanSection.style.display = 'none';
    resultSection.style.display = 'block';

    if (result.access_granted) {
        resultSection.className = 'card result-card granted';
        resultIcon.innerHTML = ICONS.checkCircleLg;
        resultTitle.textContent = 'Access Granted';
        resultMessage.textContent = result.message;
        lockIcon.innerHTML = ICONS.unlockLg;
        lockIcon.classList.add('unlocked');
    } else {
        resultSection.className = 'card result-card denied';
        resultIcon.innerHTML = ICONS.xCircleLg;
        resultTitle.textContent = 'Access Denied';
        resultMessage.textContent = result.message;
        lockIcon.innerHTML = ICONS.lockLg;
        lockIcon.classList.remove('unlocked');
    }

    let secondsLeft = 7;
    if (countdownEl) {
        countdownEl.textContent = `Returning to scan in ${secondsLeft}s...`;
    }
    resultCountdownTimer = setInterval(() => {
        secondsLeft -= 1;
        if (secondsLeft <= 0) {
            clearResultCountdown();
            resetAccessPage();
            return;
        }
        if (countdownEl) {
            countdownEl.textContent = `Returning to scan in ${secondsLeft}s...`;
        }
    }, 1000);
}

/**
 * Cancel the face scan and stop the camera.
 */
function cancelScan() {
    stopAutoScan();
    stopCamera(currentStream);
    currentStream = null;
    resetAccessPage();
}

/**
 * Reset the access page to its initial state.
 */
function resetAccessPage() {
    clearResultCountdown();
    stopAutoScan();
    isVerifying = false;
    document.getElementById('camera-container').style.display = 'none';
    document.getElementById('scan-status').style.display = 'none';
    document.getElementById('btn-start-scan').style.display = 'flex';
    document.getElementById('btn-cancel').style.display = 'none';
    document.getElementById('result-section').style.display = 'none';
    document.getElementById('scan-section').style.display = 'block';
    document.getElementById('lock-icon').innerHTML = ICONS.lockLg;
    document.getElementById('lock-icon').classList.remove('unlocked');
    const faceGuide = document.getElementById('face-guide');
    if (faceGuide) faceGuide.classList.remove('detected');
}

// ============================================================
// ADMIN AUTHENTICATION
// ============================================================

/**
 * Admin login.
 */
async function adminLogin() {
    const username = document.getElementById('admin-username').value;
    const password = document.getElementById('admin-password').value;
    const errorEl = document.getElementById('login-error');

    if (!username || !password) {
        errorEl.textContent = 'Please enter both username and password.';
        errorEl.style.display = 'block';
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/api/auth/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        const result = await response.json();

        if (response.ok) {
            authToken = result.access_token;
            localStorage.setItem('adminToken', authToken);
            document.getElementById('admin-welcome').textContent = `Welcome, ${username}`;
            showPage('admin-dashboard');
            errorEl.style.display = 'none';
        } else {
            errorEl.textContent = result.detail || 'Login failed.';
            errorEl.style.display = 'block';
        }
    } catch (err) {
        errorEl.textContent = 'Network error. Please try again.';
        errorEl.style.display = 'block';
    }
}

/**
 * Admin logout.
 */
function adminLogout() {
    authToken = null;
    localStorage.removeItem('adminToken');
    document.getElementById('admin-username').value = '';
    document.getElementById('admin-password').value = '';
    showPage('access-page');
}

/**
 * Make an authenticated API request.
 */
async function apiRequest(url, options = {}) {
    if (!options.headers) options.headers = {};
    options.headers['Authorization'] = `Bearer ${authToken}`;
    
    const response = await fetch(url, options);
    
    if (response.status === 401) {
        adminLogout();
        alert('Session expired. Please login again.');
        throw new Error('Unauthorized');
    }
    
    return response;
}

// ============================================================
// ADMIN - USER REGISTRATION
// ============================================================

/**
 * Start the camera for user registration.
 */
async function startRegisterCamera() {
    const cameraContainer = document.getElementById('register-camera-container');
    const videoElement = document.getElementById('register-camera-preview');
    const btnCamera = document.getElementById('btn-register-camera');
    const btnCapture = document.getElementById('btn-register-capture');
    const resultEl = document.getElementById('register-result');

    resultEl.style.display = 'none';

    try {
        registerStream = await startCamera(videoElement);
        cameraContainer.style.display = 'block';
        btnCamera.style.display = 'none';
        btnCapture.style.display = 'flex';
    } catch (err) {
        // Error shown by startCamera
    }
}

/**
 * Capture a face and register the user.
 */
async function captureAndRegister() {
    const name = document.getElementById('register-name').value.trim();
    const videoElement = document.getElementById('register-camera-preview');
    const canvasElement = document.getElementById('register-camera-canvas');
    const resultEl = document.getElementById('register-result');
    const btnCapture = document.getElementById('btn-register-capture');

    if (!name) {
        resultEl.textContent = 'Please enter the person\'s name first.';
        resultEl.className = 'result-inline error';
        resultEl.style.display = 'block';
        return;
    }

    btnCapture.disabled = true;
    btnCapture.innerHTML = '<span class="spinner"></span> Registering...';

    const imageData = captureFrame(videoElement, canvasElement);

    try {
        const response = await apiRequest(`${API_BASE}/api/register-face`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, image: imageData })
        });

        const result = await response.json();

        if (response.ok) {
            resultEl.innerHTML = `${ICONS.checkSm} ${escapeHtml(name)} registered successfully!`;
            resultEl.className = 'result-inline success';
            document.getElementById('register-name').value = '';
            
            // Stop camera
            stopCamera(registerStream);
            registerStream = null;
            document.getElementById('register-camera-container').style.display = 'none';
            document.getElementById('btn-register-camera').style.display = 'flex';
            document.getElementById('btn-register-capture').style.display = 'none';
            
            loadUsers(); // Refresh user list
        } else {
            resultEl.textContent = result.detail || 'Registration failed.';
            resultEl.className = 'result-inline error';
        }
    } catch (err) {
        if (err.message !== 'Unauthorized') {
            resultEl.textContent = 'Network error. Please try again.';
            resultEl.className = 'result-inline error';
        }
    } finally {
        resultEl.style.display = 'block';
        btnCapture.disabled = false;
        btnCapture.innerHTML = `${ICONS.checkSm} Capture & Register`;
    }
}

// ============================================================
// ADMIN - USER MANAGEMENT
// ============================================================

/**
 * Load and display registered users.
 */
async function loadUsers() {
    const container = document.getElementById('users-list');
    
    try {
        const response = await apiRequest(`${API_BASE}/api/users`);
        const users = await response.json();

        if (users.length === 0) {
            container.innerHTML = '<p class="empty-state">No registered users yet.</p>';
            return;
        }

        container.innerHTML = users.map(user => `
            <div class="list-item">
                <div class="list-item-info">
                    <div class="list-item-name">${escapeHtml(user.name)}</div>
                    <div class="list-item-detail">
                        ID: ${user.id} • 
                        ${user.is_active ? '<span style="color: var(--success); font-weight: 600;">Active</span>' : '<span style="color: var(--danger); font-weight: 600;">Inactive</span>'} • 
                        Added: ${new Date(user.created_at).toLocaleDateString()}
                    </div>
                </div>
                <button class="list-item-action" onclick="deleteUser(${user.id}, '${escapeHtml(user.name)}')">
                    Remove
                </button>
            </div>
        `).join('');
    } catch (err) {
        if (err.message !== 'Unauthorized') {
            container.innerHTML = '<p class="empty-state">Failed to load users.</p>';
        }
    }
}

/**
 * Delete a registered user.
 */
async function deleteUser(userId, userName) {
    if (!confirm(`Remove ${userName} from authorized users?`)) return;

    try {
        const response = await apiRequest(`${API_BASE}/api/users/${userId}`, {
            method: 'DELETE'
        });

        if (response.ok) {
            loadUsers(); // Refresh list
        } else {
            alert('Failed to remove user.');
        }
    } catch (err) {
        if (err.message !== 'Unauthorized') {
            alert('Network error. Please try again.');
        }
    }
}

// ============================================================
// ADMIN - STUDENT ATTENDANCE
// ============================================================

let lastAttendanceData = null;

function getLocalDateString() {
    const now = new Date();
    const year = now.getFullYear();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

function initAttendanceDate() {
    const dateInput = document.getElementById('attendance-date');
    if (dateInput && !dateInput.value) {
        dateInput.value = getLocalDateString();
    }
}

/**
 * Load and display daily student attendance.
 */
async function loadAttendance() {
    const container = document.getElementById('attendance-list');
    const summaryEl = document.getElementById('attendance-summary');
    const dateInput = document.getElementById('attendance-date');
    const selectedDate = (dateInput && dateInput.value) ? dateInput.value : getLocalDateString();
    const tzOffset = new Date().getTimezoneOffset();

    try {
        const response = await apiRequest(
            `${API_BASE}/api/attendance?date=${encodeURIComponent(selectedDate)}&tz_offset=${tzOffset}`
        );
        const data = await response.json();
        lastAttendanceData = data;

        summaryEl.innerHTML = `
            <div class="summary-pill present"><strong>${data.present_count}</strong>Present</div>
            <div class="summary-pill absent"><strong>${data.absent_count}</strong>Absent</div>
            <div class="summary-pill"><strong>${data.total_students}</strong>Total</div>
        `;

        if (!data.records || data.records.length === 0) {
            container.innerHTML = '<p class="empty-state">No registered students yet.</p>';
            return;
        }

        container.innerHTML = data.records.map(record => {
            const isPresent = record.status === 'present';
            const checkIn = record.first_check_in
                ? new Date(record.first_check_in).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
                : 'Not checked in';
            const detail = isPresent
                ? `Check-in: ${checkIn}${record.scan_count > 1 ? ` (${record.scan_count} scans)` : ''}`
                : 'Not checked in';

            return `
                <div class="list-item ${isPresent ? 'log-granted' : 'log-denied'}">
                    <div class="list-item-info">
                        <div class="list-item-name">${escapeHtml(record.name)}</div>
                        <div class="list-item-detail">${detail}</div>
                    </div>
                    <span class="status-badge ${isPresent ? 'present' : 'absent'}">
                        ${isPresent ? 'Present' : 'Absent'}
                    </span>
                </div>
            `;
        }).join('');
    } catch (err) {
        if (err.message !== 'Unauthorized') {
            container.innerHTML = '<p class="empty-state">Failed to load attendance.</p>';
        }
    }
}

/**
 * Export the current attendance view as a CSV file.
 */
function exportAttendanceCSV() {
    if (!lastAttendanceData || !lastAttendanceData.records) {
        alert('No attendance data to export.');
        return;
    }

    const rows = [['Date', 'Student ID', 'Name', 'Status', 'First Check-In', 'Scan Count']];
    for (const r of lastAttendanceData.records) {
        const checkIn = r.first_check_in ? new Date(r.first_check_in).toLocaleString() : '';
        rows.push([
            lastAttendanceData.date,
            r.user_id,
            `"${String(r.name).replace(/"/g, '""')}"`,
            r.status.toUpperCase(),
            `"${checkIn}"`,
            r.scan_count
        ]);
    }

    const csv = rows.map(row => row.join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `attendance-${lastAttendanceData.date}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
}

// ============================================================
// ADMIN - ACCESS LOGS
// ============================================================

/**
 * Load and display access logs.
 */
async function loadAccessLogs() {
    const container = document.getElementById('logs-list');

    try {
        const response = await apiRequest(`${API_BASE}/api/access-logs?limit=50`);
        const logs = await response.json();

        if (logs.length === 0) {
            container.innerHTML = '<p class="empty-state">No access logs yet.</p>';
            return;
        }

        container.innerHTML = logs.map(log => {
            const cssClass = log.access_granted ? 'log-granted' : 'log-denied';
            const icon = log.access_granted ? ICONS.checkCircleSm : ICONS.xCircleSm;
            const time = new Date(log.timestamp).toLocaleString();
            
            return `
                <div class="list-item ${cssClass}">
                    <div class="list-item-info">
                        <div class="list-item-name">
                            ${icon} ${log.user_name || 'Unknown'}
                        </div>
                        <div class="list-item-detail">
                            ${time} • ${log.method}
                            ${log.confidence ? ` • Confidence: ${(log.confidence * 100).toFixed(1)}%` : ''}
                            ${log.details ? ` • ${escapeHtml(log.details)}` : ''}
                        </div>
                    </div>
                </div>
            `;
        }).join('');
    } catch (err) {
        if (err.message !== 'Unauthorized') {
            container.innerHTML = '<p class="empty-state">Failed to load logs.</p>';
        }
    }
}

// ============================================================
// ADMIN - DOOR STATUS & CONTROL
// ============================================================

/**
 * Check and display current door status.
 */
async function checkDoorStatus() {
    const icon = document.getElementById('door-status-icon');
    const text = document.getElementById('door-status-text');

    try {
        const response = await fetch(`${API_BASE}/api/door-status`);
        const data = await response.json();

        if (response.ok) {
            if (data.status === 'locked') {
                icon.innerHTML = ICONS.lockLg;
                icon.style.color = 'var(--danger)';
                text.textContent = 'Door is LOCKED';
                text.style.color = 'var(--danger)';
            } else {
                icon.innerHTML = ICONS.unlockLg;
                icon.style.color = 'var(--success)';
                text.textContent = 'Door is UNLOCKED';
                text.style.color = 'var(--success)';
            }
        } else {
            icon.innerHTML = ICONS.alertLg;
            icon.style.color = 'var(--warning)';
            text.textContent = data.detail || 'Cannot reach door controller';
            text.style.color = 'var(--warning)';
        }
    } catch (err) {
        icon.innerHTML = ICONS.alertLg;
        icon.style.color = 'var(--warning)';
        text.textContent = 'Connection error';
        text.style.color = 'var(--warning)';
    }
}

/**
 * Send remote door control command.
 */
async function remoteDoorControl(action) {
    try {
        const response = await apiRequest(`${API_BASE}/api/door-status`);
        // For remote control, we call the ESP32 through the backend
        // The admin uses the verify-face endpoint concept but we need a direct control
        // For now, we use the door-status endpoint to check, then would need 
        // a dedicated admin endpoint. Let's use direct ESP32 proxy.
        
        // Actually, remote control should go through Blynk or through
        // a dedicated admin endpoint. For now, alert the user.
        alert(`Remote ${action} command: Use the Blynk app for remote door control, or add a dedicated admin endpoint.`);
        
    } catch (err) {
        alert('Failed to send command.');
    }
}

// ============================================================
// ADMIN - ENTRANCE QR CODE
// ============================================================

/**
 * Generate and display the QR code for door entrance.
 */
async function generateDoorQR() {
    const customUrlInput = document.getElementById('custom-qr-url');
    const qrImg = document.getElementById('qr-image');
    const qrText = document.getElementById('qr-target-text');

    let customUrl = customUrlInput ? customUrlInput.value.trim() : '';
    let apiUrl = `${API_BASE}/api/qr-info`;
    if (customUrl) {
        apiUrl += `?custom_url=${encodeURIComponent(customUrl)}`;
    }

    try {
        const response = await fetch(apiUrl);
        const data = await response.json();

        if (response.ok) {
            qrImg.src = `${API_BASE}${data.qr_image_url}&t=${Date.now()}`;
            qrText.innerHTML = `Encoded Link: <a href="${escapeHtml(data.target_url)}" target="_blank" style="color: var(--primary);">${escapeHtml(data.target_url)}</a>`;
            if (customUrlInput && !customUrlInput.value && data.target_url) {
                customUrlInput.placeholder = data.target_url;
            }
        }
    } catch (err) {
        console.error('Error fetching QR info:', err);
    }
}

/**
 * Open the generated QR code in a new tab for display or printing.
 */
function openQRInNewTab() {
    const qrImg = document.getElementById('qr-image');
    if (qrImg && qrImg.src) {
        window.open(qrImg.src, '_blank');
    }
}

// ============================================================
// UTILITY FUNCTIONS
// ============================================================

/**
 * Escape HTML to prevent XSS.
 */
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// ============================================================
// INITIALIZATION
// ============================================================

// Check URL for session token (from QR code) or /admin route
document.addEventListener('DOMContentLoaded', () => {
    const urlParams = new URLSearchParams(window.location.search);
    const currentPath = window.location.pathname.replace(/\/+$/, '') || '/';
    
    // If there's a session token, we came from a QR code
    if (urlParams.has('session')) {
        console.log('QR session detected');
    }

    if (currentPath === '/admin') {
        if (authToken) {
            showPage('admin-dashboard');
        } else {
            showPage('admin-login');
        }
        return;
    }

    // Automatically open camera and start scanning on the access page
    const accessPage = document.getElementById('access-page');
    if (accessPage && accessPage.classList.contains('active')) {
        startFaceScan(true);
    }
});
