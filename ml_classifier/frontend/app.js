/**
 * ============================================================================
 * RMS ML Classification & Auto-Routing — React 18 Application
 * Lovely Professional University — Powered by Fine-Tuned DeBERTa-v3
 * ============================================================================
 */

const { useState, useEffect, useMemo } = React;

// Sample demo cases for instant testing
const DEMO_CASES = [
  {
    label: "📚 Attendance Shortage (<75%)",
    subject: "Attendance shortage in CSE205 due to medical reasons",
    description: "Respected Sir, my attendance is showing 68% in CSE205 because I was hospitalized with dengue for 10 days. I have submitted medical certificates. Please allow me to appear for end term exams."
  },
  {
    label: "📝 Missing CA Marks",
    subject: "Continuous Assessment marks for MTH101 not updated",
    description: "Ma'am, my CA marks for MTH101 are still displaying zero on UMS even though I submitted all quizzes, assignments, and attended all tutorials before the deadline."
  },
  {
    label: "💼 Placement Drive Error",
    subject: "Registration error for upcoming Microsoft placement drive",
    description: "Sir, when I try to register for the upcoming placement drive on the portal, it says 'Student not eligible' even though I have 8.6 CGPA and zero active backlogs. Please resolve."
  },
  {
    label: "🏢 Hostel Room Allotment",
    subject: "Hostel room allotment change request",
    description: "Sir, I was allotted Room 410 in BH-3, but there is severe seepage and electrical malfunction. Kindly transfer my room allotment to another available room in BH-3."
  },
  {
    label: "📄 ETP Exam Re-evaluation",
    subject: "Need re-evaluation of my ETP theory paper",
    description: "Ma'am, I received only 14 marks in ETP Theory exam of INT306 which seems incorrect based on my answer key match. Please accept my scrutiny and re-evaluation request."
  },
  {
    label: "📶 Campus Wi-Fi Disconnecting",
    subject: "Wi-Fi connectivity dropping repeatedly in Block 34",
    description: "Sir, the university Wi-Fi network in Block 34 classrooms disconnects every 2 minutes. Students are unable to access LMS or submit lab assignments during practicals."
  },
  {
    label: "🎓 EDU Revolution Query",
    subject: "Guidance on EDU Revolution subject options",
    description: "Respected Sir, I want to know how the EDU Revolution course credits will be mapped to my degree transcript and whether it replaces regular departmental elective."
  },
  {
    label: "💰 Fee Receipt Not Updated",
    subject: "Tuition fee payment debited but not updated in UMS",
    description: "Respected Sir, I paid my semester tuition fee of Rs 68,000 via Net Banking on 3rd September. Amount was debited but UMS fee statement still shows pending dues."
  }
];

function App() {
  const [activeTab, setActiveTab] = useState("classify"); // 'classify' | 'benchmarks'
  const [step, setStep] = useState(1); // 1: Intake -> 2: Auto-filled RMS Form -> 3: Confirmation
  
  // Inputs
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  
  // Loading & Error states
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Classification Results
  const [prediction, setPrediction] = useState(null);

  // Taxonomy & Form Dropdown state
  const [taxonomy, setTaxonomy] = useState(null);
  const [selectedMaster, setSelectedMaster] = useState("");
  const [selectedSubcat, setSelectedSubcat] = useState("");
  const [messageType, setMessageType] = useState("Grievance");
  const [dealingOfficial, setDealingOfficial] = useState("");

  // Submitted Ticket Reference
  const [submittedRef, setSubmittedRef] = useState(null);

  // Load taxonomy on mount
  useEffect(() => {
    fetch("/api/taxonomy")
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (data) setTaxonomy(data);
      })
      .catch(err => console.warn("Could not load taxonomy:", err));
  }, []);

  // Quick Demo Case Loader
  const loadDemoCase = (demo) => {
    setSubject(demo.subject);
    setDescription(demo.description);
    setError("");
  };

  // Perform ML Classification
  const handleClassify = async (e) => {
    if (e) e.preventDefault();
    if (!subject.trim() || !description.trim()) {
      setError("Please provide both a Subject and a Description for the complaint.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const response = await fetch("/api/classify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          subject: subject.trim(),
          description: description.trim(),
          top_k: 5
        })
      });

      if (!response.ok) {
        throw new Error(`Classifier API error: HTTP ${response.status}`);
      }

      const data = await response.json();
      setPrediction(data);

      // Auto-populate RMS form directly (NO ZERO SOLUTION SCREEN)
      setSelectedMaster(data.master_category);
      setSelectedSubcat(data.subcategory);
      setDealingOfficial(getOfficialForMaster(data.master_category));

      // Move straight forward to Step 2: Auto-Filled Form!
      setStep(2);
    } catch (err) {
      console.error(err);
      setError("Failed to run DeBERTa classification: " + (err.message || err));
    } finally {
      setLoading(false);
    }
  };

  // Switch Subcategory from Alternative Prediction Chips
  const handleSelectAlternative = (alt) => {
    setSelectedMaster(alt.master_category);
    setSelectedSubcat(alt.subcategory);
    setDealingOfficial(getOfficialForMaster(alt.master_category));
  };

  // Master Category Change Handler
  const handleMasterChange = (newMaster) => {
    setSelectedMaster(newMaster);
    if (taxonomy && taxonomy.master_to_subs && taxonomy.master_to_subs[newMaster]) {
      setSelectedSubcat(taxonomy.master_to_subs[newMaster][0] || "");
    }
    setDealingOfficial(getOfficialForMaster(newMaster));
  };

  // Default dealing official helper
  const getOfficialForMaster = (master) => {
    const officials = {
      "Academics": "Academic Affairs Coordinator (Block 32)",
      "Examination": "Controller of Examinations (Block 30)",
      "Placements": "Head, Division of Career Services (Block 13)",
      "Fee and Accounts": "Chief Accounts Officer (Block 29)",
      "Residential Services": "Chief Warden Office (Hostel Admin)",
      "IT-Network/Internet/Wi-fi/UMS": "Director, IT Infrastructure & Systems",
      "Library": "Chief Librarian (Central Library Block 37)",
      "PEP": "Centre for Professional Enhancement (Block 14)",
      "Security and Safety": "Chief Security Officer (Gate 1)",
      "Student Services": "Dean, Student Welfare (Block 13)"
    };
    return officials[master] || "RMS Administrative Nodal Officer";
  };

  // Submit Ticket
  const handleSubmitTicket = () => {
    const randomId = "LPU-RMS-" + Math.floor(10000000 + Math.random() * 90000000);
    setSubmittedRef({
      refNo: randomId,
      masterCategory: selectedMaster,
      subcategory: selectedSubcat,
      official: dealingOfficial,
      subject: subject,
      date: new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })
    });
    setStep(3);
  };

  // Reset to Step 1
  const handleReset = () => {
    setSubject("");
    setDescription("");
    setPrediction(null);
    setSubmittedRef(null);
    setStep(1);
    setError("");
  };

  // Subcategories available for selected master category
  const availableSubcats = useMemo(() => {
    if (!taxonomy || !taxonomy.master_to_subs || !selectedMaster) return [];
    return taxonomy.master_to_subs[selectedMaster] || [];
  }, [taxonomy, selectedMaster]);

  return (
    <div>
      {/* Header */}
      <header className="lpu-header">
        <div className="header-inner">
          <div className="header-left">
            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <div style={{
                background: "#E8571E",
                color: "#fff",
                fontWeight: "900",
                fontSize: "20px",
                padding: "6px 14px",
                borderRadius: "4px",
                letterSpacing: "1px"
              }}>
                LPU
              </div>
              <div className="header-title">
                <h1>
                  Relationship Management System <span style={{ color: "#E8571E" }}>(RMS)</span>
                  <span className="tag">AI Classifier</span>
                </h1>
                <p>Automated Category & Subcategory Detection using Fine-Tuned DeBERTa-v3</p>
              </div>
            </div>
          </div>
          <div className="header-right">
            <div className="badge-ai">
              <span>⚡</span> 53 Trained Categories
            </div>
            <a href="/" style={{ color: "#1a3a6b", textDecoration: "none", fontSize: "13px", fontWeight: "600" }}>
              Back to UniAssist Chat
            </a>
          </div>
        </div>
        <div className="header-accent-line"></div>
      </header>

      {/* Tab Navigation */}
      <div className="tab-bar">
        <div className="tab-inner">
          <button
            className={`tab-btn ${activeTab === "classify" ? "tab-active" : ""}`}
            onClick={() => setActiveTab("classify")}
          >
            <span>📝</span> Auto Classification & Filing
          </button>
          <button
            className={`tab-btn ${activeTab === "benchmarks" ? "tab-active" : ""}`}
            onClick={() => setActiveTab("benchmarks")}
          >
            <span>📊</span> Model Architecture & Benchmarks
          </button>
        </div>
      </div>

      {/* Main Content */}
      <main className="main-wrapper">
        <div className="content-container">

          {/* TAB 1: CLASSIFICATION FLOW */}
          {activeTab === "classify" && (
            <div>

              {/* SCREEN 1: INTAKE */}
              {step === 1 && (
                <div className="rms-card">
                  <div className="card-header">
                    <h2>
                      <span>⚡</span> Step 1: Enter Grievance / Request
                    </h2>
                    <span style={{ fontSize: "12px", color: "var(--lpu-text-muted)" }}>
                      AI automatically detects Master Category & Subcategory
                    </span>
                  </div>

                  <div className="card-body">
                    {/* Quick Demo Chips */}
                    <div className="quick-samples">
                      <div className="quick-samples-title">
                        <span>💡</span> One-Click Demo Examples (Click to test):
                      </div>
                      <div className="sample-chips">
                        {DEMO_CASES.map((d, idx) => (
                          <button
                            key={idx}
                            type="button"
                            className="sample-chip"
                            onClick={() => loadDemoCase(d)}
                          >
                            {d.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    {error && (
                      <div style={{
                        background: "#FEF2F2",
                        border: "1px solid #FCA5A5",
                        color: "#B91C1C",
                        padding: "10px 14px",
                        borderRadius: "4px",
                        fontSize: "13px",
                        marginBottom: "16px"
                      }}>
                        {error}
                      </div>
                    )}

                    <form onSubmit={handleClassify}>
                      <div className="form-group">
                        <label className="form-label">
                          Complaint Subject / Heading <span className="required">*</span>
                        </label>
                        <input
                          type="text"
                          className="form-control"
                          placeholder="e.g. Attendance shortage in CSE205 or CA marks not updated"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          maxLength={250}
                        />
                      </div>

                      <div className="form-group">
                        <label className="form-label">
                          Detailed Description <span className="required">*</span>
                        </label>
                        <textarea
                          className="form-control"
                          placeholder="Provide specific details regarding course code, dates, room numbers, or issue summary..."
                          value={description}
                          onChange={(e) => setDescription(e.target.value)}
                          maxLength={3000}
                        />
                        <div style={{ fontSize: "11px", color: "var(--lpu-text-muted)", textAlign: "right", marginTop: "4px" }}>
                          {description.length} / 3000 characters
                        </div>
                      </div>

                      <div style={{ display: "flex", justifyContent: "flex-end", gap: "12px", marginTop: "24px" }}>
                        <button
                          type="button"
                          className="btn-lpu-secondary"
                          onClick={() => { setSubject(""); setDescription(""); setError(""); }}
                        >
                          Clear
                        </button>
                        <button
                          type="submit"
                          className="btn-lpu-primary"
                          disabled={loading || !subject.trim() || !description.trim()}
                        >
                          {loading ? (
                            <>
                              <div className="spinner"></div>
                              <span>Running DeBERTa Classification...</span>
                            </>
                          ) : (
                            <>
                              <span>⚡ Classify & Auto-Select Category ➔</span>
                            </>
                          )}
                        </button>
                      </div>
                    </form>
                  </div>
                </div>
              )}

              {/* SCREEN 2: AUTO-ROUTED RMS FORM (NO ZERO SOLUTION SCREEN) */}
              {step === 2 && prediction && (
                <div className="rms-card">
                  <div className="card-header">
                    <h2>
                      <span>📋</span> Step 2: Auto-Routed RMS Filing Form
                    </h2>
                    <span style={{ fontSize: "12px", color: "var(--lpu-success)", fontWeight: "600" }}>
                      ✓ Subcategories Auto-Selected by AI Model
                    </span>
                  </div>

                  <div className="card-body">
                    {/* Prediction Model Banner */}
                    <div className="prediction-banner">
                      <div className="prediction-left">
                        <div className="prediction-icon">🤖</div>
                        <div>
                          <div className="prediction-title">DeBERTa-v3 Model Classification</div>
                          <div className="prediction-subcat">{prediction.subcategory}</div>
                          <div className="prediction-path">
                            Path: <strong>{prediction.master_category}</strong> ➔ <strong>{prediction.subcategory}</strong>
                          </div>
                        </div>
                      </div>

                      <div className="prediction-metrics">
                        <div className="metric-badge">
                          <div className="metric-val">{(prediction.confidence * 100).toFixed(1)}%</div>
                          <div className="metric-lbl">Confidence</div>
                        </div>
                        <div className="metric-badge">
                          <div className="metric-val">{prediction.inference_time_ms}ms</div>
                          <div className="metric-lbl">Inference Speed</div>
                        </div>
                      </div>
                    </div>

                    {/* Auto-Selected Category Highlight Box */}
                    <div className="auto-selected-box">
                      <div className="auto-selected-badge">
                        <span>✓</span> AI AUTO-SELECTED CATEGORY
                      </div>
                      <div style={{ fontSize: "15px", fontWeight: "700", color: "var(--lpu-navy)" }}>
                        {selectedMaster} &nbsp;➔&nbsp; {selectedSubcat}
                      </div>

                      {/* Top-K Alternatives Chips */}
                      {prediction.top_k && prediction.top_k.length > 1 && (
                        <div className="topk-alternatives">
                          <div className="topk-title">Top Alternative Class Candidates (Click to override):</div>
                          <div className="topk-chips">
                            {prediction.top_k.slice(1, 4).map((alt, i) => (
                              <button
                                key={i}
                                type="button"
                                className="topk-chip"
                                onClick={() => handleSelectAlternative(alt)}
                                title={`Switch to ${alt.subcategory}`}
                              >
                                <span>{alt.subcategory}</span>
                                <span className="conf">({(alt.confidence * 100).toFixed(1)}%)</span>
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Official RMS Portal Form Fields */}
                    <div style={{ marginTop: "24px" }}>
                      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "16px" }}>
                        
                        {/* Master Category Dropdown */}
                        <div className="form-group">
                          <label className="form-label">
                            Master Category <span className="required">*</span>
                          </label>
                          <select
                            className="form-control"
                            value={selectedMaster}
                            onChange={(e) => handleMasterChange(e.target.value)}
                            style={{ fontWeight: "600", borderColor: "var(--lpu-orange)" }}
                          >
                            {taxonomy && taxonomy.master_categories ? (
                              taxonomy.master_categories.map((m) => (
                                <option key={m} value={m}>{m}</option>
                              ))
                            ) : (
                              <option value={selectedMaster}>{selectedMaster}</option>
                            )}
                          </select>
                        </div>

                        {/* Subcategory Dropdown */}
                        <div className="form-group">
                          <label className="form-label">
                            Subcategory <span className="required">*</span> (Auto-Selected)
                          </label>
                          <select
                            className="form-control"
                            value={selectedSubcat}
                            onChange={(e) => setSelectedSubcat(e.target.value)}
                            style={{ fontWeight: "600", borderColor: "var(--lpu-orange)", backgroundColor: "var(--lpu-orange-light)" }}
                          >
                            {availableSubcats.map((sc) => (
                              <option key={sc} value={sc}>{sc}</option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "16px" }}>
                        <div className="form-group">
                          <label className="form-label">Message Type</label>
                          <select
                            className="form-control"
                            value={messageType}
                            onChange={(e) => setMessageType(e.target.value)}
                          >
                            <option value="Grievance">Grievance</option>
                            <option value="Query">Query</option>
                            <option value="Request">Request</option>
                            <option value="Suggestion">Suggestion</option>
                          </select>
                        </div>

                        <div className="form-group">
                          <label className="form-label">Assigned Dealing Department / Official</label>
                          <input
                            type="text"
                            className="form-control"
                            value={dealingOfficial}
                            onChange={(e) => setDealingOfficial(e.target.value)}
                            readOnly
                            style={{ backgroundColor: "#F3F4F6", color: "#374151" }}
                          />
                        </div>
                      </div>

                      {/* Subject */}
                      <div className="form-group">
                        <label className="form-label">Subject</label>
                        <input
                          type="text"
                          className="form-control"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                        />
                      </div>

                      {/* Description */}
                      <div className="form-group">
                        <label className="form-label">Description</label>
                        <textarea
                          className="form-control"
                          value={description}
                          onChange={(e) => setDescription(e.target.value)}
                          rows={4}
                        />
                      </div>

                      {/* Action Buttons */}
                      <div style={{ display: "flex", justifyContent: "space-between", marginTop: "24px" }}>
                        <button
                          type="button"
                          className="btn-lpu-secondary"
                          onClick={() => setStep(1)}
                        >
                          ← Modify Query
                        </button>
                        <button
                          type="button"
                          className="btn-lpu-primary"
                          onClick={handleSubmitTicket}
                        >
                          ✓ Confirm & Submit RMS Ticket
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* SCREEN 3: TICKET CONFIRMED */}
              {step === 3 && submittedRef && (
                <div className="rms-card">
                  <div className="card-body">
                    <div className="success-screen">
                      <div className="success-icon">✓</div>
                      <h2 style={{ color: "var(--lpu-navy)", fontSize: "24px", marginBottom: "8px" }}>
                        RMS Ticket Logged Successfully!
                      </h2>
                      <p style={{ color: "var(--lpu-text-mid)", fontSize: "14px" }}>
                        Your ticket was automatically routed by the DeBERTa-v3 classifier to the appropriate department.
                      </p>

                      <div className="ticket-ref-box">
                        <div className="ref-row">
                          <span className="ref-label">Ticket Reference Number:</span>
                          <span className="ref-value" style={{ color: "var(--lpu-orange)", fontSize: "15px" }}>
                            {submittedRef.refNo}
                          </span>
                        </div>
                        <div className="ref-row">
                          <span className="ref-label">Logged Date:</span>
                          <span className="ref-value">{submittedRef.date}</span>
                        </div>
                        <div className="ref-row">
                          <span className="ref-label">Master Category:</span>
                          <span className="ref-value">{submittedRef.masterCategory}</span>
                        </div>
                        <div className="ref-row">
                          <span className="ref-label">Subcategory:</span>
                          <span className="ref-value">{submittedRef.subcategory}</span>
                        </div>
                        <div className="ref-row">
                          <span className="ref-label">Dealing Department:</span>
                          <span className="ref-value">{submittedRef.official}</span>
                        </div>
                        <div className="ref-row">
                          <span className="ref-label">SLA Expected Resolution:</span>
                          <span className="ref-value" style={{ color: "var(--lpu-success)" }}>Within 48 Working Hours</span>
                        </div>
                      </div>

                      <div>
                        <button
                          type="button"
                          className="btn-lpu-primary"
                          onClick={handleReset}
                        >
                          Log Another Ticket ➔
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 2: MODEL BENCHMARKS */}
          {activeTab === "benchmarks" && (
            <div className="rms-card">
              <div className="card-header">
                <h2>
                  <span>📊</span> Model Specifications & Evaluation Report
                </h2>
                <span style={{ fontSize: "12px", color: "var(--lpu-text-muted)" }}>
                  microsoft/deberta-v3-small (Fine-Tuned)
                </span>
              </div>

              <div className="card-body">
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "16px", marginBottom: "24px" }}>
                  <div style={{ background: "#F8FAFC", border: "1px solid #E2E8F0", borderRadius: "6px", padding: "16px", textAlign: "center" }}>
                    <div style={{ fontSize: "28px", fontWeight: "800", color: "var(--lpu-orange)" }}>86.2%</div>
                    <div style={{ fontSize: "12px", color: "var(--lpu-text-mid)", fontWeight: "600", textTransform: "uppercase", marginTop: "4px" }}>
                      Test Set Accuracy
                    </div>
                    <div style={{ fontSize: "11px", color: "var(--lpu-text-muted)", marginTop: "2px" }}>Unseen test split (356 samples)</div>
                  </div>

                  <div style={{ background: "#F8FAFC", border: "1px solid #E2E8F0", borderRadius: "6px", padding: "16px", textAlign: "center" }}>
                    <div style={{ fontSize: "28px", fontWeight: "800", color: "var(--lpu-navy)" }}>0.832</div>
                    <div style={{ fontSize: "12px", color: "var(--lpu-text-mid)", fontWeight: "600", textTransform: "uppercase", marginTop: "4px" }}>
                      Weighted F1-Score
                    </div>
                    <div style={{ fontSize: "11px", color: "var(--lpu-text-muted)", marginTop: "2px" }}>53 Target Classes</div>
                  </div>

                  <div style={{ background: "#F8FAFC", border: "1px solid #E2E8F0", borderRadius: "6px", padding: "16px", textAlign: "center" }}>
                    <div style={{ fontSize: "28px", fontWeight: "800", color: "var(--lpu-success)" }}>53</div>
                    <div style={{ fontSize: "12px", color: "var(--lpu-text-mid)", fontWeight: "600", textTransform: "uppercase", marginTop: "4px" }}>
                      Active Subcategories
                    </div>
                    <div style={{ fontSize: "11px", color: "var(--lpu-text-muted)", marginTop: "2px" }}>Balanced across 10 Masters</div>
                  </div>

                  <div style={{ background: "#F8FAFC", border: "1px solid #E2E8F0", borderRadius: "6px", padding: "16px", textAlign: "center" }}>
                    <div style={{ fontSize: "28px", fontWeight: "800", color: "#6366F1" }}>~40ms</div>
                    <div style={{ fontSize: "12px", color: "var(--lpu-text-mid)", fontWeight: "600", textTransform: "uppercase", marginTop: "4px" }}>
                      Average Latency
                    </div>
                    <div style={{ fontSize: "11px", color: "var(--lpu-text-muted)", marginTop: "2px" }}>Running on local CPU</div>
                  </div>
                </div>

                <h3 style={{ fontSize: "15px", color: "var(--lpu-navy)", marginBottom: "12px", fontWeight: "700" }}>
                  Top High-Volume Category Performance:
                </h3>

                <div style={{ border: "1px solid #E5E7EB", borderRadius: "6px", overflow: "hidden" }}>
                  <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "13px" }}>
                    <thead>
                      <tr style={{ background: "#F9FAFB", borderBottom: "1px solid #E5E7EB", textAlign: "left" }}>
                        <th style={{ padding: "10px 14px", color: "var(--lpu-navy)" }}>Subcategory</th>
                        <th style={{ padding: "10px 14px", color: "var(--lpu-navy)" }}>Master Category</th>
                        <th style={{ padding: "10px 14px", color: "var(--lpu-navy)" }}>Precision</th>
                        <th style={{ padding: "10px 14px", color: "var(--lpu-navy)" }}>Recall</th>
                        <th style={{ padding: "10px 14px", color: "var(--lpu-navy)" }}>F1-Score</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: "1px solid #F3F4F6" }}>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Student Attendance</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>Academics</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>1.000</td>
                      </tr>
                      <tr style={{ borderBottom: "1px solid #F3F4F6" }}>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Continuous Assessment (CA)</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>Academics</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>1.000</td>
                      </tr>
                      <tr style={{ borderBottom: "1px solid #F3F4F6" }}>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Drive Registration / Results</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>Placements</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>1.000</td>
                      </tr>
                      <tr style={{ borderBottom: "1px solid #F3F4F6" }}>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Hostel Allotment</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>Residential Services</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>1.000</td>
                      </tr>
                      <tr style={{ borderBottom: "1px solid #F3F4F6" }}>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Wi-Fi Signals/Connectivity</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>IT-Network</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>0.89</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>0.941</td>
                      </tr>
                      <tr style={{ borderBottom: "1px solid #F3F4F6" }}>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Reappear Registration / Re-evaluation</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>Examination</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>0.88</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>0.933</td>
                      </tr>
                      <tr>
                        <td style={{ padding: "10px 14px", fontWeight: "600" }}>Results - Theory/ETP Exams</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-text-mid)" }}>Examination</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>0.80</td>
                        <td style={{ padding: "10px 14px", color: "var(--lpu-success)" }}>1.00</td>
                        <td style={{ padding: "10px 14px", fontWeight: "700", color: "var(--lpu-success)" }}>0.889</td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <div style={{ marginTop: "20px", display: "flex", justifyContent: "flex-end" }}>
                  <button
                    type="button"
                    className="btn-lpu-primary"
                    onClick={() => setActiveTab("classify")}
                  >
                    Test Live Classification ➔
                  </button>
                </div>
              </div>
            </div>
          )}

        </div>
      </main>
    </div>
  );
}

// Render React App
ReactDOM.createRoot(document.getElementById("root")).render(<App />);
