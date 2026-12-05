const MAX_RECIPIENTS = 3;
const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

let recipients = ["product-team@groww-pulse.local", "support-ops@groww-pulse.local"];
let activeRunState = null;
const charts = {};

const els = {
  datasetSelect: document.getElementById("datasetSelect"),
  providerSelect: document.getElementById("providerSelect"),
  scrapeLiveToggle: document.getElementById("scrapeLiveToggle"),
  csvUploadInput: document.getElementById("csvUploadInput"),
  newRunBtn: document.getElementById("newRunBtn"),
  stepper: document.getElementById("pipelineStepper"),
  llmKeyBadge: document.getElementById("llmKeyBadge"),
  resendKeyBadge: document.getElementById("resendKeyBadge"),
  rateLimitBadge: document.getElementById("rateLimitBadge"),
  rateLimitBanner: document.getElementById("rateLimitBanner"),
  rateLimitText: document.getElementById("rateLimitText"),
  emailQuotaBadge: document.getElementById("emailQuotaBadge"),
  runStatusBadge: document.getElementById("runStatusBadge"),
  threadMeta: document.getElementById("threadMeta"),
  loadingBanner: document.getElementById("loadingBanner"),
  copySnippetBtn: document.getElementById("copySnippetBtn"),
  recipientChips: document.getElementById("recipientChips"),
  recipientInput: document.getElementById("recipientInput"),
  addRecipientBtn: document.getElementById("addRecipientBtn"),
  recipientCapBadge: document.getElementById("recipientCapBadge"),
  mailingRuleMsg: document.getElementById("mailingRuleMsg"),
  emailSubjectInput: document.getElementById("emailSubjectInput"),
  emailHtmlFrame: document.getElementById("emailHtmlFrame"),
  emailBodyTextarea: document.getElementById("emailBodyTextarea"),
  sendResendBtn: document.getElementById("sendResendBtn"),
  sendStatusBox: document.getElementById("sendStatusBox"),
  reviewSearchInput: document.getElementById("reviewSearchInput"),
  reviewThemeFilter: document.getElementById("reviewThemeFilter"),
  reviewRatingFilter: document.getElementById("reviewRatingFilter"),
  feeOnlyFilter: document.getElementById("feeOnlyFilter"),
};

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdownSimple(mdText) {
  const lines = String(mdText || "").split("\n");
  let html = "";
  let inList = false;

  const formatInline = (text) =>
    escapeHtml(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(https:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');

  for (const raw of lines) {
    const line = raw.trim();
    if (!line) {
      if (inList) { html += "</ul>"; inList = false; }
      continue;
    }
    if (line.startsWith("### ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h4>${formatInline(line.slice(4))}</h4>`;
    } else if (line.startsWith("- ")) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${formatInline(line.slice(2))}</li>`;
    } else if (/^\d+\.\s/.test(line)) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${formatInline(line.replace(/^\d+\.\s/, ""))}</li>`;
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<p>${formatInline(line)}</p>`;
    }
  }
  if (inList) html += "</ul>";
  return html;
}

function setStepperState(activeIdx, allDone = false) {
  const nodes = els.stepper.querySelectorAll(".step");
  nodes.forEach((node) => {
    const idx = Number(node.dataset.step);
    node.classList.remove("active", "done");
    if (allDone || idx < activeIdx) {
      node.classList.add("done");
    } else if (idx === activeIdx) {
      node.classList.add("active");
    }
  });
}

function renderRecipients() {
  els.recipientChips.innerHTML = "";
  recipients.forEach((email, idx) => {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.innerHTML = `${escapeHtml(email)} <button class="chip-remove" type="button" data-idx="${idx}" title="Remove">&times;</button>`;
    els.recipientChips.appendChild(chip);
  });

  els.recipientChips.querySelectorAll(".chip-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      recipients.splice(Number(btn.dataset.idx), 1);
      renderRecipients();
    });
  });

  const count = recipients.length;
  els.recipientCapBadge.textContent = `${count} / ${MAX_RECIPIENTS} recipients`;
  els.recipientCapBadge.className = "badge " + (count >= 1 && count <= MAX_RECIPIENTS ? "badge-green" : "badge-red");
  els.addRecipientBtn.disabled = count >= MAX_RECIPIENTS;
  els.sendResendBtn.disabled = count === 0 || count > MAX_RECIPIENTS;
}

function addRecipientFromInput() {
  const raw = els.recipientInput.value.trim();
  if (!raw) return;
  if (recipients.length >= MAX_RECIPIENTS) {
    els.mailingRuleMsg.textContent = `Maximum ${MAX_RECIPIENTS} recipients allowed per dispatch.`;
    els.mailingRuleMsg.style.color = "#dc2626";
    return;
  }
  if (!EMAIL_RE.test(raw)) {
    els.mailingRuleMsg.textContent = `Please enter a valid email address ("${raw}").`;
    els.mailingRuleMsg.style.color = "#dc2626";
    return;
  }
  if (!recipients.some((r) => r.toLowerCase() === raw.toLowerCase())) {
    recipients.push(raw);
  }
  els.recipientInput.value = "";
  els.mailingRuleMsg.textContent = `Limited to ${MAX_RECIPIENTS} recipients per dispatch.`;
  els.mailingRuleMsg.style.color = "";
  renderRecipients();
}

function destroyChart(key) {
  if (charts[key]) {
    charts[key].destroy();
    delete charts[key];
  }
}

function renderCharts(intel) {
  destroyChart("happySad");
  const weekly = intel.weekly_trends || [];
  charts.happySad = new Chart(document.getElementById("happySadTrendChart"), {
    data: {
      labels: weekly.map((w) => w.week_label),
      datasets: [
        {
          type: "line",
          label: "Happy Share (4–5★ %)",
          data: weekly.map((w) => w.happy_pct ?? 0),
          borderColor: "#00b386",
          backgroundColor: "rgba(0, 179, 134, 0.14)",
          fill: true,
          tension: 0.3,
          yAxisID: "yPct",
        },
        {
          type: "line",
          label: "Sad Share (1–2★ %)",
          data: weekly.map((w) => w.sad_pct ?? 0),
          borderColor: "#ef4444",
          backgroundColor: "rgba(239, 68, 68, 0.10)",
          fill: true,
          tension: 0.3,
          yAxisID: "yPct",
        },
        {
          type: "bar",
          label: "Happy Count (4–5★)",
          data: weekly.map((w) => w.happy_count ?? 0),
          backgroundColor: "rgba(16, 185, 129, 0.25)",
          borderRadius: 4,
          yAxisID: "yCnt",
        },
        {
          type: "bar",
          label: "Sad Count (1–2★)",
          data: weekly.map((w) => w.sad_count ?? w.negative_count ?? 0),
          backgroundColor: "rgba(239, 68, 68, 0.25)",
          borderRadius: 4,
          yAxisID: "yCnt",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        yPct: {
          min: 0,
          max: 100,
          position: "left",
          title: { display: true, text: "Sentiment Share (%)" },
        },
        yCnt: {
          beginAtZero: true,
          position: "right",
          grid: { drawOnChartArea: false },
          title: { display: true, text: "Weekly Count" },
        },
      },
    },
  });

  destroyChart("weekly");
  charts.weekly = new Chart(document.getElementById("weeklyTrendChart"), {
    data: {
      labels: weekly.map((w) => w.week_label),
      datasets: [
        {
          type: "bar",
          label: "Reviews",
          data: weekly.map((w) => w.review_count),
          backgroundColor: "rgba(0, 179, 134, 0.22)",
          borderColor: "#00b386",
          borderWidth: 1,
          borderRadius: 4,
          yAxisID: "y",
        },
        {
          type: "line",
          label: "Avg Rating",
          data: weekly.map((w) => w.avg_rating),
          borderColor: "#0f172a",
          backgroundColor: "#0f172a",
          tension: 0.3,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: { beginAtZero: true, title: { display: true, text: "Reviews" } },
        y1: { min: 1, max: 5, position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "Avg ★" } },
      },
    },
  });

  destroyChart("themes");
  const themes = intel.themes || [];
  charts.themes = new Chart(document.getElementById("themeClusterChart"), {
    type: "bar",
    data: {
      labels: themes.map((t) => t.name.length > 28 ? t.name.slice(0, 26) + "…" : t.name),
      datasets: [
        {
          label: "Positive / Neutral",
          data: themes.map((t) => Math.max(0, t.review_count - t.negative_count)),
          backgroundColor: "#00b386",
          borderRadius: 4,
        },
        {
          label: "Negative (≤2★)",
          data: themes.map((t) => t.negative_count),
          backgroundColor: "#ef4444",
          borderRadius: 4,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      scales: { x: { stacked: true }, y: { stacked: true } },
    },
  });

  destroyChart("ratings");
  const rDist = intel.rating_distribution || {};
  charts.ratings = new Chart(document.getElementById("ratingDistChart"), {
    type: "bar",
    data: {
      labels: ["1★", "2★", "3★", "4★", "5★"],
      datasets: [
        {
          label: "Reviews",
          data: ["1", "2", "3", "4", "5"].map((k) => rDist[k] || 0),
          backgroundColor: ["#ef4444", "#f97316", "#eab308", "#34d399", "#00b386"],
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
    },
  });

  destroyChart("fees");
  const fees = intel.fee_breakdown || [];
  charts.fees = new Chart(document.getElementById("feeBreakdownChart"), {
    type: "bar",
    data: {
      labels: fees.map((f) => f.label),
      datasets: [
        {
          label: "Total Mentions",
          data: fees.map((f) => f.total_mentions),
          backgroundColor: "#94a3b8",
          borderRadius: 4,
        },
        {
          label: "Negative (≤3★)",
          data: fees.map((f) => f.negative_mentions),
          backgroundColor: "#dc2626",
          borderRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
    },
  });
}

function renderReviewsTable() {
  const reviews = (activeRunState?.intelligence?.recent_reviews) || [];
  const search = els.reviewSearchInput.value.trim().toLowerCase();
  const themeVal = els.reviewThemeFilter.value;
  const ratingVal = els.reviewRatingFilter.value;
  const feeOnly = els.feeOnlyFilter.checked;

  const filtered = reviews.filter((r) => {
    if (themeVal !== "all" && r.theme !== themeVal) return false;
    if (ratingVal !== "all" && String(r.rating) !== ratingVal) return false;
    if (feeOnly && !r.is_fee_related) return false;
    if (search && !r.review_text.toLowerCase().includes(search)) return false;
    return true;
  });

  const tbody = document.getElementById("reviewsTableBody");
  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="4" class="muted-hint">No matching reviews found.</td></tr>';
    return;
  }

  tbody.innerHTML = filtered
    .slice(0, 50)
    .map(
      (r) => `
      <tr>
        <td style="white-space:nowrap;">${escapeHtml(r.date.slice(0, 10))}</td>
        <td><span class="badge ${r.rating <= 2 ? "badge-red" : r.rating >= 4 ? "badge-green" : "badge-warn"}">${r.rating}★</span></td>
        <td>${escapeHtml(r.theme)}${r.is_fee_related ? ' <span class="badge badge-warn">Fee</span>' : ""}</td>
        <td>${escapeHtml(r.review_text)}</td>
      </tr>`
    )
    .join("");
}

function formatDelta(val, suffix = "") {
  if (!val) return `0${suffix} WoW`;
  const sign = val > 0 ? "+" : "";
  return `${sign}${val}${suffix} WoW`;
}

function renderCurrentWeekSection(cw) {
  const section = document.getElementById("currentWeekSection");
  if (!section || !cw) {
    if (section) section.style.display = "none";
    return;
  }
  section.style.display = "";
  document.getElementById("cwDateRange").textContent = `${cw.start_date} to ${cw.end_date}`;
  document.getElementById("cwTotalReviews").textContent = cw.total_reviews.toLocaleString();
  document.getElementById("cwVolumeDelta").textContent = `${formatDelta(cw.wow_volume_delta)} vs prior week`;
  document.getElementById("cwHappyPct").textContent = `${cw.happy_pct}%`;
  document.getElementById("cwHappySub").textContent = `${cw.happy_count} happy (${formatDelta(cw.wow_happy_pct_delta, " pts")})`;
  document.getElementById("cwSadPct").textContent = `${cw.sad_pct}%`;
  document.getElementById("cwSadSub").textContent = `${cw.sad_count} sad (${formatDelta(cw.wow_sad_pct_delta, " pts")})`;
  document.getElementById("cwAvgRating").textContent = `${cw.avg_rating} ★ (${formatDelta(cw.wow_rating_delta, "★")})`;
  document.getElementById("cwTopFeeTitle").textContent =
    `${cw.identified_fee_issue.issue_title} (${cw.identified_fee_issue.negative_mention_count}/${cw.identified_fee_issue.mention_count} neg)`;

  document.getElementById("cwThemesList").innerHTML = (cw.top_3_themes || [])
    .map(
      (t) => `
      <div class="item-card">
        <div class="item-card-head">
          <span class="item-card-title">${escapeHtml(t.name)}</span>
          <span class="item-card-meta">${t.review_count} (${t.share_pct}%) · ${t.avg_rating}★</span>
        </div>
        <p class="item-card-summary">${escapeHtml(t.description)}</p>
      </div>`
    )
    .join("");

  document.getElementById("cwQuotesList").innerHTML = (cw.extracted_quotes || [])
    .map(
      (q) => `
      <div class="item-card">
        <div class="item-card-head">
          <span class="badge ${q.rating <= 2 ? "badge-red" : q.rating >= 4 ? "badge-green" : "badge-warn"}">${q.rating}★</span>
          <span class="item-card-meta">${escapeHtml(q.date.slice(0, 10))} · ${escapeHtml(q.theme)}</span>
        </div>
        <blockquote class="item-card-quote">"${escapeHtml(q.quote)}"</blockquote>
      </div>`
    )
    .join("");
}

function renderDashboard(data) {
  activeRunState = data;
  const intel = data.intelligence;
  const dash = data.dashboard;
  const pulse = data.pulse;
  const explainer = data.explainer;
  const verifier = data.verification_report;
  const emailPayload = data.email_payload;
  const mcpRes = data.mcp_result || {};

  const negTotal = (intel.rating_distribution["1"] || 0) + (intel.rating_distribution["2"] || 0);
  const negPct = ((negTotal / Math.max(1, intel.total_reviews)) * 100).toFixed(1);

  els.threadMeta.textContent = `run: ${data.thread_id}`;
  els.runStatusBadge.textContent = data.status === "completed" ? "Up to date" : data.status;
  els.runStatusBadge.className = "badge " + (data.status === "completed" ? "badge-green" : "badge-red");

  document.getElementById("execHeadline").textContent = dash.headline;
  document.getElementById("execSummary").textContent = dash.executive_summary;
  document.getElementById("statTotalReviews").textContent = intel.total_reviews.toLocaleString();
  document.getElementById("statDateWindow").textContent = `${intel.date_range_start} to ${intel.date_range_end}`;
  document.getElementById("statAvgRating").textContent = `${intel.avg_rating} ★`;
  document.getElementById("statFeeMentions").textContent = `${intel.identified_fee_issue.mention_count} mentions`;
  document.getElementById("statFeeTitle").textContent = intel.identified_fee_issue.issue_title;
  document.getElementById("statNegShare").textContent = `${negPct}%`;
  document.getElementById("statNegCount").textContent = `${negTotal.toLocaleString()} reviews rated 1–2★`;

  renderCurrentWeekSection(intel.current_week);
  const dispatchHint = document.getElementById("dispatchScopeHint");
  if (dispatchHint && intel.current_week) {
    dispatchHint.textContent =
      `Scoped strictly to this week (${intel.current_week.start_date} to ${intel.current_week.end_date}, ${intel.current_week.total_reviews} reviews) — synced to internal notes and staged as an email draft below.`;
  }

  const vPill = document.getElementById("verifierPill");
  vPill.textContent = verifier.approved
    ? `QA Passed · ${Math.round(verifier.confidence * 100)}%`
    : "QA Attention Needed";
  vPill.className = "verifier-pill " + (verifier.approved ? "badge-green" : "badge-red");

  document.getElementById("synthesisModeTag").textContent =
    dash.synthesis_mode.startsWith("llm") ? "AI-assisted forecast from current review volume" : "Rule-based forecast";

  document.getElementById("kpiImpactGrid").innerHTML = (dash.kpi_impacts || [])
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-card-top">
          <span class="kpi-metric">${escapeHtml(k.metric)}</span>
          <span class="badge badge-green">${k.direction === "down" ? "↓" : "↑"}</span>
        </div>
        <div class="kpi-impact">${escapeHtml(k.estimated_impact)}</div>
        <div class="kpi-vol">${escapeHtml(k.affected_volume)}</div>
        <p class="kpi-rationale">${escapeHtml(k.rationale)}</p>
      </div>`
    )
    .join("");

  renderCharts(intel);

  const renderItems = (items) =>
    (items || [])
      .map(
        (item) => `
      <div class="item-card">
        <div class="item-card-head">
          <span class="item-card-title">${escapeHtml(item.title)}</span>
          <span class="item-card-meta">${item.count} reviews · ${item.avg_rating}★</span>
        </div>
        <p class="item-card-summary">${escapeHtml(item.summary)}</p>
        <blockquote class="item-card-quote">"${escapeHtml(item.sample_quote)}"</blockquote>
      </div>`
      )
      .join("");

  document.getElementById("winsList").innerHTML = renderItems(dash.common_wins);
  document.getElementById("issuesList").innerHTML = renderItems(dash.common_issues);

  document.getElementById("pulseWordBadge").textContent = `${pulse.word_count} words`;
  document.getElementById("pulseContent").innerHTML = renderMarkdownSimple(pulse.markdown);

  document.getElementById("explainerBadge").textContent = `Updated ${explainer.last_checked}`;
  document.getElementById("explainerContent").innerHTML = renderMarkdownSimple(explainer.markdown);

  document.getElementById("actionMatrixBody").innerHTML = (dash.action_matrix || [])
    .map(
      (a) => `
      <tr>
        <td>${escapeHtml(a.action)}</td>
        <td>${escapeHtml(a.owner)}</td>
        <td><span class="badge badge-green">${escapeHtml(a.impact)}</span></td>
        <td><span class="badge badge-soft">${escapeHtml(a.effort)}</span></td>
      </tr>`
    )
    .join("");

  const evalRep = data.eval_report;
  const passedCount = (verifier.checks || []).filter((c) => c.passed).length;
  const evalBadgeText = evalRep
    ? ` · Eval Score: ${Math.round((evalRep.overall_score || 0) * 100)}%`
    : "";
  document.getElementById("verifierConfBadge").textContent = `${passedCount}/${(verifier.checks || []).length} checks${evalBadgeText}`;
  document.getElementById("verifierReasoning").textContent = verifier.reasoning;

  const evalRowsHtml = (evalRep?.metrics || []).map(
    (m) => `
      <div class="check-row">
        <span class="status-dot ${m.passed ? "pass" : "fail"}"></span>
        <div><strong>[Eval · ${Math.round(m.score * 100)}%] ${escapeHtml(m.name)}</strong> — ${escapeHtml(m.detail)}</div>
      </div>`
  );
  const checkRowsHtml = (verifier.checks || []).map(
    (c) => `
      <div class="check-row">
        <span class="status-dot ${c.passed ? "pass" : "fail"}"></span>
        <div><strong>${escapeHtml(c.name)}</strong> — ${escapeHtml(c.detail)}</div>
      </div>`
  );
  document.getElementById("verifierChecksList").innerHTML = [...evalRowsHtml, ...checkRowsHtml].join("");

  const currentTheme = els.reviewThemeFilter.value;
  els.reviewThemeFilter.innerHTML =
    '<option value="all">All Themes</option>' +
    (intel.themes || []).map((t) => `<option value="${escapeHtml(t.name)}">${escapeHtml(t.name)}</option>`).join("");
  if ([...els.reviewThemeFilter.options].some((o) => o.value === currentTheme)) {
    els.reviewThemeFilter.value = currentTheme;
  }
  renderReviewsTable();

  document.getElementById("mcpDocBadge").textContent =
    mcpRes.append_to_doc?.status === "appended" ? "Notes Log: Synced" : "Notes Log: Blocked";
  document.getElementById("mcpDraftBadge").textContent =
    mcpRes.create_email_draft?.status === "draft_created"
      ? `Draft: ${mcpRes.create_email_draft.draft_id}`
      : "Draft: Blocked";

  els.emailSubjectInput.value = emailPayload.subject || "";
  els.emailBodyTextarea.value = emailPayload.body || "";
  els.emailHtmlFrame.srcdoc = data.email_html || "<p>No preview available</p>";
  renderRecipients();
}

function updateRateLimitBadge(rl) {
  if (!rl) return;
  els.rateLimitBadge.textContent = `Quota: ${rl.remaining}/${rl.limit} left (15m)`;
  els.rateLimitBadge.className = "badge " + (rl.remaining > 0 ? "badge-soft" : "badge-warn");
  if (rl.remaining === 0 && rl.retry_after_seconds > 0) {
    const mins = Math.floor(rl.retry_after_seconds / 60);
    const secs = rl.retry_after_seconds % 60;
    const waitStr = mins ? `${mins}m ${secs}s` : `${secs}s`;
    els.rateLimitText.textContent = `Refresh limit reached (${rl.limit}/${rl.limit} per 15 mins). Next refresh available in ${waitStr}.`;
    els.rateLimitBanner.classList.remove("hidden");
  } else {
    els.rateLimitBanner.classList.add("hidden");
  }
}

async function loadLatestCachedRun() {
  try {
    const resp = await fetch("/api/runs/latest");
    if (!resp.ok) return;
    const data = await resp.json();
    setStepperState(5, true);
    renderDashboard(data);
    if (data.rate_limit) updateRateLimitBadge(data.rate_limit);
  } catch {
    // No cached run available
  }
}

async function startNewRun() {
  els.newRunBtn.disabled = true;
  els.loadingBanner.classList.remove("hidden");
  els.runStatusBadge.textContent = "Analyzing...";
  els.runStatusBadge.className = "badge badge-warn";
  els.sendStatusBox.classList.add("hidden");

  let stepTick = 1;
  setStepperState(1, false);
  const timer = setInterval(() => {
    if (stepTick < 4) {
      stepTick += 1;
      setStepperState(stepTick, false);
    }
  }, 650);

  try {
    const resp = await fetch("/api/runs/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset: els.datasetSelect.value,
        scrape_live: els.scrapeLiveToggle.checked,
        provider: els.providerSelect.value,
        recipients: recipients,
      }),
    });
    const data = await resp.json();
    if (resp.status === 429) {
      clearInterval(timer);
      const detail = data.detail || {};
      updateRateLimitBadge(detail.rate_limit);
      els.rateLimitText.textContent = detail.message || "Rate limit reached (max 3 refreshes per 15 mins).";
      els.rateLimitBanner.classList.remove("hidden");
      els.runStatusBadge.textContent = "Rate Limited";
      els.runStatusBadge.className = "badge badge-warn";
      await loadLatestCachedRun();
      return;
    }
    if (!resp.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Pipeline run failed");

    clearInterval(timer);
    setStepperState(5, true);
    renderDashboard(data);
    if (data.rate_limit) updateRateLimitBadge(data.rate_limit);
  } catch (err) {
    clearInterval(timer);
    els.runStatusBadge.textContent = "Run Error";
    els.runStatusBadge.className = "badge badge-red";
    alert(err.message);
  } finally {
    els.loadingBanner.classList.add("hidden");
    els.newRunBtn.disabled = false;
  }
}

async function handleCsvUpload(file) {
  if (!file) return;
  els.loadingBanner.classList.remove("hidden");
  setStepperState(1, false);
  const formData = new FormData();
  formData.append("file", file);
  formData.append("provider", els.providerSelect.value);
  formData.append("recipients_raw", recipients.join(", "));

  try {
    const resp = await fetch("/api/runs/upload", { method: "POST", body: formData });
    const data = await resp.json();
    if (resp.status === 429) {
      const detail = data.detail || {};
      updateRateLimitBadge(detail.rate_limit);
      els.rateLimitText.textContent = detail.message || "Rate limit reached (max 3 refreshes per 15 mins).";
      els.rateLimitBanner.classList.remove("hidden");
      return;
    }
    if (!resp.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Upload failed");
    setStepperState(5, true);
    renderDashboard(data);
    if (data.rate_limit) updateRateLimitBadge(data.rate_limit);
  } catch (err) {
    alert(err.message);
  } finally {
    els.loadingBanner.classList.add("hidden");
    els.csvUploadInput.value = "";
  }
}

function updateEmailQuotaBadge(rl) {
  if (!rl || !els.emailQuotaBadge) return;
  els.emailQuotaBadge.textContent = `Send Quota: ${rl.remaining}/${rl.limit} left (30m)`;
  els.emailQuotaBadge.className = "badge " + (rl.remaining > 0 ? "badge-soft" : "badge-warn");
}

async function sendEmailViaResend() {
  if (recipients.length === 0 || recipients.length > MAX_RECIPIENTS) {
    els.sendStatusBox.textContent = `Provide between 1 and ${MAX_RECIPIENTS} valid recipient emails.`;
    els.sendStatusBox.className = "send-status err";
    els.sendStatusBox.classList.remove("hidden");
    return;
  }

  els.sendResendBtn.disabled = true;
  els.sendResendBtn.textContent = "Sending...";
  try {
    const resp = await fetch("/api/send-email", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        recipients: recipients,
        subject: els.emailSubjectInput.value,
        text_body: els.emailBodyTextarea.value,
        pulse_markdown: activeRunState?.pulse?.markdown || "",
        explainer_markdown: activeRunState?.explainer?.markdown || "",
      }),
    });
    const data = await resp.json();
    if (resp.status === 429) {
      const detail = data.detail || {};
      updateEmailQuotaBadge(detail.rate_limit);
      throw new Error(detail.message || "Email send rate limit reached (max 5 per 30 mins).");
    }
    if (!resp.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "Failed to send email");
    }

    if (data.email_rate_limit) updateEmailQuotaBadge(data.email_rate_limit);
    els.sendStatusBox.textContent = `Dispatched (${data.email_id || "ok"}) to ${data.recipients.join(", ")}`;
    els.sendStatusBox.className = "send-status ok";
    els.sendStatusBox.classList.remove("hidden");
  } catch (err) {
    els.sendStatusBox.textContent = err.message;
    els.sendStatusBox.className = "send-status err";
    els.sendStatusBox.classList.remove("hidden");
  } finally {
    els.sendResendBtn.textContent = "Send Weekly Brief";
    renderRecipients();
  }
}

els.copySnippetBtn.addEventListener("click", async () => {
  const md = activeRunState?.explainer?.markdown;
  if (!md) return;
  try {
    await navigator.clipboard.writeText(md);
    els.copySnippetBtn.textContent = "Copied";
    setTimeout(() => { els.copySnippetBtn.textContent = "Copy Snippet"; }, 1600);
  } catch {
    els.copySnippetBtn.textContent = "Copy failed";
  }
});

els.newRunBtn.addEventListener("click", startNewRun);
els.csvUploadInput.addEventListener("change", (e) => handleCsvUpload(e.target.files[0]));
els.addRecipientBtn.addEventListener("click", addRecipientFromInput);
els.recipientInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    addRecipientFromInput();
  }
});
els.sendResendBtn.addEventListener("click", sendEmailViaResend);

[els.reviewSearchInput, els.reviewThemeFilter, els.reviewRatingFilter, els.feeOnlyFilter].forEach((ctrl) =>
  ctrl.addEventListener("input", renderReviewsTable)
);

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const isHtml = btn.dataset.tab === "html";
    els.emailHtmlFrame.classList.toggle("hidden", !isHtml);
    els.emailBodyTextarea.classList.toggle("hidden", isHtml);
  });
});

async function loadApiKeyStatus() {
  try {
    const resp = await fetch("/api/health");
    if (!resp.ok) return;
    const h = await resp.json();

    const configured = h.configured_llm_providers || {};
    const activeList = Object.entries(configured)
      .filter(([, present]) => Boolean(present))
      .map(([name]) => name);

    if (h.llm_active) {
      const others = activeList.filter((n) => n !== h.llm_provider);
      const suffix = others.length ? ` (+${others.join(", ")})` : "";
      els.llmKeyBadge.textContent = `LLM Key: ${h.llm_provider}${suffix}`;
      els.llmKeyBadge.className = "badge badge-green";
      els.llmKeyBadge.title = `Active model: ${h.llm_model || "default"}`;
    } else {
      els.llmKeyBadge.textContent = "LLM Key: None (Local Rules)";
      els.llmKeyBadge.className = "badge badge-warn";
    }

    if (h.resend_configured) {
      els.resendKeyBadge.textContent = "Resend: Ready";
      els.resendKeyBadge.className = "badge badge-green";
    } else {
      els.resendKeyBadge.textContent = "Resend: Key Missing";
      els.resendKeyBadge.className = "badge badge-soft";
    }

    if (h.rate_limit) {
      updateRateLimitBadge(h.rate_limit);
    }
    if (h.email_rate_limit) {
      updateEmailQuotaBadge(h.email_rate_limit);
    }

    // Annotate provider dropdown options with key availability
    [...els.providerSelect.options].forEach((opt) => {
      if (opt.value in configured) {
        const labelBase = opt.textContent.replace(/\s*\((Key Set|No Key)\)$/, "");
        opt.textContent = `${labelBase} (${configured[opt.value] ? "Key Set" : "No Key"})`;
      }
    });
  } catch {
    els.llmKeyBadge.textContent = "LLM Key: Unknown";
  }
}

window.addEventListener("DOMContentLoaded", () => {
  renderRecipients();
  loadApiKeyStatus();
  startNewRun();
});
