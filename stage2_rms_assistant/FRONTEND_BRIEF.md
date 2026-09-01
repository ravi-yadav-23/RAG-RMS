# Frontend Implementation Brief — RMS Pre-Filing Assistant
## For: Another AI Model to Implement

> Read every section before writing a single line of code.
> This document is the complete source of truth. No guessing allowed.

---

## What You Are Building

A **standalone HTML file** (`frontend/rms_assistant.html`) served at `http://localhost:8000/rms`.

This is an AI-powered pre-filing assistant for LPU's Relationship Management System.
It is a **3-screen flow** in a SINGLE HTML file (no page reloads — screens toggle with JS).

```
Screen 1 → (API call to Gemini) → Screen 2 → (if not satisfied) → Screen 3 → (submit) → Screen 4 (success)
```

The page **must visually match the existing LPU RMS portal** seen in the screenshots provided.
Reference portal: https://ums.lpu.in/lpuums/frmMtsMessage.aspx

---

## Files to Create / Modify

### CREATE (new file):
```
frontend/rms_assistant.html   ← entire 3-screen app (HTML + CSS + JS all in one file)
```

### MODIFY (add 3 lines to existing file):
Find in `api/main.py`, after the existing `serve_ui()` function:
```python
@app.api_route("/rms", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_rms():
    return FileResponse(str(frontend_dir / "rms_assistant.html"))
```

### DO NOT TOUCH:
- `frontend/index.html` — existing chatbot, leave 100% untouched
- `frontend/style.css` — do not modify
- `frontend/app.js` — do not modify
- `api/routes/classify.py` — backend already done
- `rag/classifier.py` — backend already done

---

## Design System — LPU Portal Colors (EXACT, copy these)

```css
--lpu-orange:        #E8571E;   /* buttons, active tabs, accents */
--lpu-orange-dark:   #C44A18;   /* button hover */
--lpu-orange-light:  #FFF3ED;   /* AI-filled field background tint */
--lpu-navy:          #1a3a6b;   /* header title */
--lpu-page-bg:       #5B8DAE;   /* page background, steel blue — matches portal */
--lpu-card-bg:       #FFFFFF;
--lpu-border:        #CCCCCC;
--lpu-text-dark:     #333333;
--lpu-text-mid:      #555555;
--lpu-success:       #2E7D32;
```

**Font:** `'Segoe UI', Arial, sans-serif` — matches LPU portal exactly. Do NOT use Google Fonts.

**Card border-radius:** 4px — institutional, not bubbly.

---

## Header (Exact Match of Real Portal)

```html
<header class="lpu-header">
  <div class="header-inner">
    <img src="/static/lpu_logo.png" alt="LPU" height="60"
         onerror="this.outerHTML='<div class=logo-fallback>LPU</div>'" />
    <div class="header-title">
      <h1>Relationship Management System <span style="color:#E8571E">(RMS)</span></h1>
    </div>
    <a href="#" class="ums-home-link">UMS Home</a>
  </div>
  <div style="height:3px;background:linear-gradient(90deg,#E8571E,#C44A18)"></div>
</header>
```

```css
.lpu-header { background:#fff; border-bottom:1px solid #e0e0e0; }
.header-inner { display:flex; align-items:center; justify-content:space-between; padding:10px 24px; max-width:1200px; margin:0 auto; }
.header-title h1 { font-size:22px; font-weight:700; color:#1a3a6b; margin:0; }
.ums-home-link { color:#1a3a6b; font-size:13px; text-decoration:none; font-weight:500; }
.logo-fallback { font-size:18px; font-weight:700; color:#E8571E; }
```

---

## Tab Bar (Exact Match of Real Portal)

```html
<div class="tab-bar">
  <div class="tab-inner">
    <button class="tab-btn tab-active">
      <!-- chat-bubble SVG icon -->
      Log Request
    </button>
    <button class="tab-btn">
      <!-- list SVG icon -->
      RMS History
    </button>
  </div>
</div>
```

```css
.tab-bar { background:#f5f5f5; border-bottom:1px solid #ddd; }
.tab-inner { display:flex; max-width:1000px; margin:0 auto; padding:0 24px; }
.tab-btn { display:flex; align-items:center; gap:6px; padding:12px 20px; font-size:14px; font-weight:500; color:#777; background:none; border:none; border-bottom:3px solid transparent; cursor:pointer; }
.tab-active { color:#E8571E; border-bottom-color:#E8571E; background:#fff; }
```

---

## Page Body + Wrapper

```html
<body>
  <!-- header -->
  <!-- tab bar -->
  <main style="background:#5B8DAE; min-height:calc(100vh - 80px); padding:24px 16px;">
    <div style="max-width:900px; margin:0 auto;">
      <div id="screen1">...</div>
      <div id="screen2" style="display:none">...</div>
      <div id="screen3" style="display:none">...</div>
      <div id="screen4" style="display:none">...</div>
    </div>
  </main>
</body>
```

---

## SCREEN 1 — Query Input

**Visible:** on page load
**Hides when:** user clicks "Check with AI First"

### Visual:
- Step indicator (1 of 3) — top right
- Disclaimer checklist box (orange left border, grey background)
- Message Type radio buttons (from data.json)
- Subject input (200 char limit with counter)
- Description textarea (500 char, counter shows "X/500 characters left")
- Orange "Check with AI First →" button centered
- Hint text below button

### HTML Structure:
```html
<div id="screen1">
  <!-- Top bar: step indicator -->
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px">
    <p style="color:#fff;font-size:14px;margin:0;text-shadow:0 1px 2px rgba(0,0,0,.3)">
      Describe your issue and let our AI try to resolve it instantly.
    </p>
    <div class="step-indicator">
      <span class="step step-active">1</span>
      <span class="step-line"></span>
      <span class="step">2</span>
      <span class="step-line"></span>
      <span class="step">3</span>
    </div>
  </div>

  <div class="form-card">
    <!-- Disclaimer -->
    <div class="disclaimer-box">
      <div class="disclaimer-item">✓ I have not misused or abused the RMS facility</div>
      <div class="disclaimer-item">✓ I am responsible for the accuracy of information provided</div>
      <div class="disclaimer-item">✓ I understand false statements may lead to disciplinary action</div>
      <div class="disclaimer-item">✓ I have read the relevant policy / UMS Notification before submitting</div>
    </div>

    <!-- Message Type -->
    <div class="field-group">
      <label class="field-label">Message Type <span class="req">*</span></label>
      <div class="radio-row" id="msgTypeS1">
        <!-- JS fills from taxonomy -->
      </div>
    </div>

    <!-- Subject -->
    <div class="field-group">
      <label class="field-label" for="s1Subject">Subject <span class="req">*</span></label>
      <input type="text" id="s1Subject" class="lpu-input" maxlength="200"
             placeholder="Brief heading of your issue"
             oninput="document.getElementById('s1SubjectCount').textContent=this.value.length" />
      <div class="char-count"><span id="s1SubjectCount">0</span>/200</div>
    </div>

    <!-- Description -->
    <div class="field-group">
      <label class="field-label" for="s1Desc">Description <span class="req">*</span></label>
      <textarea id="s1Desc" class="lpu-textarea" maxlength="500" rows="5"
                placeholder="Describe your issue in detail..."
                oninput="document.getElementById('s1DescCount').textContent=500-this.value.length"></textarea>
      <div class="char-count"><span id="s1DescCount">500</span> characters left</div>
    </div>

    <!-- Button -->
    <div class="form-footer">
      <button id="aiCheckBtn" class="btn-primary" onclick="checkWithAI()">
        <span id="aiCheckText">Check with AI First →</span>
        <span id="aiCheckLoader" style="display:none">⏳ Analyzing your query...</span>
      </button>
      <p style="font-size:12px;color:#888;text-align:center;margin-top:8px">
        Our AI will try to answer your query instantly before filing
      </p>
    </div>
  </div>
</div>
```

### Disclaimer CSS:
```css
.disclaimer-box {
  background:#f8f9fa; border:1px solid #e0e0e0;
  border-left:4px solid #E8571E; border-radius:4px;
  padding:14px 16px; margin-bottom:20px;
}
.disclaimer-item { font-size:13px; color:#555; padding:3px 0; }
```

---

## SCREEN 2 — AI Answer

**Visible when:** API returns successfully
**Hides when:** user clicks either action button

### HTML:
```html
<div id="screen2" style="display:none">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px">
    <button class="btn-back" onclick="goTo(1)">← Back</button>
    <div class="step-indicator">
      <span class="step step-done">✓</span>
      <span class="step-line step-line-done"></span>
      <span class="step step-active">2</span>
      <span class="step-line"></span>
      <span class="step">3</span>
    </div>
  </div>

  <!-- AI Answer card -->
  <div class="answer-card">
    <div style="display:flex;align-items:center;justify-content:space-between;padding-bottom:12px;border-bottom:1px solid #f0f0f0;margin-bottom:16px">
      <div style="display:flex;align-items:center;gap:8px">
        <span style="font-size:20px">🎓</span>
        <span style="font-weight:600;color:#1a3a6b;font-size:15px">UniAssist AI</span>
      </div>
      <span id="s2ConfBadge" class="conf-badge"></span>
    </div>
    <div id="s2Answer" style="font-size:14px;line-height:1.7;color:#333;white-space:pre-wrap"></div>
    <div style="margin-top:16px;padding-top:12px;border-top:1px solid #f5f5f5;font-size:12px;color:#888">
      📄 Generated from official LPU university documents and policies
    </div>
  </div>

  <!-- Satisfaction -->
  <div style="text-align:center">
    <p style="font-size:15px;font-weight:600;color:#fff;margin-bottom:16px;text-shadow:0 1px 2px rgba(0,0,0,.3)">
      Was this helpful?
    </p>
    <div style="display:flex;gap:16px;justify-content:center;flex-wrap:wrap" id="satisfactionBtns">
      <button class="btn-satisfied" onclick="markSatisfied()">✅ Yes, Issue Resolved</button>
      <button class="btn-file-rms" onclick="goTo(3)">📝 No, I Still Need to File RMS →</button>
    </div>
    <p style="font-size:12px;color:#ddd;margin-top:10px">
      Filing RMS will auto-fill the form with the AI-detected category
    </p>
  </div>
</div>
```

### Answer Card + Badge CSS:
```css
.answer-card {
  background:#fff; border-radius:6px;
  border:1px solid #e0e0e0; border-top:3px solid #E8571E;
  padding:20px 24px; margin-bottom:24px;
  box-shadow:0 2px 8px rgba(0,0,0,.08);
}
.conf-badge { padding:4px 12px; border-radius:20px; font-size:12px; font-weight:600; }
.conf-high   { background:#E8F5E9; color:#2E7D32; }
.conf-medium { background:#FFF3E0; color:#E65100; }
.conf-low    { background:#FFEBEE; color:#C62828; }
.btn-satisfied {
  padding:12px 28px; background:#fff; color:#2E7D32;
  border:2px solid #2E7D32; border-radius:4px;
  font-size:14px; font-weight:600; cursor:pointer;
}
.btn-satisfied:hover { background:#E8F5E9; }
.btn-file-rms {
  padding:12px 28px; background:#E8571E; color:#fff;
  border:none; border-radius:4px; font-size:14px; font-weight:600; cursor:pointer;
}
.btn-file-rms:hover { background:#C44A18; }
```

---

## SCREEN 3 — Auto-Filled RMS Form

**Visible when:** user clicks "File RMS" on Screen 2
**Looks exactly like the real LPU RMS form** (see portal screenshots)

### Key Points:
- AI-filled fields get orange tint background `#FFF3ED` + orange border + small "AI" orange badge
- Dropdowns cascade: Category Type → Master Category → Category → Sub Category
- Dealing Official auto-reads from selected Category's `dealing_person` field (format: `Name::code`)
- Subject + Description pre-filled from Screen 1
- Contact Number is blank — student must fill

### HTML:
```html
<div id="screen3" style="display:none">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:20px">
    <button class="btn-back" onclick="goTo(2)">← Back</button>
    <div class="step-indicator">
      <span class="step step-done">✓</span>
      <span class="step-line step-line-done"></span>
      <span class="step step-done">✓</span>
      <span class="step-line step-line-done"></span>
      <span class="step step-active">3</span>
    </div>
  </div>

  <!-- AI warning -->
  <div style="background:#FFF8E1;border:1px solid #F9A825;border-radius:4px;padding:12px 16px;font-size:13px;color:#5D4037;margin-bottom:20px">
    ⚠️ AI has pre-filled the category and details below. Please verify before submitting. You can edit any field.
  </div>

  <div class="form-card">

    <!-- Message Type -->
    <div class="field-group">
      <label class="field-label">Message Type <span class="req">*</span></label>
      <div class="radio-row" id="msgTypeS3"></div>
    </div>

    <!-- Category Type + Master Category (2 columns) -->
    <div style="display:flex;gap:16px">
      <div class="field-group" style="flex:1">
        <label class="field-label">
          Category Type <span class="req">*</span>
          <span class="ai-badge">AI</span>
        </label>
        <select id="s3CatType" class="lpu-select ai-field" onchange="cascadeMaster()"></select>
      </div>
      <div class="field-group" style="flex:1">
        <label class="field-label">
          Master Category <span class="req">*</span>
          <span class="ai-badge">AI</span>
        </label>
        <select id="s3Master" class="lpu-select ai-field" onchange="cascadeCategory()">
          <option value="">-- Select --</option>
        </select>
      </div>
    </div>

    <!-- Category + Sub Category (2 columns) -->
    <div style="display:flex;gap:16px">
      <div class="field-group" style="flex:1">
        <label class="field-label">
          Category <span class="req">*</span>
          <span class="ai-badge">AI</span>
        </label>
        <select id="s3Category" class="lpu-select ai-field" onchange="cascadeSub()">
          <option value="">-- Select --</option>
        </select>
      </div>
      <div class="field-group" style="flex:1">
        <label class="field-label">
          Sub Category <span class="req">*</span>
          <span class="ai-badge">AI</span>
        </label>
        <select id="s3Sub" class="lpu-select ai-field">
          <option value="">-- Select --</option>
        </select>
      </div>
    </div>

    <!-- Dealing Official (display only) -->
    <div class="field-group">
      <label class="field-label">
        Dealing Official
        <span class="ai-badge">AI Detected</span>
      </label>
      <div id="s3Official" style="background:#f8f9fa;border:1px solid #ddd;border-left:4px solid #E8571E;padding:10px 14px;border-radius:4px;font-size:14px;color:#333;display:flex;align-items:center;justify-content:space-between">
        <span>—</span>
      </div>
    </div>

    <!-- Contact Number -->
    <div class="field-group">
      <label class="field-label" for="s3Contact">Contact Number <span class="req">*</span></label>
      <input type="tel" id="s3Contact" class="lpu-input" maxlength="10"
             placeholder="Your 10-digit mobile number" />
    </div>

    <!-- Subject (pre-filled) -->
    <div class="field-group">
      <label class="field-label">
        Subject <span class="req">*</span>
        <span class="ai-badge">Pre-filled</span>
      </label>
      <input type="text" id="s3Subject" class="lpu-input ai-field" maxlength="200" />
    </div>

    <!-- Description (pre-filled) -->
    <div class="field-group">
      <label class="field-label">
        Description <span class="req">*</span>
        <span class="ai-badge">Pre-filled</span>
      </label>
      <textarea id="s3Desc" class="lpu-textarea ai-field" maxlength="500" rows="5"
                oninput="document.getElementById('s3DescCount').textContent=500-this.value.length"></textarea>
      <div class="char-count"><span id="s3DescCount">500</span> characters left</div>
    </div>

    <!-- Supporting Document -->
    <div class="field-group">
      <label class="field-label">Supporting Document (If any):</label>
      <div style="display:flex;align-items:center;gap:12px">
        <input type="file" id="s3Doc" accept=".doc,.zip,.pdf,.jpg" />
      </div>
      <p style="font-size:12px;color:#777;margin-top:6px">
        For effective communication, upload supporting docs. *Not mandatory (Max 1MB). Upload only .doc/.zip/.pdf/.jpg
      </p>
    </div>

    <!-- Buttons -->
    <div class="form-footer">
      <button class="btn-primary" onclick="submitRMS()">Save</button>
      <button class="btn-secondary" onclick="resetS3()">Reset</button>
    </div>

  </div>
</div>
```

### AI Badge + Field CSS:
```css
.ai-field { background:#FFF3ED !important; border-color:#E8571E !important; }
.ai-badge {
  display:inline-block; background:#E8571E; color:#fff;
  font-size:10px; font-weight:700; padding:2px 7px;
  border-radius:10px; margin-left:6px; vertical-align:middle;
}
```

---

## SCREEN 4 — Success

```html
<div id="screen4" style="display:none">
  <div style="background:#fff;border-radius:8px;padding:48px 32px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.1);max-width:500px;margin:40px auto">
    <div style="font-size:52px;margin-bottom:16px">✅</div>
    <h2 style="font-size:22px;font-weight:700;color:#1a3a6b;margin-bottom:12px">Request Submitted Successfully</h2>
    <p style="font-size:14px;color:#555;line-height:1.7;margin-bottom:20px">
      Your RMS request has been submitted to the concerned department.
      You will receive a response within 3–5 working days.
    </p>
    <div style="background:#f5f5f5;border-radius:4px;padding:10px;font-size:14px;color:#333;margin-bottom:24px">
      Reference ID: <strong id="s4RefId"></strong>
    </div>
    <button class="btn-primary" onclick="resetAll()">Submit Another Request</button>
  </div>
</div>
```

---

## Complete JavaScript

```javascript
// ── State ──────────────────────────────────────────────
let aiResult   = null;    // response from /api/rms/preflight
let taxonomy   = null;    // response from /api/rms/taxonomy

// ── Init ───────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  try {
    const r = await fetch('/api/rms/taxonomy');
    taxonomy = await r.json();
    fillRadios('msgTypeS1', 'msgType1');
  } catch(e) {
    console.error('Taxonomy load failed:', e);
  }
});

function fillRadios(containerId, radioName) {
  if (!taxonomy) return;
  const c = document.getElementById(containerId);
  if (!c) return;
  c.innerHTML = taxonomy.message_types.map((t, i) =>
    `<label style="display:flex;align-items:center;gap:6px;cursor:pointer;font-size:13px">
      <input type="radio" name="${radioName}" value="${t}" ${i===0?'checked':''} /> ${t}
     </label>`
  ).join('');
}

// ── Screen Navigation ──────────────────────────────────
function goTo(n) {
  [1,2,3,4].forEach(i => {
    document.getElementById('screen'+i).style.display = (i===n)?'block':'none';
  });
  if (n === 3) populateScreen3();
  window.scrollTo(0,0);
}

// ── Screen 1 — AI Check ────────────────────────────────
async function checkWithAI() {
  const subject = document.getElementById('s1Subject').value.trim();
  const desc    = document.getElementById('s1Desc').value.trim();

  if (subject.length < 3) { alert('Please enter a subject (min 3 characters).'); return; }
  if (desc.length < 10)   { alert('Please describe your issue (min 10 characters).'); return; }

  const msgRadio = document.querySelector('#msgTypeS1 input[name="msgType1"]:checked');
  if (!msgRadio)           { alert('Please select a message type.'); return; }

  // Show loader
  document.getElementById('aiCheckText').style.display   = 'none';
  document.getElementById('aiCheckLoader').style.display = 'inline';
  document.getElementById('aiCheckBtn').disabled         = true;

  try {
    const res = await fetch('/api/rms/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ subject, description: desc })
    });
    if (!res.ok) throw new Error('Server error ' + res.status);
    aiResult = await res.json();
    populateScreen2();
    goTo(2);
  } catch(err) {
    alert('Could not connect to AI. Please try again.\n' + err.message);
  } finally {
    document.getElementById('aiCheckText').style.display   = 'inline';
    document.getElementById('aiCheckLoader').style.display = 'none';
    document.getElementById('aiCheckBtn').disabled         = false;
  }
}

// ── Screen 2 — Populate Answer ─────────────────────────
function populateScreen2() {
  document.getElementById('s2Answer').textContent = aiResult.answer || '';
  const badge = document.getElementById('s2ConfBadge');
  const conf  = aiResult.confidence || 'medium';
  const map   = { high:'● High Confidence', medium:'● Medium Confidence', low:'● Low Confidence' };
  const cls   = { high:'conf-high', medium:'conf-medium', low:'conf-low' };
  badge.textContent  = map[conf];
  badge.className    = 'conf-badge ' + (cls[conf] || 'conf-medium');
}

function markSatisfied() {
  const el = document.getElementById('satisfactionBtns');
  if (el) el.outerHTML = `
    <div style="background:#E8F5E9;border:1px solid #2E7D32;border-radius:4px;padding:16px;text-align:center;font-size:14px;color:#1B5E20;margin-top:8px">
      ✅ <strong>Issue resolved!</strong> No RMS will be filed. Your query was answered by UniAssist AI.
    </div>`;
}

// ── Screen 3 — Populate Auto-filled Form ──────────────
function populateScreen3() {
  if (!taxonomy || !aiResult) return;

  // Pre-fill subject + description
  document.getElementById('s3Subject').value = document.getElementById('s1Subject').value;
  document.getElementById('s3Desc').value    = document.getElementById('s1Desc').value;
  const l = document.getElementById('s3Desc').value.length;
  document.getElementById('s3DescCount').textContent = 500 - l;

  // Sync message type
  fillRadios('msgTypeS3', 'msgType3');
  const s1Val = document.querySelector('#msgTypeS1 input[name="msgType1"]:checked')?.value;
  if (s1Val) {
    const r = document.querySelector(`#msgTypeS3 input[value="${s1Val}"]`);
    if (r) r.checked = true;
  }

  // Populate Category Type dropdown
  const ctSel = document.getElementById('s3CatType');
  ctSel.innerHTML = '';
  taxonomy.category_types.forEach(ct => {
    const o = document.createElement('option');
    o.value = ct.name; o.textContent = ct.name;
    ctSel.appendChild(o);
  });

  // Select AI-suggested values
  const cat = aiResult.category;
  setVal('s3CatType', cat.category_type);
  cascadeMaster();
  setVal('s3Master', cat.master_category);
  cascadeCategory();
  setVal('s3Category', cat.category);
  cascadeSub();
  setVal('s3Sub', cat.sub_category);
}

// ── Dropdown Cascade ───────────────────────────────────
function cascadeMaster() {
  const ctName = document.getElementById('s3CatType').value;
  const ct     = taxonomy.category_types.find(c => c.name === ctName);
  const sel    = document.getElementById('s3Master');
  sel.innerHTML = '<option value="">-- Select --</option>';
  (ct?.master_categories || []).forEach(mc => {
    if ((mc.categories||[]).length > 0) {
      const o = document.createElement('option');
      o.value = mc.name; o.textContent = mc.name;
      sel.appendChild(o);
    }
  });
  cascadeCategory();
}

function cascadeCategory() {
  const ctName = document.getElementById('s3CatType').value;
  const mcName = document.getElementById('s3Master').value;
  const ct     = taxonomy.category_types.find(c => c.name === ctName);
  const mc     = ct?.master_categories.find(m => m.name === mcName);
  const sel    = document.getElementById('s3Category');
  sel.innerHTML = '<option value="">-- Select --</option>';
  (mc?.categories || []).forEach(c => {
    const o = document.createElement('option');
    o.value = c.name; o.textContent = c.name;
    sel.appendChild(o);
  });
  cascadeSub();
}

function cascadeSub() {
  const ctName  = document.getElementById('s3CatType').value;
  const mcName  = document.getElementById('s3Master').value;
  const catName = document.getElementById('s3Category').value;
  const ct  = taxonomy.category_types.find(c => c.name === ctName);
  const mc  = ct?.master_categories.find(m => m.name === mcName);
  const cat = mc?.categories.find(c => c.name === catName);
  const sel = document.getElementById('s3Sub');
  sel.innerHTML = '<option value="">-- Select --</option>';
  (cat?.sub_categories || []).forEach(s => {
    const o = document.createElement('option');
    o.value = s; o.textContent = s;
    sel.appendChild(o);
  });

  // Update dealing official display
  const off = document.getElementById('s3Official');
  if (cat?.dealing_person) {
    const [name, code] = cat.dealing_person.split('::');
    off.innerHTML = `<span>${name} <em style="color:#888">(${code})</em></span><span class="ai-badge">AI</span>`;
  } else {
    off.innerHTML = '<span style="color:#888">To be determined</span>';
  }
}

// ── Submit ─────────────────────────────────────────────
function submitRMS() {
  const contact = document.getElementById('s3Contact').value.trim();
  if (!/^\d{10}$/.test(contact)) {
    alert('Please enter a valid 10-digit contact number.');
    return;
  }
  if (!document.getElementById('s3Subject').value.trim()) {
    alert('Subject cannot be empty.');
    return;
  }

  // Generate fake reference ID (prototype)
  document.getElementById('s4RefId').textContent = 'LPU-' + Date.now().toString().slice(-8);
  goTo(4);
}

// ── Helpers ────────────────────────────────────────────
function setVal(selectId, value) {
  if (!value) return;
  const sel = document.getElementById(selectId);
  for (const opt of sel.options) {
    if (opt.value === value || opt.value.toLowerCase().includes(value.toLowerCase())) {
      sel.value = opt.value;
      return;
    }
  }
}

function resetS3() {
  document.getElementById('s3Contact').value = '';
  document.getElementById('s3Doc').value     = '';
}

function resetAll() {
  document.getElementById('s1Subject').value   = '';
  document.getElementById('s1Desc').value      = '';
  document.getElementById('s1SubjectCount').textContent = '0';
  document.getElementById('s1DescCount').textContent    = '500';
  aiResult = null;
  goTo(1);
}
```

---

## Base Input / Button CSS (Full Reference)

```css
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: 'Segoe UI', Arial, sans-serif; }

.form-card {
  background: #fff; border-radius: 4px;
  padding: 24px; box-shadow: 0 1px 4px rgba(0,0,0,.1);
}
.field-group { margin-bottom: 18px; }
.field-label { display:block; font-size:13px; font-weight:600; color:#444; margin-bottom:6px; }
.req { color:#E8571E; }
.char-count { font-size:12px; color:#888; text-align:right; margin-top:4px; }
.radio-row { display:flex; gap:20px; flex-wrap:wrap; }
.radio-row label { display:flex; align-items:center; gap:6px; font-size:13px; cursor:pointer; }

.lpu-input {
  width:100%; padding:8px 12px; border:1px solid #ccc; border-radius:3px;
  font-size:14px; font-family:inherit;
}
.lpu-input:focus { outline:none; border-color:#E8571E; box-shadow:0 0 0 2px rgba(232,87,30,.12); }

.lpu-textarea {
  width:100%; padding:8px 12px; border:1px solid #ccc; border-radius:3px;
  font-size:14px; font-family:inherit; resize:vertical;
}
.lpu-textarea:focus { outline:none; border-color:#E8571E; box-shadow:0 0 0 2px rgba(232,87,30,.12); }

.lpu-select {
  width:100%; padding:8px 12px; border:1px solid #ccc; border-radius:3px;
  font-size:14px; font-family:inherit; background:#fff; cursor:pointer;
}
.lpu-select:focus { outline:none; border-color:#E8571E; }

.btn-primary {
  background:#E8571E; color:#fff; border:none;
  padding:10px 32px; font-size:14px; font-weight:600;
  border-radius:4px; cursor:pointer;
}
.btn-primary:hover { background:#C44A18; }
.btn-primary:disabled { background:#ccc; cursor:not-allowed; }

.btn-secondary {
  background:#fff; color:#555; border:1px solid #ccc;
  padding:10px 24px; font-size:14px; border-radius:4px; cursor:pointer;
}
.btn-secondary:hover { background:#f5f5f5; }

.btn-back {
  background:none; border:1px solid rgba(255,255,255,.5);
  padding:6px 14px; border-radius:4px; cursor:pointer;
  font-size:13px; color:#fff;
}

.form-footer {
  display:flex; gap:12px; justify-content:center;
  margin-top:24px; padding-top:20px; border-top:1px solid #eee;
}

/* Step indicator */
.step-indicator { display:flex; align-items:center; gap:4px; }
.step {
  width:28px; height:28px; border-radius:50%;
  border:2px solid rgba(255,255,255,.4); display:flex;
  align-items:center; justify-content:center;
  font-size:12px; font-weight:600; color:rgba(255,255,255,.5);
}
.step-active { border-color:#fff; color:#fff; }
.step-done { background:#E8571E; border-color:#E8571E; color:#fff; }
.step-line { width:32px; height:2px; background:rgba(255,255,255,.3); }
.step-line-done { background:#E8571E; }
```

---

## API Reference

### GET /api/rms/taxonomy
Returns the full category taxonomy and message types from data.json.

Response shape:
```json
{
  "message_types": ["Grievance", "Assistance", "Enquiry", "Feedback", "Positive Feedback"],
  "category_types": [
    {
      "name": "Academic and Administrative Issues",
      "master_categories": [
        {
          "name": "Academics",
          "categories": [
            {
              "name": "Academics",
              "dealing_person": "Khushbu Sharma::30538",
              "sub_categories": ["Student Attendance", "Time Table", ...]
            }
          ]
        }
      ]
    }
  ]
}
```

### POST /api/rms/preflight
Body: `{ "subject": "string", "description": "string" }`

Response shape:
```json
{
  "answer": "Your DL will be updated within 3-5 working days...",
  "confidence": "medium",
  "category": {
    "category_type": "Academic and Administrative Issues",
    "master_category": "PEP (Centre for Professional Enhancement)",
    "category": "PEP Classes",
    "sub_category": "PEP Classes-Duty Leaves",
    "dealing_official": "Khushbu Sharma",
    "official_code": "30538",
    "reasoning": "..."
  }
}
```

---

## LPU Logo

- Place the logo file provided by the user as: `frontend/lpu_logo.png`
- In the header: `<img src="/static/lpu_logo.png" alt="LPU" height="60" />`
- If file missing, fallback: `onerror="this.outerHTML='<div class=logo-fallback>LPU</div>'"`

---

## Hard Rules

1. Single HTML file only (`rms_assistant.html`) — all CSS and JS inline
2. NO React, Vue, Angular, or any framework
3. NO TailwindCSS
4. NO dark mode — LPU portal is light themed
5. NO page reloads — screens toggle with `display:block/none`
6. Submit button does NOT call any API — just shows Screen 4 with a fake reference ID
7. Do NOT modify `index.html`, `style.css`, `app.js`
8. Font must be `'Segoe UI', Arial, sans-serif` — no Google Fonts

---

## Test Queries to Verify After Build

1. **Subject:** "Duty leave not updated"
   **Desc:** "I attended LPU Fest on 28th Aug. My DL is still not showing after 4 days. Attendance at 72%."
   **Expected:** PEP > PEP Classes > PEP Classes-Duty Leaves | Official: Khushbu Sharma (30538)

2. **Subject:** "Cannot login to MARS platform"
   **Desc:** "MARS practice platform shows invalid credentials even after password reset."
   **Expected:** PEP > Practice Platform > Login Credential Issue | Official: Suman Lata (31902)

3. **Subject:** "Scholarship not credited"
   **Desc:** "My merit scholarship was not credited to my fee account this semester."
   **Expected:** Fee and Accounts > Fee Accounts > Scholarship Related Issues
