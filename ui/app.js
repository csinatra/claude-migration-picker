"use strict";

const $ = id => document.getElementById(id);
const token = location.hash.slice(1);
const PAGE_SIZE = 50;
const NS = "http://www.w3.org/2000/svg";
const normalized = text => text.trim().replace(/\s+/gu, " ").toLowerCase();
const quantity = (n, name) => `${n} ${name}${n === 1 ? "" : "s"}`;
const model = {
  data: null, projects: new Map(), chats: new Map(), newProjects: new Map(),
  scope: "all", checked: new Set(), bundled: new Map(), included: new Set(),
  skills: new Set(), continuations: new Set(), page: 0, rangeStart: null, preview: null, previewSeq: 0, matches: [],
  tab: "chats", target: "perplexity",
};

function node(tag, name, value) {
  const el = document.createElement(tag);
  if (name) el.className = name;
  if (value !== undefined) el.textContent = value;
  return el;
}

function icon(name) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(NS, "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

function button(name, text) {
  const el = node("button", name, text);
  el.type = "button";
  return el;
}

async function api(action, data = {}, asZip = false) {
  const response = await fetch("/api/" + action, {
    method: "POST", cache: "no-store", credentials: "omit",
    headers: {"Content-Type": "application/json", "X-Picker-Session": token},
    body: JSON.stringify({revision: model.data?.revision ?? 0, ...data}),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || "The local picker could not complete the request.");
  }
  return asZip ? response.blob() : response.json();
}

function say(text) {
  $("status").textContent = text;
}

function projectTitle(ref) {
  return model.projects.get(ref)?.title || "Standalone";
}

function grouping(chat) {
  return model.bundled.has(chat.id) ? model.bundled.get(chat.id) : chat.project;
}

function recordedChats(ref) {
  return Array.from(model.chats.values()).filter(chat => chat.project === ref &&
    (!model.bundled.has(chat.id) || model.bundled.get(chat.id) === ref));
}

function visibleChats() {
  const query = normalized($("query").value);
  return Array.from(model.chats.values()).filter(chat => {
    const scope = model.scope;
    if (scope === "bundle" && !model.bundled.has(chat.id)) return false;
    if (scope === "unlinked" && grouping(chat)) return false;
    if (model.projects.has(scope) && grouping(chat) !== scope) return false;
    return !query || chat.search.includes(query);
  });
}

function renderNav() {
  const make = (ref, title, count, glyph, inBundle = false) => {
    const el = button("nav-item");
    el.dataset.scope = ref;
    if (model.scope === ref) el.setAttribute("aria-current", "true");
    const label = node("span", "nav-label", title);
    label.title = title;
    el.append(icon(glyph), label);
    if (inBundle) {
      const marker = node("span", "project-dot");
      marker.title = "Project included in bundle";
      marker.setAttribute("role", "img");
      marker.setAttribute("aria-label", marker.title);
      el.append(marker);
    }
    el.append(node("span", "nav-count", count));
    el.addEventListener("click", () => {
      setScope(ref);
      document.querySelector(`.nav-item[data-scope="${ref}"]`)?.focus({preventScroll: true});
    });
    return el;
  };
  const counts = new Map();
  for (const chat of model.chats.values()) {
    const ref = grouping(chat);
    counts.set(ref, (counts.get(ref) || 0) + 1);
  }
  $("views").replaceChildren(
    make("all", "All conversations", model.chats.size, "chat"),
    make("unlinked", "Unlinked chats", counts.get(null) || 0, "link"),
    make("bundle", "Bundled chats", model.bundled.size, "box"),
  );
  $("projects").replaceChildren(...Array.from(model.projects.values(), p =>
    make(p.id, p.title, counts.get(p.id) || 0, "folder", model.included.has(p.id))));
  if (!model.projects.size) $("projects").append(node("p", "muted small", "No projects loaded. Use + to add a destination."));
}

function renderProjectActions() {
  const project = model.projects.get(model.scope);
  $("library-title").textContent = project?.title || ({
    all: "Conversations", unlinked: "Unlinked chats", bundle: "Bundled chats",
  })[model.scope];
  $("project-actions").hidden = !project;
  if (project) {
    const included = model.included.has(project.id);
    const addable = recordedChats(project.id).filter(chat => !model.bundled.has(chat.id));
    $("include-project").textContent = included ? "Remove project from bundle" : "Include project context";
    $("include-linked").textContent = addable.length
      ? `Add ${addable.length} recorded ${addable.length === 1 ? "chat" : "chats"}` : "No new recorded chats";
    $("include-linked").disabled = !addable.length;
  }
}

function renderDest(wanted = $("destination").value) {
  const options = [node("option", "", "Standalone"), ...Array.from(model.projects.values(), p => {
    const opt = node("option", "", p.title);
    opt.value = p.id;
    return opt;
  })];
  options[0].value = "";
  $("destination").replaceChildren(...options);
  $("destination").value = model.projects.has(wanted) ? wanted : "";
}

function renderBundleCount() {
  const items = model.bundled.size + model.included.size;
  $("bundle-count").textContent = items;
  $("review-open").disabled = !items;
}

function renderChecked() {
  $("checked-count").textContent = `${model.checked.size} selected`;
  $("add").disabled = !model.checked.size;
  $("clear-checked").disabled = !model.checked.size;
  $("remove-checked").hidden = !Array.from(model.checked).some(id => model.bundled.has(id));
}

function renderChats(refocus) {
  const list = visibleChats();
  const pages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
  model.page = Math.min(model.page, pages - 1);
  const start = model.page * PAGE_SIZE;
  const slice = list.slice(start, start + PAGE_SIZE);
  $("results-count").textContent = pages > 1
    ? `${start + 1}–${start + slice.length} of ${quantity(list.length, "conversation")}`
    : quantity(list.length, "conversation");
  $("select-filtered").disabled = !list.length || list.every(chat => model.checked.has(chat.id));
  $("pagination").hidden = pages <= 1;
  $("page-count").textContent = `Page ${model.page + 1} of ${pages}`;
  $("prev").disabled = !model.page;
  $("next").disabled = model.page + 1 >= pages;
  const rows = slice.map((chat, n) => {
    const row = node("li", "chat-row");
    row.classList.toggle("previewing", model.preview === chat.id);
    const check = node("input", "chat-check");
    check.type = "checkbox";
    check.dataset.chat = chat.id;
    check.checked = model.checked.has(chat.id);
    check.setAttribute("aria-label", `Select ${chat.title}`);
    check.addEventListener("click", event => {
      const before = slice.findIndex(item => item.id === model.rangeStart);
      const range = event.shiftKey && before !== -1
        ? slice.slice(Math.min(n, before), Math.max(n, before) + 1) : [chat];
      for (const item of range) {
        if (check.checked) model.checked.add(item.id);
        else model.checked.delete(item.id);
      }
      model.rangeStart = chat.id;
      renderChats(chat.id);
    });
    const content = button("chat-content");
    content.dataset.preview = chat.id;
    if (model.preview === chat.id) content.setAttribute("aria-current", "true");
    const top = node("span", "row-top");
    const name = node("span", "row-title", chat.title);
    name.title = chat.title;
    top.append(name);
    if (chat.date) top.append(node("time", "row-date", chat.date));
    const meta = node("span", "row-meta");
    const inBundle = model.bundled.has(chat.id);
    const project = grouping(chat);
    const groupingLabel = project ? projectTitle(project) : inBundle ? "Standalone" : "No recorded project";
    const group = node("span", "row-project", groupingLabel);
    group.title = !inBundle && chat.linkNote ? chat.linkNote : groupingLabel;
    meta.append(group);
    if (inBundle) meta.append(node("span", "included-tag", "In bundle"));
    content.append(top, meta);
    content.addEventListener("click", () => openPreview(chat.id, true));
    row.append(check, content);
    return row;
  });
  if (!rows.length) {
    let message = "No conversations in this view.";
    if ($("query").value.trim()) message = "No matching conversations. Try another search.";
    else if (!model.chats.size) message = "No chat transcripts were loaded. Restart with the conversations ZIP or a saved transcript.";
    else if (model.scope === "bundle") message = "No chats in your bundle yet.";
    else if (model.projects.has(model.scope)) message = "No chats linked here. Find chats in All conversations, then assign them to this project.";
    rows.push(node("li", "empty-list", message));
  }
  $("chat-list").replaceChildren(...rows);
  if (refocus) $("chat-list").querySelector(`input[data-chat="${refocus}"]`)?.focus({preventScroll: true});
  renderChecked();
}

function setScope(scope, keepDestination = false) {
  model.scope = scope;
  model.page = 0;
  model.rangeStart = null;
  $("query").value = "";
  $("chat-list").scrollTop = 0;
  if (!keepDestination) renderDest(scope);
  renderNav();
  renderProjectActions();
  if (model.projects.has(scope)) openPreview(scope);
  else renderChats();
}

function refreshSelection() {
  renderBundleCount();
  renderNav();
  renderProjectActions();
  renderChats();
  renderPreviewMarker();
}

function renderPreviewMarker() {
  const ref = model.preview;
  const marker = $("preview-marker");
  const selectedChat = model.bundled.has(ref);
  const selectedProject = model.included.has(ref);
  marker.hidden = !selectedChat && !selectedProject;
  marker.textContent = selectedChat ? `In bundle · ${projectTitle(model.bundled.get(ref))}` : "Project context included in bundle";
}

function knowledgeLabel(project) {
  const available = quantity(project.knowledge, "knowledge file");
  return project.missingKnowledge ? `${available} with text; ${project.missingKnowledge} unavailable` : available;
}

async function openPreview(ref, userOpenedChat = false) {
  const chat = model.chats.get(ref);
  const project = model.projects.get(ref);
  if (!chat && !project) return;
  model.preview = ref;
  const seq = ++model.previewSeq;
  $("preview-kind").textContent = chat ? "Transcript preview" : "Project preview";
  $("preview-title").textContent = (chat || project).title;
  $("preview-meta").textContent = chat
    ? [chat.date, chat.messages === null ? "Saved transcript" : quantity(chat.messages, "message"), chat.sourceId].filter(Boolean).join(" · ")
    : [knowledgeLabel(project), project.instructions ? "Project instructions" : ""].filter(Boolean).join(" · ");
  renderPreviewMarker();
  $("preview-body").replaceChildren(node("p", "preview-note", "Loading preview…"));
  $("preview-body").scrollTop = 0;
  renderChats();
  if (userOpenedChat) {
    $("preview-title").focus({preventScroll: true});
    if (matchMedia("(max-width: 760px)").matches) $("preview").scrollIntoView({block: "start"});
  }
  try {
    const result = model.newProjects.has(ref)
      ? {text: "Local destination. Only chats assigned here and this project name will be in the handoff."}
      : await api("preview", {id: ref});
    if (seq !== model.previewSeq) return;
    const text = node("pre", "transcript", result.text);
    $("preview-body").replaceChildren(text);
    if (result.truncated) $("preview-body").append(node("p", "preview-note", "Preview shortened. The ZIP retains the full selected transcript or project context."));
  } catch (error) {
    if (seq === model.previewSeq) $("preview-body").replaceChildren(node("p", "preview-note", error.message));
  }
}

function addToBundle(ids, destination) {
  if (destination) model.included.add(destination);
  for (const ref of ids) {
    model.bundled.set(ref, destination);
    model.checked.delete(ref);
  }
  model.rangeStart = null;
  say(`${quantity(ids.length, "conversation")} added to ${projectTitle(destination)}.`);
  refreshSelection();
}

function emptyMatch() {
  model.matches = [];
  $("match-results").replaceChildren();
  $("match-status").textContent = "";
  $("match-use").disabled = true;
}

function matchValue(text, byId, byTitle) {
  const value = text.trim();
  if (/^https?:\/\//i.test(value)) {
    try {
      const url = new URL(value);
      const path = url.pathname.match(/^\/(?:project\/[^/]+\/)?chat\/([^/]+)\/?$/);
      if (url.protocol === "https:" && ["claude.ai", "www.claude.ai"].includes(url.host)
          && !url.username && !url.password && path) {
        return byId.get(normalized(decodeURIComponent(path[1]))) || [];
      }
    } catch { return []; }
    return [];
  }
  const key = normalized(value);
  return byId.get(key) || byTitle.get(key) || [];
}

function renderMatch() {
  const byId = new Map(), byTitle = new Map();
  const index = (map, key, chat) => {
    if (!key) return;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(chat);
  };
  for (const chat of model.chats.values()) {
    index(byId, normalized(chat.sourceId), chat);
    index(byTitle, normalized(chat.title), chat);
  }
  const lines = $("match-input").value.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
  const values = Array.from(new Set(lines));
  emptyMatch();
  if (!values.length) {
    $("match-status").textContent = "Paste at least one title, URL, or ID.";
    return;
  }
  if (values.length > 500) {
    $("match-status").textContent = "Match up to 500 distinct lines at a time.";
    return;
  }
  let exact = 0, ambiguous = 0, missing = 0;
  for (const text of values) {
    const candidates = matchValue(text, byId, byTitle);
    const state = {ref: candidates.length === 1 ? candidates[0].id : null};
    model.matches.push(state);
    const row = node("li", "match-row");
    row.append(node("strong", "match-key", text));
    if (!candidates.length) {
      missing++;
      row.append(node("span", "muted small", "Not found in loaded conversations"));
    } else if (candidates.length === 1) {
      exact++;
      row.append(node("span", "match-found small", `Found: ${candidates[0].title}`));
    } else {
      ambiguous++;
      const select = node("select");
      select.setAttribute("aria-label", `Choose match for ${text}`);
      const unresolved = node("option", "", "Multiple matches: choose one or skip");
      unresolved.value = "";
      select.append(unresolved);
      for (const chat of candidates) {
        const opt = node("option", "", [chat.title, chat.date, chat.sourceId || chat.id].filter(Boolean).join(" · "));
        opt.value = chat.id;
        select.append(opt);
      }
      select.addEventListener("change", () => {
        state.ref = select.value || null;
        $("match-use").disabled = !model.matches.some(item => item.ref);
      });
      row.append(select);
    }
    $("match-results").append(row);
  }
  $("match-status").textContent = `${exact} exact · ${ambiguous} ambiguous · ${missing} not found. Unresolved lines will be skipped.`;
  $("match-use").disabled = !exact;
}

function renderReview() {
  const total = model.included.size + model.bundled.size;
  const route = exportRoute();
  const canContinue = route.continuations;
  $("review-counts").textContent = [
    quantity(model.included.size, "project"), quantity(model.bundled.size, "conversation"), route.title,
  ].join(" · ");
  $("review-privacy").textContent = canContinue
    ? "This ZIP is unencrypted and not redacted. The picker does not upload it. Review it before sharing it with Perplexity; original chat history is not restored."
    : "This ZIP is unencrypted and not redacted. It contains portable Markdown, not native chat history or a continuation plan.";
  $("review-empty").hidden = !!model.bundled.size;
  const withChats = new Set(model.bundled.values());
  $("review-continuations").hidden = !canContinue || !model.bundled.size;
  const updateContinuationCount = () => {
    $("continuation-count").textContent = `${quantity(model.continuations.size, "continuation thread")} requested`;
  };
  updateContinuationCount();
  const names = Array.from(model.included).filter(p => !withChats.has(p)).map(projectTitle);
  $("review-missing").hidden = !model.bundled.size || !names.length;
  $("review-missing").textContent = names.length ? "No chats assigned to: " + names.join("; ") + "." : "";
  const groups = new Map(Array.from(model.included, ref => [ref, []]));
  for (const [chat, ref] of model.bundled) {
    if (!groups.has(ref)) groups.set(ref, []);
    groups.get(ref).push(model.chats.get(chat));
  }
  $("review-groups").replaceChildren(...Array.from(groups, ([ref, chats]) => {
    const details = node("details", "review-group");
    details.open = true;
    const summary = node("summary", "", `${projectTitle(ref)} · ${quantity(chats.length, "conversation")}`);
    details.append(summary);
    if (ref) {
      const p = model.projects.get(ref);
      details.append(node("p", "small muted", [knowledgeLabel(p),
        p.instructions ? "Project instructions included" : "No project instructions"].join(" · ")));
    }
    if (chats.length) {
      const list = node("ul");
      const inputs = new Map();
      const all = node("input");
      all.type = "checkbox";
      const updateGroup = () => {
        const total = chats.filter(chat => model.continuations.has(chat.id)).length;
        all.checked = total === chats.length;
        all.indeterminate = total > 0 && total < chats.length;
        updateContinuationCount();
      };
      if (canContinue) {
        const label = node("label", "continuation-check continuation-all");
        label.append(all, node("span", "", ref ? "Request threads for all chats in " + projectTitle(ref)
          : "Request threads for all standalone chats"));
        details.append(label);
        all.addEventListener("change", () => {
          for (const [id, input] of inputs) {
            if (all.checked) model.continuations.add(id);
            else model.continuations.delete(id);
            input.checked = all.checked;
          }
          updateGroup();
        });
      }
      for (const chat of chats) {
        const title = chat.title + (chat.date ? " · " + chat.date : "");
        const item = node("li", canContinue ? "continuation-row" : "");
        if (canContinue) {
          const label = node("label", "continuation-check");
          const input = node("input");
          input.type = "checkbox";
          input.checked = model.continuations.has(chat.id);
          input.setAttribute("aria-label", "Request continuation for " + title);
          inputs.set(chat.id, input);
          input.addEventListener("change", () => {
            if (input.checked) model.continuations.add(chat.id);
            else model.continuations.delete(chat.id);
            updateGroup();
          });
          label.append(input, node("span", "", title));
          item.append(label);
        } else {
          item.textContent = title;
        }
        list.append(item);
      }
      if (canContinue) updateGroup();
      details.append(list);
    }
    return details;
  }));
  $("review-attachments").hidden = !model.data.attachmentText || !model.bundled.size;
  $("export").disabled = !total;
  $("export").querySelector("span").textContent = model.bundled.size ? "Download ZIP" : "Download without chats";
}

async function download() {
  const data = {
    projects: Array.from(model.included), chats: Object.fromEntries(model.bundled), target: model.target,
    continuations: exportRoute().continuations ? Array.from(model.continuations) : [],
    newProjects: Object.fromEntries(Array.from(model.newProjects).filter(([id]) => model.included.has(id))),
  };
  const controls = Array.from($("review-dialog").querySelectorAll("button, input"));
  const enabled = controls.filter(el => !el.disabled);
  for (const el of enabled) el.disabled = true;
  $("export-status").textContent = "Preparing the local ZIP…";
  try {
    const blob = await api("export", data, true);
    saveBlob(blob, exportRoute().filename);
    $("export-status").textContent = "ZIP sent to your browser’s downloads. No files were sent to a remote service.";
  } catch (error) {
    $("export-status").textContent = error.message;
  } finally {
    for (const el of enabled) el.disabled = false;
  }
}

function exportRoute() {
  return model.data.targets.find(item => item.key === model.target);
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = node("a");
  link.href = url;
  link.download = model.data.demo ? filename.replace(/\.zip$/u, "-demo.zip") : filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function updateSkillSelection() {
  $("skills-selected").textContent = quantity(model.skills.size, "package") + " selected";
  $("skills-download").disabled = !model.skills.size;
  $("skills-clear").disabled = !model.skills.size;
  $("skills-select").disabled = !model.data.skills.some(skill => !skill.duplicate && !model.skills.has(skill.id));
}

function renderSkills() {
  const list = $("skills-list");
  list.replaceChildren();
  if (!model.data.skills.length) list.append(node("li", "empty-list", "No Skills loaded. Choose Load files to add a Skills archive."));
  for (const skill of model.data.skills) {
    const item = node("li", "skill-card");
    const top = node("div", "skill-card-top");
    const toggle = node("input");
    toggle.type = "checkbox";
    toggle.checked = model.skills.has(skill.id);
    toggle.setAttribute("aria-label", "Export " + skill.title + " from " + (skill.file || skill.id));
    toggle.addEventListener("change", () => {
      if (toggle.checked) {
        for (const other of model.data.skills) {
          if (other.title === skill.title) {
            model.skills.delete(other.id);
            if (other.id !== skill.id) document.querySelector(`#skills-list input[data-skill="${other.id}"]`).checked = false;
          }
        }
        model.skills.add(skill.id);
      } else model.skills.delete(skill.id);
      updateSkillSelection();
    });
    toggle.dataset.skill = skill.id;
    const label = node("div", "skill-info");
    label.append(node("h3", "", skill.title), node("p", "small muted", skill.file || ""));
    top.append(toggle, label);
    item.append(top);
    if (skill.description) item.append(node("p", "small skill-description", skill.description));
    if (skill.duplicate) item.append(node("p", "small skill-note", "Duplicate name in this batch. Only one version can be exported."));
    if (skill.reviewNonText) item.append(node("p", "small skill-note", "Contains non-text resources. Inspect them before importing."));
    if (skill.files) {
      const details = node("details", "skill-details");
      details.append(node("summary", "", "Preview instructions and " + quantity(skill.files.length, "file")));
      const files = node("ul", "skill-files");
      for (const name of skill.files) files.append(node("li", "", name));
      const previewBox = node("pre", "transcript skill-preview", "Loading local preview…");
      details.append(files, previewBox);
      details.addEventListener("toggle", async () => {
        if (!details.open || details.dataset.ready === "true") return;
        try {
          const result = await api("preview", {id: skill.id});
          previewBox.textContent = result.text + (result.truncated ? "\n\n[Preview shortened.]" : "");
          details.dataset.ready = "true";
        } catch (error) {
          previewBox.textContent = error.message;
        }
      });
      item.append(details);
    }
    list.append(item);
  }
  updateSkillSelection();
}

function setTab(tab) {
  const empty = !(model.data.projects.length || model.data.chats.length || model.data.skills.length);
  model.tab = tab;
  $("workspace-views").hidden = empty;
  $("chat-workbench").hidden = empty || tab !== "chats";
  $("skills-workbench").hidden = empty || tab !== "skills";
  $("tab-chats").setAttribute("aria-pressed", String(tab === "chats"));
  $("tab-skills").setAttribute("aria-pressed", String(tab === "skills"));
  $("export-route").hidden = tab !== "chats";
  $("review-open").hidden = empty || tab !== "chats";
  $("input-warning").hidden = empty || tab !== "chats" || !!model.chats.size || !model.projects.size;
  if (tab === "skills") renderSkills();
}

function choiceList(el, values, selected) {
  el.replaceChildren(...values.map(([key, title]) => {
    const option = node("option", "", title);
    option.value = key;
    return option;
  }));
  el.value = selected;
}

function applyCatalog(data) {
  Object.assign(model, {data, target: data.target, scope: "all", page: 0, rangeStart: null,
    checked: new Set(), bundled: new Map(), included: new Set(), newProjects: new Map(),
    skills: new Set(), continuations: new Set(), preview: null, matches: []});
  model.previewSeq += 1;
  model.projects = new Map(data.projects.map(project => [project.id, project]));
  model.chats = new Map(data.chats.map(chat => [chat.id, {
    ...chat, search: normalized([chat.title, chat.summary, chat.sourceId, chat.id].join(" ")),
  }]));
  $("query").value = "";
  $("match-input").value = "";
  emptyMatch();
  $("preview-kind").textContent = "Preview";
  $("preview-title").textContent = "Nothing open";
  $("preview-meta").textContent = "";
  $("preview-marker").hidden = true;
  $("preview-body").replaceChildren(node("p", "empty-list", "Open a conversation or project to inspect it before export."));
  $("inventory").textContent = [quantity(model.projects.size, "project"), quantity(model.chats.size, "conversation"),
    quantity(data.skills.length, "Skill package")].join(" · ");
  $("skills-count").textContent = data.skills.length;
  $("demo-label").hidden = !data.demo;
  $("source-notes").hidden = !data.notes.length;
  $("note-list").replaceChildren(...data.notes.map(note => node("li", "", note)));
  $("input-warning").textContent = "No conversations loaded. A memory or project-only export is useful for context, but doesn’t contain original chat transcripts.";
  choiceList($("source-choice"), Object.entries(data.sources), data.source);
  for (const id of ["target-choice", "export-target"]) {
    choiceList($(id), data.targets.map(item => [item.key, item.title]), data.target);
  }
  $("archive-field").hidden = data.source !== "claude";
  const hasData = !!(model.chats.size || model.projects.size || data.skills.length);
  $("load-panel").hidden = hasData;
  $("load-close").hidden = !hasData;
  $("replace-field").hidden = !hasData;
  $("load-replace").checked = false;
  $("load-excerpts").checked = data.attachmentText;
  $("load-open").hidden = !hasData;
  $("load-open").setAttribute("aria-expanded", String(!hasData));
  renderDest();
  refreshSelection();
  setTab(data.skills.length && !data.projects.length && !data.chats.length ? "skills" : "chats");
}

async function loadFiles(event) {
  event.preventDefault();
  const fields = ["archive", "memory", "transcript", "skill"];
  const files = fields.flatMap(kind => kind === "archive" && $("archive-field").hidden ? [] :
    Array.from($("load-" + kind).files, file => ({kind, file})));
  if (!files.length) {
    $("load-status").textContent = "Choose at least one local file.";
    return;
  }
  if (!$("replace-field").hidden && !$("load-replace").checked) {
    $("load-status").textContent = "Confirm that this batch should replace the current one.";
    $("load-replace").focus();
    return;
  }
  const meta = new TextEncoder().encode(JSON.stringify({
    source: $("source-choice").value, target: $("target-choice").value,
    includeAttachments: $("load-excerpts").checked,
    items: files.map(({kind, file}) => ({kind, name: file.name, size: file.size})),
  }));
  const body = new Blob([String(meta.length).padStart(8, "0") + "\n", meta, ...files.map(item => item.file)]);
  if (files.length > 250 || body.size > 512 * 1024 * 1024) {
    $("load-status").textContent = "Choose fewer than 251 files and keep each batch under 512 MiB.";
    return;
  }
  const controls = Array.from($("load-form").querySelectorAll("button,input,select"));
  for (const control of controls) control.disabled = true;
  $("load-close").disabled = true;
  $("load-open").disabled = true;
  $("load-status").textContent = "Reading and checking files on this device…";
  try {
    const response = await fetch("/api/load", {
      method: "POST", cache: "no-store", credentials: "omit", body,
      headers: {"Content-Type": "application/octet-stream", "X-Picker-Session": token},
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not read the selected files.");
    $("load-form").reset();
    applyCatalog(data);
    $("load-status").textContent = "";
    say("New batch loaded. Review the items you want before exporting.");
    $(model.tab === "skills" ? "tab-skills" : "tab-chats").focus();
  } catch (error) {
    $("load-status").textContent = error.message;
  } finally {
    for (const control of controls) control.disabled = false;
    $("load-close").disabled = false;
    $("load-open").disabled = false;
  }
}

function setup() {
  $("load-open").addEventListener("click", () => {
    $("load-panel").hidden = false;
    $("load-open").setAttribute("aria-expanded", "true");
    $("load-title").focus();
  });
  $("load-close").addEventListener("click", () => {
    $("load-panel").hidden = true;
    $("load-open").setAttribute("aria-expanded", "false");
    $("load-open").focus();
  });
  $("source-choice").addEventListener("change", () => {
    $("archive-field").hidden = $("source-choice").value !== "claude";
  });
  $("load-form").addEventListener("submit", loadFiles);
  $("tab-chats").addEventListener("click", () => setTab("chats"));
  $("tab-skills").addEventListener("click", () => setTab("skills"));
  $("export-target").addEventListener("change", () => {
    model.target = $("export-target").value;
    $("target-choice").value = model.target;
    if (!exportRoute().continuations && model.continuations.size) {
      model.continuations.clear();
      say("Portable Markdown selected. Continuation requests were cleared; transcripts remain selected.");
    } else say(exportRoute().title + " selected.");
  });
  $("skills-select").addEventListener("click", () => {
    for (const skill of model.data.skills) {
      if (skill.duplicate) continue;
      model.skills.add(skill.id);
      document.querySelector(`#skills-list input[data-skill="${skill.id}"]`).checked = true;
    }
    updateSkillSelection();
    $("skills-download").focus();
  });
  $("skills-clear").addEventListener("click", () => {
    model.skills.clear();
    for (const check of $("skills-list").querySelectorAll('input[type="checkbox"]')) check.checked = false;
    updateSkillSelection();
    $("skills-select").focus();
  });
  $("skills-download").addEventListener("click", async () => {
    $("skills-download").disabled = true;
    $("skills-status").textContent = "Preparing the local Skills ZIP…";
    try {
      const blob = await api("skills", {skills: Array.from(model.skills)}, true);
      saveBlob(blob, "ai-migration-skills.zip");
      $("skills-status").textContent = "Skills ZIP sent to your browser’s downloads. No Skills were installed.";
    } catch (error) {
      $("skills-status").textContent = error.message;
    } finally {
      updateSkillSelection();
    }
  });
  for (const el of document.querySelectorAll("[data-close]")) {
    el.addEventListener("click", () => $(el.dataset.close).close());
  }
  $("query").addEventListener("input", () => {
    model.page = 0;
    model.rangeStart = null;
    $("chat-list").scrollTop = 0;
    renderChats();
  });
  for (const [id, delta] of [["prev", -1], ["next", 1]]) {
    $(id).addEventListener("click", () => {
      model.page += delta;
      model.rangeStart = null;
      $("chat-list").scrollTop = 0;
      renderChats();
    });
  }
  $("select-filtered").addEventListener("click", () => {
    const chats = visibleChats();
    for (const chat of chats) model.checked.add(chat.id);
    renderChats();
    say(`Selected ${quantity(chats.length, "conversation")} in this view. The bundle has not changed.`);
  });
  $("clear-checked").addEventListener("click", () => {
    model.checked.clear();
    model.rangeStart = null;
    renderChats();
    say("Checkbox selection cleared. The bundle has not changed.");
  });
  $("add").addEventListener("click", () => addToBundle(Array.from(model.checked), $("destination").value || null));
  $("remove-checked").addEventListener("click", () => {
    let count = 0;
    for (const ref of model.checked) {
      if (model.bundled.delete(ref)) count++;
      model.continuations.delete(ref);
    }
    model.checked.clear();
    model.rangeStart = null;
    say(`Removed ${quantity(count, "conversation")} from the bundle. Projects were kept.`);
    refreshSelection();
  });
  $("include-project").addEventListener("click", () => {
    const ref = model.scope;
    if (model.included.has(ref)) {
      if (Array.from(model.bundled.values()).includes(ref)) {
        say("Reassign or remove the bundled chats first, then remove the project.");
        return;
      }
      model.included.delete(ref);
      say("Project removed from the bundle.");
    } else {
      model.included.add(ref);
      say("Project context added to the bundle.");
    }
    refreshSelection();
  });
  $("include-linked").addEventListener("click", () => {
    const ids = recordedChats(model.scope).filter(chat => !model.bundled.has(chat.id)).map(chat => chat.id);
    if (ids.length) addToBundle(ids, model.scope);
  });
  $("match-open").addEventListener("click", () => {
    $("match-dialog").showModal();
    $("match-input").focus();
  });
  $("match-input").addEventListener("input", emptyMatch);
  $("match-run").addEventListener("click", renderMatch);
  $("match-use").addEventListener("click", () => {
    const selected = new Set(model.matches.map(item => item.ref).filter(Boolean));
    model.checked = selected;
    $("match-dialog").close();
    setScope("all", true);
    say(`Selected ${quantity(selected.size, "matched conversation")}. Choose a destination and add them to the bundle.`);
  });
  $("new-open").addEventListener("click", () => {
    $("new-name").value = "";
    $("new-status").textContent = "";
    $("new-dialog").showModal();
    $("new-name").focus();
  });
  $("new-form").addEventListener("submit", event => {
    event.preventDefault();
    const title = $("new-name").value.trim().replace(/\s+/gu, " ");
    const error = !title ? "Enter a project name." : model.newProjects.size >= 100 ? "This session already has 100 new projects."
      : Array.from(model.projects.values()).some(p => normalized(p.title) === normalized(title)) ? "A project with that name already exists." : "";
    $("new-status").textContent = error;
    if (error) return;
    const id = "N" + (model.newProjects.size + 1);
    model.newProjects.set(id, title);
    model.projects.set(id, {id, title, knowledge: 0, instructions: false});
    $("new-dialog").close();
    setScope(id);
    say("Local project added. Include its context or assign chats to add it to the bundle.");
  });
  $("review-open").addEventListener("click", () => {
    $("export-status").textContent = "";
    renderReview();
    $("review-dialog").showModal();
  });
  $("export").addEventListener("click", download);
}

async function start() {
  if (!/^[A-Za-z0-9_-]{32}$/.test(token)) {
    $("startup").textContent = "Open the full local URL printed by the picker in your terminal.";
    return;
  }
  try {
    const data = await api("catalog");
    setup();
    applyCatalog(data);
    $("startup").hidden = true;
    $("workspace").hidden = false;
  } catch (error) {
    $("startup").textContent = `${error.message} Check that the picker is still running in your terminal.`;
  }
}

start();
