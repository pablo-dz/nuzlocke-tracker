"use strict";

const byId = (id) => document.getElementById(id);
const tabs = [...document.querySelectorAll("[data-section]")];
const dateFormat = new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" });
const pollInterval = 4000;
const uuidPattern = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i;
const accessOptions = [...document.querySelectorAll("[data-mode]")];
let roomId, token, selected, observation, section, request, timer, roomOperation, creation;
let mode = "join";
let species = {};

fetch("/dashboard/species.json").then((response) => response.ok ? response.json() : {})
  .then((catalog) => { species = catalog; if (observation) renderDetails(); })
  .catch(() => {});

function text(tag, value, className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "fecha desconocida" : dateFormat.format(date);
}

async function api(path, signal, data) {
  const options = { headers: { Authorization: `Bearer ${token}` }, signal, cache: "no-store" };
  if (data) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  if (!response.ok) throw new ResponseError(response.status);
  return response.json();
}

class ResponseError extends Error {
  constructor(status) { super(`HTTP ${status}`); this.status = status; }
}

function feedback(id, message, error = false) {
  const element = byId(id);
  element.textContent = message;
  element.dataset.error = error;
}

function cancelRefresh() {
  clearTimeout(timer);
  request?.abort();
  request = null;
}

function leave(message = "") {
  cancelRefresh();
  roomOperation?.abort();
  roomOperation = null;
  token = roomId = selected = observation = creation = null;
  byId("token").value = "";
  byId("room-link").value = "";
  byId("share").open = byId("manage-members").open = false;
  byId("add-member").reset();
  byId("players").replaceChildren();
  byId("details").replaceChildren();
  byId("progress").replaceChildren();
  for (const id of ["player-name", "received", "room-name", "view-state"]) byId(id).textContent = "";
  byId("observation").hidden = byId("dashboard").hidden = byId("leave").hidden = true;
  byId("access").hidden = false;
  byId("entry-submit").disabled = false;
  setMode("join");
  for (const id of ["room-feedback", "share-feedback", "member-feedback"]) feedback(id, "");
  feedback("access-feedback", message, Boolean(message));
  byId("room").focus();
}

function setMode(next) {
  mode = next;
  const create = mode === "create";
  byId("join-fields").hidden = byId("join-fields").disabled = create;
  byId("create-fields").hidden = byId("create-fields").disabled = !create;
  byId("entry-submit").textContent = create ? "Crear sala" : "Abrir sala";
  for (const option of accessOptions) option.setAttribute("aria-pressed", String(option.dataset.mode === mode));
  feedback("access-feedback", "");
}

function renderRoom({ room, members, viewer_id: viewer }) {
  byId("room-name").textContent = room.name;
  byId("manage-members").hidden = viewer !== room.owner_id;
  const player = members.find((member) => member.player_id === selected?.player_id)
    || members.find((member) => member.player_id === viewer);
  byId("players").replaceChildren(...members.map((member) => {
    const button = text("button", member.display_name, "player");
    button.type = "button";
    button.dataset.player = member.player_id;
    button.setAttribute("aria-pressed", String(member.player_id === player.player_id));
    button.addEventListener("click", () => select(member));
    return button;
  }));
  if (player.player_id !== selected?.player_id) select(player);
  else selected = player;
}

async function updateRoom(id, action) {
  if (roomOperation) return;
  const controller = new AbortController();
  roomOperation = controller;
  const timeout = setTimeout(() => controller.abort(), 6000);
  try {
    if (action) await action(controller.signal);
    const result = await api(`/v1/rooms/${roomId}`, controller.signal);
    if (roomOperation !== controller) return;
    renderRoom(result);
    feedback(id, action ? "Jugador agregado." : "Sala actualizada.");
    if (action) byId("add-member").reset();
    else { cancelRefresh(); void refresh(); }
  } catch (error) {
    if (roomOperation !== controller) return;
    if (error.status === 401) leave("Tu token ya no es válido. Vuelve a entrar con uno vigente.");
    else if (error.status === 403) feedback(id, "Solo el dueño de la sala puede agregar jugadores.", true);
    else if (error.status === 400 && action) feedback(id, "Comprueba que el jugador tenga un token y que el nombre coincida si ya está en la sala.", true);
    else feedback(id, "No se pudo actualizar la sala. Puedes volver a intentarlo.", true);
  } finally {
    clearTimeout(timeout);
    if (roomOperation === controller) roomOperation = null;
  }
}

function select(player) {
  cancelRefresh();
  selected = player;
  observation = null;
  byId("observation").hidden = true;
  for (const button of byId("players").children) {
    button.setAttribute("aria-pressed", String(button.dataset.player === player.player_id));
  }
  feedback("view-state", `Cargando observaciones de ${player.display_name}…`);
  void refresh();
}

function renderObservation() {
  const { observation: view, received_at: received } = observation;
  byId("player-name").textContent = selected.display_name;
  byId("received").textContent = `Última publicación en la sala · ${formatDate(received)}`;
  const node = byId("progress");
  node.replaceChildren();
  if (view.progress) {
    const { badge_mask: mask, league_cleared: cleared, observed_at: observed } = view.progress;
    const badges = Array.from({ length: 8 }, (_, index) => Boolean(mask & (1 << index)));
    const line = text("div", "", "badge-line");
    line.append(text("span", `${badges.filter(Boolean).length} de 8 medallas`),
      text("span", cleared ? "Liga completada" : "Liga pendiente"));
    const strip = text("div", "", "badge-strip");
    strip.setAttribute("aria-hidden", "true");
    strip.append(...badges.map((earned) => text("span", "", earned ? "earned" : "")));
    node.append(line, strip, text("p", `Progreso observado · ${formatDate(observed)}`, "muted"));
  } else {
    node.append(text("p", "Todavía no hay progreso observado.", "muted timestamp"));
  }
  renderDetails();
  byId("observation").hidden = false;
}

function renderDetails() {
  const view = observation.observation;
  const node = byId("details");
  for (const button of tabs) button.setAttribute("aria-pressed", String(button.dataset.section === section));
  node.replaceChildren();
  if (section === "releases") {
    renderReleases(node, observation.releases);
    return;
  }
  if (section === "review") {
    renderReview(node, view.review, view.inventory?.items || []);
    return;
  }
  const inventory = view.inventory;
  if (!inventory) {
    node.append(text("p", "Todavía no hay inventario observado.", "muted"));
    return;
  }
  node.append(text("p", `Inventario observado · ${formatDate(inventory.observed_at)}`, "muted"));
  if (section === "box" && !inventory.box_observed) {
    node.append(text("p", "El último registro solo incluyó el equipo.", "muted timestamp"));
    return;
  }
  const entries = inventory.items.filter((item) => item.location === section);
  if (entries.length) {
    const list = text("ul", "", "inventory-list");
    for (const entry of entries) {
      const row = text("li", "");
      const slot = section === "party" ? `Puesto ${entry.slot}` : `Caja ${entry.box} · ${entry.slot}`;
      const name = species[entry.species] || `Especie ${entry.species}`;
      row.append(text("span", slot, "slot"), text("strong", entry.is_egg ? `Huevo · ${name}` : name, "pokemon-name"));
      if (entry.level !== null) row.append(text("span", `Nv. ${entry.level}`, "pokemon-level"));
      list.append(row);
    }
    node.append(list);
  } else {
    node.append(text("p", "No se observaron Pokémon en esta ubicación.", "muted timestamp"));
  }
  if (inventory.unknown_count) {
    node.append(text("p", `Ubicación desconocida · ${inventory.unknown_count}`, "muted timestamp"));
  }
}

function renderReleases(node, releases) {
  if (!releases) {
    node.append(text("p", "Cargando liberaciones…", "muted"));
    return;
  }
  if (!releases.items.length) {
    node.append(text("p", "Todavía no hay liberaciones compartidas.", "muted"));
    return;
  }
  const list = text("ul", "", "finding-list");
  for (const fact of releases.items) {
    const record = fact.payload;
    const { source } = record;
    const origin = source.type === "party" ? `Equipo · puesto ${source.slot}`
      : source.type === "box" ? `Caja ${source.box} · ranura ${source.slot}` : "Cursor del PC";
    const item = text("li", "");
    const name = species[record.species] || `Especie ${record.species}`;
    item.append(text("strong", `${name} · ${origin}`),
      text("p", formatDate(fact.occurred_at), "muted"));
    const evidence = text("details", "", "evidence");
    evidence.append(text("summary", "Ver evidencia"), text("p",
      `${fact.pokemon_id} · sesión ${fact.session_id} · secuencia ${fact.sequence} · frames ${record.prompt_frame} → ${record.frame}`,
      "muted"));
    item.append(evidence);
    list.append(item);
  }
  node.append(list);
  if (releases.has_more) node.append(text("p", "Se muestran las 20 últimas publicadas.", "muted"));
}

const groupNames = { permadeath: "Muerte permanente", capture_gaps: "Oportunidades indeterminadas",
  capture_decisions: "Decisiones de captura", level_caps: "Límites de nivel" };
const statuses = { violation: "Infracción", review: "Para revisión", indeterminate: "Indeterminado",
  reobserved: "Reobservado", exempt: "Exento" };
const reasons = {
  opportunity_spent: "La oportunidad de captura de esta zona ya se había usado.",
  same_provisional_identity: "Este Pokémon ya se había registrado.",
  duplicate_reobserved: "Este Pokémon ya se había registrado.",
  duplicate_capture: "Ya había una captura válida de esta familia.",
  duplicate_encounter: "La familia ya tenía una captura válida.",
  first_opportunity_unresolved: "La primera oportunidad quedó sin resolver.",
  continuity_unverified: "Falta evidencia para confirmar un encuentro distinto.",
  shiny_bonus: "Se aplicó la excepción shiny.",
  invalid_inventory: "La captura no pudo confirmarse con el inventario observado.",
  transport_closed: "La conexión con mGBA se cortó durante la observación.",
};

function renderReview(node, review, inventory) {
  for (const [key, title] of Object.entries(groupNames)) {
    const group = review[key];
    if (!group?.items.length) continue;
    const block = text("section", "", "rules-group");
    block.append(text("h3", title));
    const list = text("ul", "", "finding-list");
    for (const entry of group.items) {
      const item = text("li", "");
      const label = Object.hasOwn(statuses, entry.status) ? statuses[entry.status]
        : (key === "permadeath" ? "Excluido" : "Indeterminado");
      const pokemon = inventory.find((record) => record.pokemon_id === entry.pokemon_id);
      const qualifiers = [label, pokemon && species[pokemon.species], entry.zone_id,
        entry.cap && `Nv. ${entry.level} / límite ${entry.cap}`];
      item.append(text("strong", qualifiers.filter(Boolean).join(" · ")));
      if (Object.hasOwn(reasons, entry.reason)) item.append(text("p", reasons[entry.reason], "muted"));
      const reference = key === "level_caps" ? `Inventario ${entry.inventory_sequence} · progreso ${entry.progress_sequence}`
        : `Secuencia ${entry.sequence}`;
      const related = entry.family_capture_session_id ? ` · captura previa ${entry.family_capture_session_id} / ${entry.family_capture_sequence}`
        : (entry.first_session_id ? ` · primera oportunidad ${entry.first_session_id} / ${entry.first_sequence}` : "");
      const event = entry.event_id ?? entry.level_event_id;
      const evidence = text("details", "", "evidence");
      evidence.append(text("summary", "Ver evidencia"), text("p",
        `${reference} · sesión ${entry.session_id}${event ? ` · evento ${event}` : ""}${related}`, "muted"));
      item.append(evidence);
      list.append(item);
    }
    block.append(list);
    if (group.has_more) block.append(text("p", "Hay más registros disponibles en el tracker local.", "muted"));
    node.append(block);
  }
  if (!node.childElementCount) node.append(text("p", "Todavía no hay decisiones compartidas.", "muted"));
}

async function refresh() {
  if (!selected || request || document.hidden) return;
  clearTimeout(timer);
  const controller = new AbortController();
  request = controller;
  const timeout = setTimeout(() => controller.abort(), 6000);
  try {
    const releasesQuery = section === "releases" ? "&include_releases=1" : "";
    const path = `/v1/rooms/${roomId}/view?player_id=${encodeURIComponent(selected.player_id)}${releasesQuery}`;
    const next = await api(path, controller.signal);
    if (request !== controller) return;
    if (!observation || next.received_at !== observation.received_at
        || Boolean(next.releases) !== Boolean(observation.releases)
        || next.observation.position !== observation.observation.position
        || next.observation.inventory?.sequence !== observation.observation.inventory?.sequence) {
      observation = next;
      renderObservation();
    }
    feedback("view-state", "");
  } catch (error) {
    if (request !== controller) return;
    if (error.status === 401) leave("Tu token ya no es válido. Vuelve a entrar con uno vigente.");
    else if (error.status === 404) feedback("view-state", `${selected.display_name} aún no ha publicado observaciones.`);
    else feedback("view-state", observation ? "Conexión interrumpida. Se muestra la última publicación recibida."
      : "No hay conexión con la sala. Volveremos a intentar.", true);
  } finally {
    clearTimeout(timeout);
    if (request === controller) {
      request = null;
      if (selected && !document.hidden) timer = setTimeout(refresh, pollInterval);
    }
  }
}

byId("entry").addEventListener("submit", async (event) => {
  event.preventDefault();
  const create = mode === "create";
  const button = byId("entry-submit");
  if (button.disabled) return;
  const requestedRoom = byId("room").value.trim().toLowerCase();
  if (!create && !uuidPattern.test(requestedRoom)) {
    feedback("access-feedback", "Introduce el UUID de la sala.", true);
    return;
  }
  token = byId("token").value.trim();
  if (create) {
    const name = byId("new-room").value.trim(), display_name = byId("display-name").value.trim();
    if (!name || !display_name) {
      feedback("access-feedback", "Escribe un nombre para la sala y para tu jugador.", true);
      return;
    }
    if (!creation || creation.name !== name || creation.display_name !== display_name) {
      creation = { room_id: crypto.randomUUID(), name, display_name };
    }
  }
  button.disabled = true;
  for (const option of accessOptions) option.disabled = true;
  feedback("access-feedback", "Conectando…");
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6000);
  try {
    if (create) {
      const created = await api("/v1/rooms", controller.signal, creation);
      byId("room").value = created.id;
    }
    const result = await api(`/v1/rooms/${create ? creation.room_id : requestedRoom}`, controller.signal);
    roomId = result.room.id;
    byId("room-link").value = `${location.origin}/dashboard?room=${encodeURIComponent(roomId)}`;
    section = "party";
    byId("token").value = "";
    byId("access").hidden = true;
    byId("dashboard").hidden = byId("leave").hidden = false;
    renderRoom(result);
    byId("players").querySelector('[aria-pressed="true"]').focus();
  } catch (error) {
    token = null;
    const message = error.status === 401 ? "El token de jugador no es válido."
      : error.status === 404 ? "No encontramos esa sala para tu jugador." : "No se pudo conectar con el servicio de salas.";
    feedback("access-feedback", message, true);
  } finally {
    clearTimeout(timeout);
    button.disabled = false;
    for (const option of accessOptions) option.disabled = false;
  }
});

for (const button of tabs) button.addEventListener("click", () => {
  const next = button.dataset.section;
  const releasesChanged = next !== section && (next === "releases" || section === "releases");
  section = next;
  renderDetails();
  if (releasesChanged) { cancelRefresh(); void refresh(); }
});
byId("leave").addEventListener("click", () => leave());
byId("refresh").addEventListener("click", () => void updateRoom("room-feedback"));
for (const option of accessOptions) option.addEventListener("click", () => {
  setMode(option.dataset.mode);
  byId(mode === "create" ? "new-room" : "room").focus();
});
byId("add-member").addEventListener("submit", (event) => {
  event.preventDefault();
  const player_id = byId("member-id").value.trim();
  const display_name = byId("member-name").value.trim();
  if (!uuidPattern.test(player_id) || !display_name) {
    feedback("member-feedback", "Introduce el UUID y el nombre del jugador.", true);
    return;
  }
  void updateRoom("member-feedback", (signal) => api(`/v1/rooms/${roomId}/members`, signal, { player_id, display_name }));
});
byId("copy-room-link").addEventListener("click", async () => {
  const input = byId("room-link");
  try {
    await navigator.clipboard.writeText(input.value);
    feedback("share-feedback", "Enlace copiado.");
  } catch {
    input.select();
    feedback("share-feedback", "Copia el enlace seleccionado.");
  }
});
document.addEventListener("visibilitychange", () => { if (document.hidden) cancelRefresh(); else void refresh(); });

const linkedRoom = new URLSearchParams(location.search).get("room");
if (linkedRoom && uuidPattern.test(linkedRoom)) byId("room").value = linkedRoom;


// The desktop app opens a private, one-use handoff in the fragment. Remove it
// before any request. The regular bearer is kept only in this page's memory.
async function enterFromDesktop() {
  const match = /^#access=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  if (!match) return;
  history.replaceState(null, "", location.pathname + location.search);
  if (!linkedRoom || !uuidPattern.test(linkedRoom)) return;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6000);
  feedback("access-feedback", "Abriendo sala desde el lanzador…");
  try {
    const response = await fetch(`/v1/rooms/${linkedRoom}/dashboard-access`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: match[1] }), cache: "no-store", signal: controller.signal
    });
    if (!response.ok) throw new ResponseError(response.status);
    const access = await response.json();
    if (!/^[A-Za-z0-9_-]{43}$/.test(access.token)) throw new Error("Invalid access");
    byId("token").value = access.token;
    byId("entry").requestSubmit();
    byId("token").value = "";
  } catch {
    feedback("access-feedback", "No se pudo abrir la sala. Pulsa Ver sala en navegador otra vez en el lanzador.", true);
  } finally {
    clearTimeout(timeout);
  }
}
void enterFromDesktop();
