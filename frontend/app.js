/**
 * ============================================================================
 * Relationship Management System (RMS) — Pre-Filing Assistant Logic
 * ============================================================================
 */

// ── Application State ────────────────────────────────────────────────────────
let taxonomyData = null;
let currentAiResult = null;
let simulatedHistory = [
  {
    refNo: "LPU-RMS-78241901",
    categoryPath: "Academics > Examination > Results - Theory/ETP Exams",
    subject: "Clarification regarding ETP marks discrepancy in MTH166",
    loggedDate: "2026-08-14",
    status: "Resolved",
    official: "Khushbu Sharma (30538)",
    rating: "⭐⭐⭐⭐⭐"
  },
  {
    refNo: "LPU-RMS-78210342",
    categoryPath: "Fee and Accounts > Fee Accounts > Tuition/Hostel Fee not updated",
    subject: "Odd Semester Hostel Fee receipt generation",
    loggedDate: "2026-07-28",
    status: "Resolved",
    official: "Khushbu Sharma (30538)",
    rating: "⭐⭐⭐⭐"
  }
];

// ── Initialization on Page Load ─────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", async () => {
  setupCharacterCounters();
  await loadTaxonomy();
  renderHistoryTable();
});

// ── Fetch Categories Taxonomy ───────────────────────────────────────────────
async function loadTaxonomy() {
  try {
    const res = await fetch("/api/rms/taxonomy");
    if (!res.ok) throw new Error("Failed to load category taxonomy");
    taxonomyData = await res.json();
    populateMessageTypes();
  } catch (error) {
    console.error("Taxonomy error:", error);
    showToast("⚠️ Could not load categories. Using fallback list.");
  }
}

// ── Populate Message Type Radios ────────────────────────────────────────────
function populateMessageTypes() {
  const types = taxonomyData?.message_types || ["Grievance", "Assistance", "Enquiry", "Feedback", "Positive Feedback"];
  
  const s1Container = document.getElementById("s1MessageTypes");
  const s3Container = document.getElementById("s3MessageTypes");

  if (s1Container) {
    s1Container.innerHTML = types.map((t, idx) => `
      <label class="radio-option">
        <input type="radio" name="s1MsgType" value="${t}" ${idx === 0 ? "checked" : ""} />
        <span>${t}</span>
      </label>
    `).join("");
  }

  if (s3Container) {
    s3Container.innerHTML = types.map((t, idx) => `
      <label class="radio-option">
        <input type="radio" name="s3MsgType" value="${t}" ${idx === 0 ? "checked" : ""} />
        <span>${t}</span>
      </label>
    `).join("");
  }
}

// ── Character Counters ──────────────────────────────────────────────────────
function setupCharacterCounters() {
  const s1Subj = document.getElementById("s1SubjectInput");
  const s1Desc = document.getElementById("s1DescInput");
  const s1SubjCnt = document.getElementById("s1SubjectCount");
  const s1DescLeft = document.getElementById("s1DescLeft");

  if (s1Subj && s1SubjCnt) {
    s1Subj.addEventListener("input", () => {
      s1SubjCnt.textContent = s1Subj.value.length;
    });
  }

  if (s1Desc && s1DescLeft) {
    s1Desc.addEventListener("input", () => {
      s1DescLeft.textContent = 500 - s1Desc.value.length;
    });
  }
}

function updateS3DescCounter() {
  const s3Desc = document.getElementById("s3Description");
  const s3DescLeft = document.getElementById("s3DescLeft");
  if (s3Desc && s3DescLeft) {
    s3DescLeft.textContent = 500 - s3Desc.value.length;
  }
}

// ── Screen Transitions & Tabs ───────────────────────────────────────────────
function navigateToScreen(screenNumber) {
  const screens = ["screen1", "screen2", "screen3", "screen4", "screenHistory"];
  screens.forEach(id => {
    const el = document.getElementById(id);
    if (el) el.classList.remove("active");
  });

  const target = document.getElementById(`screen${screenNumber}`);
  if (target) {
    target.classList.add("active");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (screenNumber === 3) {
    populateScreen3Form();
  }
}

function switchNavTab(tab) {
  const tabLog = document.getElementById("tabLogRequest");
  const tabHist = document.getElementById("tabRmsHistory");

  if (tab === "log") {
    tabLog.classList.add("active");
    tabHist.classList.remove("active");
    navigateToScreen(1);
  } else {
    tabHist.classList.add("active");
    tabLog.classList.remove("active");
    navigateToScreen("History");
  }
}

// ── Screen 1: Submit to AI Pre-Check ─────────────────────────────────────────
async function handleCheckWithAI() {
  const subject = document.getElementById("s1SubjectInput").value.trim();
  const description = document.getElementById("s1DescInput").value.trim();
  const selectedMsgType = document.querySelector('input[name="s1MsgType"]:checked')?.value || "Grievance";

  if (!subject || subject.length < 3) {
    showToast("Please enter a valid subject (min 3 characters).");
    return;
  }

  if (!description || description.length < 10) {
    showToast("Please describe your problem in detail (min 10 characters).");
    return;
  }

  const btn = document.getElementById("btnCheckAI");
  const btnText = document.getElementById("btnCheckText");
  const btnSpinner = document.getElementById("btnCheckSpinner");

  btn.disabled = true;
  btnText.style.display = "none";
  btnSpinner.style.display = "inline-flex";

  try {
    const response = await fetch("/api/rms/preflight", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject, description }),
    });

    if (!response.ok) {
      throw new Error(`Server returned status ${response.status}`);
    }

    currentAiResult = await response.json();
    renderScreen2(subject, currentAiResult);
    navigateToScreen(2);

  } catch (err) {
    console.error("AI pre-check failed:", err);
    showToast("Could not complete AI pre-check. Routing to manual form.");
    // Fallback directly to form with user's typed text
    currentAiResult = {
      answer: "We could not automatically retrieve specific policy documentation for this query. You can proceed with standard RMS logging below.",
      confidence: "low",
      category: {
        category_type: document.querySelector('input[name="screen1CatType"]:checked')?.value || "Academic and Administrative Issues",
        master_category: "Academics",
        category: "Academics",
        sub_category: "Student Attendance",
        dealing_official: "Khushbu Sharma",
        official_code: "30538",
        reasoning: "Standard academic routing"
      }
    };
    navigateToScreen(3);
  } finally {
    btn.disabled = false;
    btnText.style.display = "inline";
    btnSpinner.style.display = "none";
  }
}

// ── Screen 2: Render AI Response ────────────────────────────────────────────
function renderScreen2(userSubject, aiData) {
  document.getElementById("s2QueryRecap").textContent = userSubject;
  document.getElementById("s2AnswerText").textContent = aiData.answer || "No response received.";

  const badge = document.getElementById("s2ConfidenceBadge");
  const conf = (aiData.confidence || "medium").toLowerCase();
  
  if (conf === "high") {
    badge.className = "badge-confidence conf-high";
    badge.textContent = "● High Confidence (Official Policy)";
  } else if (conf === "low") {
    badge.className = "badge-confidence conf-low";
    badge.textContent = "● Low Confidence (Department Review Recommended)";
  } else {
    badge.className = "badge-confidence conf-medium";
    badge.textContent = "● Medium Confidence";
  }

  // Extract Sources if present in answer
  const sourcesBox = document.getElementById("s2SourcesBox");
  const sourcesList = document.getElementById("s2SourcesList");
  
  if (aiData.answer && aiData.answer.includes("**Sources:**")) {
    const parts = aiData.answer.split("**Sources:**");
    document.getElementById("s2AnswerText").textContent = parts[0].trim();
    sourcesList.textContent = parts[1].trim();
    sourcesBox.style.display = "block";
  } else {
    sourcesBox.style.display = "none";
  }
}

// ── Screen 2: Handle "Issue Resolved" (Deflection) ───────────────────────────
function handleIssueResolved() {
  const gateCard = document.querySelector(".resolution-gate-card");
  if (gateCard) {
    gateCard.innerHTML = `
      <div style="background-color:#f0fdf4; border:1px solid #86efac; border-radius:8px; padding:20px; text-align:center;">
        <div style="font-size:36px; margin-bottom:10px;">🎉</div>
        <h3 style="color:#166534; font-size:18px; font-weight:700; margin-bottom:6px;">Issue Marked as Resolved!</h3>
        <p style="color:#15803d; font-size:13.5px; max-width:500px; margin:0 auto 16px;">
          Thank you! By getting your answer instantly via UniAssist AI, no RMS ticket was created. This saved both your time and university administrative resources.
        </p>
        <button class="btn-lpu btn-lpu-primary" onclick="resetEntireFlow()">Log Another Query</button>
      </div>
    `;
  }
  showToast("Issue successfully resolved without ticket creation.");
}

// ── Screen 3: Populate Auto-Filled Form ──────────────────────────────────────
function populateScreen3Form() {
  if (!taxonomyData) return;

  const s1Subject = document.getElementById("s1SubjectInput")?.value || "";
  const s1Desc = document.getElementById("s1DescInput")?.value || "";
  const s1MsgType = document.querySelector('input[name="s1MsgType"]:checked')?.value || "Grievance";

  // Sync Subject & Description
  const s3Subj = document.getElementById("s3Subject");
  const s3Desc = document.getElementById("s3Description");
  if (s3Subj) s3Subj.value = s1Subject;
  if (s3Desc) s3Desc.value = s1Desc;
  updateS3DescCounter();

  // Sync Message Type radio
  const s3Radio = document.querySelector(`input[name="s3MsgType"][value="${s1MsgType}"]`);
  if (s3Radio) s3Radio.checked = true;

  // Populate Cascading Dropdowns
  const targetCatType = currentAiResult?.category?.category_type || document.querySelector('input[name="screen1CatType"]:checked')?.value || "Academic and Administrative Issues";
  const targetMaster = currentAiResult?.category?.master_category || "";
  const targetCat = currentAiResult?.category?.category || "";
  const targetSub = currentAiResult?.category?.sub_category || "";

  populateMasterDropdown(targetCatType, targetMaster);
  populateCategoryDropdown(targetCatType, targetMaster, targetCat);
  populateSubCategoryDropdown(targetCatType, targetMaster, targetCat, targetSub);
  updateDealingOfficialDisplay(targetCatType, targetMaster, targetCat);
}

// ── Cascading Dropdown Handlers ─────────────────────────────────────────────
function populateMasterDropdown(catTypeName, selectedMaster = "") {
  const masterSelect = document.getElementById("s3MasterCategory");
  if (!masterSelect || !taxonomyData) return;

  const ct = taxonomyData.category_types?.find(c => c.name === catTypeName);
  const masters = ct?.master_categories || [];

  masterSelect.innerHTML = `<option value="">Select Master Category</option>` +
    masters.map(m => `<option value="${m.name}" ${m.name.toLowerCase() === selectedMaster.toLowerCase() ? "selected" : ""}>${m.name}</option>`).join("");
}

function onMasterCategorySelect() {
  const catTypeName = document.querySelector('input[name="screen1CatType"]:checked')?.value || "Academic and Administrative Issues";
  const masterName = document.getElementById("s3MasterCategory")?.value || "";
  populateCategoryDropdown(catTypeName, masterName);
  populateSubCategoryDropdown(catTypeName, masterName, "");
  updateDealingOfficialDisplay(catTypeName, masterName, "");
}

function populateCategoryDropdown(catTypeName, masterName, selectedCat = "") {
  const catSelect = document.getElementById("s3Category");
  if (!catSelect || !taxonomyData) return;

  const ct = taxonomyData.category_types?.find(c => c.name === catTypeName);
  const mc = ct?.master_categories?.find(m => m.name === masterName);
  const cats = mc?.categories || [];

  catSelect.innerHTML = `<option value="">Select Category</option>` +
    cats.map(c => `<option value="${c.name}" ${c.name.toLowerCase() === selectedCat.toLowerCase() ? "selected" : ""}>${c.name}</option>`).join("");
}

function onCategorySelect() {
  const catTypeName = document.querySelector('input[name="screen1CatType"]:checked')?.value || "Academic and Administrative Issues";
  const masterName = document.getElementById("s3MasterCategory")?.value || "";
  const catName = document.getElementById("s3Category")?.value || "";
  populateSubCategoryDropdown(catTypeName, masterName, catName);
  updateDealingOfficialDisplay(catTypeName, masterName, catName);
}

function populateSubCategoryDropdown(catTypeName, masterName, catName, selectedSub = "") {
  const subSelect = document.getElementById("s3SubCategory");
  if (!subSelect || !taxonomyData) return;

  const ct = taxonomyData.category_types?.find(c => c.name === catTypeName);
  const mc = ct?.master_categories?.find(m => m.name === masterName);
  const cat = mc?.categories?.find(c => c.name === catName);
  const subs = cat?.sub_categories || [];

  subSelect.innerHTML = `<option value="">Select Sub Category</option>` +
    subs.map(s => `<option value="${s}" ${s.toLowerCase() === selectedSub.toLowerCase() ? "selected" : ""}>${s}</option>`).join("");
}

function updateDealingOfficialDisplay(catTypeName, masterName, catName) {
  const officialSpan = document.getElementById("s3DealingOfficialName");
  if (!officialSpan || !taxonomyData) return;

  const ct = taxonomyData.category_types?.find(c => c.name === catTypeName);
  const mc = ct?.master_categories?.find(m => m.name === masterName);
  const cat = mc?.categories?.find(c => c.name === catName);

  if (cat && cat.dealing_person) {
    const parts = cat.dealing_person.split("::");
    const name = parts[0];
    const code = parts[1] ? ` (${parts[1]})` : "";
    officialSpan.textContent = `${name}${code}`;
  } else if (currentAiResult?.category?.dealing_official) {
    const name = currentAiResult.category.dealing_official;
    const code = currentAiResult.category.official_code ? ` (${currentAiResult.category.official_code})` : "";
    officialSpan.textContent = `${name}${code}`;
  } else {
    officialSpan.textContent = "Assigned automatically upon submission";
  }
}

// ── Search Category Filter ──────────────────────────────────────────────────
function handleCategorySearch(query) {
  if (!query || query.length < 2 || !taxonomyData) return;
  const q = query.toLowerCase();

  for (const ct of taxonomyData.category_types || []) {
    for (const mc of ct.master_categories || []) {
      for (const cat of mc.categories || []) {
        if (cat.name.toLowerCase().includes(q) || (cat.sub_categories || []).some(s => s.toLowerCase().includes(q))) {
          document.getElementById("s3MasterCategory").value = mc.name;
          onMasterCategorySelect();
          document.getElementById("s3Category").value = cat.name;
          onCategorySelect();
          return;
        }
      }
    }
  }
}

// ── Screen 3: Submit RMS Form ───────────────────────────────────────────────
function handleSubmitRMS() {
  const master = document.getElementById("s3MasterCategory").value;
  const category = document.getElementById("s3Category").value;
  const subCategory = document.getElementById("s3SubCategory").value;
  const contact = document.getElementById("s3ContactNo").value.trim();
  const subject = document.getElementById("s3Subject").value.trim();
  const desc = document.getElementById("s3Description").value.trim();
  const official = document.getElementById("s3DealingOfficialName").textContent;

  if (!master || !category || !subCategory) {
    showToast("Please select Master Category, Category, and Sub Category.");
    return;
  }

  if (!contact || contact.length !== 10 || !/^\d+$/.test(contact)) {
    showToast("Please provide a valid 10-digit mobile contact number.");
    return;
  }

  if (!subject || !desc) {
    showToast("Subject and description cannot be empty.");
    return;
  }

  // Generate unique LPU Reference ID
  const randomRef = "LPU-RMS-" + Math.floor(10000000 + Math.random() * 90000000);
  const now = new Date().toISOString().split("T")[0];

  // Populate Screen 4 Confirmation
  document.getElementById("s4RefNo").textContent = randomRef;
  document.getElementById("s4MasterCategory").textContent = master;
  document.getElementById("s4CategoryPath").textContent = `${category} > ${subCategory}`;
  document.getElementById("s4OfficialName").textContent = official;

  // Add to simulated history
  simulatedHistory.unshift({
    refNo: randomRef,
    categoryPath: `${master} > ${category} > ${subCategory}`,
    subject: subject,
    loggedDate: now,
    status: "Pending",
    official: official,
    rating: "Pending"
  });

  renderHistoryTable();
  navigateToScreen(4);
  showToast("RMS Request Logged Successfully!");
}

function handleResetS3() {
  document.getElementById("officialRmsForm").reset();
  document.getElementById("s3DealingOfficialName").textContent = "—";
  updateS3DescCounter();
}

// ── History Table Rendering ─────────────────────────────────────────────────
function renderHistoryTable() {
  const tbody = document.getElementById("rmsHistoryTableBody");
  if (!tbody) return;

  tbody.innerHTML = simulatedHistory.map(item => `
    <tr>
      <td><strong>${item.refNo}</strong></td>
      <td>${item.categoryPath}</td>
      <td>${item.subject}</td>
      <td>${item.loggedDate}</td>
      <td>
        <span class="status-badge ${item.status === 'Resolved' ? 'status-resolved' : 'status-pending'}">
          ${item.status}
        </span>
      </td>
      <td>${item.official}</td>
      <td>${item.rating}</td>
    </tr>
  `).join("");
}

// ── Reset Flow ──────────────────────────────────────────────────────────────
function resetEntireFlow() {
  document.getElementById("preflightForm")?.reset();
  document.getElementById("officialRmsForm")?.reset();
  document.getElementById("s1SubjectCount").textContent = "0";
  document.getElementById("s1DescLeft").textContent = "500";
  currentAiResult = null;
  navigateToScreen(1);
}

// ── Toast Utility ───────────────────────────────────────────────────────────
let toastTimer = null;
function showToast(message) {
  const toast = document.getElementById("portalToast");
  if (!toast) return;

  toast.textContent = message;
  toast.classList.add("show");

  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.remove("show");
  }, 3500);
}

function onS1CatTypeChange() {
  // Trigger update if category type is changed on Screen 1
  const selectedCatType = document.querySelector('input[name="screen1CatType"]:checked')?.value;
  if (selectedCatType) {
    populateMasterDropdown(selectedCatType);
  }
}
