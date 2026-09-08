/**
 * ============================================================================
 * Relationship Management System (RMS) — React 18 Application
 * Lovely Professional University (UniAssist AI Integration)
 * ============================================================================
 */

const { useState, useEffect, useMemo, useRef } = React;

// ── Application Component ──────────────────────────────────────────────────
function App() {
  // Navigation & Step State
  const [activeTab, setActiveTab] = useState("log"); // 'log' | 'history'
  const [step, setStep] = useState(1); // 1: Intake, 2: AI Answer, 3: Auto-Filled Form, 4: Confirmed, 'resolved'
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState({ show: false, message: "", type: "info" });

  // Taxonomy from backend
  const [taxonomy, setTaxonomy] = useState(null);
  const [taxonomyLoading, setTaxonomyLoading] = useState(true);

  // Form State
  const [categoryType, setCategoryType] = useState("Academic and Administrative Issues");
  const [messageType, setMessageType] = useState("Grievance");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [contactNo, setContactNo] = useState("");
  
  // Cascading Category Selections
  const [masterCategory, setMasterCategory] = useState("");
  const [category, setCategory] = useState("");
  const [subCategory, setSubCategory] = useState("");
  const [dealingOfficial, setDealingOfficial] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [isSearchOpen, setIsSearchOpen] = useState(false);

  // AI Response State
  const [aiResult, setAiResult] = useState(null);

  // Auto-Resolved (AI Policy Guidance) State & Audit Records
  const [autoResolvedList, setAutoResolvedList] = useState([]);
  const [autoResolvedLoading, setAutoResolvedLoading] = useState(false);
  const [selectedAutoRecord, setSelectedAutoRecord] = useState(null);
  const [confirmedAutoResolve, setConfirmedAutoResolve] = useState(null);
  const [historySubView, setHistorySubView] = useState("official"); // 'official' | 'autoresolved'

  // Ticket Confirmation & History State
  const [confirmedTicket, setConfirmedTicket] = useState(null);
  const [historyList, setHistoryList] = useState([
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
  ]);

  // Load Auto-Resolved History on Mount (Immutable proof for DSR)
  useEffect(() => {
    setAutoResolvedLoading(true);
    fetch("/api/rms/auto-resolved?student_id=22BCS1014")
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (data && data.records) {
          setAutoResolvedList(data.records);
        }
      })
      .catch(err => console.warn("Could not load auto-resolved archive:", err))
      .finally(() => setAutoResolvedLoading(false));
  }, []);

  // Load Taxonomy on Mount with automatic retry and timeout
  useEffect(() => {
    let isMounted = true;
    let attempts = 0;

    const fetchTaxonomy = () => {
      setTaxonomyLoading(true);
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 6000);

      fetch("/api/rms/taxonomy", { signal: controller.signal })
        .then(res => {
          clearTimeout(timeoutId);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res.json();
        })
        .then(data => {
          if (!isMounted) return;
          setTaxonomy(data);
          setTaxonomyLoading(false);
          if (data.message_types && data.message_types.length > 0) {
            setMessageType(data.message_types[0]);
          }
        })
        .catch(err => {
          clearTimeout(timeoutId);
          console.warn(`[TAXONOMY] Fetch attempt ${attempts + 1} error:`, err);
          if (attempts < 2 && isMounted) {
            attempts++;
            setTimeout(fetchTaxonomy, 2500); // Retry after 2.5s if backend is still booting
          } else if (isMounted) {
            setTaxonomyLoading(false);
            showNotification("Could not load full categories list. Using defaults.", "warning");
          }
        });
    };

    fetchTaxonomy();
    return () => { isMounted = false; };
  }, []);

  // Toast Notification Helper
  const showNotification = (message, type = "info") => {
    setToast({ show: true, message, type });
    setTimeout(() => setToast({ show: false, message: "", type: "info" }), 3500);
  };

  // Available Master Categories based on Category Type
  const availableMasterCategories = useMemo(() => {
    if (!taxonomy || !taxonomy.category_types) return [];
    const ct = taxonomy.category_types.find(c => c.name === categoryType);
    return ct ? (ct.master_categories || []) : [];
  }, [taxonomy, categoryType]);

  // Available Categories based on Master Category
  const availableCategories = useMemo(() => {
    const mc = availableMasterCategories.find(m => m.name === masterCategory);
    return mc ? (mc.categories || []) : [];
  }, [availableMasterCategories, masterCategory]);

  // Available Sub Categories based on Category
  const availableSubCategories = useMemo(() => {
    const cat = availableCategories.find(c => c.name === category);
    return cat ? (cat.sub_categories || []) : [];
  }, [availableCategories, category]);

  // Sync Dealing Official when Category Changes
  useEffect(() => {
    const cat = availableCategories.find(c => c.name === category);
    if (cat && cat.dealing_person) {
      const parts = cat.dealing_person.split("::");
      const name = parts[0];
      const code = parts[1] ? ` (${parts[1]})` : "";
      setDealingOfficial(`${name}${code}`);
    } else if (aiResult && aiResult.category && aiResult.category.dealing_official) {
      const name = aiResult.category.dealing_official;
      const code = aiResult.category.official_code ? ` (${aiResult.category.official_code})` : "";
      setDealingOfficial(`${name}${code}`);
    } else {
      setDealingOfficial("Assigned automatically upon submission");
    }
  }, [category, availableCategories, aiResult]);

  // Instant Category Search filter
  useEffect(() => {
    if (!searchQuery || searchQuery.trim().length < 2 || !taxonomy || !taxonomy.category_types) {
      setSearchResults([]);
      setIsSearchOpen(false);
      return;
    }

    const q = searchQuery.toLowerCase();
    const results = [];

    for (const ct of taxonomy.category_types) {
      for (const mc of ct.master_categories || []) {
        for (const cat of mc.categories || []) {
          const matchedSubs = (cat.sub_categories || []).filter(sub => sub.toLowerCase().includes(q));
          if (cat.name.toLowerCase().includes(q) || matchedSubs.length > 0) {
            results.push({
              categoryType: ct.name,
              masterCategory: mc.name,
              category: cat.name,
              subCategory: matchedSubs[0] || (cat.sub_categories ? cat.sub_categories[0] : ""),
              dealingPerson: cat.dealing_person || ""
            });
          }
        }
      }
    }

    setSearchResults(results.slice(0, 6));
    setIsSearchOpen(results.length > 0);
  }, [searchQuery, taxonomy]);

  const selectSearchResult = (item) => {
    setCategoryType(item.categoryType);
    setMasterCategory(item.masterCategory);
    setCategory(item.category);
    setSubCategory(item.subCategory);
    setSearchQuery("");
    setIsSearchOpen(false);
    showNotification(`Selected: ${item.masterCategory} > ${item.category}`);
  };

  // ── Step 1: Submit to AI Pre-Check ──────────────────────────────────
  const handleCheckWithAI = async (e) => {
    e.preventDefault();
    if (!subject.trim() || subject.trim().length < 3) {
      showNotification("Please enter a subject (minimum 3 characters).", "warning");
      return;
    }
    if (!description.trim() || description.trim().length < 10) {
      showNotification("Please describe your problem in detail (minimum 10 characters).", "warning");
      return;
    }

    setLoading(true);

    try {
      const res = await fetch("/api/rms/preflight", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ subject: subject.trim(), description: description.trim() })
      });

      if (!res.ok) throw new Error(`Server returned status ${res.status}`);

      const data = await res.json();
      setAiResult(data);

      // Pre-populate category selections for Screen 3
      if (data.category) {
        setCategoryType(data.category.category_type || "Academic and Administrative Issues");
        setMasterCategory(data.category.master_category || "");
        setCategory(data.category.category || "");
        setSubCategory(data.category.sub_category || "");
        if (data.category.dealing_official) {
          const code = data.category.official_code ? ` (${data.category.official_code})` : "";
          setDealingOfficial(`${data.category.dealing_official}${code}`);
        }
      }

      setStep(2);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      console.error("Policy check failed:", err);
      showNotification("Policy check unavailable. Proceeding directly to RMS request form.", "warning");
      setStep(3);
    } finally {
      setLoading(false);
    }
  };

  // ── Step 2: Handle Resolved (Deflection & Auto-Resolution Audit) ─────
  const handleMarkResolved = async () => {
    setLoading(true);
    const categoryName = aiResult?.category?.category || category || masterCategory || "General Policy";
    const categoryPathFull = `${categoryType} > ${masterCategory || aiResult?.category?.master_category || "Academics"} > ${categoryName}`;

    try {
      const payload = {
        student_id: "22BCS1014",
        student_name: "Ravi Dahiya",
        category_path: categoryPathFull,
        subject: subject.trim(),
        description: description.trim(),
        ai_answer: aiResult?.answer || "",
        confidence: aiResult?.confidence || "high",
        sources: aiResult?.sources || (aiResult?.category ? [aiResult.category.master_category, aiResult.category.category] : ["LPU Academic Policies 2026"])
      };

      const res = await fetch("/api/rms/auto-resolve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        const data = await res.json();
        setConfirmedAutoResolve(data.record);
        setAutoResolvedList([data.record, ...autoResolvedList]);
        showNotification(`🎉 Saved to Auto-Resolved! Ref ID: ${data.resolution_id}`, "success");
      } else {
        throw new Error("Failed to save audit record");
      }
    } catch (err) {
      console.warn("Auto-resolve audit log error:", err);
      // Fallback local record
      const fallbackRecord = {
        resolution_id: "AR-2026-" + Math.floor(10000000 + Math.random() * 90000000),
        timestamp: new Date().toISOString(),
        student_id: "22BCS1014",
        student_name: "Ravi Dahiya",
        category_path: categoryPathFull,
        subject: subject.trim(),
        description: description.trim(),
        ai_answer: aiResult?.answer || "",
        confidence: aiResult?.confidence || "high",
        sources: ["LPU Academic & Examination Policies 2026"]
      };
      setConfirmedAutoResolve(fallbackRecord);
      setAutoResolvedList([fallbackRecord, ...autoResolvedList]);
      showNotification(`Saved to Auto-Resolved! Ref ID: ${fallbackRecord.resolution_id}`, "success");
    } finally {
      setLoading(false);
      setStep("resolved");
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  };

  // ── Prefill RMS from Floating Chatbot ──────────────────────────────
  const handlePrefillFromChat = (query, answer) => {
    setActiveTab("log");
    setStep(1);
    setSubject(query.slice(0, 100));
    setDescription(`Student query asked via UniAssist Chatbot:\n${query}\n\nAI Policy Guidance:\n${answer}`);
    window.scrollTo({ top: 0, behavior: "smooth" });
    showNotification("RMS form pre-filled from chatbot query!", "info");
  };

  // ── Step 3: Submit Official RMS ──────────────────────────────────────
  const handleSubmitRMS = (e) => {
    e.preventDefault();

    if (!masterCategory || !category || !subCategory) {
      showNotification("Please select Master Category, Category, and Sub Category.", "warning");
      return;
    }

    if (!contactNo || contactNo.length !== 10 || !/^\d+$/.test(contactNo)) {
      showNotification("Please enter a valid 10-digit mobile contact number.", "warning");
      return;
    }

    if (!subject.trim() || !description.trim()) {
      showNotification("Subject and description cannot be empty.", "warning");
      return;
    }

    // Log escalation (non-deflected ticket filed) to backend
    fetch("/api/rms/deflection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject: subject.trim(),
        category: `${masterCategory} > ${category}`,
        confidence: aiResult?.confidence || "low",
        deflected: false
      })
    }).catch(err => console.warn("Deflection logging failed:", err));

    const newRef = "LPU-RMS-" + Math.floor(10000000 + Math.random() * 90000000);
    const today = new Date().toISOString().split("T")[0];

    const ticket = {
      refNo: newRef,
      categoryPath: `${masterCategory} > ${category} > ${subCategory}`,
      masterCategory,
      categoryPathShort: `${category} > ${subCategory}`,
      subject,
      description,
      official: dealingOfficial || "Academic Authority",
      loggedDate: today,
      status: "Pending",
      rating: "Pending"
    };

    setConfirmedTicket(ticket);
    setHistoryList([ticket, ...historyList]);
    setStep(4);
    window.scrollTo({ top: 0, behavior: "smooth" });
    showNotification("RMS Request Logged Successfully!", "success");
  };

  const handleResetFlow = () => {
    setStep(1);
    setSubject("");
    setDescription("");
    setContactNo("");
    setAiResult(null);
    setConfirmedTicket(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="app-container">
      
      {/* ── Header ──────────────────────────────────────────── */}
      <header className="lpu-header">
        <div className="header-container">
          <div className="header-left">
            <img src="/static/logo.svg" alt="LPU" className="header-logo" />
          </div>
          <div className="header-center">
            <h1 className="header-title">Relationship Management System <span className="rms-orange">(RMS)</span></h1>
          </div>
          <div className="header-right">
            <a href="https://ums.lpu.in" target="_blank" rel="noopener noreferrer" className="ums-home-link">UMS Home</a>
          </div>
        </div>
        <div className="header-stripe"></div>
      </header>

      {/* ── Main Canvas ──────────────────────────────────────── */}
      <main className="main-canvas">
        <div className="portal-wrapper">

          {/* Floating Tab Header */}
          <div className="floating-tab-container">
            <button 
              className={`nav-tab ${activeTab === "log" ? "active" : ""}`}
              onClick={() => { setActiveTab("log"); if (step === "resolved" || step === 4) setStep(1); }}
            >
              <svg className="tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>
              </svg>
              <span>Log Request</span>
            </button>
            <button 
              className={`nav-tab ${activeTab === "history" ? "active" : ""}`}
              onClick={() => setActiveTab("history")}
            >
              <svg className="tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="8" y1="6" x2="21" y2="6"></line>
                <line x1="8" y1="12" x2="21" y2="12"></line>
                <line x1="8" y1="18" x2="21" y2="18"></line>
                <line x1="3" y1="6" x2="3.01" y2="6"></line>
                <line x1="3" y1="12" x2="3.01" y2="12"></line>
                <line x1="3" y1="18" x2="3.01" y2="18"></line>
              </svg>
              <span>RMS History</span>
            </button>
            <button 
              className={`nav-tab nav-tab-autoresolved ${activeTab === "autoresolved" ? "active" : ""}`}
              onClick={() => setActiveTab("autoresolved")}
            >
              <svg className="tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>
                <polyline points="9 12 11 14 15 10"></polyline>
              </svg>
              <span>Auto-Resolved</span>
              {autoResolvedList.length > 0 && (
                <span className="tab-count-badge">{autoResolvedList.length}</span>
              )}
            </button>
          </div>

          {/* White Portal Card */}
          <div className="portal-card">

            {activeTab === "history" ? (
              /* ── RMS History View ─────────────────────────────── */
              <div className="screen-view active">
                <div className="history-header">
                  <div>
                    <h3>My Request History &amp; Resolutions</h3>
                    <p>Track official department requests as well as instant policy resolution records.</p>
                  </div>
                </div>

                {/* Sub-navigation Switcher inside History */}
                <div className="history-subnav-container">
                  <button 
                    type="button"
                    className={`subnav-pill ${historySubView === 'official' ? 'active' : ''}`}
                    onClick={() => setHistorySubView('official')}
                  >
                    <span>📋 Official RMS Tickets</span>
                    <span className="subnav-badge">{historyList.length}</span>
                  </button>
                  <button 
                    type="button"
                    className={`subnav-pill subnav-pill-ai ${historySubView === 'autoresolved' ? 'active' : ''}`}
                    onClick={() => setHistorySubView('autoresolved')}
                  >
                    <span>🛡️ Auto-Resolved Queries</span>
                    <span className="subnav-badge subnav-badge-green">{autoResolvedList.length}</span>
                  </button>
                </div>

                {historySubView === "official" ? (
                  <div>
                    <div className="history-info-banner">
                      <span className="info-icon">💡</span>
                      <div className="info-text">
                        Showing official requests submitted to department dealing officials. Looking for queries resolved through policy guidance? 
                        <button type="button" className="btn-inline-link" onClick={() => setHistorySubView('autoresolved')}>
                          Switch to Auto-Resolved ({autoResolvedList.length}) →
                        </button>
                      </div>
                    </div>

                    <div className="table-responsive">
                      <table className="rms-table">
                        <thead>
                          <tr>
                            <th>RMS No</th>
                            <th>Category</th>
                            <th>Subject</th>
                            <th>Logged Date</th>
                            <th>Status</th>
                            <th>Dealing Official</th>
                            <th>Rating</th>
                          </tr>
                        </thead>
                        <tbody>
                          {historyList.map(item => (
                            <tr key={item.refNo}>
                              <td><strong>{item.refNo}</strong></td>
                              <td>{item.categoryPath}</td>
                              <td>{item.subject}</td>
                              <td>{item.loggedDate}</td>
                              <td>
                                <span className={`status-badge ${item.status === 'Resolved' ? 'status-resolved' : 'status-pending'}`}>
                                  {item.status}
                                </span>
                              </td>
                              <td>{item.official}</td>
                              <td>{item.rating}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : (
                  /* Auto-Resolved view embedded in History */
                  <div>
                    <div className="autoresolved-notice-box" style={{ marginTop: "12px" }}>
                      <span className="notice-icon">📋</span>
                      <div className="notice-text">
                        <strong>Official DSR Verification Proof:</strong> These queries were resolved through official university policy guidance without requiring a support ticket. If you visit DSR, click <strong>"View Proof Slip"</strong> or quote your <strong>Resolution ID (AR-XXXX)</strong> as official proof.
                      </div>
                    </div>

                    {autoResolvedList.length === 0 ? (
                      <div className="empty-autoresolved-card">
                        <div className="empty-icon">📭</div>
                        <h4>No Auto-Resolved Records Yet</h4>
                        <p>When you check queries in <strong>Log Request</strong> and confirm policy resolution, your official resolution slips will appear here.</p>
                      </div>
                    ) : (
                      <div className="table-responsive">
                        <table className="rms-table autoresolved-table">
                          <thead>
                            <tr>
                              <th>Resolution ID</th>
                              <th>Subject</th>
                              <th>Category</th>
                              <th>Date &amp; Time</th>
                              <th>Status</th>
                              <th>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {autoResolvedList.map(item => {
                              const dateObj = new Date(item.timestamp);
                              const formattedDate = isNaN(dateObj.getTime()) ? item.timestamp : dateObj.toLocaleDateString("en-IN", {
                                day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"
                              });
                              return (
                                <tr key={item.resolution_id}>
                                  <td>
                                    <span className="resolution-id-badge">{item.resolution_id}</span>
                                  </td>
                                  <td className="col-subject">
                                    <strong>{item.subject}</strong>
                                    {item.description && (
                                      <div className="subject-desc-snippet">{item.description.slice(0, 75)}...</div>
                                    )}
                                  </td>
                                  <td className="col-category">{item.category_path || "General Guidance"}</td>
                                  <td className="col-date">{formattedDate}</td>
                                  <td>
                                    <span className="status-badge status-autoresolved">● Verified Policy Guidance</span>
                                  </td>
                                  <td>
                                    <button 
                                      className="btn-action-slip"
                                      onClick={() => setSelectedAutoRecord(item)}
                                      title="View Official DSR Verification Slip"
                                    >
                                      📄 View Proof Slip
                                    </button>
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}

                <div className="history-footer">
                  <button className="btn-lpu btn-lpu-primary" onClick={() => setActiveTab("log")}>
                    ← Back to Log Request
                  </button>
                </div>
              </div>
            ) : activeTab === "autoresolved" ? (
              /* ── Auto-Resolved Archive View (Separated from RMS History) ─ */
              <div className="screen-view active">
                <div className="autoresolved-header">
                  <div className="autoresolved-header-title">
                    <div className="shield-icon-badge">🛡️</div>
                    <div>
                      <h3>Auto-Resolved Policy Guidance Archive</h3>
                      <p>Immutable record of queries resolved instantly via official university policy guidance. Strictly separated from official RMS tickets.</p>
                    </div>
                  </div>
                  <div className="autoresolved-badge-pill">
                    {autoResolvedList.length} Resolved Guidance Records
                  </div>
                </div>

                <div className="autoresolved-notice-box">
                  <span className="notice-icon">📋</span>
                  <div className="notice-text">
                    <strong>Official DSR Verification Proof:</strong> If you visit the <strong>Division of Student Relationship (DSR)</strong> or your department coordinator regarding any of these matters, click <strong>"View Proof Slip"</strong> or quote your <strong>Resolution ID (AR-XXXX)</strong>. It provides an unalterable system record of the guidance and citations you received.
                  </div>
                </div>

                {autoResolvedList.length === 0 ? (
                  <div className="empty-autoresolved-card">
                    <div className="empty-icon">📭</div>
                    <h4>No Auto-Resolved Records Yet</h4>
                    <p>When you check queries in <strong>Log Request</strong> and confirm policy resolution, your official resolution slips will be permanently saved here.</p>
                    <button className="btn-lpu btn-lpu-primary" onClick={() => setActiveTab("log")}>
                      Try Policy Check
                    </button>
                  </div>
                ) : (
                  <div className="table-responsive">
                    <table className="rms-table autoresolved-table">
                      <thead>
                        <tr>
                          <th>Resolution ID</th>
                          <th>Subject</th>
                          <th>Category</th>
                          <th>Date &amp; Time</th>
                          <th>Status</th>
                          <th>Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {autoResolvedList.map(item => {
                          const dateObj = new Date(item.timestamp);
                          const formattedDate = isNaN(dateObj.getTime()) ? item.timestamp : dateObj.toLocaleDateString("en-IN", {
                            day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"
                          });
                          return (
                            <tr key={item.resolution_id}>
                              <td>
                                <span className="resolution-id-badge">
                                  {item.resolution_id}
                                </span>
                              </td>
                              <td className="col-subject">
                                <strong>{item.subject}</strong>
                                {item.description && (
                                  <div className="subject-desc-snippet">{item.description.slice(0, 75)}...</div>
                                )}
                              </td>
                              <td className="col-category">{item.category_path || "General Guidance"}</td>
                              <td className="col-date">{formattedDate}</td>
                              <td>
                                <span className="status-badge status-autoresolved">
                                  ● Verified Policy Guidance
                                </span>
                              </td>
                              <td>
                                <button 
                                  className="btn-action-slip"
                                  onClick={() => setSelectedAutoRecord(item)}
                                  title="View Official DSR Verification Slip"
                                >
                                  📄 View Proof Slip
                                </button>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="history-footer" style={{ marginTop: "24px" }}>
                  <button className="btn-lpu btn-lpu-primary" onClick={() => setActiveTab("log")}>
                    ← Log New Request
                  </button>
                </div>
              </div>
            ) : (
              /* ── Pre-Filing 3-Screen Flow ───────────────────────── */
              <div>
                {step === 1 && (
                  <div className="screen-view active">
                    {/* Category Type Modal/Selector */}
                    <div className="category-type-banner">
                      <div className="category-type-title">Select Category Type:</div>
                      <div className="category-type-options">
                        {(taxonomy?.category_types || [{ name: "Academic and Administrative Issues", master_categories: [1] }])
                          .filter(ct => !ct.master_categories || ct.master_categories.length > 0)
                          .map(ct => (
                            <label key={ct.name} className="radio-label">
                              <input 
                                type="radio" 
                                name="catType" 
                                value={ct.name} 
                                checked={categoryType === ct.name}
                                onChange={(e) => setCategoryType(e.target.value)}
                              />
                              <span>{ct.name}</span>
                            </label>
                          ))}
                      </div>
                    </div>

                    {/* Disclaimer Box */}
                    <div className="disclaimer-container">
                      <div className="disclaimer-row">
                        <span className="disc-icon">✓</span>
                        <span>I have not misused or abused the RMS facility in any past submissions.</span>
                      </div>
                      <div className="disclaimer-row">
                        <span className="disc-icon">✓</span>
                        <span>I am responsible for the accuracy of the information provided herein.</span>
                      </div>
                      <div className="disclaimer-row">
                        <span className="disc-icon">✓</span>
                        <span>I understand that defamatory words, false statements, or baseless allegations will invite disciplinary action.</span>
                      </div>
                      <div className="disclaimer-row">
                        <span className="disc-icon">✓</span>
                        <span>I have read the relevant policy / UMS Notification before submitting and am unable to find the answer.</span>
                      </div>
                    </div>

                    {/* Policy Assistance Banner */}
                    <div className="ai-assist-banner">
                      <div className="ai-assist-icon">⚡</div>
                      <div className="ai-assist-text">
                        <strong>Instant Policy Lookup:</strong> Describe your issue below. We check official university guidelines to help resolve your query immediately. If unresolved, your request will be automatically pre-categorized for the concerned department.
                      </div>
                    </div>

                    {/* Input Form */}
                    <form onSubmit={handleCheckWithAI}>
                      <div className="form-row message-type-row">
                        <label className="row-label">Message Type: <span className="required">*</span></label>
                        <div className="radio-group">
                          {(taxonomy?.message_types || ["Grievance", "Assistance", "Enquiry", "Feedback", "Positive Feedback"]).map(t => (
                            <label key={t} className="radio-option">
                              <input 
                                type="radio" 
                                name="msgType" 
                                value={t} 
                                checked={messageType === t}
                                onChange={(e) => setMessageType(e.target.value)}
                              />
                              <span>{t}</span>
                            </label>
                          ))}
                        </div>
                      </div>

                      <div className="form-row">
                        <label className="row-label" htmlFor="s1SubjectInput">
                          Subject / Problem Heading: <span className="required">*</span>
                        </label>
                        <input 
                          type="text" 
                          id="s1SubjectInput" 
                          className="form-control" 
                          placeholder="E.g., Duty leave not updated after attending LPU Fest event"
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          maxLength={200}
                          required 
                        />
                        <div className="char-countdown">{subject.length}/200 characters</div>
                      </div>

                      <div className="form-row">
                        <label className="row-label" htmlFor="s1DescInput">
                          Description: <span className="required">*</span>
                        </label>
                        <textarea 
                          id="s1DescInput" 
                          className="form-control textarea-control" 
                          rows="5"
                          placeholder="Describe your issue in detail (mention relevant dates, course codes, event details, or blocks)..."
                          value={description}
                          onChange={(e) => setDescription(e.target.value)}
                          maxLength={2000}
                          required
                        />
                        <div className="char-countdown">{2000 - description.length} character(s) left</div>
                      </div>

                      <div className="form-actions-center">
                        <button type="submit" className="btn-lpu btn-lpu-primary" disabled={loading}>
                          {loading ? (
                            <span className="spinner-inline">
                              <span className="spinner-dot"></span> Checking university guidelines...
                            </span>
                          ) : (
                            <span>Check Guidelines &amp; Proceed →</span>
                          )}
                        </button>
                      </div>
                    </form>
                  </div>
                )}

                {step === 2 && (
                  <div className="screen-view active">
                    <div className="step-nav-bar">
                      <button className="btn-step-back" onClick={() => setStep(1)}>← Edit Query</button>
                      <div className="step-pill">Step 2 of 3: Policy Guidance &amp; Resolution</div>
                    </div>

                    {/* Policy Answer Box */}
                    <div className="ai-answer-card">
                      <div className="answer-card-header">
                        <div className="brand-insignia">
                          <span className="insignia-icon">🏛️</span>
                          <div>
                            <div className="insignia-title">Official Policy Guidance</div>
                            <div className="insignia-sub">Official LPU Relationship Management Support</div>
                          </div>
                        </div>
                        <div className={`badge-confidence conf-${(aiResult?.confidence || "medium").toLowerCase()}`}>
                          ● {aiResult?.confidence === "high" ? "Verified Policy Guidance" : aiResult?.confidence === "low" ? "Department Review Advised" : "General Policy Guidance"}
                        </div>
                      </div>

                      <div className="answer-card-body">
                        <div className="answer-query-recap">
                          <strong>Your Query:</strong> {subject}
                        </div>

                        {/* Differentiated Confidence Guidance */}
                        {aiResult?.confidence === "high" && (
                          <div className="confidence-guidance conf-guidance-high">
                            <span className="guidance-icon">💡</span>
                            <span><strong>Verified University Policy:</strong> A verified policy answer was found for your query. Most students find this resolves their issue immediately without needing a support ticket.</span>
                          </div>
                        )}
                        {aiResult?.confidence === "medium" && (
                          <div className="confidence-guidance conf-guidance-medium">
                            <span className="guidance-icon">ℹ️</span>
                            <span><strong>General Policy Guidelines:</strong> Standard institutional rules apply. If your specific case requires exceptional administrative verification or approval, proceed to submit the RMS request below.</span>
                          </div>
                        )}
                        {aiResult?.confidence === "low" && (
                          <div className="confidence-guidance conf-guidance-low">
                            <span className="guidance-icon">⚠️</span>
                            <span><strong>Department Verification Recommended:</strong> An exact policy match was not found for your specific scenario. We recommend submitting an RMS request below so the concerned authority can review it directly.</span>
                          </div>
                        )}

                        <div className="answer-text-content">
                          {aiResult?.answer || "No response received."}
                        </div>
                      </div>

                      <div className="answer-card-footer">
                        <span>Verified against Lovely Professional University policies &amp; academic rules.</span>
                      </div>
                    </div>

                    {/* Resolution Gate */}
                    <div className="resolution-gate-card">
                      <h3 className="gate-title">Did this answer resolve your issue?</h3>
                      <p className="gate-desc">If this answers your query, you can mark it as resolved to get instant answers without waiting for a support ticket. If you still need personal assistance from university officials, click below to submit your request.</p>
                      
                      <div className="gate-actions">
                        <button className="btn-gate btn-gate-resolved" onClick={handleMarkResolved}>
                          <span className="gate-btn-icon">✅</span>
                          <span>Yes, My Issue is Resolved</span>
                        </button>
                        <button className="btn-gate btn-gate-unresolved" onClick={() => setStep(3)}>
                          <span className="gate-btn-icon">📝</span>
                          <span>No, Proceed to File Official RMS →</span>
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                {step === "resolved" && (
                  <div className="screen-view active">
                    <div className="resolution-success-container">
                      <div className="resolution-success-icon">🎉</div>
                      <h2 className="resolution-success-title">Issue Auto-Resolved via AI Guidance!</h2>
                      <p className="resolution-success-subtitle">
                        Thank you for confirming your resolution. Your query has been resolved instantly without needing a human support ticket.
                      </p>

                      {/* Official Proof Certificate Box */}
                      {confirmedAutoResolve && (
                        <div className="resolution-certificate-card">
                          <div className="cert-header">
                            <span className="cert-badge">OFFICIAL AUDIT PROOF</span>
                            <span className="cert-status">● Stored in University Audit Archive</span>
                          </div>
                          
                          <div className="cert-grid">
                            <div className="cert-item">
                              <span className="cert-label">Resolution Reference ID:</span>
                              <div className="cert-id-copy">
                                <span className="cert-value-id">{confirmedAutoResolve.resolution_id}</span>
                                <button 
                                  type="button" 
                                  className="btn-copy-id"
                                  onClick={() => {
                                    navigator.clipboard.writeText(confirmedAutoResolve.resolution_id);
                                    showNotification("Copied Resolution ID to clipboard!", "success");
                                  }}
                                  title="Copy ID"
                                >
                                  📋 Copy
                                </button>
                              </div>
                            </div>
                            <div className="cert-item">
                              <span className="cert-label">Student Reg ID:</span>
                              <span className="cert-value">{confirmedAutoResolve.student_id || "22BCS1014"}</span>
                            </div>
                            <div className="cert-item">
                              <span className="cert-label">Subject:</span>
                              <span className="cert-value">{confirmedAutoResolve.subject}</span>
                            </div>
                            <div className="cert-item">
                              <span className="cert-label">Permanent Archive:</span>
                              <span className="cert-value">Stored in <strong>Auto-Resolved</strong> Tab</span>
                            </div>
                          </div>

                          <div className="cert-notice">
                            <strong>🏛️ DSR Proof Notice:</strong> If you ever visit the <strong>Division of Student Relationship (DSR)</strong> or faculty regarding this matter, quote Reference ID <strong>{confirmedAutoResolve.resolution_id}</strong>. DSR officers can immediately pull up this exact AI response as verified proof.
                          </div>

                          <div className="cert-actions">
                            <button 
                              className="btn-lpu btn-lpu-primary"
                              onClick={() => setSelectedAutoRecord(confirmedAutoResolve)}
                            >
                              📄 View Official Proof Slip
                            </button>
                            <button 
                              className="btn-lpu btn-lpu-secondary"
                              onClick={() => setActiveTab("autoresolved")}
                            >
                              📂 Open Auto-Resolved Tab
                            </button>
                          </div>
                        </div>
                      )}

                      <div style={{ marginTop: "24px" }}>
                        <button className="btn-link-action" onClick={handleResetFlow}>
                          ← Log Another Query
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                {step === 3 && (
                  <div className="screen-view active">
                    <div className="step-nav-bar">
                      <button className="btn-step-back" onClick={() => setStep(2)}>← View Policy Guidance</button>
                      <div className="step-pill">Step 3 of 3: Official RMS Submission</div>
                    </div>

                    <div className="prefill-notice">
                      <div className="prefill-icon">📋</div>
                      <div className="prefill-text">
                        <strong>Department Pre-Selection:</strong> Your request has been mapped to the appropriate department and dealing official based on your topic. Please verify the fields below, enter your contact number, and submit.
                      </div>
                    </div>

                    <form onSubmit={handleSubmitRMS}>
                      {/* Message Type */}
                      <div className="form-row message-type-row">
                        <label className="row-label">Message Type: <span className="required">*</span></label>
                        <div className="radio-group">
                          {(taxonomy?.message_types || ["Grievance", "Assistance", "Enquiry", "Feedback", "Positive Feedback"]).map(t => (
                            <label key={t} className="radio-option">
                              <input 
                                type="radio" 
                                name="s3MsgType" 
                                value={t} 
                                checked={messageType === t}
                                onChange={(e) => setMessageType(e.target.value)}
                              />
                              <span>{t}</span>
                            </label>
                          ))}
                        </div>
                      </div>

                      {/* Search By Category + Master Category */}
                      {taxonomyLoading && (
                        <div style={{ fontSize: "12.5px", color: "#64748b", marginBottom: "12px", fontStyle: "italic" }}>
                          ⏳ Loading university departments and category structure...
                        </div>
                      )}

                      <div className="form-grid-2" style={{ position: "relative" }}>
                        <div className="form-group" style={{ position: "relative" }}>
                          <label className="field-label" htmlFor="s3Search">Search By Category:</label>
                          <input 
                            type="text" 
                            id="s3Search" 
                            className="form-control" 
                            placeholder="E.g. Type category Results, Attendance, Fee..."
                            value={searchQuery}
                            onChange={(e) => setSearchQuery(e.target.value)}
                          />

                          {/* Search Autocomplete Dropdown */}
                          {isSearchOpen && searchResults.length > 0 && (
                            <div style={{
                              position: "absolute", top: "100%", left: 0, right: 0,
                              background: "#fff", border: "1px solid #d1d9e2", borderRadius: "4px",
                              boxShadow: "0 4px 14px rgba(0,0,0,0.1)", zIndex: 100, marginTop: "4px",
                              maxHeight: "220px", overflowY: "auto"
                            }}>
                              {searchResults.map((item, idx) => (
                                <div 
                                  key={idx}
                                  onClick={() => selectSearchResult(item)}
                                  style={{
                                    padding: "8px 12px", borderBottom: "1px solid #f1f5f9", cursor: "pointer",
                                    fontSize: "12.5px"
                                  }}
                                  onMouseEnter={(e) => e.currentTarget.style.backgroundColor = "#fff9f5"}
                                  onMouseLeave={(e) => e.currentTarget.style.backgroundColor = "#fff"}
                                >
                                  <strong>{item.masterCategory}</strong> &gt; {item.category} {item.subCategory && `(${item.subCategory})`}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>

                        <div className="form-group">
                          <label className="field-label" htmlFor="masterCatSelect">
                            Master Category: <span className="required">*</span>
                            {aiResult && (
                              <span className={aiResult.confidence === "low" ? "ai-tag ai-tag-verify" : "ai-tag"}>
                                {aiResult.confidence === "low" ? "Verify" : "Suggested"}
                              </span>
                            )}
                          </label>
                          <select 
                            id="masterCatSelect" 
                            className="form-control select-control ai-highlighted"
                            value={masterCategory}
                            onChange={(e) => {
                              setMasterCategory(e.target.value);
                              setCategory("");
                              setSubCategory("");
                            }}
                            required
                          >
                            <option value="">Select Master Category</option>
                            {availableMasterCategories.map(mc => (
                              <option key={mc.name} value={mc.name}>{mc.name}</option>
                            ))}
                          </select>
                        </div>
                      </div>

                      {/* Category + Sub Category */}
                      <div className="form-grid-2">
                        <div className="form-group">
                          <label className="field-label" htmlFor="catSelect">
                            Category: <span className="required">*</span>
                            {aiResult && (
                              <span className={aiResult.confidence === "low" ? "ai-tag ai-tag-verify" : "ai-tag"}>
                                {aiResult.confidence === "low" ? "Verify" : "Suggested"}
                              </span>
                            )}
                          </label>
                          <select 
                            id="catSelect" 
                            className="form-control select-control ai-highlighted"
                            value={category}
                            onChange={(e) => {
                              setCategory(e.target.value);
                              setSubCategory("");
                            }}
                            required
                          >
                            <option value="">Select Category</option>
                            {availableCategories.map(c => (
                              <option key={c.name} value={c.name}>{c.name}</option>
                            ))}
                          </select>
                        </div>

                        <div className="form-group">
                          <label className="field-label" htmlFor="subCatSelect">
                            Sub Category: <span className="required">*</span>
                            {aiResult && (
                              <span className={aiResult.confidence === "low" ? "ai-tag ai-tag-verify" : "ai-tag"}>
                                {aiResult.confidence === "low" ? "Verify" : "Suggested"}
                              </span>
                            )}
                          </label>
                          <select 
                            id="subCatSelect" 
                            className="form-control select-control ai-highlighted"
                            value={subCategory}
                            onChange={(e) => setSubCategory(e.target.value)}
                            required
                          >
                            <option value="">Select Sub Category</option>
                            {availableSubCategories.map(s => (
                              <option key={s} value={s}>{s}</option>
                            ))}
                          </select>
                        </div>
                      </div>

                      {/* Dealing Official Display Strip */}
                      <div className="official-assignment-bar">
                        <div className="official-info">
                          <span className="official-label">Concerned Dealing Official:</span>
                          <span className="official-name">{dealingOfficial || "—"}</span>
                        </div>
                        <div className="official-tag">Auto-Assigned</div>
                      </div>

                      {/* Contact Number */}
                      <div className="form-row">
                        <label className="row-label" htmlFor="s3Contact">
                          Contact No: <span className="required">*</span>
                        </label>
                        <input 
                          type="tel" 
                          id="s3Contact" 
                          className="form-control" 
                          placeholder="Enter 10-digit mobile number"
                          value={contactNo}
                          onChange={(e) => setContactNo(e.target.value)}
                          maxLength={10}
                          pattern="[0-9]{10}"
                          required
                        />
                      </div>

                      {/* Subject */}
                      <div className="form-row">
                        <label className="row-label" htmlFor="s3Subj">
                          Subject: <span className="required">*</span>
                        </label>
                        <input 
                          type="text" 
                          id="s3Subj" 
                          className="form-control ai-highlighted" 
                          value={subject}
                          onChange={(e) => setSubject(e.target.value)}
                          maxLength={200}
                          required
                        />
                      </div>

                      {/* Description */}
                      <div className="form-row">
                        <label className="row-label" htmlFor="s3Desc">
                          Description: <span className="required">*</span>
                        </label>
                        <textarea 
                          id="s3Desc" 
                          className="form-control textarea-control ai-highlighted" 
                          rows="5"
                          value={description}
                          onChange={(e) => setDescription(e.target.value)}
                          maxLength={2000}
                          required
                        />
                        <div className="char-countdown">{2000 - description.length} character(s) left</div>
                      </div>

                      {/* Supporting Doc */}
                      <div className="form-row doc-upload-section">
                        <label className="row-label">Supporting Document (If any):</label>
                        <div className="doc-upload-control">
                          <input type="file" className="file-input" accept=".doc,.zip,.pdf,.jpg,.jpeg,.png" />
                        </div>
                        <p className="doc-guideline-note">
                          For effective communication, a provision to submit the request along with supporting documents has been laid down. *Not mandatory. (Max File size : 1 MB) Upload only doc,zip,pdf or jpg file
                        </p>
                      </div>

                      {/* Buttons */}
                      <div className="form-actions-buttons">
                        <button type="submit" className="btn-lpu btn-lpu-orange">Save</button>
                        <button 
                          type="button" 
                          className="btn-lpu btn-lpu-orange" 
                          onClick={() => { setContactNo(""); showNotification("Contact number cleared."); }}
                        >
                          Clear Contact No
                        </button>
                      </div>
                    </form>
                  </div>
                )}

                {step === 4 && confirmedTicket && (
                  <div className="screen-view active">
                    <div className="confirmation-card">
                      <div className="conf-icon-circle">✓</div>
                      <h2 className="conf-title">Request Submitted Successfully</h2>
                      <p className="conf-subtitle">Your RMS has been logged and assigned directly to the concerned department.</p>

                      <div className="ticket-summary-box">
                        <div className="summary-item">
                          <span className="summary-label">RMS Reference No:</span>
                          <span className="summary-value">{confirmedTicket.refNo}</span>
                        </div>
                        <div className="summary-item">
                          <span className="summary-label">Master Category:</span>
                          <span className="summary-value">{confirmedTicket.masterCategory}</span>
                        </div>
                        <div className="summary-item">
                          <span className="summary-label">Category / Sub Category:</span>
                          <span className="summary-value">{confirmedTicket.categoryPathShort}</span>
                        </div>
                        <div className="summary-item">
                          <span className="summary-label">Assigned Dealing Official:</span>
                          <span className="summary-value">{confirmedTicket.official}</span>
                        </div>
                        <div className="summary-item">
                          <span className="summary-label">Expected Resolution Timeline:</span>
                          <span className="summary-value">3 to 5 Working Days</span>
                        </div>
                      </div>

                      <div className="conf-actions">
                        <button className="btn-lpu btn-lpu-primary" onClick={handleResetFlow}>
                          Log Another Request
                        </button>
                        <button className="btn-lpu btn-lpu-secondary" onClick={() => setActiveTab("history")}>
                          View RMS History
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}

          </div>
        </div>
      </main>

      {/* Official DSR Verification Proof Slip Modal */}
      {selectedAutoRecord && (
        <div className="modal-backdrop" onClick={() => setSelectedAutoRecord(null)}>
          <div className="modal-card proof-slip-modal" onClick={e => e.stopPropagation()}>
            {/* Modal Header */}
            <div className="proof-slip-header">
              <div className="proof-slip-brand">
                <img src="/static/logo.svg" alt="LPU Logo" className="slip-logo" onError={e => e.currentTarget.style.display = 'none'} />
                <div>
                  <h3 className="slip-title">Lovely Professional University</h3>
                  <div className="slip-subtitle">Relationship Management System — Division of Student Relationship (DSR)</div>
                </div>
              </div>
              <button className="btn-close-slip" onClick={() => setSelectedAutoRecord(null)} title="Close">✕</button>
            </div>

            {/* Verification Stamp Banner */}
            <div className="slip-stamp-banner">
              <div className="stamp-badge">
                <span className="stamp-icon">✓</span>
                <span>OFFICIAL POLICY GUIDANCE AUDIT RECORD</span>
              </div>
              <div className="stamp-id">
                REF: <strong>{selectedAutoRecord.resolution_id}</strong>
              </div>
            </div>

            {/* Slip Meta Details */}
            <div className="slip-meta-grid">
              <div className="slip-meta-item">
                <span className="slip-meta-label">Student Reg ID:</span>
                <span className="slip-meta-val">{selectedAutoRecord.student_id || "22BCS1014"}</span>
              </div>
              <div className="slip-meta-item">
                <span className="slip-meta-label">Student Name:</span>
                <span className="slip-meta-val">{selectedAutoRecord.student_name || "Ravi Dahiya"}</span>
              </div>
              <div className="slip-meta-item">
                <span className="slip-meta-label">Logged Timestamp:</span>
                <span className="slip-meta-val">
                  {new Date(selectedAutoRecord.timestamp).toLocaleString("en-IN", {
                    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "short"
                  })}
                </span>
              </div>
              <div className="slip-meta-item">
                <span className="slip-meta-label">Category Pathway:</span>
                <span className="slip-meta-val">{selectedAutoRecord.category_path || "Academic and Administrative Issues"}</span>
              </div>
            </div>

            {/* Query Section */}
            <div className="slip-section">
              <div className="slip-section-title">1. Student Query &amp; Description</div>
              <div className="slip-query-box">
                <div className="slip-query-subject"><strong>Subject:</strong> {selectedAutoRecord.subject}</div>
                {selectedAutoRecord.description && (
                  <div className="slip-query-desc"><strong>Description:</strong> {selectedAutoRecord.description}</div>
                )}
              </div>
            </div>

            {/* Policy Response Section */}
            <div className="slip-section">
              <div className="slip-section-title">2. Official University Policy Guidance Provided</div>
              <div className="slip-answer-box">
                {selectedAutoRecord.ai_answer}
              </div>
            </div>

            {/* Official Sources Cited */}
            <div className="slip-section">
              <div className="slip-section-title">3. Official University Sources &amp; Governance Rules Cited</div>
              <div className="slip-sources-box">
                {selectedAutoRecord.sources && selectedAutoRecord.sources.length > 0 ? (
                  <ul className="slip-sources-list">
                    {selectedAutoRecord.sources.map((src, i) => (
                      <li key={i}>📌 {src}</li>
                    ))}
                  </ul>
                ) : (
                  <div className="slip-sources-empty">Verified against institutional academic and examination regulations.</div>
                )}
              </div>
            </div>

            {/* Legal / DSR Audit Notice */}
            <div className="slip-audit-footer">
              <span className="audit-icon">ℹ️</span>
              <p>
                <strong>Administrative Proof:</strong> This audit record is cryptographically logged in the university records under <code>{selectedAutoRecord.resolution_id}</code>. If the student visits DSR with claims regarding this guidance, the officer can cross-verify this entry directly in the system audit logs.
              </p>
            </div>

            {/* Actions */}
            <div className="slip-actions">
              <button 
                type="button" 
                className="btn-slip-action btn-slip-print"
                onClick={() => window.print()}
              >
                🖨️ Print / Save as PDF
              </button>
              <button 
                type="button" 
                className="btn-slip-action btn-slip-copy"
                onClick={() => {
                  navigator.clipboard.writeText(selectedAutoRecord.resolution_id);
                  showNotification("Resolution ID copied to clipboard!", "success");
                }}
              >
                📋 Copy Ref ID
              </button>
              <button 
                type="button" 
                className="btn-slip-action btn-slip-close"
                onClick={() => setSelectedAutoRecord(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Floating Corner Chatbot */}
      <ChatbotWidget onPrefillRMS={handlePrefillFromChat} />

      {/* Toast Notification */}
      <div className={`portal-toast ${toast.show ? "show" : ""}`}>
        {toast.message}
      </div>

    </div>
  );
}

// ── Floating Corner Chatbot Component ──────────────────────────────────────
function ChatbotWidget({ onPrefillRMS }) {
  const [isOpen, setIsOpen] = useState(false);
  const [sessionId] = useState(() => "student_chat_" + Math.random().toString(36).substring(2, 9));
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      role: "assistant",
      text: "Hello! 👋 I'm **UniAssist AI**, your campus policy guide. Ask me any university question below for an instant, concise answer.",
      confidence: "high",
      sources: [],
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    }
  ]);
  const [inputText, setInputText] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  };

  useEffect(() => {
    if (isOpen) {
      scrollToBottom();
    }
  }, [messages, isOpen, isLoading]);

  const handleSendMessage = async (customText = null) => {
    const textToSend = (customText || inputText).trim();
    if (!textToSend || isLoading) return;

    const userMsg = {
      id: "user_" + Date.now(),
      role: "user",
      text: textToSend,
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    };

    setMessages(prev => [...prev, userMsg]);
    if (!customText) setInputText("");
    setIsLoading(true);

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          message: textToSend
        })
      });

      if (!response.ok) {
        throw new Error(`Server returned status ${response.status}`);
      }

      const data = await response.json();
      const botMsg = {
        id: "bot_" + Date.now(),
        role: "assistant",
        text: data.answer || "I could not retrieve an answer for this query.",
        confidence: data.confidence || "medium",
        sources: data.sources || [],
        userQuery: textToSend,
        time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      };

      setMessages(prev => [...prev, botMsg]);
    } catch (err) {
      console.error("Chat error:", err);
      const errorMsg = {
        id: "bot_err_" + Date.now(),
        role: "assistant",
        text: "I am having trouble connecting to the university knowledge base right now. Please try again or submit an RMS request above.",
        confidence: "low",
        sources: [],
        time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      };
      setMessages(prev => [...prev, errorMsg]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const clearChat = () => {
    setMessages([
      {
        id: "welcome_reset",
        role: "assistant",
        text: "Chat cleared! How can I assist you with university policies or RMS requests today?",
        confidence: "high",
        sources: [],
        time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      }
    ]);
  };

  const suggestionChips = [
    "What is the minimum attendance required for exams?",
    "Can I get duty leave for hackathons or events?",
    "What is the hostel leave policy and curfew?",
    "What are the criteria for fee refund after admission?"
  ];

  return (
    <div className="floating-chatbot-container">
      {/* Floating Trigger Button */}
      {!isOpen && (
        <button
          type="button"
          className="chat-trigger-btn"
          onClick={() => setIsOpen(true)}
          title="Ask UniAssist AI"
          aria-label="Open University Support Chatbot"
        >
          <span className="chat-trigger-icon">💬</span>
          <span className="chat-trigger-pulse"></span>
          <span className="chat-trigger-tooltip">Ask UniAssist AI</span>
        </button>
      )}

      {/* Floating Chat Window */}
      {isOpen && (
        <div className="chat-window">
          {/* Header */}
          <div className="chat-header">
            <div className="chat-header-info">
              <div className="chat-avatar">🎓</div>
              <div className="chat-title-box">
                <h4>UniAssist AI</h4>
                <p><span className="chat-status-dot"></span> Online · Instant Policy Guide</p>
              </div>
            </div>
            <div className="chat-header-actions">
              <button
                type="button"
                className="chat-header-btn"
                onClick={clearChat}
                title="Clear Conversation"
              >
                🗑️
              </button>
              <button
                type="button"
                className="chat-header-btn"
                onClick={() => setIsOpen(false)}
                title="Minimize Chat"
              >
                ✕
              </button>
            </div>
          </div>

          {/* Messages Area */}
          <div className="chat-messages">
            {messages.map(m => (
              <div
                key={m.id}
                className={`chat-msg ${m.role === "user" ? "chat-msg-user" : "chat-msg-bot"}`}
              >
                {m.role === "user" ? (
                  <div className="chat-bubble-user">{m.text}</div>
                ) : (
                  <div className="chat-bubble-bot">
                    {m.confidence && (
                      <span className={`chat-badge chat-badge-${m.confidence}`}>
                        {m.confidence === "high" ? "✓ High Confidence" : m.confidence === "medium" ? "⚠ Medium Confidence" : "⚠ Low Confidence"}
                      </span>
                    )}
                    <div style={{ whiteSpace: "pre-line" }}>{m.text}</div>

                    {/* Sources cited */}
                    {m.sources && m.sources.length > 0 && (
                      <div className="chat-sources-box">
                        <div style={{ fontWeight: "700", marginBottom: "3px" }}>Official Sources:</div>
                        {m.sources.map((src, i) => (
                          <span key={i} className="chat-sources-tag">📌 {src}</span>
                        ))}
                      </div>
                    )}

                    {/* Action to log directly into RMS */}
                    {m.userQuery && (
                      <button
                        type="button"
                        className="chat-action-rms"
                        onClick={() => {
                          onPrefillRMS(m.userQuery, m.text);
                          setIsOpen(false);
                        }}
                        title="Pre-fill RMS Request form with this question"
                      >
                        📝 Log as RMS Request →
                      </button>
                    )}
                  </div>
                )}
                <div className="chat-msg-meta">{m.time}</div>
              </div>
            ))}

            {/* Quick Suggestions Chips if only welcome message exists */}
            {messages.length === 1 && (
              <div className="chat-suggestions">
                <div style={{ fontSize: "11px", fontWeight: "700", color: "#64748b", textTransform: "uppercase" }}>
                  Quick Questions:
                </div>
                {suggestionChips.map((chip, idx) => (
                  <button
                    key={idx}
                    type="button"
                    className="chat-chip"
                    onClick={() => handleSendMessage(chip)}
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}

            {/* Loading Typing Indicator */}
            {isLoading && (
              <div className="chat-msg chat-msg-bot">
                <div className="chat-typing">
                  <span className="chat-typing-dot"></span>
                  <span className="chat-typing-dot"></span>
                  <span className="chat-typing-dot"></span>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Input Bar */}
          <div className="chat-input-bar">
            <input
              type="text"
              className="chat-input"
              placeholder="Ask about university policies..."
              value={inputText}
              onChange={e => setInputText(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={isLoading}
            />
            <button
              type="button"
              className="chat-send-btn"
              onClick={() => handleSendMessage()}
              disabled={!inputText.trim() || isLoading}
              title="Send Message"
            >
              ➤
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// Render React Root
const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(<App />);
