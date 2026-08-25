/**
 * UniAssist AI — Official University Student Support Chat UI
 * Enterprise-grade client layer for RAG retrieval, citations, and RMS escalation.
 */

const API_BASE = ''; // Same origin relative to FastAPI backend

// ── State ───────────────────────────────────────────────────────────────────
let studentProfile = loadStudentProfile();
let sessionId = generateSessionId();
let isLoading = false;
let activeCategory = 'all';
let currentDbStats = null;

// ── DOM References ──────────────────────────────────────────────────────────
const chatViewport        = document.getElementById('chatViewport');
const messagesContainer   = document.getElementById('messagesContainer');
const welcomeContainer    = document.getElementById('welcomeContainer');
const queryInput          = document.getElementById('queryInput');
const sendBtn             = document.getElementById('sendBtn');
const newChatBtn          = document.getElementById('newChatBtn');
const statusDot           = document.getElementById('statusDot');
const statusText          = document.getElementById('statusText');
const statusCard          = document.getElementById('statusCard');
const hamburger           = document.getElementById('hamburger');
const sidebar             = document.getElementById('sidebar');
const activeCategoryBadge = document.getElementById('activeCategoryBadge');
const heroStudentName     = document.getElementById('heroStudentName');

// Modals
const profileModal        = document.getElementById('profileModal');
const editProfileBtn      = document.getElementById('editProfileBtn');
const studentCard         = document.getElementById('studentCard');
const closeProfileModal   = document.getElementById('closeProfileModal');
const cancelProfileBtn    = document.getElementById('cancelProfileBtn');
const profileForm         = document.getElementById('profileForm');

const statsModal          = document.getElementById('statsModal');
const kbStatsBtn          = document.getElementById('kbStatsBtn');
const closeStatsModal     = document.getElementById('closeStatsModal');
const refreshStatsBtn     = document.getElementById('refreshStatsBtn');

const rmsGuideModal       = document.getElementById('rmsGuideModal');
const rmsHelpBtn          = document.getElementById('rmsHelpBtn');
const closeRmsModal       = document.getElementById('closeRmsModal');
const ackRmsBtn           = document.getElementById('ackRmsBtn');

const toastContainer      = document.getElementById('toastContainer');

// ── Server Warm-up (Render free tier cold-start prevention) ────────────────
async function warmupServer() {
  // Silently ping /api/health so Render wakes the container before the
  // student types their first message. Swallows all errors (fire-and-forget).
  try {
    await fetch(`${API_BASE}/api/health`, { method: 'GET', signal: AbortSignal.timeout(30000) });
  } catch (_) { /* ignore — server may still be waking */ }
}

// ── Lifecycle Initialization ────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  renderStudentProfile();
  warmupServer();          // kick off silent warm-up immediately
  initTextareaAutoResize();

  // Sidebar Category Filter Buttons
  document.querySelectorAll('.cat-pill').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.cat-pill').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      activeCategory = btn.dataset.category;
      activeCategoryBadge.textContent = btn.textContent + (activeCategory === 'all' ? ' Categories' : ' Policy');
      filterTopicChips();
    });
  });

  // Topic chips (Sidebar)
  document.querySelectorAll('.topic-chip').forEach(btn => {
    btn.addEventListener('click', () => {
      sendMessage(btn.dataset.prompt);
      if (window.innerWidth <= 860) sidebar.classList.remove('open');
    });
  });

  // Starter Cards (Welcome screen)
  document.querySelectorAll('.starter-card').forEach(card => {
    card.addEventListener('click', () => {
      sendMessage(card.dataset.prompt);
    });
  });

  // Suggestion Pills
  document.querySelectorAll('.suggest-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      sendMessage(chip.dataset.prompt);
    });
  });

  // Send Actions
  sendBtn.addEventListener('click', () => {
    const text = queryInput.value.trim();
    if (text) sendMessage(text);
  });

  queryInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      const text = queryInput.value.trim();
      if (text && !isLoading) sendMessage(text);
    }
  });

  queryInput.addEventListener('input', () => {
    sendBtn.disabled = !queryInput.value.trim() || isLoading;
  });

  // New Conversation Button
  newChatBtn.addEventListener('click', resetConversation);

  // Mobile Drawer Toggle
  hamburger.addEventListener('click', () => sidebar.classList.toggle('open'));
  document.addEventListener('click', e => {
    if (sidebar.classList.contains('open') &&
        !sidebar.contains(e.target) &&
        !hamburger.contains(e.target)) {
      sidebar.classList.remove('open');
    }
  });

  // Profile Modal Triggers
  studentCard.addEventListener('click', openProfileDialog);
  editProfileBtn.addEventListener('click', e => {
    e.stopPropagation();
    openProfileDialog();
  });
  closeProfileModal.addEventListener('click', closeProfileDialog);
  cancelProfileBtn.addEventListener('click', closeProfileDialog);
  profileForm.addEventListener('submit', handleProfileSave);

  // Stats Modal Triggers
  statusCard.addEventListener('click', openStatsDialog);
  kbStatsBtn.addEventListener('click', openStatsDialog);
  closeStatsModal.addEventListener('click', closeStatsDialog);
  refreshStatsBtn.addEventListener('click', () => {
    checkSystemHealth();
    showToast('Knowledge Base metrics updated');
  });

  // RMS Guide Modal Triggers
  rmsHelpBtn.addEventListener('click', () => rmsGuideModal.classList.add('open'));
  closeRmsModal.addEventListener('click', () => rmsGuideModal.classList.remove('open'));
  ackRmsBtn.addEventListener('click', () => rmsGuideModal.classList.remove('open'));

  // Close modals on escape key or backdrop click
  window.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      profileModal.classList.remove('open');
      statsModal.classList.remove('open');
      rmsGuideModal.classList.remove('open');
    }
  });

  [profileModal, statsModal, rmsGuideModal].forEach(modal => {
    modal.addEventListener('click', e => {
      if (e.target === modal) modal.classList.remove('open');
    });
  });
});

// ── Student Profile Management ──────────────────────────────────────────────
function loadStudentProfile() {
  const saved = localStorage.getItem('uniassist_student_profile');
  if (saved) {
    try { return JSON.parse(saved); } catch (_) {}
  }
  return {
    name: 'Ravi Dahiya',
    id: '22BCS1014',
    dept: 'School of Computer Science',
    sem: 'Semester 5'
  };
}

function renderStudentProfile() {
  const nameEl = document.getElementById('studentNameDisplay');
  const idEl   = document.getElementById('studentIdDisplay');
  const avEl   = document.getElementById('studentAvatar');

  nameEl.textContent = studentProfile.name;
  idEl.textContent   = `Reg ID: ${studentProfile.id}`;

  const initials = studentProfile.name.split(' ')
    .filter(Boolean)
    .map(p => p[0].toUpperCase())
    .slice(0, 2)
    .join('') || 'ST';
  avEl.textContent = initials;

  const firstName = studentProfile.name.split(' ')[0] || 'Student';
  heroStudentName.textContent = firstName;
}

function openProfileDialog() {
  document.getElementById('studentNameInput').value = studentProfile.name;
  document.getElementById('studentIdInput').value   = studentProfile.id;
  document.getElementById('studentDeptInput').value = studentProfile.dept || '';
  document.getElementById('studentSemInput').value  = studentProfile.sem || '';
  profileModal.classList.add('open');
}

function closeProfileDialog() {
  profileModal.classList.remove('open');
}

function handleProfileSave(e) {
  e.preventDefault();
  const name = document.getElementById('studentNameInput').value.trim();
  const id   = document.getElementById('studentIdInput').value.trim();
  const dept = document.getElementById('studentDeptInput').value.trim();
  const sem  = document.getElementById('studentSemInput').value.trim();

  if (!name || !id) {
    showToast('Name and Registration ID are required', 'error');
    return;
  }

  studentProfile = { name, id, dept, sem };
  localStorage.setItem('uniassist_student_profile', JSON.stringify(studentProfile));
  renderStudentProfile();
  closeProfileDialog();
  showToast(`Profile updated for ${name}`);
}

// ── System Health & DB Statistics ───────────────────────────────────────────
async function checkSystemHealth() {
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    currentDbStats = data;

    const chunks = data.db_chunk_count || 0;
    const docs   = data.db_doc_count || 0;

    statusDot.className = 'status-dot ok';
    statusText.textContent = `${chunks} Chunks · ${docs} Docs`;

    document.getElementById('modalChunkCount').textContent = chunks;
    document.getElementById('modalDocCount').textContent = docs;
    document.getElementById('modalStatusBadge').textContent = 'ONLINE';
    document.getElementById('modalStatusBadge').style.color = 'var(--emerald)';

    if (data.db_categories && data.db_categories.length > 0) {
      const list = document.getElementById('modalCategoriesList');
      list.innerHTML = data.db_categories.map(c => `<span class="cat-tag">${escapeHtml(c)}</span>`).join('');
    }
  } catch (err) {
    statusDot.className = 'status-dot error';
    statusText.textContent = 'Server Offline';
    const badge = document.getElementById('modalStatusBadge');
    if (badge) {
      badge.textContent = 'OFFLINE';
      badge.style.color = 'var(--rose)';
    }
  }
}

function openStatsDialog() {
  statsModal.classList.add('open');
  checkSystemHealth();
}

function closeStatsDialog() {
  statsModal.classList.remove('open');
}

// ── Category Filter ─────────────────────────────────────────────────────────
function filterTopicChips() {
  const chips = document.querySelectorAll('.topic-chip');
  chips.forEach(chip => {
    const cat = chip.dataset.cat;
    if (activeCategory === 'all' || cat === activeCategory) {
      chip.style.display = 'flex';
    } else {
      chip.style.display = 'none';
    }
  });
}

// ── Query Pipeline Execution ────────────────────────────────────────────────
async function sendMessage(text) {
  if (isLoading || !text.trim()) return;

  // Transition UI from Welcome to Conversation
  welcomeContainer.style.display = 'none';

  // Render User Message Bubble
  appendUserBubble(text);

  // Clear and resize input
  queryInput.value = '';
  queryInput.style.height = 'auto';
  sendBtn.disabled = true;
  setLoadingState(true);

  // Render Typing Indicator
  const typingEl = showTypingIndicator();

  try {
    const payload = {
      session_id: sessionId,
      message: text.trim()
    };

    // ── Retry-with-warmup for Render free tier cold starts ──────────────────
    // On 502/503/504 the server is waking up. Retry up to 3 times with a
    // 5-second delay, showing a friendly warming-up message in the meantime.
    const MAX_RETRIES = 3;
    const RETRY_DELAY_MS = 5000;
    let res = null;

    for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
      try {
        res = await fetch(`${API_BASE}/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
      } catch (networkErr) {
        if (attempt === MAX_RETRIES) throw networkErr;
        showToast(`Server is waking up… retrying (${attempt}/${MAX_RETRIES})`, 'info');
        await new Promise(r => setTimeout(r, RETRY_DELAY_MS));
        continue;
      }

      if (res.status === 502 || res.status === 503 || res.status === 504) {
        if (attempt === MAX_RETRIES) {
          throw new Error('Server is currently starting up. Please wait ~30 seconds and try again.');
        }
        showToast(`Server is warming up… retrying in ${RETRY_DELAY_MS / 1000}s (${attempt}/${MAX_RETRIES})`, 'info');
        await new Promise(r => setTimeout(r, RETRY_DELAY_MS));
        continue;
      }

      break; // success or non-retryable error
    }

    if (!res.ok) {
      if (res.status === 429) {
        const errData = await res.json().catch(() => ({}));
        removeTypingIndicator(typingEl);
        showToast('Daily limit reached (10 questions/24h)', 'error');
        appendAIBubble({
          answer: `⏳ **Daily Query Quota Reached (10 Questions / 24 Hours)**\n\nYou have used your allocated 10 questions for this 24-hour period. Your quota will reset automatically tomorrow.\n\nIf you have an urgent or time-sensitive query regarding examinations, fees, or hostel allocation, please submit an official **RMS ticket** or visit the **Division of Student Relationship** block directly.`,
          confidence: 'low',
          escalate: true,
          escalateSoft: false,
          sources: []
        });
        return;
      }
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Server returned ${res.status}`);
    }

    const data = await res.json();
    removeTypingIndicator(typingEl);

    appendAIBubble({
      answer: data.answer,
      confidence: data.confidence,
      escalate: data.escalate,
      escalateSoft: data.escalate_soft,
      sources: data.sources || []
    });

  } catch (err) {
    removeTypingIndicator(typingEl);
    appendAIBubble({
      answer: `**Technical Notice:** ${err.message}.\n\nPlease try again shortly or contact the Division of Student Relationship.`,
      confidence: 'low',
      escalate: true,
      escalateSoft: false,
      sources: []
    });
  } finally {
    setLoadingState(false);
  }
}

// ── Session Reset ───────────────────────────────────────────────────────────
async function resetConversation() {
  if (sessionId) {
    try {
      await fetch(`${API_BASE}/api/session/${sessionId}`, { method: 'DELETE' });
    } catch (_) {}
  }

  sessionId = generateSessionId();
  messagesContainer.innerHTML = '';
  welcomeContainer.style.display = '';
  queryInput.value = '';
  queryInput.focus();
  showToast('Started new conversation');
}

// ── DOM Message Rendering ───────────────────────────────────────────────────
function appendUserBubble(text) {
  const row = document.createElement('div');
  row.className = 'message-row user';

  const initials = studentProfile.name.split(' ')
    .filter(Boolean)
    .map(p => p[0].toUpperCase())
    .slice(0, 2)
    .join('') || 'U';

  row.innerHTML = `
    <div class="message-avatar user">${escapeHtml(initials)}</div>
    <div class="bubble-wrapper">
      <div class="message-bubble user">${escapeHtml(text)}</div>
    </div>
  `;

  messagesContainer.appendChild(row);
  scrollToBottom();
}

function appendAIBubble({ answer, confidence, escalate, escalateSoft, sources }) {
  const row = document.createElement('div');
  row.className = 'message-row ai';

  // 1. Parse markdown & extract sources block if embedded in text
  const cleanAnswerText = stripEmbeddedSources(answer);
  const parsedMarkdown = renderMarkdown(cleanAnswerText);

  // 2. Confidence badge
  const conf = confidence || 'high';
  const confidenceLabels = {
    high: '🛡️ Verified Policy',
    medium: '⚠️ Partial Match',
    low: '🔍 Needs Verification'
  };

  const confidenceBadge = `
    <div class="confidence-indicator ${conf}">
      ${confidenceLabels[conf] || conf}
    </div>
  `;

  // 3. Citations Component
  let citationsHtml = '';
  if (sources && sources.length > 0) {
    const citationItems = sources.map(s => `
      <div class="citation-pill">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path>
          <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path>
        </svg>
        <span>${escapeHtml(s)}</span>
      </div>
    `).join('');

    citationsHtml = `
      <div class="citations-box">
        <div class="citations-header">
          <span>📚 Official University Sources (${sources.length})</span>
        </div>
        <div class="citations-list">${citationItems}</div>
      </div>
    `;
  }

  // 4. Soft Advisory vs Hard RMS Escalation Banner
  let escalationHtml = '';
  if (escalateSoft) {
    escalationHtml = `
      <div class="advisory-card">
        <span class="advisory-icon">ℹ️</span>
        <div class="advisory-text">
          This answer is derived from university policy guidelines. If your case involves special exemptions or a recent semester change, please verify with your department coordinator.
        </div>
      </div>
    `;
  } else if (escalate) {
    escalationHtml = `
      <div class="escalate-banner">
        <div class="escalate-header">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
            <line x1="12" y1="9" x2="12" y2="13"></line>
            <line x1="12" y1="17" x2="12.01" y2="17"></line>
          </svg>
          <span>RMS Escalation Advised</span>
        </div>
        <div class="escalate-desc">
          Official records for this specific query could not be verified automatically. You can raise a formal ticket under the Request Management System.
        </div>
        <div class="escalate-actions">
          <button class="btn-rms-action" onclick="document.getElementById('rmsGuideModal').classList.add('open')">
            <span>📋 How to Raise RMS Ticket</span>
          </button>
        </div>
      </div>
    `;
  }

  row.innerHTML = `
    <div class="message-avatar ai">AI</div>
    <div class="bubble-wrapper">
      <div class="message-bubble ai">
        <div class="bubble-meta-header">
          ${confidenceBadge}
          <div class="bubble-actions">
            <button class="action-btn" onclick="copyBubbleText(this)" title="Copy answer">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
              </svg>
              <span>Copy</span>
            </button>
            <button class="action-btn" onclick="rateBubble(this, true)" title="Helpful answer">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path>
              </svg>
            </button>
            <button class="action-btn" onclick="rateBubble(this, false)" title="Inaccurate or incomplete">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h3a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-3"></path>
              </svg>
            </button>
          </div>
        </div>

        <div class="bubble-content">${parsedMarkdown}</div>
        ${citationsHtml}
        ${escalationHtml}
      </div>
    </div>
  `;

  messagesContainer.appendChild(row);
  scrollToBottom();
}

// ── Typing Indicator ────────────────────────────────────────────────────────
function showTypingIndicator() {
  const row = document.createElement('div');
  row.className = 'typing-row';
  row.innerHTML = `
    <div class="message-avatar ai">AI</div>
    <div class="typing-bubble">
      <span class="typing-dot"></span>
      <span class="typing-dot"></span>
      <span class="typing-dot"></span>
    </div>
  `;
  messagesContainer.appendChild(row);
  scrollToBottom();
  return row;
}

function removeTypingIndicator(el) {
  if (el && el.parentNode) el.parentNode.removeChild(el);
}

// ── Action Handlers ─────────────────────────────────────────────────────────
function copyBubbleText(btn) {
  const bubble = btn.closest('.message-bubble');
  const content = bubble.querySelector('.bubble-content');
  const text = content.innerText || '';

  navigator.clipboard.writeText(text).then(() => {
    const span = btn.querySelector('span');
    span.textContent = 'Copied!';
    showToast('Answer copied to clipboard');
    setTimeout(() => { span.textContent = 'Copy'; }, 1500);
  });
}

function rateBubble(btn, isPositive) {
  const parent = btn.parentElement;
  parent.querySelectorAll('.action-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  showToast(isPositive ? 'Thank you for your feedback! 👍' : 'Feedback noted. We are improving this topic.');
}

// ── Markdown & String Processing ────────────────────────────────────────────
function stripEmbeddedSources(text) {
  // If the LLM produces a trailing "**Sources:**" block, strip it from body text
  // since we render it separately as interactive citation pills
  return text.replace(/\*{0,2}sources\*{0,2}\s*:?\s*\n[\s\S]+$/i, '').trim();
}

function renderMarkdown(raw) {
  if (!raw) return '';

  let html = escapeHtml(raw);

  // Headers (### Header)
  html = html.replace(/^### (.*$)/gim, '<h4>$1</h4>');
  html = html.replace(/^## (.*$)/gim, '<h3>$1</h3>');
  html = html.replace(/^# (.*$)/gim, '<h2>$1</h2>');

  // Blockquotes (> Quote)
  html = html.replace(/^\> (.*$)/gim, '<blockquote>$1</blockquote>');

  // Bold & Italic
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');

  // Inline Code (`code`)
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

  // Bullet Lists (• or - or *)
  html = html.replace(/^[\s]*[•\-\*]\s+(.+)$/gm, '<li>$1</li>');
  html = html.replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>');

  // Numbered Lists (1. Item)
  html = html.replace(/^[\s]*\d+\.\s+(.+)$/gm, '<li>$1</li>');

  // Paragraph formatting
  html = html.replace(/\n\n+/g, '</p><p>');
  html = html.replace(/\n/g, '<br>');

  return `<p>${html}</p>`;
}

// ── Helpers ─────────────────────────────────────────────────────────────────
function setLoadingState(state) {
  isLoading = state;
  queryInput.disabled = state;
  sendBtn.disabled = state || !queryInput.value.trim();
  if (!state) queryInput.focus();
}

function scrollToBottom() {
  requestAnimationFrame(() => {
    chatViewport.scrollTop = chatViewport.scrollHeight;
  });
}

function generateSessionId() {
  const cleanId = (studentProfile.id || 'student').toLowerCase().replace(/[^a-z0-9]/g, '');
  return `session_${cleanId}_${Math.random().toString(36).slice(2, 8)}_${Date.now().toString(36)}`;
}

function escapeHtml(str) {
  return (str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function initTextareaAutoResize() {
  queryInput.addEventListener('input', () => {
    queryInput.style.height = 'auto';
    queryInput.style.height = Math.min(queryInput.scrollHeight, 140) + 'px';
  });
}

function showToast(message, type = 'info') {
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.textContent = message;
  toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(10px)';
    toast.style.transition = 'all 0.25s ease';
    setTimeout(() => toast.remove(), 250);
  }, 2500);
}
