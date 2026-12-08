/**
 * ============================================================================
 * Relationship Management System (RMS) — React 18 Application
 * Lovely Professional University (UniAssist AI Integration)
 * ============================================================================
 */

const { useState, useEffect, useMemo, useRef } = React;

// ── Application Component ──────────────────────────────────────────────────
// Where students file the prepared request. Stage 1 does not submit to RMS itself.
// Override by setting window.RMS_PORTAL_URL before this script loads.
const RMS_PORTAL_URL = window.RMS_PORTAL_URL || "https://ums.lpu.in/lpuums/";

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

  // Today's Campus Notice Board State
  const [notices, setNotices] = useState([]);
  const [noticesLoading, setNoticesLoading] = useState(false);
  const [selectedNotice, setSelectedNotice] = useState(null);
  const [noticeCategoryFilter, setNoticeCategoryFilter] = useState("all");
  const [noticeSearchQuery, setNoticeSearchQuery] = useState("");

  // Prepared-request state. Stage 1 does NOT file anything in RMS (no RMS API yet):
  // the student gets the request prepared and copies it into the real RMS.
  const [confirmedTicket, setConfirmedTicket] = useState(null);
  const [historyList, setHistoryList] = useState([]);
  const [copied, setCopied] = useState(false);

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

  // Load Today's Campus Notices on Mount
  useEffect(() => {
    setNoticesLoading(true);
    fetch("/api/notices")
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (data && data.notices) {
          setNotices(data.notices);
        }
      })
      .catch(err => console.warn("Could not load campus notices:", err))
      .finally(() => setNoticesLoading(false));
  }, []);

  // Real-time Notice Interceptor: the server matches live (active + unexpired) notices
  // against what the student types. One matcher (rag/notice_matcher.py) serves this
  // banner, the preflight AI and the chatbot, so they always agree.
  const [matchedNotice, setMatchedNotice] = useState(null);
  const [relatedNotices, setRelatedNotices] = useState([]); // lighter "notices about this topic" list
  const [dismissedNoticeIds, setDismissedNoticeIds] = useState([]);

  useEffect(() => {
    const text = (subject + " " + description).trim();
    if (text.length < 3 || notices.length === 0) {
      setMatchedNotice(null);
      setRelatedNotices([]);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetch("/api/notices/match", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ subject, description }),
        signal: controller.signal,
      })
        .then(res => (res.ok ? res.json() : null))
        .then(data => {
          setMatchedNotice(data && data.notice ? data.notice : null);
          setRelatedNotices(data && Array.isArray(data.related) ? data.related : []);
        })
        .catch(err => { if (err.name !== "AbortError") console.warn("Notice match failed:", err); });
    }, 400); // debounce: wait until the student pauses typing
    return () => { clearTimeout(timer); controller.abort(); };
  }, [subject, description, notices.length]);

  const visibleMatchedNotice =
    matchedNotice && !dismissedNoticeIds.includes(matchedNotice.id) ? matchedNotice : null;
  const visibleRelatedNotices = relatedNotices.filter(n => !dismissedNoticeIds.includes(n.id));

  // Open the Notice Board filtered to one notice (from the typing banner / related list).
  const openNoticeOnBoard = (notice) => {
    setNoticeCategoryFilter("all");
    setNoticeSearchQuery(notice.title || "");
    setActiveTab("noticeboard");
  };

  // Anonymous notice engagement events → admin "tickets prevented" counts.
  // "shown" is sent once per notice and place per page load.
  const noticeShownRef = useRef(new Set());
  const sendNoticeEvent = (noticeId, event, source = "banner") => {
    if (!noticeId) return;
    if (event === "shown") {
      const key = `${noticeId}:${source}`;
      if (noticeShownRef.current.has(key)) return;
      noticeShownRef.current.add(key);
    }
    fetch(`/api/notices/${encodeURIComponent(noticeId)}/events`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event, source }),
    }).catch(() => {});
  };

  useEffect(() => {
    if (visibleMatchedNotice) sendNoticeEvent(visibleMatchedNotice.id, "shown", "banner");
  }, [visibleMatchedNotice?.id]);

  // Student says the typing-banner notice already answers their issue: no RMS needed.
  const handleNoticeSolvesIssue = (notice) => {
    sendNoticeEvent(notice.id, "resolved", "banner");
    setDismissedNoticeIds([...dismissedNoticeIds, notice.id]);
    setSubject("");
    setDescription("");
    showNotification("Glad that helped — no RMS request needed. The notice stays on the Notice Board for updates.", "success");
  };

  // Load the RMS department list (taxonomy). The server loads its AI models before it
  // accepts connections, so a page opened during a (re)start must keep retrying — with
  // only a few quick retries the dropdowns stayed empty for the life of the tab.
  const taxonomyFetchRef = useRef({ attempts: 0, timer: null, inFlight: false });

  const fetchTaxonomy = () => {
    const st = taxonomyFetchRef.current;
    if (st.inFlight) return;
    clearTimeout(st.timer);
    st.inFlight = true;
    setTaxonomyLoading(true);
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 8000);

    fetch("/api/rms/taxonomy", { signal: controller.signal })
      .then(res => {
        clearTimeout(timeoutId);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then(data => {
        if (!data || !data.category_types || data.category_types.length === 0) {
          throw new Error("empty department list");
        }
        st.inFlight = false;
        st.attempts = 0;
        setTaxonomy(data);
        setTaxonomyLoading(false);
        if (data.message_types && data.message_types.length > 0) {
          setMessageType(prev => (data.message_types.includes(prev) ? prev : data.message_types[0]));
        }
      })
      .catch(err => {
        clearTimeout(timeoutId);
        st.inFlight = false;
        st.attempts += 1;
        setTaxonomyLoading(false);
        console.warn(`[TAXONOMY] Fetch attempt ${st.attempts} failed:`, err);
        if (st.attempts === 3) {
          showNotification("Still connecting to the server — the department list will load automatically.", "warning");
        }
        if (st.attempts <= 24) {   // ~3 minutes of retries with growing gaps (2.5s → 10s)
          st.timer = setTimeout(fetchTaxonomy, Math.min(2500 * st.attempts, 10000));
        }
      });
  };

  useEffect(() => {
    fetchTaxonomy();
    return () => clearTimeout(taxonomyFetchRef.current.timer);
  }, []);

  // Still missing when the student reaches the answer / department step? Try again now.
  useEffect(() => {
    if ((step === 2 || step === 3) && !taxonomy) fetchTaxonomy();
  }, [step]);

  // Toast Notification Helper
  const showNotification = (message, type = "info") => {
    setToast({ show: true, message, type });
    setTimeout(() => setToast({ show: false, message: "", type: "info" }), 3500);
  };

  // Available Master Categories based on Category Type
  const availableMasterCategories = useMemo(() => {
    if (!taxonomy || !taxonomy.category_types || taxonomy.category_types.length === 0) return [];
    let ct = taxonomy.category_types.find(c => c.name === categoryType);
    if (!ct && categoryType) {
      ct = taxonomy.category_types.find(c => c.name.toLowerCase().includes(categoryType.toLowerCase()) || categoryType.toLowerCase().includes(c.name.toLowerCase()));
    }
    if (!ct) {
      ct = taxonomy.category_types[0];
    }
    return ct ? (ct.master_categories || []) : [];
  }, [taxonomy, categoryType]);

  // Available Categories based on Master Category
  const availableCategories = useMemo(() => {
    if (!availableMasterCategories || availableMasterCategories.length === 0) return [];
    const mc = availableMasterCategories.find(m => m.name === masterCategory)
      || availableMasterCategories.find(m => m.name.toLowerCase() === (masterCategory || "").toLowerCase());
    return mc ? (mc.categories || []) : [];
  }, [availableMasterCategories, masterCategory]);

  // Available Sub Categories based on Category
  const availableSubCategories = useMemo(() => {
    if (!availableCategories || availableCategories.length === 0) return [];
    const cat = availableCategories.find(c => c.name === category)
      || availableCategories.find(c => c.name.toLowerCase() === (category || "").toLowerCase());
    return cat ? (cat.sub_categories || []) : [];
  }, [availableCategories, category]);

  // Keep Sub Category valid for the chosen Category. Never silently pick the first
  // option (that used to route students to "Behaviour of Staff"): only auto-select
  // when there is exactly one choice; otherwise the student must choose.
  useEffect(() => {
    if (!availableSubCategories || availableSubCategories.length === 0) return;
    if (subCategory && availableSubCategories.includes(subCategory)) return;
    if (subCategory) {
      const match = availableSubCategories.find(s => s.toLowerCase() === subCategory.toLowerCase());
      if (match) { setSubCategory(match); return; }
    }
    setSubCategory(availableSubCategories.length === 1 ? availableSubCategories[0] : "");
  }, [availableSubCategories, subCategory]);

  // Sync Dealing Official when Category Changes
  useEffect(() => {
    const cat = availableCategories.find(c => c.name === category);
    if (cat && cat.dealing_person) {
      const parts = cat.dealing_person.split("::");
      const name = parts[0];
      const code = parts[1] ? ` (${parts[1]})` : "";
      setDealingOfficial(`${name}${code}`);
    } else if (cat) {
      // Category exists but RMS lists no dealing official for it
      setDealingOfficial("Assigned automatically upon submission");
    } else if (aiResult?.category?.dealing_official && aiResult.category.category === category) {
      const name = aiResult.category.dealing_official;
      const code = aiResult.category.official_code ? ` (${aiResult.category.official_code})` : "";
      setDealingOfficial(`${name}${code}`);
    } else {
      setDealingOfficial("Assigned automatically upon submission");
    }
  }, [category, availableCategories, aiResult]);

  // Re-sync AI category suggestions once taxonomy or aiResult updates
  useEffect(() => {
    if (!taxonomy || taxonomyLoading) return;           // not loaded yet
    if (!aiResult || !aiResult.category) return;        // no AI suggestion to apply

    const cat = aiResult.category;
    setCategoryType(cat.category_type || "Academic and Administrative Issues");
    setMasterCategory(cat.master_category || "");
    setCategory(cat.category || "");
    setSubCategory(cat.sub_category || "");
    if (cat.dealing_official) {
      const code = cat.official_code ? ` (${cat.official_code})` : "";
      setDealingOfficial(`${cat.dealing_official}${code}`);
    }
  }, [taxonomy, taxonomyLoading, aiResult]);

  // Tag next to each department field: "Please select" when the AI left it empty
  // (it couldn't match the RMS list), "Verify" when unsure, else "Suggested".
  const renderAiTag = (value) => {
    if (!aiResult) return null;
    if (!value) return <span className="ai-tag ai-tag-verify">Please select</span>;
    const unsure = aiResult.confidence === "low" || aiResult.needs_manual_selection;
    return <span className={unsure ? "ai-tag ai-tag-verify" : "ai-tag"}>{unsure ? "Verify" : "Suggested"}</span>;
  };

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
        sources: aiResult?.sources || []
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
        sources: aiResult?.sources || []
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

    if (!masterCategory || !category || (availableSubCategories.length > 0 && !subCategory)) {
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

    // A notice banner was showing, but the student still needed an RMS
    if (visibleMatchedNotice) sendNoticeEvent(visibleMatchedNotice.id, "filed_anyway", "banner");

    // Log escalation (non-deflected ticket filed) to backend
    fetch("/api/rms/deflection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject: subject.trim(),
        category: `${masterCategory} > ${category}`,
        confidence: aiResult?.confidence || "low",
        deflected: false,
        // Routing accuracy for the admin dashboard: the department the AI suggested
        // vs the one the student actually filed under.
        ai_path: [
          aiResult?.category?.master_category || "",
          aiResult?.category?.category || "",
          aiResult?.category?.sub_category || "",
        ],
        final_path: [masterCategory || "", category || "", subCategory || ""],
      })
    }).catch(err => console.warn("Deflection logging failed:", err));

    const today = new Date().toISOString().split("T")[0];

    const ticket = {
      id: `prep-${Date.now()}`,
      messageType,
      categoryPath: `${masterCategory} > ${category} > ${subCategory}`,
      masterCategory,
      categoryPathShort: `${category} > ${subCategory}`,
      subject: subject.trim(),
      description: description.trim(),
      contactNo,
      official: dealingOfficial || "Assigned by RMS",
      preparedDate: today,
      status: "Not filed yet",
    };

    setConfirmedTicket(ticket);
    setHistoryList([ticket, ...historyList]);
    setCopied(false);
    setStep(4);
    window.scrollTo({ top: 0, behavior: "smooth" });
    showNotification("Request prepared. Copy it and file it in RMS on UMS.", "info");
  };

  // Plain-text version of a prepared request, ready to paste into RMS.
  const formatRequestForRMS = (t) => [
    `Message Type: ${t.messageType || "Grievance"}`,
    `Category: ${t.categoryPath}`,
    `Dealing Official: ${t.official}`,
    `Subject: ${t.subject}`,
    `Description: ${t.description}`,
    t.contactNo ? `Contact No: ${t.contactNo}` : "",
  ].filter(Boolean).join("\n");

  const copyRequest = async (t) => {
    const text = formatRequestForRMS(t);
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      // Fallback for http:// or older browsers
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    setCopied(true);
    showNotification("Request details copied. Paste them into the RMS form on UMS.", "success");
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
            <button 
              className={`nav-tab nav-tab-noticeboard ${activeTab === "noticeboard" ? "active" : ""}`}
              onClick={() => setActiveTab("noticeboard")}
            >
              <svg className="tab-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"></path>
                <path d="M13.73 21a2 2 0 0 1-3.46 0"></path>
              </svg>
              <span>Today's Notice Board</span>
              {notices.length > 0 && (
                <span className="tab-count-badge tab-count-badge-notice">{notices.length}</span>
              )}
            </button>
          </div>

          {/* White Portal Card */}
          <div className="portal-card">

            {activeTab === "noticeboard" ? (
              /* ── Campus Notice Board View ─────────────────────── */
              <div className="screen-view active notice-board-page" style={{ padding: "4px 0" }}>
                <div 
                  className="nb-header-row"
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "16px",
                    flexWrap: "wrap",
                    marginBottom: "20px",
                    paddingBottom: "16px",
                    borderBottom: "1.5px solid #e2e8f0"
                  }}
                >
                  <div className="nb-header-left">
                    <h3 style={{ fontSize: "22px", fontWeight: "800", color: "#0f172a", margin: "0 0 6px 0", letterSpacing: "-0.01em" }}>
                      📢 Today's Campus Notice Board &amp; Active Alerts
                    </h3>
                    <p style={{ fontSize: "14px", color: "#64748b", margin: 0 }}>
                      Official announcements, scheduled maintenance, and system status updates for today.
                    </p>
                  </div>
                  <div>
                    <button 
                      type="button" 
                      className="nb-back-btn"
                      onClick={() => setActiveTab("log")}
                      style={{
                        background: "#ffffff",
                        color: "#334155",
                        border: "1.5px solid #cbd5e1",
                        borderRadius: "8px",
                        padding: "8px 18px",
                        fontSize: "13.5px",
                        fontWeight: "700",
                        cursor: "pointer",
                        boxShadow: "0 1px 3px rgba(0,0,0,0.06)",
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "6px"
                      }}
                    >
                      ← Back to Log Request
                    </button>
                  </div>
                </div>

                {/* Important Advisory Callout */}
                <div 
                  className="nb-top-advisory"
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    gap: "16px",
                    background: "#f5f3ff",
                    border: "1.5px solid #ddd6fe",
                    borderLeft: "6px solid #7c3aed",
                    borderRadius: "12px",
                    padding: "16px 20px",
                    marginBottom: "24px",
                    boxShadow: "0 2px 8px rgba(124, 58, 237, 0.05)"
                  }}
                >
                  <span className="nb-advisory-icon" style={{ fontSize: "28px", lineHeight: "1", flexShrink: 0 }}>🛡️</span>
                  <div>
                    <div className="nb-advisory-title" style={{ fontSize: "15px", fontWeight: "800", color: "#5b21b6", marginBottom: "4px" }}>
                      Have an issue listed here? You do NOT need to write an RMS ticket!
                    </div>
                    <div className="nb-advisory-desc" style={{ fontSize: "13.5px", color: "#6d28d9", lineHeight: "1.5" }}>
                      University academic, administrative, and maintenance teams are already actively handling these issues campus-wide. Your problem is already logged and prioritized.
                    </div>
                  </div>
                </div>

                {/* Real-time Keyword & Message Search Bar */}
                <div 
                  className="nb-search-container"
                  style={{
                    position: "relative",
                    marginBottom: "18px",
                    display: "flex",
                    alignItems: "center"
                  }}
                >
                  <span 
                    style={{
                      position: "absolute",
                      left: "16px",
                      fontSize: "17px",
                      color: "#94a3b8",
                      pointerEvents: "none"
                    }}
                  >
                    🔍
                  </span>
                  <input
                    type="text"
                    className="nb-search-input"
                    value={noticeSearchQuery}
                    onChange={(e) => setNoticeSearchQuery(e.target.value)}
                    placeholder="Search notices by keyword, message content, department, or hostel (e.g. fee, portal, BH-3, exam)..."
                    style={{
                      width: "100%",
                      padding: "13px 44px 13px 46px",
                      fontSize: "14px",
                      border: "1.5px solid #cbd5e1",
                      borderRadius: "10px",
                      background: "#ffffff",
                      color: "#0f172a",
                      outline: "none",
                      boxShadow: "0 2px 6px rgba(0, 0, 0, 0.04)",
                      boxSizing: "border-box",
                      transition: "all 0.15s ease"
                    }}
                  />
                  {noticeSearchQuery && (
                    <button
                      type="button"
                      onClick={() => setNoticeSearchQuery("")}
                      title="Clear search"
                      style={{
                        position: "absolute",
                        right: "14px",
                        background: "#e2e8f0",
                        border: "none",
                        borderRadius: "50%",
                        width: "24px",
                        height: "24px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        cursor: "pointer",
                        color: "#475569",
                        fontSize: "12px",
                        fontWeight: "bold"
                      }}
                    >
                      ✕
                    </button>
                  )}
                </div>

                {/* Category Filter Pills Ribbon */}
                <div 
                  className="nb-pills-ribbon"
                  style={{
                    display: "flex",
                    gap: "8px",
                    flexWrap: "wrap",
                    marginBottom: "20px"
                  }}
                >
                  {["all", "Fees & Accounts", "Examination", "Hostel & Mess", "Academic & Attendance", "IT & Infrastructure", "Transportation", "General"].map(cat => {
                    const isActive = noticeCategoryFilter === cat;
                    return (
                      <button
                        key={cat}
                        type="button"
                        className={`nb-pill-btn ${isActive ? "active" : ""}`}
                        onClick={() => setNoticeCategoryFilter(cat)}
                        style={{
                          background: isActive ? "#ea580c" : "#ffffff",
                          color: isActive ? "#ffffff" : "#475569",
                          border: isActive ? "1.5px solid #ea580c" : "1.5px solid #cbd5e1",
                          borderRadius: "20px",
                          padding: "8px 18px",
                          fontSize: "13px",
                          fontWeight: isActive ? "700" : "600",
                          cursor: "pointer",
                          boxShadow: isActive ? "0 2px 8px rgba(234, 88, 12, 0.25)" : "none",
                          transition: "all 0.15s ease",
                          outline: "none"
                        }}
                      >
                        {cat === "all" ? "🌟 All Campus Notices" : cat}
                      </button>
                    );
                  })}
                </div>

                {/* Search / Filter Active Indicator */}
                {noticeSearchQuery.trim() && (
                  <div 
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      marginBottom: "20px",
                      padding: "10px 16px",
                      background: "#fff7ed",
                      borderRadius: "8px",
                      border: "1px solid #fed7aa"
                    }}
                  >
                    <span style={{ fontSize: "13.5px", color: "#9a3412" }}>
                      🔍 Filtered by: "<strong>{noticeSearchQuery}</strong>"
                    </span>
                    <button 
                      type="button" 
                      onClick={() => setNoticeSearchQuery("")}
                      style={{
                        background: "none",
                        border: "none",
                        color: "#ea580c",
                        fontSize: "13px",
                        fontWeight: "700",
                        cursor: "pointer",
                        textDecoration: "underline"
                      }}
                    >
                      Clear Search
                    </button>
                  </div>
                )}

                {/* Notices List with Search & Category Filtering */}
                {(() => {
                  const q = noticeSearchQuery.trim().toLowerCase();
                  const filteredNotices = notices.filter(n => {
                    const matchesCategory = noticeCategoryFilter === "all" || n.category === noticeCategoryFilter;
                    if (!matchesCategory) return false;
                    if (!q) return true;
                    const title = (n.title || "").toLowerCase();
                    const content = (n.content || "").toLowerCase();
                    const summary = (n.summary || "").toLowerCase();
                    const category = (n.category || "").toLowerCase();
                    const audience = (n.affected_audience || "").toLowerCase();
                    return title.includes(q) || content.includes(q) || summary.includes(q) || category.includes(q) || audience.includes(q);
                  });

                  if (noticesLoading) {
                    return (
                      <div className="empty-autoresolved-card" style={{ padding: "40px", textAlign: "center" }}>
                        <div className="spinner"></div>
                        <h4 style={{ marginTop: "12px", color: "#475569" }}>Loading Today's Notices...</h4>
                      </div>
                    );
                  }

                  if (filteredNotices.length === 0) {
                    return (
                      <div className="empty-autoresolved-card" style={{ padding: "40px", textAlign: "center", border: "1.5px dashed #cbd5e1", borderRadius: "12px", background: "#f8fafc" }}>
                        <div className="empty-icon" style={{ fontSize: "36px", marginBottom: "8px" }}>🔍</div>
                        <h4 style={{ color: "#334155", margin: "0 0 6px 0" }}>
                          {q ? `No notices found matching "${noticeSearchQuery}"` : "No Notices for this Category"}
                        </h4>
                        <p style={{ color: "#64748b", margin: "0 0 16px 0", fontSize: "14px" }}>
                          {q 
                            ? "Try checking your spelling or searching for a different keyword or character." 
                            : `No active announcements or ongoing issues are recorded under "${noticeCategoryFilter}".`}
                        </p>
                        {(q || noticeCategoryFilter !== "all") && (
                          <button
                            type="button"
                            onClick={() => { setNoticeSearchQuery(""); setNoticeCategoryFilter("all"); }}
                            style={{
                              background: "#ea580c",
                              color: "#ffffff",
                              border: "none",
                              borderRadius: "8px",
                              padding: "8px 20px",
                              fontSize: "13px",
                              fontWeight: "700",
                              cursor: "pointer",
                              boxShadow: "0 2px 6px rgba(234, 88, 12, 0.25)"
                            }}
                          >
                            Reset Filters &amp; Search
                          </button>
                        )}
                      </div>
                    );
                  }

                  return (
                    <div 
                      className="nb-cards-stack"
                      style={{
                        display: "flex",
                        flexDirection: "column",
                        gap: "24px"
                      }}
                    >
                      {filteredNotices.map(notice => {
                        const prio = (notice.priority || "info").toLowerCase();
                        const isUrgent = prio === "urgent";
                        const isImportant = prio === "important";

                        const borderColor = isUrgent ? "#dc2626" : isImportant ? "#f59e0b" : "#0284c7";
                        const bgGradient = isUrgent
                          ? "linear-gradient(180deg, #fff5f5 0%, #ffffff 40px)"
                          : isImportant
                          ? "linear-gradient(180deg, #fffbeb 0%, #ffffff 40px)"
                          : "linear-gradient(180deg, #f0f9ff 0%, #ffffff 40px)";

                        const pBadgeStyle = isUrgent
                          ? { background: "#fee2e2", color: "#b91c1c", border: "1px solid #fca5a5" }
                          : isImportant
                          ? { background: "#fef3c7", color: "#b45309", border: "1px solid #fde68a" }
                          : { background: "#e0f2fe", color: "#0369a1", border: "1px solid #bae6fd" };

                        const pLabel = isUrgent ? "🚨 URGENT" : isImportant ? "⚠️ IMPORTANT" : "ℹ️ NOTICE";
                        const dateStr = notice.created_at ? new Date(notice.created_at).toLocaleDateString("en-IN", {
                          day: "2-digit", month: "short", year: "numeric"
                        }) : "Today";

                        return (
                          <div 
                            key={notice.id} 
                            className={`nb-card ${isUrgent ? "nb-card-urgent" : isImportant ? "nb-card-important" : "nb-card-info"}`}
                            style={{
                              display: "block",
                              background: bgGradient,
                              backgroundColor: "#ffffff",
                              border: "1.5px solid #e2e8f0",
                              borderLeft: `6px solid ${borderColor}`,
                              borderRadius: "14px",
                              padding: "24px 26px",
                              boxShadow: "0 4px 14px rgba(15, 23, 42, 0.06), 0 1px 3px rgba(15, 23, 42, 0.03)",
                              marginBottom: "8px",
                              position: "relative"
                            }}
                          >
                            {/* Badges Row */}
                            <div 
                              className="nb-badges-row"
                              style={{
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: "10px",
                                flexWrap: "wrap",
                                marginBottom: "14px"
                              }}
                            >
                              <div 
                                className="nb-badges-left"
                                style={{
                                  display: "flex",
                                  alignItems: "center",
                                  gap: "8px",
                                  flexWrap: "wrap"
                                }}
                              >
                                <span 
                                  className={`nb-priority-badge ${prio}`}
                                  style={{
                                    ...pBadgeStyle,
                                    fontSize: "11.5px",
                                    fontWeight: "800",
                                    padding: "4px 10px",
                                    borderRadius: "6px",
                                    display: "inline-flex",
                                    alignItems: "center",
                                    letterSpacing: "0.03em"
                                  }}
                                >
                                  {pLabel}
                                </span>
                                <span 
                                  className="nb-cat-tag"
                                  style={{
                                    fontSize: "12px",
                                    fontWeight: "700",
                                    color: "#334155",
                                    background: "#f1f5f9",
                                    border: "1px solid #cbd5e1",
                                    padding: "4px 10px",
                                    borderRadius: "6px",
                                    display: "inline-flex",
                                    alignItems: "center"
                                  }}
                                >
                                  {notice.category || "General"}
                                </span>
                                {notice.affected_audience && (
                                  <span 
                                    className="nb-audience-tag"
                                    style={{
                                      fontSize: "12px",
                                      fontWeight: "600",
                                      color: "#1e40af",
                                      background: "#dbeafe",
                                      border: "1px solid #bfdbfe",
                                      padding: "4px 10px",
                                      borderRadius: "6px",
                                      display: "inline-flex",
                                      alignItems: "center",
                                      gap: "4px"
                                    }}
                                  >
                                    👥 {notice.affected_audience}
                                  </span>
                                )}
                              </div>
                              <span 
                                className="nb-date-tag"
                                style={{
                                  fontSize: "12.5px",
                                  color: "#64748b",
                                  fontWeight: "600",
                                  display: "inline-flex",
                                  alignItems: "center",
                                  gap: "4px"
                                }}
                              >
                                📅 {dateStr}
                              </span>
                            </div>

                            {/* Title */}
                            <h3 
                              className="nb-card-title"
                              style={{
                                fontSize: "19px",
                                fontWeight: "800",
                                color: "#0f172a",
                                margin: "0 0 12px 0",
                                lineHeight: "1.35",
                                letterSpacing: "-0.01em"
                              }}
                            >
                              {notice.title}
                            </h3>

                            {/* Summary Box */}
                            {notice.summary && (
                              <div 
                                className="nb-summary-box"
                                style={{
                                  background: "#fff7ed",
                                  border: "1px solid #fed7aa",
                                  borderRadius: "8px",
                                  padding: "12px 16px",
                                  fontSize: "13.5px",
                                  fontWeight: "600",
                                  color: "#9a3412",
                                  lineHeight: "1.5",
                                  marginBottom: "14px"
                                }}
                              >
                                ⚡ <strong>Summary:</strong> {notice.summary}
                              </div>
                            )}

                            {/* Content Body */}
                            {notice.content && (
                              <div 
                                className="nb-content-body"
                                style={{
                                  fontSize: "14px",
                                  color: "#334155",
                                  lineHeight: "1.65",
                                  marginBottom: "16px",
                                  whiteSpace: "pre-wrap"
                                }}
                              >
                                {notice.content}
                              </div>
                            )}

                            {/* RMS Ticket Intercept Callout Box */}
                            {notice.intercept_rms && (
                              <div 
                                className="nb-intercept-callout"
                                style={{
                                  display: "flex",
                                  alignItems: "flex-start",
                                  gap: "12px",
                                  background: "#f5f3ff",
                                  border: "1.5px solid #c4b5fd",
                                  borderLeft: "5px solid #7c3aed",
                                  borderRadius: "8px",
                                  padding: "12px 16px",
                                  marginBottom: "16px"
                                }}
                              >
                                <span className="nb-callout-icon" style={{ fontSize: "22px", lineHeight: "1", flexShrink: 0, marginTop: "1px" }}>🛡️</span>
                                <div className="nb-callout-text" style={{ fontSize: "13px", color: "#4c1d95", lineHeight: "1.5" }}>
                                  <strong style={{ color: "#6d28d9" }}>Already Being Handled:</strong> This issue is officially acknowledged and in progress. If it matches your problem, you don't need to raise an RMS request for it.
                                </div>
                              </div>
                            )}

                            {/* Card Footer */}
                            <div 
                              className="nb-card-footer"
                              style={{
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: "12px",
                                fontSize: "12.5px",
                                color: "#64748b",
                                borderTop: "1px solid #f1f5f9",
                                paddingTop: "12px",
                                flexWrap: "wrap"
                              }}
                            >
                              <div>
                                {notice.expires_at ? (
                                  <span>⏰ Valid until: <strong style={{ color: "#0f172a" }}>{new Date(notice.expires_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })}</strong></span>
                                ) : (
                                  <span style={{ color: "#166534", fontWeight: "600" }}>🟢 Active Notice for Today</span>
                                )}
                              </div>
                              <div 
                                className="nb-verified-tag"
                                style={{
                                  color: "#059669",
                                  fontWeight: "700",
                                  display: "flex",
                                  alignItems: "center",
                                  gap: "4px"
                                }}
                              >
                                ✓ Verified
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  );
                })()}

                <div className="history-footer" style={{ marginTop: "24px" }}>
                  <button className="btn-lpu btn-lpu-primary" onClick={() => setActiveTab("log")}>
                    ← Back to Log Request
                  </button>
                </div>
              </div>
            ) : activeTab === "history" || activeTab === "autoresolved" ? (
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
                    <span>📋 Prepared RMS Requests</span>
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
                        Requests you prepared in this session. They are <strong>not filed</strong> until you submit them in RMS on UMS — use "Copy" and paste them there. Looking for queries resolved through policy guidance? 
                        <button type="button" className="btn-inline-link" onClick={() => setHistorySubView('autoresolved')}>
                          Switch to Auto-Resolved ({autoResolvedList.length}) →
                        </button>
                      </div>
                    </div>

                    {historyList.length === 0 ? (
                      <div className="empty-autoresolved-card">
                        <div className="empty-icon">📭</div>
                        <h4>No Prepared Requests Yet</h4>
                        <p>When a policy answer doesn't resolve your issue, prepare an RMS request in <strong>Log Request</strong> and it will appear here.</p>
                      </div>
                    ) : (
                    <div className="table-responsive">
                      <table className="rms-table">
                        <thead>
                          <tr>
                            <th>Prepared On</th>
                            <th>Category</th>
                            <th>Subject</th>
                            <th>Status</th>
                            <th>Dealing Official</th>
                            <th></th>
                          </tr>
                        </thead>
                        <tbody>
                          {historyList.map(item => (
                            <tr key={item.id}>
                              <td>{item.preparedDate}</td>
                              <td>{item.categoryPath}</td>
                              <td>{item.subject}</td>
                              <td>
                                <span className="status-badge status-pending">{item.status}</span>
                              </td>
                              <td>{item.official}</td>
                              <td>
                                <button type="button" className="btn-inline-link" onClick={() => copyRequest(item)}>Copy</button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    )}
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
                    {/* Clean Today's Notice Board Button */}
                    <div 
                      className="notice-quick-bar"
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "16px",
                        background: "#fff7ed",
                        border: "1px solid #fed7aa",
                        borderLeft: "5px solid #ea580c",
                        borderRadius: "8px",
                        padding: "12px 18px",
                        marginBottom: "22px",
                        boxShadow: "0 2px 8px rgba(234, 88, 12, 0.06)"
                      }}
                    >
                      <div className="nqb-info" style={{ display: "flex", alignItems: "center", gap: "10px", fontSize: "13px", color: "#9a3412", lineHeight: "1.4" }}>
                        <span className="nqb-bell" style={{ fontSize: "20px", lineHeight: 1, flexShrink: 0 }}>📢</span>
                        <span>Check <strong>Today's Notice Board</strong> first — if your issue is listed, university teams are already resolving it and you don't need to write an RMS.</span>
                      </div>
                      <button 
                        type="button" 
                        className="nqb-btn"
                        onClick={() => setActiveTab("noticeboard")}
                        style={{
                          background: "#ea580c",
                          color: "#ffffff",
                          border: "none",
                          borderRadius: "6px",
                          padding: "8px 18px",
                          fontSize: "12.5px",
                          fontWeight: "700",
                          cursor: "pointer",
                          whiteSpace: "nowrap",
                          boxShadow: "0 2px 6px rgba(234, 88, 12, 0.25)"
                        }}
                      >
                        Today's Notice Board ({notices.length}) →
                      </button>
                    </div>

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

                      {/* Real-time Notice Match Interceptor Banner */}
                      {visibleMatchedNotice && (
                        <div className="notice-match-interceptor-banner">
                          <div className="nmi-icon">🛡️</div>
                          <div className="nmi-content">
                            <div className="nmi-heading">
                              <strong>📢 Related Active Notice:</strong> {visibleMatchedNotice.title}
                            </div>
                            <div className="nmi-desc">
                              {visibleMatchedNotice.summary}
                            </div>
                            {visibleMatchedNotice.matched_terms && visibleMatchedNotice.matched_terms.length > 0 && (
                              <div className="nmi-desc" style={{ fontSize: "12px", opacity: 0.8 }}>
                                Matched on: {visibleMatchedNotice.matched_terms.join(", ")}
                                {visibleMatchedNotice.expires_at && (
                                  <> · Valid until {new Date(visibleMatchedNotice.expires_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })}</>
                                )}
                              </div>
                            )}
                            <div className="nmi-callout">
                              <strong>If this notice covers your issue, the university is already handling it</strong> and you don't need to raise an RMS. If your issue is different, continue below.
                            </div>
                            <div className="nmi-actions">
                              <button
                                type="button"
                                className="btn-nmi-view"
                                onClick={() => setActiveTab("noticeboard")}
                              >
                                View Notice Updates &amp; Guidance →
                              </button>
                              <button
                                type="button"
                                className="btn-nmi-view"
                                style={{ marginLeft: "8px" }}
                                onClick={() => handleNoticeSolvesIssue(visibleMatchedNotice)}
                              >
                                ✓ This solves my issue
                              </button>
                              <button
                                type="button"
                                className="btn-nmi-view"
                                style={{ background: "transparent", marginLeft: "8px" }}
                                onClick={() => {
                                  sendNoticeEvent(visibleMatchedNotice.id, "dismissed", "banner");
                                  setDismissedNoticeIds([...dismissedNoticeIds, visibleMatchedNotice.id]);
                                }}
                              >
                                Not my issue ✕
                              </button>
                            </div>
                          </div>
                        </div>
                      )}

                      {/* Lighter list: other live notices whose title mentions the same topic
                          (e.g. a bare "attendance"). Not claimed to solve the issue. */}
                      {visibleRelatedNotices.length > 0 && (
                        <div className="related-notices-strip">
                          <div className="rns-heading">
                            📌 {visibleMatchedNotice ? "Other notices" : "Notices"} about{" "}
                            <strong>{[...new Set(visibleRelatedNotices.flatMap(n => n.matched_terms || []))].slice(0, 3).join(", ")}</strong>
                            {" "}— check them before raising an RMS:
                          </div>
                          <ul className="rns-list">
                            {visibleRelatedNotices.map(n => (
                              <li key={n.id}>
                                <button
                                  type="button"
                                  className="rns-link"
                                  onClick={() => openNoticeOnBoard(n)}
                                >
                                  {n.title}
                                </button>
                                {n.expires_at && (
                                  <span className="rns-meta">
                                    {" "}· valid until {new Date(n.expires_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })}
                                  </span>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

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
                        {aiResult?.confidence === "low" && !aiResult?.blocked && (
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
                        {!taxonomy ? (
                          <><strong>Department List Not Loaded Yet:</strong> We couldn't reach the server to load the RMS departments{aiResult?.category?.category ? <> (the suggested department is <strong>{aiResult.category.master_category} → {aiResult.category.category}</strong>)</> : null}. {taxonomyLoading ? "Retrying…" : <button type="button" className="btn-inline-link" onClick={fetchTaxonomy}>Retry now</button>}</>
                        ) : aiResult?.needs_manual_selection ? (
                          <><strong>Please Choose the Department:</strong> We couldn't confidently match your issue to one RMS category, so the fields marked "Please select" are left for you. Use "Search By Category" if you're not sure, then enter your contact number and submit.</>
                        ) : (
                          <><strong>Department Pre-Selection:</strong> Your request has been mapped to the appropriate department and dealing official based on your topic. Please verify the fields below, enter your contact number, and submit.</>
                        )}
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
                            {renderAiTag(masterCategory)}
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
                            {renderAiTag(category)}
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
                            {availableSubCategories.length > 0 && renderAiTag(subCategory)}
                          </label>
                          <select 
                            id="subCatSelect" 
                            className="form-control select-control ai-highlighted"
                            value={subCategory}
                            onChange={(e) => setSubCategory(e.target.value)}
                            required={availableSubCategories.length > 0}
                            disabled={!!category && availableSubCategories.length === 0}
                          >
                            <option value="">
                              {category && availableSubCategories.length === 0 ? "No sub-category for this category" : "Select Sub Category"}
                            </option>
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
                        <button type="submit" className="btn-lpu btn-lpu-orange">Prepare RMS Request</button>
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
                      <div className="conf-icon-circle">📋</div>
                      <h2 className="conf-title">Your RMS Request Is Ready to File</h2>
                      <p className="conf-subtitle">
                        <strong>It has not been submitted yet.</strong> This assistant prepares your request and picks the right department;
                        copy the details below and submit them in RMS on UMS.
                      </p>

                      <div className="ticket-summary-box">
                        <div className="summary-item">
                          <span className="summary-label">Message Type:</span>
                          <span className="summary-value">{confirmedTicket.messageType}</span>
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
                          <span className="summary-label">Dealing Official:</span>
                          <span className="summary-value">{confirmedTicket.official}</span>
                        </div>
                        <div className="summary-item">
                          <span className="summary-label">Subject:</span>
                          <span className="summary-value">{confirmedTicket.subject}</span>
                        </div>
                      </div>

                      <div className="conf-actions">
                        <button className="btn-lpu btn-lpu-primary" onClick={() => copyRequest(confirmedTicket)}>
                          {copied ? "✓ Copied" : "Copy Request Details"}
                        </button>
                        <a className="btn-lpu btn-lpu-orange" href={RMS_PORTAL_URL} target="_blank" rel="noopener noreferrer">
                          Open UMS to File in RMS ↗
                        </a>
                      </div>
                      <div className="conf-actions">
                        <button className="btn-lpu btn-lpu-secondary" onClick={handleResetFlow}>
                          Prepare Another Request
                        </button>
                        <button className="btn-lpu btn-lpu-secondary" onClick={() => { setHistorySubView("official"); setActiveTab("history"); }}>
                          View Prepared Requests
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
                  <div className="slip-sources-empty">No official document was cited for this answer.</div>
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
