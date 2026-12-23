const app = document.getElementById("app");
const toast = document.getElementById("toast");
let state = { sessionId: null, role: null, profile: null, activeTurn: null, turnCount: 0, videoAgentUrl: null, chatHistory: [] };
let questionTypingTimer = null;
let questionRenderGeneration = 0;

function setStep(step) {
  const steps = ["Candidate details", "Target role", "Resume review", "Interview", "Your feedback"];
  document.getElementById("workflow-label").textContent = steps[step - 1] || steps[0];
  document.getElementById("workflow-count").textContent = `${String(step).padStart(2, "0")} / 05`;
}

function clearQuestionTyping() {
  if (questionTypingTimer !== null) clearTimeout(questionTypingTimer);
  questionTypingTimer = null;
  questionRenderGeneration += 1;
}

function uiIcon(name) {
  const paths = {
    upload: '<path d="M12 16V4m-4 4 4-4 4 4M5 14v5h14v-5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    text: '<path d="M4 5h16v12H9l-5 4z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M8 9h8m-8 4h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    video: '<rect x="3" y="5" width="13" height="14" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="m16 10 5-3v10l-5-3" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>',
    user: '<circle cx="12" cy="8" r="3.5" stroke="currentColor" stroke-width="1.8"/><path d="M5 20c.7-3.3 3.2-5 7-5s6.3 1.7 7 5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    send: '<path d="M5 12h14m-6-6 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    repeat: '<path d="M20 7v5h-5M4 17v-5h5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M5.5 9A7 7 0 0 1 18 7l2 5M4 12l2 5a7 7 0 0 0 12.5-2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    skip: '<path d="m9 6 6 6-6 6m8-12v12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    end: '<path d="m7 7 10 10M17 7 7 17" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
  };
  return `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">${paths[name] || paths.text}</svg>`;
}

function priyaAvatar(small = false) {
  const sizeClass = small ? " priya-avatar-small" : "";
  const accessibleName = small ? ' aria-hidden="true"' : ' role="img" aria-label="Illustration of Priya, your AI interviewer"';
  return `<span class="priya-avatar${sizeClass}"${accessibleName}>
    <svg viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <rect width="48" height="48" fill="#eaf2ff"/>
      <path d="M4 48c1-10 7-15 14-17l6-2 7 2c8 2 13 8 14 17z" fill="#2563eb"/>
      <path d="M18 29h12v8c-3 3-9 3-12 0z" fill="#b96f50"/>
      <path d="M10 24C7 10 15 4 25 4c11 0 17 8 13 21l-4-7c-5 1-13-1-18-5z" fill="#302b32"/>
      <ellipse cx="24" cy="21" rx="10.5" ry="13" fill="#d99873"/>
      <path d="M13.5 17C15 8 21 6 27 7c5 1 8 5 9 10-4-2-7-5-9-8-3 4-7 6-13.5 8z" fill="#302b32"/>
      <path d="M19 21h.1m9.8 0h.1" stroke="#382a2a" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M21 27c2 1.5 4 1.5 6 0" fill="none" stroke="#9e574c" stroke-width="1.5" stroke-linecap="round"/>
      <path d="m18 36 6 5 6-5" fill="#fff"/>
    </svg>
  </span>`;
}

function renderChatMessage(message) {
  const interviewer = message.role === "interviewer";
  return `<div class="chat-message ${interviewer ? "assistant" : "candidate"}">
    ${interviewer ? priyaAvatar(true) : ""}
    <div class="message-content">
      <div class="message-meta">${interviewer ? "Priya" : "You"}${interviewer && message.question_number ? `<span>Question ${message.question_number}</span>` : ""}</div>
      <p>${escapeHtml(message.text)}</p>
    </div>
  </div>`;
}

function showError(message) {
  toast.textContent = message;
  toast.hidden = false;
  setTimeout(() => toast.hidden = true, 5000);
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data = {};
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) throw new Error(data.detail || "The request could not be completed.");
  return data;
}

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

function candidateScreen() {
  clearQuestionTyping();
  setStep(1);
  document.getElementById("delete-session").hidden = true;
  app.innerHTML = `<div class="card"><h2>Welcome, candidate</h2><p class="subtitle">Tell us who you are and review your privacy options.</p>
    <form id="candidate-form">
      <div class="field"><label for="name">Display name</label><input id="name" name="name" minlength="2" maxlength="80" required autocomplete="name" placeholder="Your name"></div>
      <div class="notice"><label><input type="checkbox" id="consent" required> I consent to resume analysis and processing of my interview answers by the configured AI providers. Video mode requests camera and microphone access for the live call and sends audio/video to Beyond Presence, which may retain conversation transcripts under its policies. No camera or microphone is used in text mode.</label></div>
      <div class="actions"><span></span><button class="button" type="submit">Continue</button></div>
    </form></div>`;
  document.getElementById("candidate-form").addEventListener("submit", async event => {
    event.preventDefault();
    const button = event.submitter;
    button.disabled = true;
    try {
      const data = await api("/api/v1/sessions", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({candidate_name:document.getElementById("name").value.trim(), consent:document.getElementById("consent").checked})});
      state.sessionId = data.session_id;
      document.getElementById("delete-session").hidden = false;
      roleScreen();
    } catch (error) { showError(error.message); button.disabled = false; }
  });
}

function roleScreen() {
  setStep(2);
  const roles = ["Python Developer","Backend Developer","Frontend Developer","Full Stack Developer","Data Analyst","Data Scientist","AI/ML Engineer","Software Engineer","QA Engineer"];
  app.innerHTML = `<div class="card"><h2>Choose a target role</h2><p class="subtitle">Select a preset or enter a custom job title.</p>
    <div class="role-grid">${roles.map(role=>`<button class="role-chip" data-role="${escapeHtml(role)}">${escapeHtml(role)}</button>`).join("")}</div>
    <form id="role-form"><div class="field"><label for="role">Target role</label><input id="role" required minlength="2" maxlength="100" placeholder="e.g. Backend Developer"></div>
    <div class="actions"><button type="button" class="button secondary" id="back">Back</button><button class="button" type="submit">Continue</button></div></form></div>`;
  document.querySelectorAll(".role-chip").forEach(button => button.addEventListener("click", () => document.getElementById("role").value = button.dataset.role));
  document.getElementById("back").addEventListener("click", candidateScreen);
  document.getElementById("role-form").addEventListener("submit", async event => {
    event.preventDefault();
    const role = document.getElementById("role").value.trim();
    event.submitter.disabled = true;
    try {
      await api(`/api/v1/sessions/${state.sessionId}/role`, {method:"PATCH", headers:{"Content-Type":"application/json"}, body:JSON.stringify({target_role:role})});
      state.role = role;
      resumeScreen();
    } catch (error) { showError(error.message); event.submitter.disabled = false; }
  });
}

function resumeScreen() {
  setStep(3);
  app.innerHTML = `<div class="card"><h2>Upload your resume</h2><p class="subtitle">We accept readable PDF files up to 5 MB and 15 pages.</p>
    <form id="resume-form"><label class="dropzone" id="dropzone"><input type="file" id="resume" accept=".pdf,application/pdf" required><span class="dropzone-icon">${uiIcon("upload")}</span><strong id="file-name">Choose or drop a PDF</strong><small>Text-based resumes work best</small></label>
    <div class="actions"><button type="button" class="button secondary" id="back">Back</button><button class="button" type="submit" id="analyze">Upload and analyze</button></div></form></div>`;
  const input = document.getElementById("resume");
  input.addEventListener("change", () => document.getElementById("file-name").textContent = input.files[0]?.name || "Choose or drop a PDF");
  document.getElementById("back").addEventListener("click", roleScreen);
  document.getElementById("resume-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!input.files.length) return;
    const button = document.getElementById("analyze");
    button.disabled = true;
    button.innerHTML = '<span class="loading"><span class="spinner"></span>Analyzing resume</span>';
    const form = new FormData();
    form.append("file", input.files[0]);
    try {
      const data = await api(`/api/v1/sessions/${state.sessionId}/resume`, {method:"POST", body:form});
      state.profile = data.profile;
      analysisScreen();
    } catch (error) { showError(error.message); button.disabled = false; button.textContent = "Upload and analyze"; }
  });
}

function analysisScreen() {
  setStep(3);
  const p = state.profile;
  app.innerHTML = `<div class="card"><h2>Review resume summary</h2><p class="subtitle">Confirm the extracted facts before starting. You can correct any field.</p>
    <div class="profile-list">
      ${profileBox("Skills", p.skills)}
      ${profileBox("Education", p.education)}
      ${profileBox("Experience", p.experience)}
      ${profileBox("Projects", p.projects.map(x => typeof x === "string" ? x : `${x.name || ""}: ${x.description || ""}`))}
      ${profileBox("Interview topics", p.interview_topics)}
      ${profileBox("Uncertain fields", p.uncertain_fields)}
    </div>
    <form id="profile-form">
      <div class="field"><label for="skills">Skills (comma separated)</label><input id="skills" value="${escapeHtml((p.skills||[]).join(", "))}"></div>
      <div class="actions"><button type="button" class="button secondary" id="back">Back</button><button class="button" type="submit">Continue</button></div>
    </form></div>`;
  document.getElementById("back").addEventListener("click", resumeScreen);
  document.getElementById("profile-form").addEventListener("submit", async event => {
    event.preventDefault();
    p.skills = document.getElementById("skills").value.split(",").map(x=>x.trim()).filter(Boolean);
    await api(`/api/v1/sessions/${state.sessionId}/resume/profile`, {method:"PATCH", headers:{"Content-Type":"application/json"}, body:JSON.stringify(p)});
    modeScreen();
  });
}

function profileBox(title, items) {
  return `<div class="profile-box"><h3>${escapeHtml(title)}</h3><p>${escapeHtml((items||[]).join(" • ") || "None detected")}</p></div>`;
}

function modeScreen() {
  setStep(3);
  app.innerHTML = `<div class="card"><h2>Select interview mode</h2><p class="subtitle">Both modes use the same eight-question flow and scoring rubric.</p>
    <div class="mode-grid">
      <button class="mode-card" data-mode="text"><span class="mode-icon">${uiIcon("text")}</span><span class="mode-copy"><strong>Text interview</strong><span>Type answers in a private, accessible chat experience.</span></span></button>
      <button class="mode-card" data-mode="video"><span class="mode-icon">${uiIcon("video")}</span><span class="mode-copy"><strong>Video interview</strong><span>Live Beyond Presence avatar using your microphone. Provider availability is required; text fallback is always available.</span></span></button>
    </div>
    <div class="actions"><button type="button" class="button secondary" id="back">Back</button><span></span></div></div>`;
  document.getElementById("back").addEventListener("click", analysisScreen);
    document.querySelectorAll(".mode-card").forEach(button => button.addEventListener("click", () => {
      if (button.dataset.mode === "video") chooseVideoAvatar();
      else startInterview("text");
    }));
}

async function chooseVideoAvatar() {
    try {
      const data = await api(`/api/v1/sessions/${state.sessionId}/video/avatars`);
      if (data.configured_avatar_available) {
        startInterview("video");
        return;
      }
      videoAvatarScreen(data.avatars || []);
    } catch (error) {
      showError(error.message);
    }
}

function videoAvatarScreen(avatars) {
    setStep(3);
    app.innerHTML = `<div class="card"><h2>Choose your interviewer</h2><p class="subtitle">Select an available avatar from your Beyond Presence account.</p>
      ${avatars.length ? `<div class="mode-grid">${avatars.map((avatar, index) => `<button type="button" class="mode-card avatar-card" data-avatar-index="${index}"><span class="avatar-icon">${uiIcon("user")}</span><span class="mode-copy"><strong>${escapeHtml(avatar.name)}</strong><span>${escapeHtml(avatar.visibility === "public" ? "Stock avatar" : "Your avatar")}${avatar.model ? ` · ${escapeHtml(avatar.model)}` : ""}</span></span></button>`).join("")}</div>` : `<div class="notice">No available avatars were found in this Beyond Presence account. Check the account in Beyond Presence Studio and try again.</div>`}
      <div class="actions"><button type="button" class="button secondary" id="back">Back</button><span></span></div></div>`;
    document.getElementById("back").addEventListener("click", modeScreen);
    document.querySelectorAll(".avatar-card").forEach(button => button.addEventListener("click", () => {
      const avatar = avatars[Number(button.dataset.avatarIndex)];
      if (avatar) startInterview("video", avatar.id);
    }));
}

async function startInterview(mode, avatarId = null) {
  try {
      const payload = {mode};
      if (avatarId) payload.avatar_id = avatarId;
      const data = await api(`/api/v1/sessions/${state.sessionId}/start`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)});
    state.activeTurn = {turn_id:data.turn_id, question_number:data.question_number, question:data.question};
    state.mode = mode;
    state.videoAgentUrl = data.agent_url || null;
    state.chatHistory = [];
    interviewScreen();
  } catch (error) { showError(error.message); }
}

function interviewScreen() {
  clearQuestionTyping();
  const renderGeneration = questionRenderGeneration;
  setStep(4);
  const turn = state.activeTurn;
  const isVideo = state.mode === "video";
  const interviewerMark = isVideo ? `<span class="mode-icon">${uiIcon("video")}</span>` : priyaAvatar();
  const interviewerName = isVideo ? "Beyond Presence AI Interviewer" : "Priya";
  const interviewerSubtitle = isVideo ? "Live video interviewer" : "AI Interviewer";
  const chatHistory = (state.chatHistory || []).map(renderChatMessage).join("");
  app.innerHTML = `<div class="card chat-card">
    <div class="chat-header">
      <div class="chat-interviewer">${interviewerMark}<span class="chat-interviewer-copy"><strong>${interviewerName}</strong><small>${interviewerSubtitle}</small></span></div>
      <div class="chat-header-meta">${isVideo ? "<strong>LIVE VIDEO</strong>Provider call" : `<strong>Question ${turn.question_number} of 8</strong>Personalized practice`}</div>
    </div>
    ${isVideo ? `
      <div class="question"><div class="question-label">Personalized interview</div><p>Your interviewer will ask questions based on your resume and target role. Answer naturally, one question at a time.</p></div>
      <div class="video-stage"><iframe id="managed-agent-frame" title="Beyond Presence live interview" src="about:blank" allow="camera; microphone; fullscreen" allowfullscreen></iframe></div>
      <p class="video-status" role="status">Start the call inside the frame and allow camera and microphone access when your browser asks. The provider handles the live conversation.</p>
      <div class="video-controls"><button type="button" class="button secondary" id="switch">${uiIcon("text")}<span>Continue with text</span></button></div>
    ` : `
      <div class="conversation" id="conversation" aria-live="off">
        ${chatHistory}
        <div class="chat-message assistant typing-message" id="typing-indicator" role="status" aria-live="polite">
          ${priyaAvatar(true)}
          <div class="typing-bubble"><span>Priya is typing...</span><span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span></div>
        </div>
        <div class="chat-message assistant" id="question-message" aria-live="polite" hidden>
          ${priyaAvatar(true)}
          <div class="message-content"><div class="message-meta">Priya<span>Question ${turn.question_number}</span></div><p>${escapeHtml(turn.question)}</p></div>
        </div>
      </div>
      <form id="answer-form" class="answer-form" hidden>
        <div class="field answer-area"><label for="answer">Your answer</label><textarea id="answer" required minlength="1" placeholder="Share your answer with context, action and results..."></textarea></div>
        <div class="chat-actions">
          <button type="button" class="button secondary" id="repeat">${uiIcon("repeat")}<span>Repeat question</span></button>
          <button type="button" class="button secondary" id="skip">${uiIcon("skip")}<span>Skip</span></button>
          <button type="submit" class="button" id="send">${uiIcon("send")}<span>Send answer</span></button>
        </div>
      </form>
    `}
    <div class="actions"><button type="button" class="button danger" id="end">${uiIcon("end")}<span>End interview</span></button></div>
  </div>`;
  document.getElementById("repeat")?.addEventListener("click", () => {
    const question = document.getElementById("question-message") || document.querySelector(".question");
    question?.animate([{opacity:.55},{opacity:1}], {duration:500});
    question?.scrollIntoView({behavior:"smooth", block:"center"});
  });
  document.getElementById("end").addEventListener("click", () => {
    if (confirm("End this interview now and evaluate saved answers?")) finishInterview();
  });
  if (state.mode === "video") {
    const frame = document.getElementById("managed-agent-frame");
    frame.src = state.videoAgentUrl;
    document.getElementById("switch").addEventListener("click", switchToText);
  } else {
    questionTypingTimer = window.setTimeout(() => {
      if (renderGeneration !== questionRenderGeneration) return;
      const typingIndicator = document.getElementById("typing-indicator");
      const questionMessage = document.getElementById("question-message");
      const answerForm = document.getElementById("answer-form");
      if (!typingIndicator || !questionMessage || !answerForm) return;
      typingIndicator.hidden = true;
      questionMessage.hidden = false;
      answerForm.hidden = false;
      const conversation = document.getElementById("conversation");
      conversation.scrollTop = conversation.scrollHeight;
      questionTypingTimer = null;
    }, 1500);
    document.getElementById("skip").addEventListener("click", () => skipTurn());
    document.getElementById("answer-form").addEventListener("submit", async event => {
      event.preventDefault();
      const send = document.getElementById("send");
      send.disabled = true;
      send.innerHTML = '<span class="loading"><span class="spinner"></span>Saving</span>';
      const answer = document.getElementById("answer").value.trim();
      try {
        const data = await api(`/api/v1/sessions/${state.sessionId}/turns/${turn.turn_id}/answer`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({answer, source:"text", idempotency_key:`${turn.turn_id}-${crypto.randomUUID()}`})});
        state.chatHistory.push({role:"interviewer", text:turn.question, question_number:turn.question_number});
        state.chatHistory.push({role:"candidate", text:answer});
        if (data.status === "COMPLETING") finishInterview();
        else { state.activeTurn = {turn_id:data.next_turn_id, question_number:data.question_number, question:data.question}; interviewScreen(); }
      } catch (error) { showError(error.message); send.disabled=false; send.innerHTML=`${uiIcon("send")}<span>Send answer</span>`; }
    });
  }
}

async function switchToText() {
  try {
    await closeVideoRoom();
    await api(`/api/v1/sessions/${state.sessionId}/mode`, {method:"PATCH", headers:{"Content-Type":"application/json"}, body:JSON.stringify({mode:"text"})});
    state.mode = "text";
    state.chatHistory = [];
    interviewScreen();
  } catch (error) {
    showError(error.message);
  }
}

async function closeVideoRoom() {
  const frame = document.getElementById("managed-agent-frame");
  if (frame) frame.src = "about:blank";
}

async function skipTurn() {
  try {
    const data = await api(`/api/v1/sessions/${state.sessionId}/turns/${state.activeTurn.turn_id}/skip`, {method:"POST"});
    state.chatHistory.push({role:"interviewer", text:state.activeTurn.question, question_number:state.activeTurn.question_number});
    state.chatHistory.push({role:"candidate", text:"Skipped this question."});
    if (data.status === "COMPLETING") finishInterview();
    else { state.activeTurn = {turn_id:data.next_turn_id, question_number:data.question_number, question:data.question}; interviewScreen(); }
  } catch (error) { showError(error.message); }
}

async function finishInterview() {
  clearQuestionTyping();
  setStep(5);
  await closeVideoRoom();
  app.innerHTML = `<div class="card"><h2>Evaluating your interview</h2><p class="subtitle"><span class="loading"><span class="spinner"></span>Generating structured feedback</span></p></div>`;
  try {
    await api(`/api/v1/sessions/${state.sessionId}/finish`, {method:"POST"});
    const result = await api(`/api/v1/sessions/${state.sessionId}/result`);
    resultsScreen(result);
  } catch (error) {
    showError(error.message);
    app.innerHTML = `<div class="card"><h2>Evaluation needs a retry</h2><p class="subtitle">${escapeHtml(error.message)}</p><div class="actions"><button class="button" id="retry">Retry evaluation</button>${state.mode === "video" ? '<button class="button secondary" id="continue-text">Continue with text</button>' : ""}</div></div>`;
    document.getElementById("retry").addEventListener("click", finishInterview);
    document.getElementById("continue-text")?.addEventListener("click", switchToText);
  }
}

function resultsScreen(result) {
  setStep(5);
  const score = result.total_score == null ? "—" : result.total_score.toFixed(1);
  app.innerHTML = `<div class="card"><div class="score-hero"><p class="eyebrow">Practice result</p><div class="score">${score}<small>/100</small></div><h2>${escapeHtml(result.practice_feedback)}</h2><p>${escapeHtml(result.is_partial ? "Partial interview" : "Completed interview")}</p></div>
    ${result.provider_cleanup_warning ? `<p class="video-status" role="status">Provider cleanup needs attention: ${escapeHtml(result.provider_cleanup_warning)}</p>` : ""}
    <div class="metrics"><div class="metric"><strong>${result.answered_count}/${result.question_limit}</strong><span>Answers</span></div><div class="metric"><strong>${result.presented_count}</strong><span>Presented/evaluated</span></div><div class="metric"><strong>${escapeHtml(result.mode||"text")}</strong><span>Mode</span></div></div>
    <div class="profile-list"><div class="profile-box"><h3>Strengths</h3><p>${escapeHtml((result.strengths||[]).join(" • ") || "Complete more answers to identify strengths.")}</p></div><div class="profile-box"><h3>Action plan</h3><p>${escapeHtml((result.improvements||[]).join(" • ") || "Keep practicing with structured examples.")}</p></div></div>
    <h2 style="margin-top:28px">Question review</h2>${(result.reviews||[]).map(review => `<div class="review"><div class="question-label">${escapeHtml(review.category)} · ${review.answer_status}</div><h3>${escapeHtml(review.question)}</h3><p><strong>Answer:</strong> ${escapeHtml(review.answer || "Skipped")}</p>${review.accuracy!=null?`<p><strong>Scores:</strong> Accuracy ${review.accuracy}/5 · Relevance ${review.relevance}/5 · Reasoning ${review.reasoning}/5 · Clarity ${review.clarity}/5</p>`:""}<p>${escapeHtml(review.explanation||"")}</p>${review.better_answer?`<p><strong>Stronger example:</strong> ${escapeHtml(review.better_answer)}</p>`:""}</div>`).join("")}
    <div class="actions"><button class="button secondary" id="download">Download feedback</button><button class="button secondary" id="restart">Start another</button><button class="button danger" id="delete">Delete my data</button></div></div>`;
  document.getElementById("restart").addEventListener("click", () => { state={sessionId:null,role:null,profile:null,activeTurn:null,turnCount:0,videoAgentUrl:null,chatHistory:[]}; candidateScreen(); });
  document.getElementById("delete").addEventListener("click", deleteSession);
  document.getElementById("download").addEventListener("click", () => {
    const lines = [
      "# AI Interviewer Feedback",
      "",
      `Candidate: ${result.candidate_name || "Candidate"}`,
      `Target role: ${result.target_role || "Not specified"}`,
      `Overall score: ${score}/100`,
      `Feedback: ${result.practice_feedback}`,
      "",
      "## Strengths",
      ...(result.strengths || []).map(item => `- ${item}`),
      "",
      "## Action plan",
      ...(result.improvements || []).map(item => `- ${item}`),
      "",
      "## Question review",
      ...(result.reviews || []).flatMap(review => [
        `### ${review.question_number}. ${review.question}`,
        `Answer: ${review.answer || "Skipped"}`,
        ...(review.accuracy != null ? [`Scores: accuracy ${review.accuracy}, relevance ${review.relevance}, reasoning ${review.reasoning}, clarity ${review.clarity}`] : []),
        review.explanation || "",
      ]),
    ];
    const blob = new Blob([lines.join("\n")], {type:"text/markdown"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "ai-interviewer-feedback.md";
    link.click();
    URL.revokeObjectURL(link.href);
  });
}

async function deleteSession() {
  if (!confirm("Delete this session and all resume-derived data?")) return;
  clearQuestionTyping();
  try {
    await closeVideoRoom();
    const deletion = await api(`/api/v1/sessions/${state.sessionId}`, {method:"DELETE"});
    state = {sessionId:null,role:null,profile:null,activeTurn:null,turnCount:0,videoAgentUrl:null,chatHistory:[]};
    candidateScreen();
    if (deletion.provider_cleanup_warning) showError(`Your local data was deleted, but provider cleanup failed: ${deletion.provider_cleanup_warning}`);
    else if (deletion.provider_note) showError(`Your local data was deleted. ${deletion.provider_note}`);
  } catch (error) { showError(error.message); }
}

document.getElementById("delete-session").addEventListener("click", () => state.sessionId ? deleteSession() : null);
candidateScreen();
