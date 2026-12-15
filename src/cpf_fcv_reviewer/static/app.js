// The server supplies its WSGI mount; root hosting keeps existing URLs and keys.
const appRoot = (document.body?.dataset?.appRoot || "").replace(/\/+$/, "");
const assessmentStorageKey = `cpf_fcv_assessment_id${appRoot}`;
const countryStorageKey = `cpf_fcv_country${appRoot}`;
function appUrl(path) {
  return `${appRoot}${path}`;
}

const form = document.querySelector("#review-form");
const landingView = document.querySelector("#landing-view");
const landingHero = document.querySelector("#landing-hero");
const landingNotice = document.querySelector("#landing-notice");
const reviewWorkspace = document.querySelector("#review-workspace");
const progress = document.querySelector("#progress");
const progressTitle = document.querySelector("#progress-title") || document.createElement("h2");
const progressFill = document.querySelector("#progress-fill") || document.createElement("span");
const progressMessage = document.querySelector("#progress-message") || progress;
const queueNotice = document.querySelector("#queue-notice") || document.createElement("p");
const progressSteps = Array.from(document.querySelectorAll?.("[data-progress-step]") || []);
const progressStatusSlots = Array.from(document.querySelectorAll?.("[data-progress-status]") || []);
const progressCountry = document.querySelector("#progress-country") || document.createElement("p");
const elapsedTime = document.querySelector("#elapsed-time") || document.createElement("span");
const remainingTime = document.querySelector("#remaining-time") || document.createElement("span");
const guidanceCard = document.querySelector("#guidance-card") || document.createElement("p");
const progressKicker = document.querySelector("#progress-kicker") || document.createElement("p");
const progressStepList = document.querySelector("#progress-steps") || document.createElement("ol");
const progressTiming = document.querySelector(".progress-timing") || document.createElement("p");
const whileWeWork = document.querySelector("#while-we-work") || document.createElement("aside");
const progressKeepOpen = document.querySelector(".progress-keep-open") || document.createElement("p");
const results = document.querySelector("#results");
const resultTitle = document.querySelector("#result-title") || document.createElement("h2");
const resultContext = document.querySelector("#result-context") || document.createElement("p");
const summaryPanel = document.querySelector("#summary-panel") || results;
const detailedPanel = document.querySelector("#detailed-panel") || results;
let currentReviewResult = null;
const resultTabs = Array.from(document.querySelectorAll?.('[role="tab"][data-result-view]') || []);
const assistantCard = document.querySelector("#assistant-card") || document.createElement("section");
const assistantConversation = document.querySelector("#assistant-conversation") || document.createElement("div");
const assistantForm = document.querySelector("#assistant-form") || document.createElement("form");
const assistantInput = document.querySelector("#assistant-input") || document.createElement("textarea");
const assistantSend = document.querySelector("#assistant-send") || document.createElement("button");
const assistantStatus = document.querySelector("#assistant-status") || document.createElement("p");
const actions = document.querySelector("#actions");
const returnToIntake = document.querySelector("#return-to-intake");
const retryReviewButton = document.querySelector("#retry-review") || document.createElement("button");
const researchRecovery = document.querySelector("#research-recovery") || document.createElement("section");
const researchRecoveryHeading = document.querySelector("#research-recovery-heading") || document.createElement("h2");
const researchRecoveryMessage = document.querySelector("#research-recovery-message") || document.createElement("p");
const retryResearchButton = document.querySelector("#retry-research") || document.createElement("button");
const primaryFileInput = document.querySelector("#cpf");
const packageFileInput = document.querySelector("#package-documents");
const contextFileInput = document.querySelector("#context-documents");
const uploadSummary = document.querySelector("#upload-summary");
const countryInput = document.querySelector("#country");
const countryDetection = document.querySelector("#country-detection");
const submitButton = document.querySelector("#submit-review");
const processDialog = document.querySelector("#process-dialog");
const openProcessDialog = document.querySelector("#open-process-dialog");
const closeProcessDialog = document.querySelector("#close-process-dialog");
const resetReviewButton = document.querySelector("#reset-review");
const saveSessionButton = document.querySelector("#save-session-json");
const loadSessionButton = document.querySelector("#load-session-json");
const landingLoadSessionButton = document.querySelector("#landing-load-session");
const loadSessionInput = document.querySelector("#load-session-input");
const evidenceStatus = document.querySelector("#evidence-status") || document.createElement("aside");
const evidenceStatusLabel = document.querySelector("#evidence-status-label") || document.createElement("strong");
const evidenceStatusLimitation = document.querySelector("#evidence-status-limitation") || document.createElement("span");
let assessmentId = sessionStorage.getItem(assessmentStorageKey) || "";
const savedCountry = sessionStorage.getItem(countryStorageKey) || "";
if (assessmentId && savedCountry && savedCountry !== assessmentId) {
  countryInput.value = savedCountry;
}
let activeEventSource;
let operationEpoch = 0;
let resetPending = false;
let detectionPending = false;
let countryRequiresConfirmation = false;
let countryCorrection;
let downloadError;
let detectionEpoch = 0;
let assistantStreaming = false;
let assistantHistoryEpoch = 0;
let assistantRequestEpoch = 0;
const RESULT_RETRY_LIMIT = 3;
const RESULT_RETRY_DELAY_MS = 250;
const SOURCE_ERROR_LIMIT = 2;
const retryableResearchCodes = new Set([
  "research_provider_failed",
  "research_timeout",
  "research_malformed",
  "research_insufficient",
]);
const retryableReviewCodes = new Set([
  "review_failed",
  "review_schema_invalid",
  "model_timeout",
  "model_capacity",
]);

const stageOrder = ["documents", "research", "note"];
const progressPercent = {documents: 18, research: 58, note: 88};
const stageEstimates = {
  documents: [45, 120],
  research: [90, 300],
  note: [90, 240],
};
const guidanceCards = [
  "Strong FCV reviews connect country drivers, portfolio implications, delivery arrangements, and results.",
  "A useful recommendation identifies both the change and where it belongs in the draft.",
  "Uploaded diagnostics and independently retrieved public evidence remain clearly separated.",
];

const progressLabels = {
  extract: "Reading the submitted documents",
  resolve_sources: "Selecting the submitted evidence",
  research: "Checking recent public country evidence",
  build_evidence: "Cross-checking evidence across institutional sources",
  map: "Connecting evidence to the review focus",
  review: "Drafting findings and practical options",
  validate: "Validating the review and evidence links",
  render: "Preparing the final readout",
  research_attempt: "Checking recent public country evidence",
  research_retry: "Working from available country evidence",
  research_sufficient: "Current country evidence established",
  research_reduced: "Current country evidence partially established",
  research_document_led: "Working from the submitted evidence",
  research_curated_recovery: "Cross-checking available institutional evidence",
  package_plan: "Reading every supporting document in full",
  document_digest_progress: "Summarising the largest supporting documents",
};

const sseStageMap = {
  extract: "documents",
  resolve_sources: "documents",
  research: "research",
  research_attempt: "research",
  research_retry: "research",
  research_sufficient: "research",
  research_reduced: "research",
  research_document_led: "research",
  research_curated_recovery: "research",
  build_evidence: "note",
  package_plan: "note",
  document_digest_progress: "note",
  map: "note",
  review: "note",
  validate: "note",
  render: "note",
};

const evidenceStatusLabels = {
  full: "Current evidence established",
  reduced: "Current evidence partially established",
  document_led: "Review based primarily on submitted documents",
};
const COUNTRY_DETECTION_MAX_BYTES = 10 * 1024 * 1024;
const PACKAGE_MAX_DOCUMENTS = 10;
const CONTEXT_MAX_DOCUMENTS = 10;
const UPLOAD_MAX_BYTES = 80 * 1024 * 1024;
let uploadLimitExceeded = false;

const assessmentStatusLabels = {
  aligned: "Aligned",
  partially_aligned: "Partially aligned",
  not_evidenced: "Not evidenced",
  not_assessable: "Not assessable",
};

const strategyShiftLabels = {
  anticipate_better: "Anticipate better",
  differentiated_approach: "Differentiated approach",
  one_wbg_jobs: "One WBG approach to jobs",
  toolkit_partnerships_staffing: "Toolkit, partnerships, and staffing",
};

const gapLocusLabels = {
  cpf_narrative: "CPF narrative",
  results_framework: "Results framework",
  delivery_arrangements: "Delivery arrangements",
  monitoring_adaptation: "Monitoring and adaptation",
  downstream_operationalization: "Downstream operationalization",
};

const CORE_QUESTION_LABELS = {
  drivers_priorities: "Drivers and priorities",
  actions_commitment: "Priority reforms and government commitment",
  program_implications: "Program implications",
  if_then_calibration: "Adapting to changing conditions",
};

const REVIEW_STAGE_LABELS = {
  early_drafting: "Early drafting / PCN",
  concept_review: "Concept review",
  decision_review: "Decision review",
  roc_oc: "ROC / OC",
  finalization: "Finalization",
  response_to_comments: "Response to comments",
};

const CORE_QUESTION_EXPLANATIONS = {
  drivers_priorities: "Does the CPF show how the main FCV drivers and sources of resilience shaped its priorities?",
  actions_commitment: "Which priority reforms and trajectory-shifting actions matter most, and what evidence supports the authorities' commitment and capacity to deliver them?",
  program_implications: "What does this mean for the program's priorities, sequencing, geographic focus and delivery arrangements?",
  if_then_calibration: "Does the CPF explain how engagement would change if FCV conditions improve or deteriorate, and what conditional scenarios are warranted where that link is missing?",
};

let latestAssistantHistory = [];
const sessionCacheKey = "cpf-screener-session-cache";

let journeyStartedAt;
let journeyStageStartedAt;
let journeyCurrentStage = "documents";
let journeyClock;
let guidanceRotation;
let guidanceIndex = 0;

function formatElapsed(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${remainder}`;
}

function approximateMinutes(seconds) {
  return Math.max(1, Math.ceil(seconds / 60));
}

function formatRemainingTime(minimumMinutes, maximumMinutes) {
  if (minimumMinutes === 1 && maximumMinutes === 1) {
    return "About 1 minute remaining";
  }
  return `About ${minimumMinutes}-${maximumMinutes} minutes remaining`;
}

function updateJourneyClock() {
  if (!journeyStartedAt) return;
  const currentTime = performance.now();
  const elapsedSeconds = Math.max(0, (currentTime - journeyStartedAt) / 1000);
  const stageIndex = stageOrder.indexOf(journeyCurrentStage);
  const currentStageElapsed = Math.max(0, (currentTime - journeyStageStartedAt) / 1000);
  const remaining = stageOrder.slice(Math.max(0, stageIndex)).reduce(
    (range, stage, index) => {
      const [minimum, maximum] = stageEstimates[stage];
      if (index === 0) {
        return [
          range[0] + Math.max(1, minimum - currentStageElapsed),
          range[1] + Math.max(1, maximum - currentStageElapsed),
        ];
      }
      return [range[0] + minimum, range[1] + maximum];
    },
    [0, 0],
  );
  const minimumMinutes = approximateMinutes(remaining[0]);
  const maximumMinutes = Math.max(minimumMinutes, approximateMinutes(remaining[1]));
  elapsedTime.textContent = `${formatElapsed(elapsedSeconds)} elapsed`;
  remainingTime.textContent = formatRemainingTime(minimumMinutes, maximumMinutes);
}

function rotateGuidanceCard() {
  guidanceCard.textContent = guidanceCards[guidanceIndex % guidanceCards.length];
  guidanceIndex += 1;
}

function prefersReducedMotion() {
  return typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function startJourneyClock() {
  stopJourneyClock();
  journeyStartedAt = performance.now();
  journeyStageStartedAt = journeyStartedAt;
  journeyCurrentStage = "documents";
  guidanceIndex = 0;
  rotateGuidanceCard();
  updateJourneyClock();
  if (!prefersReducedMotion()) {
    guidanceRotation = window.setInterval?.(rotateGuidanceCard, 8000);
  }
  journeyClock = window.setInterval?.(updateJourneyClock, 1000);
}

function stopJourneyClock() {
  if (journeyClock !== undefined) window.clearInterval?.(journeyClock);
  if (guidanceRotation !== undefined) window.clearInterval?.(guidanceRotation);
  journeyClock = undefined;
  guidanceRotation = undefined;
  journeyStartedAt = undefined;
  journeyStageStartedAt = undefined;
}

function setProgressStages(activeIndex, complete = false) {
  for (const [index, item] of progressSteps.entries()) {
    const isComplete = complete || index < activeIndex;
    const isActive = !complete && index === activeIndex;
    item.classList.toggle("is-complete", isComplete);
    item.classList.toggle("is-active", isActive);
    if (isActive) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
    const status = progressStatusSlots[index];
    if (status) status.textContent = isComplete ? "Complete" : isActive ? "In progress" : "Waiting";
  }
}

function updateProgress(stage) {
  const group = sseStageMap[stage];
  if (!group) return;
  if (journeyCurrentStage !== group) {
    journeyCurrentStage = group;
    journeyStageStartedAt = performance.now();
  }
  const activeIndex = stageOrder.indexOf(group);
  setProgressStages(activeIndex);
  if (progressFill.style) progressFill.style.width = `${progressPercent[group] || 0}%`;
  progressMessage.textContent = progressLabels[stage] || "Building the review";
  updateJourneyClock();
}

function queueNoticeText(position) {
  return `Your review is queued behind ${position} other ${position === 1 ? "review" : "reviews"}.`;
}

function showQueuePosition(position) {
  const waiting = Number.isInteger(position) && position > 0;
  queueNotice.textContent = waiting ? queueNoticeText(position) : "";
  queueNotice.hidden = !waiting;
}

function resetProgress() {
  showQueuePosition(0);
  stopJourneyClock();
  progressMessage.textContent = "";
  if (progressFill.style) progressFill.style.width = "0%";
  setProgressStages(-1);
  elapsedTime.textContent = "0:00 elapsed";
  remainingTime.textContent = "About 4-11 minutes remaining";
}

// Mirrors export_docx.is_informative_comment_reference: hide placeholder references.
const placeholderCommentReference = /\b(?:not\s+(?:supplied|provided|available|readable)|no\s+(?:comment|review comments?)\b|unavailable|placeholder)/i;
function isInformativeCommentReference(value) {
  const textValue = String(value || "").trim();
  return Boolean(textValue) && !placeholderCommentReference.test(textValue);
}

const failureLabels = {
  model_timeout: "The model timed out. Try the review again.",
  model_capacity: "The model service is at capacity. Please try again later.",
  registry_unavailable: "The approved registry is unavailable.",
  document_unreadable: "The primary document could not be read.",
  document_too_large: "The primary document is too large to review in full. Upload a shorter version, or split the annexes into package documents.",
  diagnostic_coverage_unavailable: "The uploaded diagnostic could not be assessed in full. Upload a shorter or text-searchable version, or start a new review without it.",
  package_coverage_unavailable: "The accompanying package could not be reviewed in full. Upload fewer, shorter, or text-searchable package documents.",
  package_document_count_exceeded: "More than 10 package documents were uploaded. Keep the documents that matter most for this review, or move background material to Wider contextual information.",
  context_document_count_exceeded: "More than 10 wider-context documents were uploaded. Keep the most recent RRA, earlier comments and the analyses that matter most.",
  package_document_too_large: "A package document is longer than 250 pages or 600,000 characters. Split it, or upload only the relevant sections.",
  package_document_unreadable: "A package document has no readable text. Upload a text-searchable PDF, Word document, or text file.",
  review_schema_invalid: "The review could not be completed. The model's draft did not pass the quality checks; retrying usually works.",
  review_failed: "The review could not be completed. This is usually a temporary model-service problem; your files are still held, so you can retry once without uploading again.",
};

function setProgressRunningPresentation(running) {
  progressStepList.hidden = !running;
  progressTiming.hidden = !running;
  whileWeWork.hidden = !running;
  progressKeepOpen.hidden = !running;
  progressKicker.textContent = running ? "BUILDING YOUR FCV REVIEW" : "REVIEW STOPPED";
  progressTitle.textContent = running ? "Building your FCV review" : "The review stopped";
}

function showLanding(notice = "") {
  stopJourneyClock();
  landingView.hidden = false;
  if (landingHero) landingHero.hidden = false;
  reviewWorkspace.hidden = true;
  assistantCard.hidden = true;
  returnToIntake.hidden = true;
  retryReviewButton.hidden = true;
  researchRecovery.hidden = true;
  retryResearchButton.hidden = true;
  landingNotice.textContent = notice;
  landingNotice.hidden = !notice;
}

function showProgress() {
  stopJourneyClock();
  landingView.hidden = true;
  if (landingHero) landingHero.hidden = true;
  landingNotice.hidden = true;
  reviewWorkspace.hidden = false;
  progress.hidden = false;
  setProgressRunningPresentation(true);
  progressTitle.focus({preventScroll: true});
  results.hidden = true;
  assistantCard.hidden = true;
  actions.hidden = true;
  returnToIntake.hidden = true;
  retryReviewButton.hidden = true;
  researchRecovery.hidden = true;
  retryResearchButton.hidden = true;
  progressCountry.textContent = countryInput?.value?.trim()
    ? `For ${countryInput.value.trim()}`
    : "For the selected country";
  startJourneyClock();
  updateProgress("extract");
}

function showResults() {
  stopJourneyClock();
  landingView.hidden = true;
  if (landingHero) landingHero.hidden = true;
  reviewWorkspace.hidden = false;
  progress.hidden = true;
  results.hidden = false;
  assistantCard.hidden = false;
  actions.hidden = false;
  returnToIntake.hidden = true;
  retryReviewButton.hidden = true;
  researchRecovery.hidden = true;
  retryResearchButton.hidden = true;
  assistantSend.disabled = assistantStreaming;
}

function showRecoverableFailure(message, options = {}) {
  showProgress();
  stopJourneyClock();
  resetProgress();
  setProgressRunningPresentation(false);
  progressTitle.focus({preventScroll: true});
  progressMessage.textContent = message;
  retryResearchButton.hidden = true;
  researchRecovery.hidden = true;
  const allowRetry = Boolean(options.retryable && assessmentId);
  retryReviewButton.hidden = !allowRetry;
  retryReviewButton.disabled = !allowRetry;
  returnToIntake.hidden = false;
}

function showResearchFailure(message) {
  showProgress();
  stopJourneyClock();
  resetProgress();
  progress.hidden = true;
  researchRecoveryMessage.textContent = message;
  researchRecovery.hidden = false;
  retryResearchButton.hidden = false;
  retryResearchButton.disabled = false;
  returnToIntake.hidden = false;
  researchRecoveryHeading.focus({preventScroll: true});
}

function text(tag, value, className = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function updateSubmitState() {
  const hasPrimaryFile = Boolean(primaryFileInput?.files?.length);
  submitButton.disabled = detectionPending
    || countryRequiresConfirmation
    || !countryInput.value.trim()
    || !hasPrimaryFile
    || uploadLimitExceeded;
}

function selectedFiles(input) {
  return Array.from(input?.files || []);
}

function formatMegabytes(bytes) {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function updateUploadSummary() {
  const packageFiles = selectedFiles(packageFileInput);
  const contextFiles = selectedFiles(contextFileInput);
  const allFiles = [
    ...selectedFiles(primaryFileInput),
    ...packageFiles,
    ...contextFiles,
  ];
  const totalBytes = allFiles.reduce((sum, file) => sum + (file.size || 0), 0);
  const problems = [];
  if (packageFiles.length > PACKAGE_MAX_DOCUMENTS) {
    problems.push(`Remove ${packageFiles.length - PACKAGE_MAX_DOCUMENTS} package documents: the limit is ${PACKAGE_MAX_DOCUMENTS}.`);
  }
  if (contextFiles.length > CONTEXT_MAX_DOCUMENTS) {
    problems.push(`Remove ${contextFiles.length - CONTEXT_MAX_DOCUMENTS} wider-context documents: the limit is ${CONTEXT_MAX_DOCUMENTS}.`);
  }
  if (totalBytes > UPLOAD_MAX_BYTES) {
    problems.push(`Reduce the upload by ${formatMegabytes(totalBytes - UPLOAD_MAX_BYTES)}: the limit is ${formatMegabytes(UPLOAD_MAX_BYTES)} in total.`);
  }
  uploadLimitExceeded = problems.length > 0;
  if (uploadSummary) {
    if (!allFiles.length) {
      uploadSummary.textContent = "";
    } else if (uploadLimitExceeded) {
      uploadSummary.textContent = problems.join(" ");
    } else {
      uploadSummary.textContent = `${allFiles.length} ${allFiles.length === 1 ? "document" : "documents"}, ${formatMegabytes(totalBytes)}. Every document is read in full; if the package is very large, the largest supporting documents are summarised rather than supplied word for word, and the note says which.`;
    }
  }
  updateSubmitState();
}

function clearCountryCorrection() {
  countryCorrection?.remove();
  countryCorrection = undefined;
}

function showCountryCorrection(suggestedCountry) {
  const normalizedSuggestion = suggestedCountry.trim();
  const wrapper = document.createElement("div");
  wrapper.className = "country-confirmation";
  const label = document.createElement("label");
  label.textContent = normalizedSuggestion
    ? `We detected ${normalizedSuggestion}. Confirm or correct the country.`
    : "We could not identify the country. Enter it to continue.";
  countryCorrection = document.createElement("input");
  countryCorrection.type = "text";
  countryCorrection.value = normalizedSuggestion;
  countryCorrection.autocomplete = "country-name";
  countryCorrection.addEventListener("input", () => {
    countryInput.value = countryCorrection.value.trim();
    countryRequiresConfirmation = !countryInput.value;
    updateSubmitState();
  });
  label.append(countryCorrection);
  wrapper.append(label);
  if (normalizedSuggestion) {
    const acceptSuggested = document.createElement("button");
    acceptSuggested.type = "button";
    acceptSuggested.textContent = "Use detected country";
    acceptSuggested.addEventListener("click", () => {
      countryInput.value = normalizedSuggestion;
      countryRequiresConfirmation = false;
      clearCountryCorrection();
      countryDetection.textContent = `Country confirmed: ${countryInput.value}`;
      updateSubmitState();
      submitButton.focus();
    });
    wrapper.append(acceptSuggested);
  }
  countryDetection.append(wrapper);
}

async function detectCountry() {
  const file = primaryFileInput.files?.[0];
  const requestEpoch = ++detectionEpoch;
  clearCountryCorrection();
  countryInput.value = "";
  countryRequiresConfirmation = false;
  countryDetection.textContent = "";
  countryDetection.className = "country-detection";
  if (!file) {
    detectionPending = false;
    updateSubmitState();
    return;
  }

  if (file.size > COUNTRY_DETECTION_MAX_BYTES) {
    countryDetection.textContent = "This primary document exceeds the 10 MiB automatic detector budget. Enter the country manually to continue.";
    countryRequiresConfirmation = true;
    showCountryCorrection("");
    detectionPending = false;
    updateSubmitState();
    return;
  }

  detectionPending = true;
  countryDetection.textContent = "Identifying the country from the primary document...";
  updateSubmitState();
  try {
    const body = new FormData();
    body.append("cpf", file);
    const response = await fetch(appUrl("/api/detect-country"), {method: "POST", body});
    if (requestEpoch !== detectionEpoch) return;
    if (!response.ok) throw new Error("Country detection failed.");
    const detection = await response.json();
    if (requestEpoch !== detectionEpoch) return;
    countryInput.value = detection.country || "";
    if (detection.requires_confirmation) {
      countryRequiresConfirmation = true;
      showCountryCorrection(detection.country || "");
      countryDetection.firstChild?.remove();
    } else {
      countryDetection.textContent = `Country detected: ${countryInput.value}`;
    }
  } catch (_error) {
    if (requestEpoch !== detectionEpoch) return;
    countryDetection.textContent = "Country detection was unavailable. Enter the country to continue.";
    countryDetection.className = "country-detection is-error";
    countryRequiresConfirmation = true;
    showCountryCorrection("");
  } finally {
    if (requestEpoch === detectionEpoch) {
      detectionPending = false;
      updateSubmitState();
    }
  }
}

primaryFileInput.addEventListener("change", detectCountry);
for (const input of [primaryFileInput, packageFileInput, contextFileInput]) {
  input?.addEventListener("change", updateUploadSummary);
}

// How This Tool Works stepped modal navigation (DOM-only)
const hiwStepButtons = Array.from(document.querySelectorAll?.("[data-hiw-step]") || []);
const hiwPanes = Array.from(document.querySelectorAll?.("[data-hiw-pane]") || []);
const hiwPrevBtn = document.querySelector("#hiw-prev-btn");
const hiwNextBtn = document.querySelector("#hiw-next-btn");
const hiwOrder = hiwStepButtons.map((button) => button.dataset?.hiwStep).filter(Boolean);
let hiwCurrentIndex = 0;

function selectHiwStep(stepName) {
  const index = hiwOrder.indexOf(stepName);
  if (index < 0) return;
  hiwCurrentIndex = index;
  for (const button of hiwStepButtons) {
    const active = button.dataset?.hiwStep === stepName;
    button.classList?.toggle("active", active);
    button.setAttribute?.("aria-selected", String(active));
  }
  for (const pane of hiwPanes) {
    pane.hidden = pane.dataset?.hiwPane !== stepName;
  }
  if (hiwPrevBtn) hiwPrevBtn.disabled = index === 0;
  if (hiwNextBtn) {
    hiwNextBtn.textContent = index === hiwOrder.length - 1 ? "Done" : "Next \u2192";
  }
}

for (const button of hiwStepButtons) {
  button.addEventListener?.("click", () => {
    selectHiwStep(button.dataset?.hiwStep);
  });
}
hiwPrevBtn?.addEventListener?.("click", () => {
  if (hiwCurrentIndex > 0) selectHiwStep(hiwOrder[hiwCurrentIndex - 1]);
});
hiwNextBtn?.addEventListener?.("click", () => {
  if (hiwCurrentIndex < hiwOrder.length - 1) selectHiwStep(hiwOrder[hiwCurrentIndex + 1]);
  else if (typeof processDialog.close === "function") processDialog.close();
  else processDialog.hidden = true;
});

if (typeof processDialog.showModal === "function") processDialog.hidden = false;

openProcessDialog.addEventListener("click", () => {
  if (hiwOrder.length) selectHiwStep(hiwOrder[0]);
  if (typeof processDialog.showModal === "function") processDialog.showModal();
  else processDialog.hidden = false;
});

closeProcessDialog.addEventListener("click", () => {
  if (typeof processDialog.close === "function") processDialog.close();
  else processDialog.hidden = true;
});

processDialog.addEventListener("click", (event) => {
  if (event.target === processDialog && typeof processDialog.close === "function") {
    processDialog.close();
  }
});

function labelledParagraph(label, value, className) {
  const paragraph = document.createElement("p");
  paragraph.className = className;
  const lead = document.createElement("strong");
  lead.textContent = `${label}. `;
  paragraph.append(lead, document.createTextNode(plainProse(value)));
  return paragraph;
}

function splitSentences(value) {
  const source = String(value || "").trim();
  if (!source) return [];
  let sentences = [];
  if (typeof Intl !== "undefined" && Intl.Segmenter) {
    const segmenter = new Intl.Segmenter(undefined, {granularity: "sentence"});
    sentences = Array.from(segmenter.segment(source), ({segment}) => segment.trim()).filter(Boolean);
  }
  if (!sentences.length) {
    sentences = (source.match(/[^.!?]+(?:[.!?]+(?=\s|$)|$)/g) || [source])
      .map((sentence) => sentence.trim())
      .filter(Boolean);
  }
  return sentences;
}

function splitNarrativeIntoChunks(value) {
  const sentences = splitSentences(value);
  const chunks = [];
  for (let index = 0; index < sentences.length; index += 4) {
    chunks.push(sentences.slice(index, index + 4));
  }
  return chunks;
}

function plainProse(value) {
  return String(value || "").replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/^#{1,6}\s+/gm, "");
}

function appendInlineProse(node, value) {
  // Model prose always becomes text nodes, never executable HTML.
  for (const part of String(value).split(/(\*\*[^*]+\*\*)/g)) {
    node.append(part.startsWith("**") && part.endsWith("**")
      ? text("strong", part.slice(2, -2)) : document.createTextNode(part));
  }
}

function renderNarrative(value, className = "", {leadBold = false} = {}) {
  const fragment = document.createDocumentFragment?.() || document.createElement("div");
  for (const block of String(value || "").trim().split(/\n\s*\n/).filter(Boolean)) {
    const lines = block.split(/\n/);
    if (lines.every(line => /^\s*(?:[-*]|\d+[.)])\s+/.test(line))) {
      const container = document.createElement(/^\s*\d/.test(lines[0]) ? "ol" : "ul");
      for (const line of lines) {
        const item = document.createElement("li");
        appendInlineProse(item, line.replace(/^\s*(?:[-*]|\d+[.)])\s+/, ""));
        container.append(item);
      }
      fragment.append(container);
    } else {
      const paragraph = document.createElement("p");
      paragraph.className = className ? "narrative-chunk " + className : "narrative-chunk";
      const cleaned = block.replace(/^#{1,6}\s+/, "");
      const sentences = leadBold && !cleaned.includes("**") ? splitSentences(cleaned) : [];
      if (sentences.length >= 2) {
        paragraph.append(text("strong", sentences[0]), document.createTextNode(" " + sentences.slice(1).join(" ")));
      } else {
        appendInlineProse(paragraph, cleaned);
      }
      fragment.append(paragraph);
    }
  }
  return fragment;
}

function renderDisclosure(label, className, content) {
  const details = document.createElement("details");
  details.className = className;
  details.append(text("summary", label));
  if (content) details.append(content);
  return details;
}

function renderReadoutBlock(title, value) {
  return renderReadoutSectionBlock(title, value);
}

function renderReadoutSectionBlock(title, value, {leadBold = false} = {}) {
  const block = document.createElement("div");
  block.className = "readout-block";
  // Basis and limitations states the limited-framing mode; drop a leading label.
  const cleaned = typeof value === "string"
    ? value.replace(/^\s*limited\s+fcv\s+diagnostic[- ]framing(?:\s+assessment)?\s*[:.\-]\s*(\S)/i,
      (_m, first) => first.toUpperCase())
    : value;
  block.append(text("h3", title, "fr-h2c"), renderNarrative(cleaned, "readout-prose", {leadBold}));
  return block;
}

function reportDocType(result) {
  return inferDocumentType(result?.document_coverage?.primary_document) === "CEN" ? "CEN" : "CPF";
}

function firstSentences(value, count) {
  return splitNarrativeIntoChunks(value).flat().slice(0, count).join(" ");
}

function makeCopyButton(getValue, ariaLabel) {
  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "fr-copy";
  copyBtn.textContent = "Copy";
  copyBtn.setAttribute?.("aria-label", ariaLabel);
  copyBtn.addEventListener("click", async () => {
    try {
      if (navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(plainProse(getValue()));
      }
      copyBtn.textContent = "Copied";
      window.setTimeout?.(() => {
        copyBtn.textContent = "Copy";
      }, 2000);
    } catch (_error) {
      copyBtn.textContent = "Copy unavailable";
    }
  });
  return copyBtn;
}

function resolveSegue(result, key) {
  return String(result?.section_segues?.[key] || "").trim();
}

function renderSegue(copy, extraClass = "") {
  return text("p", copy, extraClass ? `fr-segue ${extraClass}` : "fr-segue");
}

function renderSectionHeader(number, title, id = "") {
  const header = document.createElement("header");
  header.className = "fr-h1";
  if (id) header.id = id;
  header.append(text("span", number, "fr-h1-num"), text("h2", title, "fr-h1-txt"));
  return header;
}

function renderCorporateCheckpoints(result) {
  const checkpoints = result.corporate_checkpoints;
  const fragment = document.createDocumentFragment?.() || document.createElement("div");
  if (!checkpoints) return fragment;
  const ida = checkpoints.ida21_fcv_policy_commitment || {};
  const envelope = checkpoints.fcv_envelope_alignment || {};
  if ((envelope.evidence_ids || []).length) {
    fragment.append(
      text("h3", "IDA21 FCV Policy Commitment", "fr-h2c"),
      renderNarrative(ida.note, "fr-p", {leadBold: true}),
      text("h3", "FCV Envelope alignment", "fr-h2c"),
      renderNarrative(envelope.note, "fr-p", {leadBold: true}),
    );
  } else {
    fragment.append(
      renderNarrative(ida.note, "fr-p", {leadBold: true}),
      renderNarrative(envelope.note, "fr-p", {leadBold: true}),
    );
  }
  return fragment;
}

function closeSectionTitle(result) {
  const hasOperations = (result.cmu_downstream_notes || [])
    .some((item) => item.category === "downstream_operations");
  if (String(result.review_close || "").trim()) {
    const label = stageCloseLabel(result);
    return hasOperations ? `${label} and for operations` : label;
  }
  return result.cmu_downstream_notes?.length ? "Before the meeting and for operations" : "";
}

function renderCmuDownstreamNotes(result) {
  const notes = result.cmu_downstream_notes || [];
  const fragment = document.createDocumentFragment?.() || document.createElement("div");
  if (String(result.review_close || "").trim()) {
    // The stage-aware close replaces the cmu_check notes; "For operations" stays.
    const operations = notes.filter((item) => item.category === "downstream_operations");
    if (operations.length) fragment.append(text("h3", stageCloseLabel(result), "fr-h2c"));
    fragment.append(renderNarrative(result.review_close, "fr-p", {leadBold: true}));
    if (operations.length) {
      fragment.append(text("h3", "For operations", "fr-h2c"));
      for (const item of operations) fragment.append(renderNarrative(item.note, "fr-p", {leadBold: true}));
    }
    return fragment;
  }
  if (!notes.length) return fragment;
  const segueText = resolveSegue(result, "cmu_downstream");
  if (segueText) fragment.append(renderSegue(segueText));
  const groups = [
    ["Before the meeting", "cmu_check"],
    ["For operations", "downstream_operations"],
  ];
  for (const [heading, category] of groups) {
    const items = notes.filter((item) => item.category === category);
    if (!items.length) continue;
    fragment.append(text("h3", heading, "fr-h2c"));
    for (const item of items) fragment.append(renderNarrative(item.note, "fr-p", {leadBold: true}));
  }
  return fragment;
}

function locatorLabel(locator) {
  if (!locator) return "";
  return [...new Set([
    locator.document_title,
    locator.page ? `page ${locator.page}` : "",
    locator.heading || "",
    locator.element || "",
  ].filter(Boolean))].join(" | ");
}

function evidenceTypeLabel(evidenceType) {
  const labels = {
    current_context: "Current context",
    registry_language: "Registry language",
    supporting_evidence: "Supporting evidence",
  };
  if (labels[evidenceType]) return labels[evidenceType];
  if (!evidenceType) return "Supporting evidence";
  return evidenceType
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

const CURRENT_CONTEXT_VERIFICATION_LABEL = {
  verified: "Verified",
  partially_verified: "Partially verified — verify before use",
  unverified: "Unverified — verify before use",
};

function currentContextChip(verification) {
  const label =
    CURRENT_CONTEXT_VERIFICATION_LABEL[verification] ||
    CURRENT_CONTEXT_VERIFICATION_LABEL.unverified;
  const chip = text("span", label);
  chip.className = "current-context-chip current-context-chip--" + (verification || "unverified");
  return chip;
}

function evidenceSourceLabel(item) {
  const location = locatorLabel(item.locator);
  if (location) return location;
  const type = evidenceTypeLabel(item.evidence_type);
  if (item.source_url) return `${type} | ${item.source_url}`;
  return type;
}

function renderEvidenceGroup(result, evidenceIds) {
  return renderTraceability(result, evidenceIds);
}

function renderTraceability(result) {
  return renderTraceabilityForEvidence(result, arguments[1]);
}

function renderTraceabilityForEvidence(result, evidenceIds, collapsible = true) {
  const resolvedItems = (evidenceIds || [])
    .map((evidenceId) => result.evidence_by_id?.[evidenceId])
    .filter(Boolean);
  if (!resolvedItems.length) {
    return text("p", "No supporting evidence was recorded for this assessment.", "empty-state");
  }
  const summary = text("summary", "Evidence and document locations");
  const traceabilityLabel = text("summary", "Traceability");
  summary.textContent = traceabilityLabel.textContent;
  summary.setAttribute?.("aria-label", "Traceability - Evidence and document locations");
  const details = collapsible
    ? renderDisclosure("Traceability", "evidence-group traceability-panel")
    : document.createElement("section");
  if (collapsible) details.replaceChildren(summary, text("p", "Evidence and document locations", "traceability-caption"));
  const hasCurrentContext = resolvedItems.some((item) => item.evidence_type === "current_context");
  if (hasCurrentContext) {
    const banner = text("p", "AI-generated from trusted sources - verify before use");
    banner.className = "current-context-banner";
    details.append(banner);
  }
  for (const item of resolvedItems) {
    const excerpt = item.locator && item.locator.excerpt || item.text;
    details.append(
      text("p", evidenceSourceLabel(item), "evidence-locator"),
      text("p", excerpt, "evidence-excerpt"),
    );
    if (item.evidence_type === "current_context") {
      details.append(currentContextChip(item.verification));
    }
  }
  return details;
}

function renderEvidenceStatusDisclosure(result) {
  const content = document.createDocumentFragment?.() || document.createElement("div");
  const label = evidenceStatusLabels[result.metadata?.current_evidence_tier]
    || "Evidence status is not available.";
  content.append(text("p", label, "evidence-status-label"));
  const limitation = result.metadata?.current_evidence_limitation;
  if (limitation) content.append(renderNarrative(limitation, "evidence-status-limitation"));
  const details = document.createElement("details");
  details.className = "evidence-status-panel";
  details.append(text("summary", "Evidence status"), content);
  return details;
}

function assessmentValueLabel(value) {
  if (!value) return "Not specified";
  return String(value)
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function appendAssessmentField(definitions, label, value, className = "") {
  const term = document.createElement("dt");
  term.textContent = label;
  const description = document.createElement("dd");
  description.className = className;
  description.append(renderNarrative(value || "Not specified", "assessment-narrative"));
  definitions.append(term, description);
}

function appendAssessmentStatus(definitions, status) {
  const badge = text(
    "span",
    assessmentStatusLabel(status),
    `assessment-status status-badge status-${status.replaceAll("_", "-")}`,
  );
  const description = document.createElement("dd");
  description.append(badge);
  definitions.append(text("dt", "Status"), description);
}

function appendAssessmentConfidence(definitions, confidence) {
  const description = document.createElement("dd");
  description.className = "assessment-confidence";
  description.textContent = assessmentValueLabel(confidence);
  definitions.append(text("dt", "Confidence"), description);
}

function appendAssessmentStanding(definitions, status, confidence) {
  const normalizedStatus = status || "not_assessable";
  const badge = text(
    "span",
    assessmentStatusLabel(normalizedStatus) + " - " + assessmentValueLabel(confidence) + " confidence",
    "assessment-status status-badge status-" + normalizedStatus.replaceAll("_", "-"),
  );
  const description = document.createElement("dd");
  description.className = "assessment-standing";
  description.append(badge);
  definitions.append(text("dt", "Status and confidence"), description);
}

function assessmentStatusLabel(status) {
  return assessmentStatusLabels[status] || assessmentValueLabel(status);
}

function assessmentLocusLabel(locus) {
  return gapLocusLabels[locus] || assessmentValueLabel(locus);
}

function strategyShiftLabel(shift) {
  return strategyShiftLabels[shift] || assessmentValueLabel(shift);
}

function renderRraAssessments(result) {
  const section = document.createElement("section");
  section.className = "assessment-section";
  section.append(text("h3", "RRA driver-to-response assessment"));
  const assessments = result.rra_driver_assessments || [];
  const limitedFraming = result.metadata?.diagnostic_mode === "limited_framing";
  if (!assessments.length) {
    section.append(
      text(
        "p",
        limitedFraming
          ? "No current RRA was supplied; RRA alignment was not assessed."
          : "No RRA driver assessments were returned for this review.",
        "empty-state",
      ),
    );
    return section;
  }
  const list = document.createElement("ul");
  list.className = "assessment-list";
  for (const assessment of assessments) {
    const card = document.createElement("li");
    card.className = "assessment-card";
    const definitions = document.createElement("dl");
    definitions.className = "assessment-definitions";
    appendAssessmentField(definitions, "Driver", assessment.driver);
    appendAssessmentField(definitions, "CPF response", assessment.cpf_response);
    appendAssessmentField(definitions, "Remaining gap", assessment.remaining_gap);
    appendAssessmentStanding(definitions, assessment.status, assessment.confidence);
    card.append(definitions);
    list.append(card);
  }
  section.append(list);
  return section;
}

function renderStrategyAssessments(result) {
  const section = document.createElement("section");
  section.className = "assessment-section";
  section.append(text("h3", "2026-2030 FCV Strategy alignment"));
  const assessments = result.fcv_strategy_assessments || [];
  if (!assessments.length) {
    section.append(
      text("p", "No FCV Strategy alignment assessments were returned for this review.", "empty-state"),
    );
    return section;
  }
  const list = document.createElement("ul");
  list.className = "assessment-list";
  for (const assessment of assessments) {
    const card = document.createElement("li");
    card.className = "assessment-card";
    const definitions = document.createElement("dl");
    definitions.className = "assessment-definitions";
    appendAssessmentField(definitions, "Strategic shift", strategyShiftLabel(assessment.strategic_shift));
    appendAssessmentField(definitions, "Assessment", assessment.assessment);
    appendAssessmentStanding(definitions, assessment.status, assessment.confidence);
    card.append(definitions);
    list.append(card);
  }
  section.append(list);
  return section;
}

function priorityAreaAnchorIds(result) {
  return new Map(
    result.priority_areas.map((_, index) => [`${index}`, `cpf-priority-area-${index + 1}`]),
  );
}

function illustrativeWordingPlacement(area, docType) {
  const destLabels = {
    cpf_text: `Draft ${docType} text`,
    results_framework: "Results framework",
    meeting_record: "Review meeting record",
    annual_business_planning: "Annual business planning",
  };
  const destLabel = destLabels[area?.destination] || "";
  const loc = area?.target_locator || {};
  const heading = String(loc.heading || "").trim();
  const page = loc.page;
  const element = String(loc.element || "").trim();
  let locPart = "";
  if (heading && page) locPart = `"${heading}" (p. ${page})`;
  else if (heading) locPart = `"${heading}"`;
  else if (page) locPart = `p. ${page}`;
  else if (element) locPart = element;
  if (
    area?.destination === "results_framework"
    && locPart
    && (!heading || !/results|annex|matrix|framework|hlo|objective|indicator|outcome/i.test(heading))
  ) {
    return `${destLabel} (see ${locPart})`;
  }
  if (destLabel && locPart) return `${destLabel} - ${locPart}`;
  return destLabel || locPart;
}

function renderPriorityAreas(result, anchorIds) {
  const fragment = document.createDocumentFragment?.() || document.createElement("div");
  const core = Boolean(result.core_findings?.length);
  const docType = reportDocType(result);
  if (!core) {
    fragment.append(text("h2", "Priority areas for strengthening"));
  }
  const areas = result.priority_areas || [];
  if (!areas.length) {
    fragment.append(text("p", "No priority areas were returned for this review.", "empty-state"));
    return fragment;
  }
  const cards = [];
  if (core && areas.length > 1) {
    const tools = document.createElement("div");
    tools.className = "fr-cards-tools";
    const expandBtn = document.createElement("button");
    expandBtn.type = "button";
    expandBtn.className = "fr-expand";
    expandBtn.textContent = "Collapse all";
    expandBtn.addEventListener("click", () => {
      const anyClosed = cards.some((card) => !card.open);
      for (const card of cards) card.open = anyClosed;
      expandBtn.textContent = anyClosed ? "Collapse all" : "Expand all";
    });
    tools.append(expandBtn);
    fragment.append(tools);
  }
  const container = document.createElement("div");
  container.className = "fr-cards";
  for (const [index, area] of areas.entries()) {
    const section = document.createElement("details");
    section.id = anchorIds.get(`${index}`);
    section.tabIndex = -1;
    section.open = true;
    section.className = "priority-area";

    const header = document.createElement("summary");
    header.className = "fr-pc-hdr";
    const titleWrap = document.createElement("div");
    titleWrap.className = "fr-pc-title";
    const meta = document.createElement("div");
    meta.className = "fr-pc-meta";
    if (isInformativeCommentReference(area.comment_reference)) meta.append(text("span", area.comment_reference));
    const titleText = text("span", area.heading, "fr-pc-title-txt");
    const label = priorityLabelNode(result, area);
    if (label) titleText.append(document.createTextNode(" "), label);
    titleWrap.append(meta, titleText);
    const chev = text("span", "\u25BE", "fr-pc-chev");
    chev.setAttribute?.("aria-hidden", "true");
    header.append(text("div", String(index + 1), "fr-pc-rank"), titleWrap, chev);

    const body = document.createElement("div");
    body.className = "fr-pc-body";
    if (core) {
      body.append(renderNarrative(
        [area.assessment, area.why_it_matters].filter(Boolean).join(" "),
        "priority-assessment",
        {leadBold: true},
      ));
      const action = document.createElement("div");
      action.className = "fr-action";
      action.append(
        renderNarrative(area.recommended_action, "recommended-action", {leadBold: true}),
        makeCopyButton(() => area.recommended_action, `Copy suggested action for ${area.heading}`),
      );
      body.append(action);
      if (String(area.illustrative_wording || "").trim()) {
        const wording = document.createElement("div");
        wording.className = "fr-draft fr-wording";
        const wordingHeader = document.createElement("div");
        wordingHeader.className = "fr-draft-hd";
        const labelWrap = document.createElement("span");
        labelWrap.className = "fr-draft-lbl-wrap";
        labelWrap.append(
          text("span", "Illustrative wording", "fr-draft-lbl"),
          text("span", " (sample text to consider)", "fr-draft-note"),
        );
        wordingHeader.append(
          labelWrap,
          makeCopyButton(() => area.illustrative_wording, `Copy illustrative wording for ${area.heading}`),
        );
        wording.append(wordingHeader);
        const placement = illustrativeWordingPlacement(area, docType);
        if (placement) {
          wording.append(text("p", `Where to consider adding: ${placement}`, "fr-wording-target"));
        }
        wording.append(renderNarrative(area.illustrative_wording, "fr-wording-text"));
        body.append(wording);
      }
    } else {
      body.append(
        text("h3", "Assessment", "fr-lbl"),
        renderNarrative(area.assessment, "priority-assessment"),
        text("h3", "Why it matters", "fr-lbl"),
        renderNarrative(area.why_it_matters, "priority-why-it-matters"),
      );
      const draftBox = document.createElement("div");
      draftBox.className = "fr-draft";
      const draftHeader = document.createElement("div");
      draftHeader.className = "fr-draft-hd";
      draftHeader.append(
        text("span", "Recommended action", "fr-draft-lbl"),
        makeCopyButton(() => area.recommended_action, `Copy recommended action for ${area.heading}`),
      );
      draftBox.append(draftHeader, labelledNarrative("Recommended action", area.recommended_action, "recommended-action"));
      body.append(draftBox);
      body.append(labelledParagraph("Target", locatorLabel(area.target_locator), "target-location"));
    }
    if (area.comment_reference) {
      body.append(labelledParagraph("Comment addressed", area.comment_reference, "comment-reference"));
    }
    section.append(header, body);
    cards.push(section);
    container.append(section);
  }
  fragment.append(container);
  return fragment;
}

function labelledNarrative(label, value, className) {
  const wrapper = document.createElement("div");
  wrapper.className = className;
  wrapper.append(text("strong", label + "."), renderNarrative(value));
  return wrapper;
}

function renderCoverage(result) {
  return renderCoverageView(result, arguments[1]);
}

function renderCoverageView(result, collapsible = true) {
  const content = document.createDocumentFragment?.() || document.createElement("div");
  if (collapsible) content.append(text("h3", "Limitations and document coverage"));
  else content.append(text("h2", "Limitations and document coverage"));
  const limitations = result.limitations || [];
  if (limitations.length) {
    const list = document.createElement("ul");
    for (const limitation of limitations) {
      const item = document.createElement("li");
      item.append(renderNarrative(limitation));
      list.append(item);
    }
    content.append(list);
  }
  const coverage = result.document_coverage;
  if (coverage) {
    content.append(
      labelledParagraph("Primary document", coverage.primary_document, "coverage-primary"),
      labelledParagraph("Package documents", coverage.package_documents.join(", ") || "None supplied", "coverage-package"),
      labelledParagraph("Context documents", coverage.context_documents.join(", ") || "None supplied", "coverage-context"),
      labelledNarrative("Coverage note", coverage.coverage_note, "coverage-note"),
    );
  }
  if (!collapsible) return content;
  const details = document.createElement("details");
  details.className = "coverage-panel";
  details.append(text("summary", "Coverage and limitations"), content);
  return details;
}

// Application-owned stage labels; mirrors review_profiles.py. The model never writes these.
const STAGE_CLOSE_LABELS = {
  concept_review: "Before the Concept Review",
  decision_review: "Before the Decision Review",
  roc_oc: "Before the ROC/OC",
  early_drafting: "Before the next review",
  finalization: "Before finalization",
  response_to_comments: "Before the response to comments",
};
const STAGE_FOR_LABELS = {
  concept_review: "For the Concept Review",
  decision_review: "For the Decision Review",
  roc_oc: "For the ROC/OC",
  early_drafting: "For the next review",
  finalization: "For finalization",
  response_to_comments: "For the response to comments",
};
const STAGE_RAISE_LABELS = {
  concept_review: "Raise at the Concept Review",
  decision_review: "Raise at the Decision Review",
  roc_oc: "Raise at the ROC/OC",
  early_drafting: "Raise at the next review",
  finalization: "Raise before finalization",
  response_to_comments: "Raise in the response to comments",
};
const LATER_STAGES = new Set(["finalization", "response_to_comments"]);

function stageCloseLabel(result) {
  return STAGE_CLOSE_LABELS[result.metadata?.review_stage] || "Before the next review";
}

function emphasisLabel(result, area) {
  if (area?.emphasis === "raise") {
    return STAGE_RAISE_LABELS[result.metadata?.review_stage] || "Raise at the next review";
  }
  return area?.emphasis === "consider" ? "Consider" : "";
}

function priorityLabelNode(result, area) {
  const label = emphasisLabel(result, area);
  return label ? text("span", label, "fr-priority-label") : null;
}

function fitHeading() {
  const name = String(countryInput?.value || "").trim().replace(/\s+/g, " ");
  if (!name) return "Fit with the country's fragility context and the FCV Strategy";
  return `Fit with ${name}${name.endsWith("s") ? "'" : "'s"} fragility context and the FCV Strategy`;
}

function renderPrioritySummaryTable(result) {
  const areas = result.priority_areas || [];
  const docType = reportDocType(result);
  const table = document.createElement("table");
  table.className = "fr-pri-table";
  const thead = document.createElement("thead");
  const headerRow = document.createElement("tr");
  for (const label of ["#", "Priority measure", "Emphasis", "Where"]) {
    headerRow.append(text("th", label));
  }
  thead.append(headerRow);
  const tbody = document.createElement("tbody");
  for (const [index, area] of areas.entries()) {
    const row = document.createElement("tr");
    const whereText = illustrativeWordingPlacement(area, docType)
      || locatorLabel(area.target_locator)
      || "";
    row.append(
      text("td", String(index + 1)),
      text("td", area.heading || ""),
      text("td", emphasisLabel(result, area) || "-"),
      text("td", whereText || "-"),
    );
    tbody.append(row);
  }
  table.append(thead, tbody);
  return table;
}

function stripLeadingStageLabel(value) {
  const stripped = String(value || "")
    .trim()
    .replace(
      /^(?:at\s+this|for\s+the)\s+(?:concept\s+review|decision\s+review|roc\/oc|next\s+review|finalization|response\s+to\s+comments)\s*[,:\-]\s*/i,
      "",
    )
    .trim();
  if (!stripped) return "";
  return stripped.charAt(0).toUpperCase() + stripped.slice(1);
}

function renderFiveMinuteReadout(result) {
  const fragment = document.createDocumentFragment?.() || document.createElement("div");
  fragment.append(text("p", "Executive summary", "read-time"));

  const overall = document.createElement("section");
  overall.className = "fr-section fr-readout-overall";
  const scorecard = document.createElement("div");
  scorecard.className = "fr-scorecard";
  const snapshot = document.createElement("div");
  snapshot.className = "fr-sc-overview fr-sc-ov-text fr-readout-snapshot";
  // Older sessions have no readout_overview and fall back to overall_read.
  const overviewText = String(result.readout_overview || "").trim() || result.overall_read;
  snapshot.append(
    text("div", "Summary", "fr-sc-label"),
    renderNarrative(overviewText, "overall-read", {leadBold: true}),
  );
  scorecard.append(snapshot);
  const areas = result.priority_areas || [];
  if (areas.length) {
    const countTile = document.createElement("div");
    countTile.className = "fr-sc-count";
    countTile.append(
      text("div", "Priority measures", "fr-sc-count-lbl"),
      text("div", String(areas.length), "fr-sc-count-num"),
    );
    const raiseCount = areas.filter((area) => area?.emphasis === "raise").length;
    const considerCount = areas.filter((area) => area?.emphasis === "consider").length;
    if (raiseCount || considerCount) {
      const pills = document.createElement("div");
      pills.className = "fr-sc-pills";
      const stage = result.metadata?.review_stage;
      const raiseLabel = STAGE_RAISE_LABELS[stage] || "Raise";
      if (raiseCount) {
        pills.append(text("span", `${raiseCount} ${raiseLabel}`, "fr-sc-pill fr-sc-pill-raise"));
      }
      if (considerCount) {
        pills.append(text("span", `${considerCount} Consider`, "fr-sc-pill fr-sc-pill-consider"));
      }
      countTile.append(pills);
    }
    scorecard.append(countTile);
  }
  overall.append(text("h2", "Overall assessment", "fr-h2c"), scorecard);
  fragment.append(overall);

  const measures = document.createElement("section");
  measures.className = "fr-section fr-readout-measures";
  measures.append(text("h2", "Priority measures", "fr-h2c"));
  if (areas.length) {
    const list = document.createElement("ol");
    list.className = "fr-measure-list";
    for (const area of areas) {
      const item = document.createElement("li");
      const summaryText = String(area.readout_summary || "").trim()
        || firstSentences(area.recommended_action, 2);
      const heading = text("strong", area.heading, "fr-measure-heading");
      const label = priorityLabelNode(result, area);
      if (label) heading.append(document.createTextNode(" "), label);
      item.append(
        heading,
        document.createTextNode(" "),
        text("span", plainProse(summaryText), "fr-measure-summary"),
      );
      list.append(item);
    }
    measures.append(list);
  } else {
    measures.append(text("p", "No priority areas were returned for this review.", "empty-state"));
  }
  fragment.append(measures);

  const close = result.before_review;
  if (close && (String(close.for_review || "").trim() || String(close.after_approval || "").trim())) {
    const stage = result.metadata?.review_stage;
    const before = document.createElement("section");
    before.className = "fr-section fr-readout-before";
    before.append(text("h2", stageCloseLabel(result), "fr-h2c"));
    const lines = [
      [STAGE_FOR_LABELS[stage] || "For the next review", stripLeadingStageLabel(close.for_review)],
      [LATER_STAGES.has(stage) ? "Later" : "After approval", close.after_approval],
    ];
    for (const [label, value] of lines) {
      if (!String(value || "").trim()) continue;
      const paragraph = document.createElement("p");
      paragraph.className = "fr-readout-close-line";
      paragraph.append(text("strong", `${label}:`), document.createTextNode(` ${plainProse(value)}`));
      before.append(paragraph);
    }
    fragment.append(before);
    return fragment;
  }

  const checks = (result.cmu_downstream_notes || []).filter((item) => item.category === "cmu_check");
  if (checks.length) {
    const before = document.createElement("section");
    before.className = "fr-section fr-readout-before";
    before.append(text("h2", "Before the meeting", "fr-h2c"));
    const list = document.createElement("ul");
    for (const item of checks) list.append(text("li", item.title));
    before.append(list);
    fragment.append(before);
  }
  fragment.append(text(
    "p",
    "The detailed note sets out the full reasoning, the evidence and illustrative wording for each measure.",
    "fr-closing",
  ));
  return fragment;
}

const FRAMING_LABELS = {
  at_risk: "an at-risk",
  conflict_affected: "a conflict-affected",
  in_crisis: "an in-crisis",
  in_transition: "an in-transition",
};
const FRAMING_OVERRIDE_LABELS = {
  at_risk: "at-risk",
  conflict_affected: "conflict-affected",
  in_crisis: "in-crisis",
  in_transition: "in-transition",
};
// Basis and limitations; mirrors export_docx.py so the website and Word say the same.
const BASIS_PURPOSE = (docType) => `This note gives advisory, evidence-linked observations on how the draft ${docType} responds to fragility, conflict and violence, to support expert judgment.`;
const ABSENCE_RULE = "Where the note says something is missing, it means it was not found in the documents supplied.";
const FALLBACK_MODEL_LINE = "Part of this review used a fallback model; quality may differ.";
const MODEL_NOTE = "The note was drafted by a language model from the documents and sources listed; check findings, quotations and dates against them.";
const CLOSING_BOUNDARY = "This note is not an official WBG classification and not a compliance, eligibility, adequacy or clearance decision.";
const NO_EXTERNAL_SOURCES_LINE = "No external public sources are cited in this note.";
const UNRESOLVED_SOURCES_LINE = "The note cites current-context sources whose details are not available in this saved session.";
const TELEMETRY_LIMITATIONS = [
  /pages attempted;.*thematic diagnostic synthesis complete\.?\s*$/,
  /distinct URLs? and .* originating publishers? (?:was|were) established/,
];
const FALLBACK_LIMITATION = /fallback model|ran on .+ because .+ usage limit/i;
const MODE_LIMITATION = /limited fcv diagnostic[- ]framing|rra alignment was not (?:assessed|rated)/i;
const MISSING_LIMITATION = /\bnot (?:supplied|available|provided|included)\b|\bunavailable\b|\bneither appears\b|\bdoes not appear\b|\bnot among\b|\bno\b.+\b(?:was|were) (?:supplied|available|provided)\b/i;
const TIME_LIMITATION = /\bdates?\b|\bdated\b|\bundated\b|\bcurrent[- ]context\b|\brecent\b|\btiming\b|\bpresent conditions\b|\bpredates?\b|\bpostdates?\b|\bcurrent (?:conditions|sources|evidence)\b/i;

function citedEvidenceIds(result) {
  const cited = new Set();
  const walk = (node, key = "") => {
    if (Array.isArray(node)) {
      if (key === "evidence_ids") node.forEach((item) => cited.add(String(item)));
      else node.forEach((item) => walk(item));
    } else if (node && typeof node === "object") {
      for (const [childKey, value] of Object.entries(node)) {
        if (childKey === "metadata" || childKey === "evidence_by_id" || childKey === "document_coverage") continue;
        walk(value, childKey);
      }
    }
  };
  walk(result);
  return cited;
}

// Only the current-context evidence the review itself cites is listed, so the
// sources list can never contradict the body.
function externalSourcesOf(result) {
  const externalMap = new Map();
  const evidence = result.evidence_by_id || {};
  const cited = [...citedEvidenceIds(result)].sort();
  for (const evidenceId of cited) {
    const item = evidence[evidenceId];
    if (item?.evidence_type !== "current_context") continue;
    const key = `${item.source_url || ""}|${item.source_title || item.text?.slice(0, 60) || ""}`;
    if (!externalMap.has(key)) externalMap.set(key, item);
  }
  const unresolved = cited.some((evidenceId) => evidenceId.startsWith("current-") && !evidence[evidenceId]);
  return {sources: Array.from(externalMap.values()), unresolved};
}

// Near-duplicate detection for Basis text. Mirrors export_docx.py
// (_BASIS_STOPWORDS, _basis_tokens, _basis_near_duplicate); keep the two in step.
const BASIS_STOPWORDS = new Set(("the and for with that this from were was are not any its into than have has "
  + "been which their they them only also more most such over under some other "
  + "these those would could should while where when there here each what being "
  + "does draft note review").split(" "));
const BASIS_NEAR_DUPLICATE = 0.6;
const ABSENCE_RESTATEMENT = /evidence of absence|missing items? (?:are|is) not treated|\bmakes? no\b[^.;]*\bdeterminations?\b/i;

function basisTokens(textValue) {
  const words = String(textValue || "").toLowerCase().match(/[a-z0-9]+/g) || [];
  return new Set(words
    .filter((word) => word.length > 3 && !BASIS_STOPWORDS.has(word))
    .map((word) => (word.endsWith("s") && word.length > 4 ? word.slice(0, -1) : word)));
}

function basisClauseTokens(textValue) {
  const out = [];
  for (const sentence of basisSentences(textValue)) {
    out.push(basisTokens(sentence));
    const clauses = sentence.split(";").filter((clause) => clause.trim());
    if (clauses.length > 1) out.push(...clauses.map(basisTokens));
  }
  return out;
}

function basisNearDuplicate(tokens, seen) {
  if (tokens.size < 3) return false;
  return seen.some((other) => {
    if (other.size < 3) return false;
    let shared = 0;
    for (const word of tokens) if (other.has(word)) shared += 1;
    return shared / Math.min(tokens.size, other.size) >= BASIS_NEAR_DUPLICATE;
  });
}

function basisSentences(textValue) {
  return String(textValue || "").replace(/\s+/g, " ").trim().split(/(?<=[.!?])\s+/).filter(Boolean);
}

function basisCoverageNote(result) {
  const kept = [];
  const seen = [];
  for (const sentence of basisSentences(result.document_coverage?.coverage_note)) {
    const tokens = basisTokens(sentence);
    if (ABSENCE_RESTATEMENT.test(sentence) || basisNearDuplicate(tokens, seen)) continue;
    kept.push(sentence);
    seen.push(...basisClauseTokens(sentence));
  }
  return kept.join(" ");
}

// Mirrors export_docx._PRIOR_COMMENTS_UNAVAILABLE.
const PRIOR_COMMENTS_UNAVAILABLE = /\b(?:earlier|previous|prior)\s+(?:review\s+)?comments?\b[^.;]*\b(?:not\s+(?:supplied|available|provided|readable)|placeholders?)\b/i;

function basisLimitationGroups(result, undatedSources = false) {
  const groups = {mode: [], other: [], missing: [], time: [], fallback: []};
  const candidates = [...(result.limitations || [])];
  const currentLimitation = result.metadata?.current_evidence_limitation;
  if (currentLimitation) candidates.push(currentLimitation);
  const seen = new Set();
  const seenTokens = basisClauseTokens(basisCoverageNote(result));
  for (const raw of candidates) {
    const entry = String(raw || "").replace(/\s+/g, " ").trim();
    const key = entry.toLowerCase();
    if (!entry || seen.has(key) || TELEMETRY_LIMITATIONS.some((pattern) => pattern.test(entry))) continue;
    const tokens = basisTokens(entry);
    if (result.prior_comment_report && PRIOR_COMMENTS_UNAVAILABLE.test(entry)) continue;
    if (ABSENCE_RESTATEMENT.test(entry)
      || (!FALLBACK_LIMITATION.test(entry) && basisNearDuplicate(tokens, seenTokens))) continue;
    seenTokens.push(...basisClauseTokens(entry));
    // Each listed source already carries "(page undated)".
    if (undatedSources && /^Retrieved /.test(entry) && /without publication dates/.test(entry)) continue;
    seen.add(key);
    let group = "other";
    if (FALLBACK_LIMITATION.test(entry)) group = "fallback";
    else if (MODE_LIMITATION.test(entry)) group = "mode";
    else if (MISSING_LIMITATION.test(entry)) group = "missing";
    else if (TIME_LIMITATION.test(entry)) group = "time";
    groups[group].push(entry);
  }
  return groups;
}

function renderFramingParagraph(result) {
  const framing = result.proposed_context_framing;
  if (!framing || !FRAMING_LABELS[framing.category]) return null;
  const rationale = String(framing.rationale || "").trim()
    .split(/(?<=[.!?])\s+/)
    .filter((sentence) => !/official\s+(?:\w+\s+)?classification/i.test(sentence))
    .join(" ");
  const copy = framing.origin === "coordinator_override"
    ? `The coordinator asked for this review to use the ${FRAMING_OVERRIDE_LABELS[framing.category]} framing. ${rationale} This is a suggested designation to frame the AI analysis, not an official classification.`
    : `As part of this AI review, the country was assessed as ${FRAMING_LABELS[framing.category]} setting. ${rationale} This is a suggested designation to frame the AI analysis, not an official classification.`;
  const lowConfidence = framing.confidence === "low" ? " Confidence in this framing is low." : "";
  return labelledParagraph("Framing used for this review", (copy + lowConfidence).replace(/\s+/g, " "), "basis-framing");
}

function basisList(items, className = "ev-flag-list") {
  const list = document.createElement("ul");
  list.className = className;
  for (const entry of items) {
    const item = document.createElement("li");
    item.className = "ev-flag-item";
    item.append(renderNarrative(entry));
    list.append(item);
  }
  return list;
}

function renderBasisAndLimitations(result, number = "") {
  const section = document.createElement("section");
  section.id = "sec-basis";
  section.className = "fr-section basis-limitations-panel";
  if (number) section.append(renderSectionHeader(number, "Basis and limitations"));
  else section.append(text("h2", "Basis and limitations", "fr-h2c"));
  const {sources, unresolved} = externalSourcesOf(result);
  const groups = basisLimitationGroups(result, sources.some((item) => !item.source_date));

  // 1. Purpose and boundary.
  section.append(labelledParagraph(
    "Purpose and boundary",
    [BASIS_PURPOSE(reportDocType(result)), ...groups.mode].join(" "),
    "basis-purpose",
  ));
  const framing = renderFramingParagraph(result);
  if (framing) section.append(framing);

  // 2. Documents reviewed.
  const cov = result.document_coverage;
  if (cov) {
    section.append(labelledParagraph("Documents reviewed", [
      `Primary draft: ${cov.primary_document || "none recorded"}.`,
      `Accompanying package documents: ${cov.package_documents?.join(", ") || "none supplied"}.`,
      `Wider contextual documents: ${cov.context_documents?.join(", ") || "none supplied"}.`,
      basisCoverageNote(result),
      result.prior_comment_report ? 'Earlier review comments were held back from the main review and checked separately under "Earlier comments: follow-through".' : "",
    ].filter(Boolean).join(" ").trim(), "coverage-note"));
  }
  if (groups.other.length) section.append(basisList(groups.other));

  // 3. Documents not available, with the absence rule.
  section.append(labelledParagraph(
    "Documents not available",
    groups.missing.length ? ABSENCE_RULE : `None noted. ${ABSENCE_RULE}`,
    "basis-missing",
  ));
  if (groups.missing.length) section.append(basisList(groups.missing));

  // 4. Time limits.
  if (groups.time.length) {
    section.append(text("p", "Time limits.", "basis-label"), basisList(groups.time));
  }

  // 5. External sources, one line each.
  section.append(text("p", "External sources.", "basis-label"));
  if (sources.length) {
    const list = document.createElement("ol");
    list.className = "ev-source-list";
    for (const item of sources) {
      const li = document.createElement("li");
      const pub = item.source_publisher || "Public source";
      const title = item.source_title || item.source_url || "External article";
      li.append(text("strong", `${pub}: `));
      if (item.source_url && /^https?:\/\//i.test(item.source_url.trim())) {
        const a = document.createElement("a");
        a.href = item.source_url.trim();
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = title;
        li.append(a);
      } else {
        li.append(text("span", title));
      }
      li.append(text("span", ` (${item.source_date || "page undated"})`, "ev-source-meta"));
      if (item.source_url && !isStandardTrustedUrl(item.source_url)) {
        li.append(text("span", " Outside the standard trusted list; verify before use.", "ev-source-meta"));
      }
      list.append(li);
    }
    section.append(list);
  } else {
    section.append(text("p", unresolved ? UNRESOLVED_SOURCES_LINE : NO_EXTERNAL_SOURCES_LINE, "helper"));
  }

  // 6. Model note.
  section.append(labelledParagraph(
    "Model note",
    [MODEL_NOTE, ...(groups.fallback.length ? [FALLBACK_MODEL_LINE] : [])].join(" "),
    "basis-model-note",
  ));
  section.append(text("p", CLOSING_BOUNDARY, "basis-boundary"));
  return section;
}

function renderDetailedAnalysis(result) {
  return renderDetailedAnalysisView(result, true);
}

function renderDetailedAnalysisView(result, includeBasis = true) {
  const anchorIds = priorityAreaAnchorIds(result);
  const fragment = document.createDocumentFragment?.() || document.createElement("div");
  const docType = reportDocType(result);
  if (result.core_findings?.length) {
    const sections = [
      ["sec-overall", "Overall assessment"],
      ["sec-fit", fitHeading()],
      ["sec-questions", "Assessment against the four review questions"],
    ];
    if (result.corporate_checkpoints) sections.push(["sec-corporate", "Corporate checkpoints"]);
    sections.push(["sec-priorities", `Priority measures to strengthen the draft ${docType}`]);
    const closeTitle = closeSectionTitle(result);
    if (closeTitle) sections.push(["sec-cmu", closeTitle]);
    if (includeBasis) sections.push(["sec-basis", "Basis and limitations"]);
    const numbers = new Map(sections.map(([id], index) => [id, String(index + 1).padStart(2, "0")]));
    const toc = document.createElement("nav");
    toc.className = "fr-toc";
    toc.setAttribute?.("aria-label", "Sections");
    for (const [id, label] of sections) {
      const anchor = document.createElement("a");
      anchor.href = "#" + id;
      anchor.textContent = `${numbers.get(id)} ${label}`;
      toc.append(anchor);
    }
    fragment.append(toc);
    const header = (id, title) => renderSectionHeader(numbers.get(id), title);

    const overallSec = document.createElement("section");
    overallSec.id = "sec-overall";
    overallSec.className = "fr-section";
    overallSec.append(
      header("sec-overall", "Overall assessment"),
      renderNarrative(result.overall_read, "overall-read", {leadBold: true}),
    );
    fragment.append(overallSec);

    const fitSec = document.createElement("section");
    fitSec.id = "sec-fit";
    fitSec.className = "fr-section";
    fitSec.append(
      header("sec-fit", fitHeading()),
      renderReadoutSectionBlock(
        `How well does the draft ${docType} respond to the RRA and current FCV dynamics?`,
        result.alignment_readout,
        {leadBold: true},
      ),
      renderReadoutSectionBlock(
        `How does the draft ${docType} contribute to current FCV Strategy priorities?`,
        result.strategy_readout,
        {leadBold: true},
      ),
    );
    fragment.append(fitSec);

    const qSec = document.createElement("section");
    qSec.id = "sec-questions";
    qSec.className = "fr-section";
    qSec.append(
      header("sec-questions", "Assessment against the four review questions"),
      renderCoreFindings(result),
    );
    fragment.append(qSec);

    if (result.corporate_checkpoints) {
      const corpSec = document.createElement("section");
      corpSec.id = "sec-corporate";
      corpSec.className = "fr-section";
      corpSec.append(
        header("sec-corporate", "Corporate checkpoints"),
        renderCorporateCheckpoints(result),
      );
      fragment.append(corpSec);
    }

    const pSec = document.createElement("section");
    pSec.id = "sec-priorities";
    pSec.tabIndex = -1;
    pSec.className = "fr-section";
    const priorityLeadIn = resolveSegue(result, "priority_measures");
    pSec.append(header("sec-priorities", `Priority measures to strengthen the draft ${docType}`));
    if (priorityLeadIn) pSec.append(renderSegue(priorityLeadIn));
    if (result.priority_areas?.length) pSec.append(renderPrioritySummaryTable(result));
    pSec.append(renderPriorityAreas(result, anchorIds));
    fragment.append(pSec);

    if (closeTitle) {
      const cmuSec = document.createElement("section");
      cmuSec.id = "sec-cmu";
      cmuSec.className = "fr-section";
      cmuSec.append(
        header("sec-cmu", closeTitle),
        renderCmuDownstreamNotes(result),
      );
      fragment.append(cmuSec);
    }
    fragment.append(renderPriorComments(result));
    if (includeBasis) fragment.append(renderBasisAndLimitations(result, numbers.get("sec-basis")));
    return fragment;
  }
  fragment.append(
    text("h2", "Overall assessment"),
    renderNarrative(result.overall_read, "overall-read"),
    renderReadoutBlock(
      "How well does the CPF respond to the RRA and current FCV dynamics?",
      result.alignment_readout,
    ),
    renderRraAssessments(result),
    renderReadoutBlock(
      "How does the CPF contribute to current FCV Strategy priorities?",
      result.strategy_readout,
    ),
    renderStrategyAssessments(result),
    renderPriorityAreas(result, anchorIds),
  );
  if (includeBasis) fragment.append(renderBasisAndLimitations(result));
  return fragment;
}

function inferDocumentType(primaryDocumentName) {
  const name = primaryDocumentName || "";
  const hasCen = /(^|[^a-z0-9])cen([^a-z0-9]|$)/i.test(name);
  const hasCpf = /(^|[^a-z0-9])cpf([^a-z0-9]|$)/i.test(name);
  if (hasCen !== hasCpf) return hasCen ? "CEN" : "CPF";
  return "CPF / CEN";
}

function setResultView(view) {
  const panels = {summary: summaryPanel, detailed: detailedPanel};
  for (const tab of resultTabs) {
    const isSelected = tab.dataset.resultView === view;
    const panel = panels[tab.dataset.resultView];
    tab.setAttribute("aria-selected", String(isSelected));
    tab.tabIndex = isSelected ? 0 : -1;
    tab.classList.toggle("is-active", isSelected);
    if (panel) panel.hidden = !isSelected;
  }
}

function handleResultTabKeydown(event) {
  const currentIndex = resultTabs.indexOf(event.currentTarget);
  let nextIndex;
  switch (event.key) {
    case "ArrowLeft":
      nextIndex = (currentIndex - 1 + resultTabs.length) % resultTabs.length;
      break;
    case "ArrowRight":
      nextIndex = (currentIndex + 1) % resultTabs.length;
      break;
    case "Home":
      nextIndex = 0;
      break;
    case "End":
      nextIndex = resultTabs.length - 1;
      break;
    default:
      return;
  }
  event.preventDefault();
  const nextTab = resultTabs[nextIndex];
  setResultView(nextTab.dataset.resultView);
  nextTab.focus();
}

for (const tab of resultTabs) {
  tab.addEventListener("click", () => setResultView(tab.dataset.resultView));
  tab.addEventListener("keydown", handleResultTabKeydown);
}

function renderEvidenceStatus(result) {
  const label = evidenceStatusLabels[result.metadata?.current_evidence_tier];
  const limitation = result.metadata?.current_evidence_limitation;
  evidenceStatusLabel.textContent = label || "";
  evidenceStatusLimitation.textContent = limitation || "";
  evidenceStatusLimitation.hidden = !limitation;
  evidenceStatus.hidden = !label;
}

function renderResult(result) {
  currentReviewResult = result;
  cacheSessionCopy();
  if (summaryPanel === detailedPanel) {
    results.replaceChildren(renderFiveMinuteReadout(result), renderDetailedAnalysisView(result, true));
  } else {
    summaryPanel.replaceChildren(renderFiveMinuteReadout(result));
    detailedPanel.replaceChildren(renderDetailedAnalysisView(result, true));
  }
  const country = countryInput.value.trim();
  const documentType = inferDocumentType(result.document_coverage.primary_document);
  const reviewStage = result.metadata?.review_stage;
  const stage = reviewStage
    ? " - " + (REVIEW_STAGE_LABELS[reviewStage] || reviewStage.replaceAll("_", " "))
    : "";
  resultTitle.textContent = [country, documentType, "review"].filter(Boolean).join(" ");
  resultContext.textContent = `${result.document_coverage.primary_document}${stage}`;
  setResultView("summary");
  showResults();
  resultTitle.focus({preventScroll: true});
  void loadAssistantHistory();
}

function renderAssistantMessage(role, content) {
  const message = document.createElement("article");
  message.className = `assistant-message assistant-message-${role}`;
  message.setAttribute("data-assistant-role", role);
  const label = role === "user" ? "Your question" : "CPF Screener";
  if (content) {
    message.append(text("span", label, "assistant-role"), renderNarrative(content));
  } else {
    message.textContent = `${label}: `;
  }
  assistantConversation.append(message);
  return message;
}

function setAssistantStatus(message) {
  assistantStatus.textContent = message;
  assistantStatus.hidden = !message;
}

function renderAssistantHistory(history) {
  latestAssistantHistory = Array.isArray(history) ? history : [];
  cacheSessionCopy();
  assistantConversation.replaceChildren();
  const visible = latestAssistantHistory.filter(
    item => item?.content?.trim() && !/^Dear colleagues[,\s]/i.test(item.content.trim()),
  );
  for (const item of visible.slice(-6)) {
    renderAssistantMessage(item.role === "user" ? "user" : "assistant", item.content);
  }
}

async function loadAssistantHistory() {
  const requestedAssessmentId = assessmentId;
  if (!requestedAssessmentId) return;
  const historyEpoch = ++assistantHistoryEpoch;
  assistantSend.disabled = true;
  assistantConversation.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(appUrl(`/api/reviews/${requestedAssessmentId}/assistant`));
    if (requestedAssessmentId !== assessmentId || historyEpoch !== assistantHistoryEpoch) return;
    if (!response.ok) {
      if (response.status === 410) setAssistantStatus("This review session has expired. Start a new review to continue.");
      return;
    }
    const history = await response.json();
    if (
      requestedAssessmentId !== assessmentId
      || historyEpoch !== assistantHistoryEpoch
      || !Array.isArray(history)
    ) return;
    renderAssistantHistory(history);
    setAssistantStatus("");
  } catch (_error) {
    if (requestedAssessmentId === assessmentId && historyEpoch === assistantHistoryEpoch) {
      setAssistantStatus("Previous responses are unavailable right now. Try again in a moment.");
    }
  } finally {
    if (
      requestedAssessmentId === assessmentId
      && historyEpoch === assistantHistoryEpoch
      && !assistantStreaming
    ) {
      assistantSend.disabled = false;
      assistantConversation.setAttribute("aria-busy", "false");
    }
  }
}

function dispatchAssistantEvent(block, onEvent) {
  let eventName = "message";
  const dataLines = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) eventName = line.slice(6).trim();
    if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  if (!dataLines.length) return;
  try {
    onEvent(eventName, JSON.parse(dataLines.join("\n")));
  } catch (_error) {
    onEvent("parse_error", {});
  }
}

async function consumeAssistantStream(response, onEvent) {
  const reader = response.body?.getReader?.();
  if (!reader) throw new Error("Assistant stream unavailable.");
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    buffer += typeof value === "string" ? value : decoder.decode(value, {stream: true});
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || "";
    for (const block of blocks) dispatchAssistantEvent(block, onEvent);
  }
  buffer += decoder.decode();
  if (buffer.trim()) dispatchAssistantEvent(buffer, onEvent);
}

async function sendAssistantMessage(event) {
  event.preventDefault();
  const message = assistantInput.value.trim();
  let requestAssessmentId = assessmentId;
  if (
    !message || !requestAssessmentId || resetPending
    || assistantStreaming || assistantSend.disabled
  ) return;

  const requestEpoch = ++assistantRequestEpoch;
  assistantHistoryEpoch += 1;
  assistantStreaming = true;
  assistantSend.disabled = true;
  assistantConversation.setAttribute("aria-busy", "true");
  setAssistantStatus("");
  assistantConversation.replaceChildren();
  renderAssistantMessage("user", message);
  const assistantMessage = renderAssistantMessage("assistant", "");
  let responseText = "";
  let completed = false;
  let failed = false;
  let responseAction = "answer";
  try {
    if (requestAssessmentId !== assessmentId || requestEpoch !== assistantRequestEpoch) return;
    const postAssistant = () => fetch(appUrl(`/api/reviews/${requestAssessmentId}/assistant`), {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({message, mode: "query"}),
    });
    let response = await postAssistant();
    if (response.status === 410 && requestAssessmentId === assessmentId && await rehydrateFromCache()) {
      requestAssessmentId = assessmentId;
      response = await postAssistant();
    }
    if (!response.ok) throw new Error("Assistant request failed.");
    await consumeAssistantStream(response, (eventName, data) => {
      if (
        requestAssessmentId !== assessmentId
        || requestEpoch !== assistantRequestEpoch
        || failed
      ) return;
      if (eventName === "action" && typeof data?.action === "string") {
        responseAction = data.action;
        assistantMessage.hidden = responseAction !== "answer";
      } else if (eventName === "chunk" && typeof data?.text === "string") {
        responseText += data.text;
        assistantMessage.textContent = `CPF Screener: ${responseText}`;
      } else if (eventName === "error" || eventName === "parse_error") {
        failed = true;
        assistantMessage.remove();
        setAssistantStatus("The request could not be completed. Please try again.");
      } else if (eventName === "done") {
        completed = true;
      }
    });
    if (!completed || !responseText) throw new Error("Assistant response incomplete.");
    if (requestAssessmentId === assessmentId && requestEpoch === assistantRequestEpoch) {
      assistantInput.value = "";
      if (responseAction === "answer") {
        assistantMessage.replaceChildren(text("span", "CPF Screener", "assistant-role"), renderNarrative(responseText));
        latestAssistantHistory = [...latestAssistantHistory, {role: "user", content: message}, {role: "assistant", content: responseText}];
        cacheSessionCopy();
      } else if (responseAction === "correct_review") {
        assistantConversation.replaceChildren();
        if (message.length > 2000) {
          assistantInput.value = message;
          setAssistantStatus("Keep an assessment correction within 2,000 characters.");
        } else {
          assistantInput.value = message;
          await updateAssessment(message);
        }
      } else {
        assistantMessage.hidden = false;
        assistantMessage.replaceChildren(text("span", "CPF Screener", "assistant-role"), renderNarrative(responseText));
      }
    }
  } catch (_error) {
    if (
      !failed
      && requestAssessmentId === assessmentId
      && requestEpoch === assistantRequestEpoch
    ) {
      assistantMessage.remove();
      setAssistantStatus("The request could not be completed. Please try again.");
    }
  } finally {
    if (requestAssessmentId === assessmentId && requestEpoch === assistantRequestEpoch) {
      assistantStreaming = false;
      assistantSend.disabled = false;
      assistantConversation.setAttribute("aria-busy", "false");
    }
  }
}

assistantForm.addEventListener("submit", sendAssistantMessage);

function isActiveSource(source) {
  return activeEventSource === source;
}

function isCurrentOperation(operation) {
  return operation === operationEpoch;
}

function closeActiveSource(source) {
  if (!isActiveSource(source)) return false;
  source.close();
  activeEventSource = undefined;
  return true;
}

function delay(milliseconds) {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

async function loadResult(resultUrl, operation, attempt = 1) {
  const response = await fetch(resultUrl);
  if (!isCurrentOperation(operation)) return null;
  if (response.status === 202) {
    if (attempt >= RESULT_RETRY_LIMIT) throw new Error("Review result is unavailable.");
    await delay(RESULT_RETRY_DELAY_MS);
    if (!isCurrentOperation(operation)) return null;
    return loadResult(resultUrl, operation, attempt + 1);
  }
  if (!response.ok) throw new Error("Review result is unavailable.");
  const result = await response.json();
  return isCurrentOperation(operation) ? result : null;
}

async function restoreSavedReview() {
  const requestedAssessmentId = assessmentId;
  if (!requestedAssessmentId) return;
  const operation = ++operationEpoch;
  showProgress();
  progressMessage.textContent = "Restoring the saved review";
  try {
    const resultUrl = appUrl(`/api/reviews/${requestedAssessmentId}/result`);
    const response = await fetch(resultUrl);
    if (!isCurrentOperation(operation) || requestedAssessmentId !== assessmentId) return;
    if (response.status === 202) {
      watchEvents(appUrl(`/api/reviews/${requestedAssessmentId}/events`), resultUrl, operation);
      return;
    }
    if (response.status === 410) {
      const restored = await rehydrateFromCache();
      if (!isCurrentOperation(operation)) return;
      if (restored) {
        renderResult(restored.result);
        if (Array.isArray(restored.result.assistant_history)) {
          renderAssistantHistory(restored.result.assistant_history);
        }
        return;
      }
      sessionStorage.removeItem(assessmentStorageKey);
      sessionStorage.removeItem(countryStorageKey);
      sessionStorage.removeItem(sessionCacheKey);
      assessmentId = "";
      showLanding("This saved review expired. Upload again.");
      return;
    }
    if (!response.ok) throw new Error("Saved review unavailable.");
    const result = await response.json();
    if (!isCurrentOperation(operation) || requestedAssessmentId !== assessmentId) return;
    renderResult(result);
  } catch (_error) {
    if (isCurrentOperation(operation) && requestedAssessmentId === assessmentId) {
      showLanding("The saved review could not be restored. You can try again or start a new review.");
    }
  }
}

function watchEvents(eventUrl, resultUrl, operation = operationEpoch) {
  activeEventSource?.close();
  const source = new EventSource(eventUrl);
  activeEventSource = source;
  let sourceErrors = 0;
  source.addEventListener("open", () => {
    if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
    sourceErrors = 0;
  });
  const parseEventJson = (raw) => {
    try {
      return JSON.parse(raw);
    } catch (_err) {
      return null;
    }
  };
  source.addEventListener("queue_position", (event) => {
    if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
    const data = parseEventJson(event.data);
    if (data && typeof data.position === "number") showQueuePosition(data.position);
  });
  source.addEventListener("step_start", (event) => {
    if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
    let step;
    try {
      step = JSON.parse(event.data).step;
    } catch (_err) {
      return;
    }
    showQueuePosition(0);
    if (typeof step === "string" && sseStageMap[step]) updateProgress(step);
  });
  for (const eventName of ["research_attempt", "research_retry", "research_sufficient"]) {
    source.addEventListener(eventName, () => {
      if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
      updateProgress(eventName);
    });
  }
  source.addEventListener("package_plan", (event) => {
    if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
    const plan = parseEventJson(event.data) || {};
    updateProgress("package_plan");
    const summarised = (plan.package_summarised || 0) + (plan.context_summarised || 0);
    if (summarised > 0) {
      progressMessage.textContent = `Reading every supporting document in full and summarising the ${summarised} largest`;
    }
  });
  source.addEventListener("document_digest_progress", (event) => {
    if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
    const data = parseEventJson(event.data) || {};
    updateProgress("document_digest_progress");
    progressMessage.textContent = `Summarised ${data.completed} of ${data.total} large supporting documents`;
  });
  for (const eventName of ["research_reduced", "research_document_led", "research_curated_recovery"]) {
    source.addEventListener(eventName, () => {
      if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
      updateProgress(eventName);
    });
  }
  source.addEventListener("run_complete", async () => {
    if (!isCurrentOperation(operation) || !closeActiveSource(source)) return;
    stopJourneyClock();
    setProgressStages(stageOrder.length, true);
    if (progressFill.style) progressFill.style.width = "100%";
    progressMessage.textContent = "Review complete";
    try {
      const result = await loadResult(resultUrl, operation);
      if (!isCurrentOperation(operation) || !result) return;
      renderResult(result);
    } catch (_error) {
      if (isCurrentOperation(operation)) {
        showRecoverableFailure("The review result is unavailable. Return to intake and try again.");
      }
    }
  });
  source.addEventListener("run_failed", (event) => {
    if (!isCurrentOperation(operation) || !closeActiveSource(source)) return;
    const data = parseEventJson(event.data) || {};
    const label = failureLabels[data.error] || failureLabels.review_failed;
    if (retryableResearchCodes.has(data.error)) {
      showResearchFailure(
        "The available research routes could not establish a sufficient current-country evidence baseline. Retry research using the uploaded package still held in this temporary session.",
      );
    } else {
      showRecoverableFailure(`Review stopped: ${label}`, {
        retryable: retryableReviewCodes.has(data.error),
      });
    }
  });
  source.addEventListener("expired", () => {
    if (!isCurrentOperation(operation) || !closeActiveSource(source)) return;
    showRecoverableFailure("This volatile review session expired. Upload again.");
  });
  source.onerror = () => {
    if (!isCurrentOperation(operation) || !isActiveSource(source)) return;
    sourceErrors += 1;
    if (sourceErrors >= SOURCE_ERROR_LIMIT && closeActiveSource(source)) {
      showRecoverableFailure("The review connection was interrupted. Return to intake and try again.");
    }
  };
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submitButton.disabled || detectionPending || countryRequiresConfirmation) {
    countryCorrection?.focus();
    return;
  }
  resetPending = false;
  const operation = ++operationEpoch;
  showProgress();
  progressMessage.textContent = "Uploading and validating";
  try {
    const response = await fetch(appUrl("/api/reviews"), {
      method: "POST",
      body: new FormData(form),
    });
    if (!isCurrentOperation(operation)) return;
    if (!response.ok) {
      showRecoverableFailure("The review could not start. Return to intake and try again.");
      return;
    }
    const created = await response.json();
    if (!isCurrentOperation(operation)) return;
    assessmentId = created.assessment_id;
    sessionStorage.setItem(countryStorageKey, countryInput.value.trim());
    sessionStorage.setItem(assessmentStorageKey, assessmentId);
    watchEvents(created.event_url, created.result_url, operation);
  } catch (_error) {
    if (!isCurrentOperation(operation)) return;
    showRecoverableFailure("The review could not start. Return to intake and try again.");
  }
});

async function retryResearch() {
  if (!assessmentId || resetPending || retryResearchButton.disabled) return;
  const operation = ++operationEpoch;
  retryResearchButton.disabled = true;
  researchRecoveryMessage.textContent = "Restarting current-country research using the uploaded package held in this temporary session.";
  try {
    const response = await fetch(appUrl(`/api/reviews/${assessmentId}/retry-research`), {
      method: "POST",
    });
    if (!isCurrentOperation(operation)) return;
    if (!response.ok) {
      if (response.status === 410) {
        showRecoverableFailure("This volatile review session expired. Upload again.");
      } else {
        showResearchFailure("Research could not restart. Retry research, or start a new review.");
      }
      return;
    }
    const retry = await response.json();
    if (!isCurrentOperation(operation)) return;
    showProgress();
    progressMessage.textContent = "Restarting the review with current-country research";
    watchEvents(retry.event_url, retry.result_url, operation);
  } catch (_error) {
    if (!isCurrentOperation(operation)) return;
    showResearchFailure("Research could not restart. Retry research, or start a new review.");
  }
}

retryResearchButton.addEventListener("click", retryResearch);

async function retryReview() {
  if (!assessmentId || resetPending || retryReviewButton.disabled) return;
  const operation = ++operationEpoch;
  retryReviewButton.disabled = true;
  progressMessage.textContent = "Restarting the review using the uploaded package held in this temporary session.";
  try {
    const response = await fetch(appUrl(`/api/reviews/${assessmentId}/retry-review`), {
      method: "POST",
    });
    if (!isCurrentOperation(operation)) return;
    if (!response.ok) {
      if (response.status === 410) {
        showRecoverableFailure("This volatile review session expired. Upload again.");
      } else if (response.status === 409) {
        const body = await response.json().catch(() => ({}));
        if (body && body.error === "retry_limit") {
          showRecoverableFailure(
            "This review has already been retried once and stopped again. Start a new review, or contact the CPF Screener team if it keeps happening.",
          );
        } else {
          await restoreSavedReview();
        }
      } else {
        showRecoverableFailure("The review could not restart. Retry review, or start a new review.", {
          retryable: true,
        });
      }
      return;
    }
    const retry = await response.json();
    if (!isCurrentOperation(operation)) return;
    showProgress();
    progressMessage.textContent = "Restarting the review";
    watchEvents(retry.event_url, retry.result_url, operation);
  } catch (_error) {
    if (!isCurrentOperation(operation)) return;
    showRecoverableFailure("The review could not restart. Retry review, or start a new review.", {
      retryable: true,
    });
  }
}

retryReviewButton.addEventListener("click", retryReview);

async function updateAssessment(correction) {
  const requestedId = assessmentId;
  const operation = ++operationEpoch;
  assistantSend.disabled = true;
  try {
    if (!isCurrentOperation(operation) || requestedId !== assessmentId) return;
    const response = await fetch(appUrl(`/api/reviews/${requestedId}/corrections`), {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text: correction}),
    });
    if (!isCurrentOperation(operation)) return;
    if (!response.ok) throw new Error("Assessment update unavailable.");
    const child = await response.json();
    if (!isCurrentOperation(operation)) return;
    assistantRequestEpoch += 1;
    assistantHistoryEpoch += 1;
    assistantStreaming = false;
    assistantSend.disabled = true;
    assistantConversation.setAttribute("aria-busy", "false");
    assistantInput.value = "";
    assessmentId = child.assessment_id;
    sessionStorage.setItem(assessmentStorageKey, assessmentId);
    showProgress();
    progressMessage.textContent = "Context or correction saved; updating the assessment.";
    watchEvents(child.event_url, child.result_url, operation);
  } catch (_error) {
    if (isCurrentOperation(operation)) {
      setAssistantStatus("The assessment could not be updated. Your request remains available.");
    }
  } finally {
    if (requestedId === assessmentId) assistantSend.disabled = false;
  }
}

function clearDownloadError() {
  if (!downloadError) return;
  downloadError.textContent = "";
  downloadError.hidden = true;
}

function showDownloadError(message) {
  if (!downloadError) {
    downloadError = document.createElement("p");
    downloadError.className = "download-error";
    downloadError.setAttribute("role", "status");
    downloadError.setAttribute("aria-live", "polite");
    actions.append(downloadError);
  }
  downloadError.textContent = message;
  downloadError.hidden = false;
}

function downloadErrorMessage(status) {
  if (status === 409 || status === 202) {
    return "The document is not ready for download yet. The results page remains available; try again in a moment.";
  }
  if (status === 410) {
    return "This review session has expired, so the document cannot be downloaded. The results page remains available; start a new review to try again.";
  }
  if (status === 500) {
    return "The document could not be generated for download. The results page remains available; try again.";
  }
  return "The document could not be downloaded. The results page remains available; try again.";
}

async function downloadDocx() {
  if (!assessmentId) return;
  clearDownloadError();
  try {
    let response = await fetch(appUrl(`/api/reviews/${assessmentId}/export.docx`));
    if (response.status === 410 && await rehydrateFromCache()) {
      response = await fetch(appUrl(`/api/reviews/${assessmentId}/export.docx`));
    }
    if (!response.ok || response.status === 202) {
      showDownloadError(downloadErrorMessage(response.status));
      return;
    }
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const downloadLink = document.createElement("a");
    downloadLink.href = objectUrl;
    downloadLink.download = "CPF-FCV-Review.docx";
    document.body.append(downloadLink);
    try {
      downloadLink.click();
    } finally {
      downloadLink.remove();
      URL.revokeObjectURL(objectUrl);
    }
  } catch (_error) {
    showDownloadError(downloadErrorMessage(0));
  }
}

document.querySelector("#export-docx").addEventListener("click", () => downloadDocx());

function buildSessionPayload() {
  if (!currentReviewResult) return null;
  const {
    evidence_by_id: evidenceById = {},
    prior_comment_report: priorCommentReport = null,
    hydrated_referrals: _hydratedReferrals,
    peer_email: _peerEmail,
    email_text: _emailText,
    email_edited: _emailEdited,
    email_stale: _emailStale,
    email_error: _emailError,
    email_fallback: _emailFallback,
    prior_comment_error: _priorCommentError,
    assistant_history: _assistantHistory,
    ...cleanResult
  } = currentReviewResult;
  const payload = {
    format: "cpf-screener-session",
    version: 1,
    saved_at: new Date().toISOString(),
    country: countryInput.value.trim(),
    result: cleanResult,
    evidence_by_id: evidenceById,
    prior_comment_report: priorCommentReport,
    assistant_history: latestAssistantHistory,
  };
  return payload;
}

// Reviews live in one server process and can be lost when it is recycled or a
// request reaches another one. Keep this tab's copy so the page can restore
// the review transparently instead of reporting it as expired.
function cacheSessionCopy() {
  try {
    const payload = buildSessionPayload();
    if (payload) sessionStorage.setItem(sessionCacheKey, JSON.stringify(payload));
  } catch (_error) {
    // Storage may be full or unavailable; the manual save still works.
  }
}

async function rehydrateFromCache() {
  let payload = null;
  try {
    payload = buildSessionPayload() || JSON.parse(sessionStorage.getItem(sessionCacheKey) || "null");
  } catch (_error) {
    payload = null;
  }
  if (!payload) return null;
  try {
    const response = await fetch(appUrl("/api/reviews/import-session"), {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body.assessment_id || !body.result) return null;
    assessmentId = body.assessment_id;
    sessionStorage.setItem(assessmentStorageKey, assessmentId);
    return body;
  } catch (_error) {
    return null;
  }
}

function saveSessionJson() {
  const payload = buildSessionPayload();
  if (!payload) return;
  clearDownloadError();
  const blob = new Blob([JSON.stringify(payload, null, 2)], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const slug = (countryInput.value.trim() || "cpf-screener")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "") || "review";
  const datePart = new Date().toISOString().slice(0, 10);
  const link = document.createElement("a");
  link.href = url;
  link.download = `cpf-screener-session-${datePart}-${slug}.json`;
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    URL.revokeObjectURL(url);
  }
}

async function importSavedSessionFile(file) {
  if (!file) return;
  clearDownloadError();
  try {
    const raw = await file.text();
    const parsed = JSON.parse(raw);
    const response = await fetch(appUrl("/api/reviews/import-session"), {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(parsed),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload.assessment_id || !payload.result) {
      throw new Error(payload.error || "Saved session file could not be loaded.");
    }
    assessmentId = payload.assessment_id;
    sessionStorage.setItem(assessmentStorageKey, assessmentId);
    if (payload.country) {
      countryInput.value = payload.country;
      sessionStorage.setItem(countryStorageKey, payload.country);
    } else {
      countryInput.value = "";
      sessionStorage.removeItem(countryStorageKey);
    }
    renderResult(payload.result);
    if (Array.isArray(payload.result.assistant_history)) {
      renderAssistantHistory(payload.result.assistant_history);
    }
  } catch (error) {
    const msg = error?.message || "Saved session file could not be loaded.";
    if (results.hidden) {
      showLanding(msg);
    } else {
      showDownloadError(msg);
    }
  }
}

saveSessionButton?.addEventListener("click", saveSessionJson);
for (const btn of [loadSessionButton, landingLoadSessionButton]) {
  btn?.addEventListener("click", () => loadSessionInput?.click());
}
loadSessionInput?.addEventListener("change", () => {
  const file = loadSessionInput.files?.[0];
  loadSessionInput.value = "";
  if (file) void importSavedSessionFile(file);
});

async function resetReview() {
  if (resetPending) return;
  const resetEpoch = ++operationEpoch;
  const assessmentToPurge = assessmentId;
  resetPending = true;
  activeEventSource?.close();
  activeEventSource = undefined;
  sessionStorage.removeItem(assessmentStorageKey);
  sessionStorage.removeItem(countryStorageKey);
  sessionStorage.removeItem(sessionCacheKey);
  assessmentId = "";
  currentReviewResult = null;
  latestAssistantHistory = [];
  if (summaryPanel === detailedPanel) {
    results.replaceChildren();
  } else {
    summaryPanel.replaceChildren();
    detailedPanel.replaceChildren();
  }
  resultContext.textContent = "";
  resultTitle.textContent = "CPF / CEN review";
  assistantConversation.replaceChildren();
  assistantInput.value = "";
  setAssistantStatus("");
  assistantHistoryEpoch += 1;
  assistantRequestEpoch += 1;
  assistantStreaming = false;
  assistantSend.disabled = true;
  assistantConversation.setAttribute("aria-busy", "false");
  evidenceStatusLabel.textContent = "";
  evidenceStatusLimitation.textContent = "";
  evidenceStatus.hidden = true;
  stopJourneyClock();
  resetProgress();
  form.reset();
  clearCountryCorrection();
  countryInput.value = "";
  countryDetection.textContent = "";
  countryDetection.className = "country-detection";
  detectionPending = false;
  countryRequiresConfirmation = false;
  updateSubmitState();
  actions.hidden = true;
  showLanding();
  let purgeConfirmed = !assessmentToPurge;
  try {
    if (assessmentToPurge) {
      const response = await fetch(appUrl(`/api/reviews/${assessmentToPurge}`), {method: "DELETE"});
      purgeConfirmed = response.ok;
    }
  } catch (_error) {
    purgeConfirmed = false;
  } finally {
    if (isCurrentOperation(resetEpoch)) {
      const notice = purgeConfirmed
        ? ""
        : "The review was cleared from this browser, but server purge was not confirmed. Any remaining volatile state will expire.";
      showLanding(notice);
    }
    resetPending = false;
  }
}

resetReviewButton.addEventListener("click", resetReview);
returnToIntake.addEventListener("click", resetReview);

if (assessmentId) void restoreSavedReview();

if (window.__CPF_FCV_REVIEWER_TEST__) {
  window.__cpfFcvReviewerTestHooks = {
    getActiveSource: () => activeEventSource,
    setAssessmentId: (value) => { assessmentId = value; },
    showProgress,
    watchEvents,
    updateProgress,
    resetProgress,
    appendAssessmentStatus,
    appendAssessmentStanding,
    renderFiveMinuteReadout,
    renderDetailedAnalysis,
    basisCoverageNote,
    basisLimitationGroups,
    splitNarrativeIntoChunks,
    renderNarrative,
    loadAssistantHistory,
    sendAssistantMessage,
    updateAssessment,
    renderAssistantMessage,
    restoreSavedReview,
  };
}

function renderCoreFindings(result) {
  const section = document.createElement("section");
  section.className = "core-findings";
  for (const [index, finding] of (result.core_findings || []).entries()) {
    const item = document.createElement("section");
    item.className = "core-finding";
    const questionText = (
      CORE_QUESTION_EXPLANATIONS[finding.question] || CORE_QUESTION_LABELS[finding.question] || finding.question
    );
    item.append(
      text("h3", `${index + 1}. ${questionText}`, "core-finding-question"),
      renderNarrative(finding.assessment, "", {leadBold: true}),
    );
    section.append(item);
  }
  return section;
}

const TRUSTED_HOST_SUFFIXES = [
  "worldbank.org", "un.org", "undp.org", "unep.org", "unhcr.org", "unicef.org",
  "unocha.org", "reliefweb.int", "wfp.org", "fao.org", "iom.int", "who.int",
  "ipcinfo.org", "ohchr.org", "unhabitat.org", "unwomen.org", "unfpa.org",
  "unesco.org", "unodc.org", "ilo.org", "undrr.org", "imf.org", "oecd.org",
  "afdb.org", "adb.org", "iadb.org", "ifad.org", "ebrd.com", "eib.org",
  "isdb.org", "aiib.org", "au.int", "ecowas.int", "europa.eu", "igad.int",
  "sadc.int", "oas.org", "crisisgroup.org", "acleddata.com", "acaps.org",
  "fews.net", "internal-displacement.org", "hrw.org", "amnesty.org",
  "issafrica.org", "africacenter.org", "afrobarometer.org", "bti-project.org",
  "freedomhouse.org", "transparency.org", "chathamhouse.org", "usip.org",
  "sipri.org", "odi.org", "brookings.edu", "csis.org", "iiss.org",
  "carnegieendowment.org", "clingendael.org", "saferworld-global.org",
  "saferworld.org.uk", "interpeace.org", "prio.org", "cgdev.org",
  "globalr2p.org", "icrc.org", "ifrc.org", "msf.org", "rescue.org",
  "thenewhumanitarian.org", "globalinitiative.net", "insightcrime.org",
  "idea.int", "reuters.com", "apnews.com", "afp.com", "bbc.com", "bbc.co.uk",
  "aljazeera.com", "france24.com", "dw.com", "theguardian.com", "ft.com",
  "nytimes.com", "washingtonpost.com", "economist.com", "bloomberg.com",
  "allafrica.com", "rfi.fr", "lemonde.fr", "elpais.com", "africanews.com",
  "devex.com", "cnn.com", "npr.org",
];

function isStandardTrustedUrl(rawUrl) {
  if (!rawUrl) return false;
  try {
    const host = new URL(rawUrl).hostname.toLowerCase();
    if (TRUSTED_HOST_SUFFIXES.some((d) => host === d || host.endsWith("." + d))) return true;
    return /\.(?:gov|gouv|go|gob|gv)(?:\.[a-z]{2})?$/.test(host)
      || /\.(?:edu(?:\.[a-z]{2})?|ac\.[a-z]{2})$/.test(host);
  } catch (_error) {
    return false;
  }
}

function renderPriorComments(result) {
  const report = result.prior_comment_report;
  if (!report?.checks?.length && !result.prior_comment_error) {
    return document.createElement("section");
  }
  const body = document.createElement("div");
  body.className = "fr-disc-body";
  if (result.prior_comment_error) {
    body.append(text("p", "Some earlier comments could not be checked. The independent findings remain available.", "helper"));
  }
  for (const check of report?.checks || []) {
    body.append(
      text("h3", check.comment_label),
      renderNarrative(check.assessment),
      labelledParagraph("Follow-through", assessmentValueLabel(check.status), "helper"),
    );
  }
  if (report?.coverage_note) body.append(renderNarrative(report.coverage_note, "helper"));
  return renderDisclosure("Earlier comments: follow-through", "fr-disc", body);
}

const sessionKeepalive = window.setInterval?.(() => {
  if (!assessmentId || document.visibilityState === "hidden") return;
  fetch(appUrl("/health"), { cache: "no-store" }).catch(() => {});
}, 90000);
window.addEventListener?.("beforeunload", () => {
  window.clearInterval?.(sessionKeepalive);
});
