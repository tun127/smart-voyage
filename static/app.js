"use strict";

const byId = (id) => document.getElementById(id);
const question = byId("question");
const chatForm = byId("chat-form");
const chatStatus = byId("chat-status");
const messages = byId("messages");
const dialog = byId("memory-dialog");
const memoryStatus = byId("memory-status");
const profileForm = byId("profile-form");
const defaultHint = "Enter 发送 · Shift + Enter 换行";
let sessionId = localStorage.getItem("smartvoyage-session");
let sessionReady = false;
let busy = false;
let profileBusy = false;
const onlinePlaces = byId("online-places");
onlinePlaces.checked = localStorage.getItem("smartvoyage-online-places") === "true";
onlinePlaces.addEventListener("change", () => {
  localStorage.setItem("smartvoyage-online-places", String(onlinePlaces.checked));
});

function jsonPost(data) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

async function readJson(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error("请求失败");
  return response.json();
}

function updateView() {
  const empty = messages.children.length === 0;
  byId("welcome").hidden = !empty;
  messages.hidden = empty;
  const scroll = byId("chat");
  scroll.scrollTop = scroll.scrollHeight;
}

function showReplyMap(message, places = [], note) {
  if (places.length) {
    appendPlaceMap(message, places);
  } else if (note) {
    const hint = document.createElement("div");
    hint.className = "place-note";
    if (note === "enable") {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "map-action";
      button.textContent = "开启联网标点";
      button.addEventListener("click", () => {
        openLargeMap();
        onlinePlaces.focus();
      });
      hint.append(button, " 未找到本地坐标，开启后可重发攻略查询。");
    } else {
      hint.textContent = "这次没找到可确认的景点坐标。可试试景点全名。";
    }
    message.append(hint);
  }
}

function addMessage(role, text, places = [], mapNote) {
  const message = document.createElement("article");
  message.className = "message " + (role === "user" ? "user" : "assistant");
  const label = document.createElement("small");
  label.textContent = role === "user" ? "你" : "SmartVoyage";
  const body = document.createElement("p");
  body.textContent = text;
  message.append(label, body);
  messages.append(message);
  if (role !== "user") {
    renderReply(body, text);
    showReplyMap(message, places, mapNote);
  }
  updateView();
  return { message, body };
}

function renderReply(body, text) {
  body.replaceChildren();
  const fragment = document.createDocumentFragment();
  for (const line of text.split("\n")) {
    const row = document.createElement("span");
    row.className = "reply-line";
    const clean = line.replace(/^\s*[-*]\s+/, "• ");
    for (const piece of clean.split(/(\*\*[^*]+\*\*)/g)) {
      if (piece.startsWith("**") && piece.endsWith("**")) {
        const strong = document.createElement("strong");
        strong.textContent = piece.slice(2, -2);
        row.append(strong);
      } else row.append(document.createTextNode(piece));
    }
    fragment.append(row);
  }
  body.append(fragment);
}

function memoryPath(path) {
  return `${path}?session_id=${encodeURIComponent(sessionId)}`;
}

async function renderHistory() {
  const { data } = await readJson("/api/sessions");
  const history = byId("history-list");
  history.replaceChildren();
  for (const entry of data) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = entry.title;
    button.title = entry.title;
    button.classList.toggle("active", entry.id === sessionId);
    button.disabled = busy;
    button.addEventListener("click", () => switchSession(entry.id).catch(() => {
      chatStatus.textContent = "无法切换会话，请重试。";
    }));
    history.append(button);
  }
  return data;
}

async function switchSession(id) {
  if (busy) return;
  busy = true;
  byId("send").disabled = true;
  byId("new-session").disabled = true;
  byId("show-memory").disabled = true;
  try {
    const { data } = await readJson(`/api/memory?session_id=${encodeURIComponent(id)}`);
    sessionId = id;
    localStorage.setItem("smartvoyage-session", id);
    closePlaceMap();
    messages.replaceChildren();
    for (const entry of data.messages) addMessage(entry.role, entry.content, entry.places, entry.map_note);
    question.value = "";
    resizeQuestion();
    updateView();
    sessionReady = true;
    chatStatus.textContent = defaultHint;
  } finally {
    busy = false;
    byId("send").disabled = !sessionReady;
    byId("new-session").disabled = false;
    byId("show-memory").disabled = !sessionReady;
    await renderHistory();
  }
}

byId("new-session").addEventListener("click", async () => {
  if (busy) return;
  byId("new-session").disabled = true;
  try {
    const { id } = await readJson("/api/sessions", jsonPost({}));
    await switchSession(id);
  } catch { chatStatus.textContent = "新建对话失败，请重试。"; }
  finally { byId("new-session").disabled = false; }
});

async function initializeSessions() {
  byId("send").disabled = true;
  byId("show-memory").disabled = true;
  const entries = await renderHistory();
  await switchSession(entries.some(entry => entry.id === sessionId) ? sessionId : entries[0].id);
}

function resizeQuestion() {
  question.style.height = "auto";
  question.style.height = Math.min(question.scrollHeight, 110) + "px";
}

async function streamReply(text, onStatus, onDelta) {
  const response = await fetch("/api/chat/stream", jsonPost({ message: text, session_id: sessionId, online_places: onlinePlaces.checked }));
  if (!response.ok || !response.body) throw new Error("无法连接对话服务，请稍后重试。");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += value;
      let boundary;
      while ((boundary = pending.indexOf("\n\n")) >= 0) {
        const packet = pending.slice(0, boundary);
        pending = pending.slice(boundary + 2);
        const event = packet.split("\n").find((line) => line.startsWith("event: "));
        const data = packet.split("\n").find((line) => line.startsWith("data: "));
        if (!event || !data) continue;
        const payload = JSON.parse(data.slice(6));
        const { message } = payload;
        if (event === "event: done") return payload;
        if (event === "event: error") throw new Error(message);
        if (event === "event: status") onStatus(message);
        if (event === "event: delta") onDelta(message);
      }
    }
    throw new Error("连接已中断，未收到完整回复。");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = question.value.trim();
  if (busy || !sessionReady || !text) return;
  busy = true;
  byId("send").disabled = true;
  byId("new-session").disabled = true;
  byId("show-memory").disabled = true;
  question.value = "";
  resizeQuestion();
  addMessage("user", text);
  const reply = addMessage("assistant", "正在查询…");
  reply.message.classList.add("waiting");
  let partial = "";
  try {
    const finalReply = await streamReply(text, (status) => {
      if (!partial) reply.body.textContent = status;
      chatStatus.textContent = status;
    }, (delta) => {
      partial += delta;
      reply.message.classList.remove("waiting");
      renderReply(reply.body, partial);
      updateView();
    });
    renderReply(reply.body, finalReply.message);
    showReplyMap(reply.message, finalReply.places, finalReply.map_note);
  } catch (error) {
    reply.body.textContent = error instanceof TypeError ? "连接失败，请确认 Web 服务正在运行。" : error.message;
    reply.message.classList.add("error");
    if (!question.value) question.value = text;
  } finally {
    reply.message.classList.remove("waiting");
    busy = false;
    byId("send").disabled = false;
    byId("show-memory").disabled = false;
    byId("new-session").disabled = false;
    renderHistory().catch(() => {});
    chatStatus.textContent = defaultHint;
    resizeQuestion();
    updateView();
  }
});

question.addEventListener("input", resizeQuestion);
question.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    question.value = button.dataset.prompt;
    resizeQuestion();
    question.focus();
  });
});

async function refreshAgents() {
  const button = byId("refresh-agents");
  const list = byId("agents");
  button.disabled = true;
  try {
    const { data, demo } = await readJson("/api/agents");
    if (demo) {
      byId("demo-badge").hidden = false;
      button.closest(".service-status").hidden = true;
      return;
    }
    list.replaceChildren(...data.map((agent) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = agent.label;
      const status = document.createElement("small");
      status.textContent = agent.online ? "在线" : "离线";
      status.classList.toggle("online", agent.online);
      item.classList.toggle("offline", !agent.online);
      item.title = `${agent.label}：${status.textContent}`;
      item.setAttribute("aria-label", item.title);
      item.append(label, status);
      return item;
    }));
  } catch {
    list.querySelectorAll("small").forEach((node) => {
      node.textContent = "检测失败";
      node.classList.remove("online");
      node.parentElement.classList.add("offline");
      node.parentElement.title = "服务状态检测失败";
      node.parentElement.setAttribute("aria-label", `${node.parentElement.querySelector("span").textContent}：检测失败`);
    });
  } finally {
    button.disabled = false;
  }
}

async function refreshMemory(restoreMessages = false) {
  const { data } = await readJson(memoryPath("/api/memory"));
  byId("memory-summary").textContent = `最近 ${data.messages.length} 条消息 · ${data.query_count} 条查询记录`;
  for (const input of profileForm.querySelectorAll("input")) input.value = data.profile[input.name] || "";
  if (restoreMessages && !messages.children.length && !busy) {
    for (const entry of data.messages) addMessage(entry.role, entry.content, entry.places, entry.map_note);
  }
}

byId("refresh-agents").addEventListener("click", refreshAgents);
byId("show-memory").addEventListener("click", async () => {
  byId("memory-summary").textContent = "正在读取…";
  memoryStatus.textContent = "";
  dialog.showModal();
  try { await refreshMemory(); }
  catch { memoryStatus.textContent = "暂时无法读取记忆。"; }
});
byId("close-memory").addEventListener("click", () => dialog.close());

async function changeMemory(action) {
  if (profileBusy) return;
  profileBusy = true;
  try { await action(); }
  catch { memoryStatus.textContent = "操作失败，请稍后重试。"; }
  finally { profileBusy = false; }
}

profileForm.addEventListener("submit", (event) => {
  event.preventDefault();
  changeMemory(async () => {
    const profile = Object.fromEntries(
      [...new FormData(profileForm)].map(([key, value]) => [key, value.trim()]).filter(([, value]) => value)
    );
    if (!Object.keys(profile).length) {
      memoryStatus.textContent = "请先填写至少一项偏好。";
      return;
    }
    const { persisted } = await readJson(memoryPath("/api/memory/profile"), jsonPost({ profile }));
    memoryStatus.textContent = persisted ? "偏好已保存。" : "偏好已更新，本次会话有效。";
  });
});

byId("clear-memory").addEventListener("click", () => {
  if (!window.confirm("确认清除当前会话的对话、偏好和查询记录？其他会话不受影响。")) return;
  changeMemory(async () => {
    const { persisted } = await readJson(memoryPath("/api/memory/clear"), jsonPost({ confirm: true }));
    closePlaceMap();
    messages.replaceChildren();
    renderHistory();
    updateView();
    await refreshMemory();
    memoryStatus.textContent = persisted ? "记忆已清除。" : "内存记忆已清除，数据库清除失败。";
  });
});

refreshAgents();
initializeSessions().catch(() => { chatStatus.textContent = "加载会话失败，请刷新重试。"; });
