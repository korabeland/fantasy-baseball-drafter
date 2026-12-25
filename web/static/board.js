"use strict";

const CHECK_EVERY = 2000;

// The only code that talks to Python. Another host replaces these two functions.
const server = {
  /** The board, or null when nothing changed since that version. */
  async read(version) {
    const answer = await fetch(`api/board?version=${encodeURIComponent(version)}`, { cache: "no-store" });
    return answer.status === 204 ? null : { status: answer.status, body: await answer.json() };
  },
  async act(request) {
    const answer = await fetch("api/board", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    return { status: answer.status, body: await answer.json() };
  },
};

let board = null;
let busy = false;
let players = [];
// What this window is looking at. None of it is part of the draft.
const view = { chosen: null, filling: null, team: null };

const $ = (id) => document.getElementById(id);
const key = (player) => `${player.name}|${player.team}`;
const plain = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^\p{L}\p{N} ]/gu, "").toLowerCase().trim();
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

class Html {
  constructor(text) { this.text = text; }
  toString() { return this.text; }
}

/** Escapes every value it is given, because names come from the reader's own files. */
function html(parts, ...values) {
  const safe = (value) => {
    if (value instanceof Html) return value.text;
    if (Array.isArray(value)) return value.map(safe).join("");
    if (value === null || value === undefined || value === false) return "";
    return String(value).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  };
  return new Html(parts.reduce((text, part, i) => text + safe(values[i - 1]) + part));
}

function put(id, content) {
  $(id).innerHTML = String(content);
}

/* Which pick is being recorded */

const teamOf = (number) => board.order[number - 1];
const isMine = (number) => teamOf(number) === board.position;
const who = (number) => (isMine(number) ? "You" : `Team ${teamOf(number)}`);
const target = () => view.filling ?? board.turn?.number;

function takeLabel(player, number) {
  return isMine(number) ? `Draft ${player.name}` : `Taken by Team ${teamOf(number)}: ${player.name}`;
}

/* Drawing */

function show(next) {
  const focused = document.activeElement?.id;
  board = next;
  if (view.team === null || view.team > board.teamCount) view.team = board.position;
  if (view.filling > (board.recorded ?? 0)) view.filling = null;
  const drafting = board.phase === "drafting";
  const running = drafting || board.phase === "over";

  $("start").hidden = running;
  $("board").hidden = $("turn").hidden = $("foot").hidden = !running;
  $("invented").hidden = !board.invented;
  $("invented").textContent = board.listSize
    ? `Sample league. All ${board.listSize} players are invented. Add your own players to use this for a real draft.`
    : "Sample league. Every player is invented.";
  if (!running) {
    $("missed").hidden = $("skip").hidden = true;
    drawStart();
    return;
  }
  drawTurn();
  drawMissed();
  drawAdvice();
  drawRecord();
  drawRoster();
  drawCategories();
  drawScarce();
  drawTeams();
  $("league").textContent = `${board.league || "Your league"}: ${board.teamCount} teams, ${board.rounds} rounds.`;
  if (focused && document.activeElement?.id !== focused) $(focused)?.focus({ preventScroll: true });
}

function drawStart() {
  const erases = board.recorded ? ` This erases the ${count(board.recorded, "pick")} recorded without it.` : "";
  put("start", html`
    <header><h1 id="start-title">${board.phase === "broken" ? "The saved draft cannot be used" : "Which pick do you have in round 1?"}</h1></header>
    <section>
      ${board.phase === "broken" && html`<p>${board.message}</p><p>To start over, choose your pick in round 1.</p>`}
      ${board.phase === "start" && html`<p>The order turns around each round, so this sets every pick you have.${erases}</p>`}
      <div class="numbers">
        ${Array.from({ length: board.teamCount }, (_, i) => html`
          <button type="button" class="btn" data-variant="outline" data-start="${i + 1}" id="start-${i + 1}" aria-label="Pick ${i + 1}">${i + 1}</button>`)}
      </div>
    </section>`);
  document.title = "Start your draft";
}

function drawTurn() {
  const { turn, order, log } = board;
  const number = turn ? turn.number : order.length;
  const first = number - ((number - 1) % board.teamCount);
  const others = turn && count(turn.othersFirst ?? 0, "other");

  $("turn").classList.toggle("mine", Boolean(turn?.mine));
  $("turn-who").textContent = !turn ? "Draft finished" : turn.mine ? "Your pick" : `Team ${turn.team}'s pick`;
  $("turn-where").textContent = turn ? `Round ${turn.round}, pick ${number}` : `All ${order.length} picks`;
  $("turn-next").textContent = !turn ? ""
    : !turn.myNext ? (turn.mine ? "This is your last pick" : "Your last pick is made")
    : turn.mine ? (turn.othersFirst ? `Your next is pick ${turn.myNext}, after ${others}` : `Pick ${turn.myNext} is also yours`)
    : `You pick at ${turn.myNext}, after ${others}`;
  $("fix").hidden = !log.length && !turn;

  const crowded = board.teamCount > 12;
  const cells = order.slice(first - 1, first - 1 + board.teamCount).map((team, i) => {
    const at = first + i;
    const pick = log[at - 1];
    const now = turn && at === number;
    const kind = [now && "now", team === board.position && "mine", pick && !pick.name && "gap"].filter(Boolean).join(" ");
    return html`<li class="${kind}" ${now && html`aria-current="step"`} ${pick?.name && html`title="${pick.name}"`}>
      <span>${at}</span>
      <b>${pick ? pick.short ?? "Missed" : crowded && team !== board.position ? html`<abbr title="Team ${team}">T${team}</abbr>` : who(at)}</b>
    </li>`;
  });
  put("round", html`${cells}`);
  $("round").style.setProperty("--cells", cells.length > 16 ? Math.ceil(cells.length / 2) : cells.length);
  $("round").setAttribute("aria-label", `Round ${turn ? turn.round : board.rounds}`);
  document.title = `${$("turn-who").textContent}${turn ? `, ${number}` : ""} | ${board.invented ? "Sample draft board" : "Draft board"}`;
}

function drawMissed() {
  const missed = board.log.filter((pick) => !pick.name);
  $("missed").hidden = !missed.length;
  if (!missed.length) return;
  const label = (pick) => `Pick ${pick.number}, ${who(pick.number)}`;
  const kept = $("missed-pick")?.value;
  put("missed", missed.length === 1
    ? html`<span>${label(missed[0])}, was missed.</span>
        <button type="button" class="btn" data-variant="outline" data-size="sm" id="fill" data-fill="${missed[0].number}">Fill in pick ${missed[0].number}</button>`
    : html`<label for="missed-pick">${missed.length} picks were missed.</label>
        <select class="select" data-size="sm" id="missed-pick">
          ${missed.map((pick) => html`<option value="${pick.number}">${label(pick)}</option>`)}
        </select>
        <button type="button" class="btn" data-variant="outline" data-size="sm" id="fill">Fill in this pick</button>`);
  if (missed.some((pick) => String(pick.number) === kept)) $("missed-pick").value = kept;
}

function drawAdvice() {
  const { advice, turn } = board;
  const [best, ...others] = advice.picks;
  if (!best) {
    put("advice", html`<section class="advice-none"><h2>${turn ? "No suggestion" : "Your team is drafted"}</h2><p>${advice.note}</p></section>`);
    return;
  }
  const badge = board.invented && html`<span class="badge" data-variant="secondary">Invented player</span>`;
  const button = (player, main) => html`
    <button type="button" class="btn" data-variant="${main && turn.mine ? "primary" : "outline"}" ${!main && html`data-size="sm"`}
      data-take="${key(player)}" data-pick="${turn.number}" id="take-${advice.picks.indexOf(player)}"
      aria-label="${takeLabel(player, turn.number)}">${turn.mine
        ? (main ? `Draft ${player.short}` : "Draft")
        : (main ? `Taken by Team ${turn.team}` : "Taken")}</button>`;
  put("advice", html`<section>
    <div class="best">
      <div>
        <p class="muted">${turn.mine ? "Best pick for your team" : `Best for your next pick, ${turn.myNext}`}</p>
        <h2>${best.name}</h2>
        <p class="plays">${best.plays}, ranked ${best.rank} ${badge}</p>
        <ul>${best.reasons.map((reason) => html`<li>${reason}</li>`)}</ul>
        ${button(best, true)}
      </div>
      <dl aria-label="Projected for the season">${best.stats.map((stat) => html`<div><dt>${stat.name}</dt><dd>${stat.value}</dd></div>`)}</dl>
    </div>
    ${others.length > 0 && html`<div class="others">${others.map((player) => html`
      <div>
        <h3>${player.name} <span class="muted">${player.codes}, ranked ${player.rank}</span></h3>
        <p>${player.reasons.slice(0, 2).join(" ")}</p>
        ${button(player, false)}
      </div>`)}</div>`}
  </section>`);
}

function drawRecord() {
  const number = target();
  const filling = view.filling !== null;
  $("undo").textContent = filling ? "Cancel" : "Undo last pick";
  $("undo").disabled = !filling && !board.log.length;
  $("record-form").hidden = $("skip").hidden = !number;
  $("record-title").textContent = !number ? "Every pick is recorded"
    : filling ? (isMine(number) ? `Who did you pick at ${number}?` : `Who did Team ${teamOf(number)} pick at ${number}?`)
    : isMine(number) ? "Who are you picking?" : `Who did Team ${teamOf(number)} pick?`;
  $("player-column").textContent = board.invented ? "Invented player" : "Player";
  fillSelect("position", [["", "All"], ...board.positions.map((p) => [p.code, p.name])]);
  if (number) drawPlayers();
}

/** Fills a list once, and again only when its choices changed, so an open one is left alone. */
function fillSelect(id, options) {
  const wanted = JSON.stringify(options);
  const select = $(id);
  if (select.dataset.options === wanted) return;
  const kept = select.value;
  put(id, html`${options.map(([value, text]) => html`<option value="${value}">${text}</option>`)}`);
  select.dataset.options = wanted;
  if (options.some(([value]) => String(value) === kept)) select.value = kept;
}

function matching() {
  const wanted = plain($("search").value);
  const position = $("position").value;
  const found = board.players.filter((p) => !position || p.positions.includes(position));
  if (!wanted) return found;
  // A name that starts with the letters comes before one that has them in the middle.
  const place = (player) => {
    const name = plain(player.name);
    if (name.startsWith(wanted)) return 0;
    if (name.includes(` ${wanted}`)) return 1;
    return name.includes(wanted) ? 2 : 3;
  };
  return found.map((player) => [place(player), player]).filter(([at]) => at < 3).sort((a, b) => a[0] - b[0]).map(([, player]) => player);
}

function drawPlayers() {
  const number = target();
  const typed = $("search").value.trim();
  players = matching();
  if (!players.some((player) => key(player) === view.chosen)) view.chosen = typed && players.length ? key(players[0]) : null;
  put("players", html`${players.map((player) => {
    const chosen = key(player) === view.chosen;
    return html`<tr class="${chosen && "chosen"}">
      <td>${player.rank}</td>
      <td><b>${player.name}</b> <span class="muted">${player.team}</span></td>
      <td>${player.codes}</td>
      <td class="projected">${player.stats.map((stat) => html`<span>${stat.value} <small>${stat.name}</small></span> `)}</td>
      <td><button type="button" class="btn" data-variant="outline" data-size="sm" tabindex="${chosen ? 0 : -1}"
        data-take="${key(player)}" data-pick="${number}" aria-label="${takeLabel(player, number)}">${isMine(number) ? "Draft" : "Taken"}</button></td>
    </tr>`;
  })}`);
  $("list").hidden = !players.length;
  drawHint(typed);
}

function drawHint(typed) {
  const number = target();
  const chosen = players.find((player) => key(player) === view.chosen);
  let hint;
  if (chosen) {
    const others = typed ? ` ${count(players.length, "match", "matches")}.` : "";
    hint = isMine(number)
      ? `Press Enter to draft ${chosen.name}, ${chosen.codes}, to your team.${others}`
      : `Press Enter to record ${chosen.name}, ${chosen.codes}, for Team ${teamOf(number)}.${others}`;
  } else if (typed) {
    const gone = board.log.find((pick) => pick.name && plain(pick.name) === plain(typed))
      ?? board.log.find((pick) => pick.name && plain(pick.name).includes(plain(typed)));
    hint = gone
      ? `${gone.name} already went to ${isMine(gone.number) ? "you" : who(gone.number)} at pick ${gone.number}.`
      : `Nobody left on your list matches “${typed}”. Press Enter to count the pick anyway.`;
  } else if (!players.length) {
    hint = board.players.length ? "Nobody is left at that position." : "Your player list has run out. Use Not on my list for each pick that is left.";
  } else {
    const picksLeft = board.order.length - board.log.length;
    hint = "Type a name, or press the down arrow to choose from the list."
      + (board.players.length < picksLeft ? ` Your list has ${count(board.players.length, "player")} for ${picksLeft} picks, so it will run out.` : "");
  }
  $("hint").textContent = hint;
}

function drawRoster() {
  const team = board.teams[view.team - 1];
  fillSelect("team", board.teams.map((t) => [t.team, t.mine ? "My team" : `Team ${t.team}`]));
  $("team").value = String(view.team);
  $("roster-title").textContent = `${team.mine ? "My team" : `Team ${team.team}`}, ${team.filled} of ${board.rounds}`;
  const listed = (names) => names.map((name, i) => html`${i > 0 && ", "}<b>${name}</b>`);
  put("roster", html`<dl class="spots">
    ${team.spots.map((spot) => html`<div>
      <dt><abbr title="${spot.name}">${spot.code}</abbr></dt>
      <dd>${listed(spot.players)}${spot.open > 0 && html`<span class="muted">${
        spot.players.length ? ` and ${spot.open} open` : spot.open === 1 ? "Open" : `${spot.open} open`}</span>`}</dd>
    </div>`)}
    ${team.extra.length > 0 && html`<div><dt>Extra</dt><dd>${listed(team.extra)} <span class="muted">no open spot fits</span></dd></div>`}
    ${team.missed > 0 && html`<div><dt>Missed</dt><dd>${count(team.missed, "pick")}</dd></div>`}
  </dl>`);
}

function drawCategories() {
  const groups = ["Hitting", "Pitching"].map((name) => [name, board.categories.filter((c) => c.group === name)]).filter(([, rows]) => rows.length);
  put("categories", html`${groups.map(([name, rows], i) => html`
    <header><h2>${name}</h2>${i === 0 && html`<p class="card-action muted">so far / target</p>`}</header>
    <section><dl class="gaps">${rows.map((row) => html`<div>
      <dt>${row.name}</dt>
      <dd>
        <div class="progress" role="progressbar" aria-label="${row.name}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${row.percent}"
          aria-valuetext="${row.total}, target ${row.target}${row.lowerIsBetter ? " or lower" : ""}"><span data-width="${row.percent}"></span></div>
        <span class="figures">${row.total === "none yet" ? "-" : row.total} / ${row.target}</span>
      </dd>
    </div>`)}</dl></section>`)}
    ${board.behind && html`<section><p>${board.behind}</p></section>`}`);
  for (const bar of $("categories").querySelectorAll("[data-width]")) bar.style.width = `${bar.dataset.width}%`;
}

function drawScarce() {
  put("scarce", html`
    <header><h2 id="scarce-title">Running out</h2></header>
    <section><table class="table">
      <thead><tr><th scope="col">Position</th><th scope="col">Left at best level</th><th scope="col">Spot open on</th></tr></thead>
      <tbody>${board.scarce.map((row) => html`<tr class="${row.mine && "mine"}">
        <th scope="row">${row.name}</th><td>${row.best}</td>
        <td>${row.mine ? `you and ${row.rivals}` : row.rivals ? count(row.rivals, "team") : "no team"}</td>
      </tr>`)}</tbody>
    </table></section>`);
}

function drawTeams() {
  const spots = board.teams[0].spots;
  put("teams", html`
    <header><h2 id="teams-title">Open spots on every team</h2></header>
    <section><div class="table-container" role="region" aria-labelledby="teams-title" tabindex="0"><table class="table">
      <thead><tr><th scope="col">Team</th><th scope="col">Next pick</th>
        ${spots.map((spot) => html`<th scope="col"><abbr title="${spot.name}">${spot.code}</abbr></th>`)}</tr></thead>
      <tbody>${board.teams.map((team) => html`<tr class="${team.mine && "mine"}">
        <th scope="row">${team.mine ? "You" : `Team ${team.team}`}</th>
        <td>${team.next === board.turn?.number && team.next ? html`<b>Now</b>` : team.next ?? "Done"}</td>
        ${team.spots.map((spot) => html`<td class="${!spot.open && "full"}">${spot.open}</td>`)}
      </tr>`)}</tbody>
    </table></div></section>`);
}

/** What was recorded last, for a page that was not open when it happened. */
function latest() {
  const pick = board.log[board.log.length - 1];
  if (!pick) return "No picks are recorded yet.";
  return pick.name ? `Pick ${pick.number}: ${isMine(pick.number) ? "you" : who(pick.number)} took ${pick.name}.` : `Pick ${pick.number} was missed.`;
}

/* Doing things */

function problem(text) {
  $("problem").hidden = !text;
  $("problem").textContent = text;
}

/** Sends one action. Returns true when the draft changed as asked. */
async function act(request) {
  if (busy) return false;
  busy = true;
  problem("");
  let answer;
  try {
    answer = await server.act({ ...request, version: board.version });
  } catch {
    stopped(true);
    return false;
  } finally {
    busy = false;
  }
  stopped(false);
  if (answer.status !== 200) {
    if (answer.body.board) show(answer.body.board);
    problem(answer.body.error);
    return false;
  }
  view.filling = null;
  view.chosen = null;
  $("search").value = "";
  show(answer.body.board);
  $("said").textContent = answer.body.said;
  return true;
}

async function record(number, choice) {
  if (await act({ action: "record", pick: number, ...choice })) {
    $("position").value = "";
    if (target()) {
      drawPlayers();
      $("list").scrollTop = 0;
      $("search").focus({ preventScroll: true });
    }
  }
}

function take(name) {
  const player = board.players.find((p) => key(p) === name);
  return { player: { name: player.name, team: player.team } };
}

function stopped(isStopped) {
  $("stopped").hidden = !isStopped;
  $("stopped").textContent = isStopped
    ? `The board has stopped. Your draft is saved. To go on, run: ${board?.restart || "the same command as before"}`
    : "";
}

async function check() {
  if (busy || document.hidden) return;
  try {
    const answer = await server.read(board?.version ?? "");
    stopped(false);
    // A click may have been answered while this was on its way.
    if (!answer || busy) return;
    if (answer.status !== 200) {
      problem(answer.body.error);
      return;
    }
    const before = board;
    if (before?.version === answer.body.version) return;
    problem("");
    if (before) document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
    show(answer.body);
    if (board.log) $("said").textContent = before ? `The draft changed outside this page. ${latest()}` : latest();
  } catch {
    stopped(true);
  }
}

function openDialog(id, first) {
  $(id).showModal();
  $(first).focus();
  $(first).select?.();
}

function openUnlisted(name) {
  const number = target();
  $("unlisted-title").textContent = isMine(number) ? `You picked someone not on your list at ${number}` : `Team ${teamOf(number)} picked someone not on your list at ${number}`;
  fillSelect("unlisted-position", [["", "Not sure"], ...board.positions.map((p) => [p.code, p.name])]);
  $("unlisted-name").value = name;
  $("unlisted-position").value = "";
  openDialog("unlisted-dialog", "unlisted-name");
}

/* Correcting the pick number */

function fixNumber() {
  const number = $("fix-number").valueAsNumber;
  return Number.isInteger(number) && number >= 1 && number <= board.order.length ? number : null;
}

function drawFix() {
  const number = fixNumber();
  const next = board.log.length + 1;
  const range = (from, to) => (from === to ? `pick ${from}` : `picks ${from} to ${to}`);
  let effect = `Type a number from 1 to ${board.order.length}.`;
  let go = "Move";
  if (number > next) {
    effect = `Marks ${range(next, number - 1)} as missed. You can fill ${number - next === 1 ? "it" : "them"} in later.`;
    go = `Move on to pick ${number}`;
  } else if (number && number < next) {
    const lost = board.log.slice(number - 1).filter((pick) => pick.name);
    const names = lost.slice(-6).map((pick) => `${pick.number} ${pick.name}`).join(", ");
    effect = lost.length
      ? `Erases ${count(lost.length, "recorded pick")}: ${lost.length > 6 ? `the latest are ${names}` : names}.`
      : `Takes back ${range(number, next - 1)}, marked missed.`;
    go = `Go back to pick ${number}`;
  } else if (number) {
    effect = `Pick ${number} is next now.`;
  }
  $("fix-effect").textContent = effect;
  $("fix-go").textContent = go;
  $("fix-go").disabled = !number || number === next;
  $("fix-less").disabled = !number || number <= 1;
  $("fix-more").disabled = !number || number >= board.order.length;
  $("fix-change").hidden = !(number < next && number);
  $("fix-change").textContent = `Change only pick ${number}`;
}

function setFix(number) {
  $("fix-number").value = number;
  drawFix();
}

function openFix() {
  const { turn } = board;
  $("fix-number").max = board.order.length;
  $("fix-mine").hidden = !turn || turn.mine || !turn.myNext;
  $("fix-mine").textContent = `It is my turn, ${turn?.myNext}`;
  setFix(Math.min(board.log.length + 1, board.order.length));
  openDialog("fix-dialog", "fix-number");
}

function fill(number) {
  view.filling = number;
  view.chosen = null;
  $("search").value = "";
  drawRecord();
  $("record").scrollIntoView({ block: "nearest" });
  $("search").focus({ preventScroll: true });
}

/* Listening */

document.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { take: name, pick, start, close } = button.dataset;
  if (name !== undefined) {
    // The next player slides under the pointer, so a double click would record two.
    if (event.detail < 2) record(Number(pick), take(name));
  } else if (start) {
    act({ action: "start", position: Number(start) }).then((done) => done && $("search").focus({ preventScroll: true }));
  } else if (close !== undefined) {
    button.closest("dialog").close();
  } else if (button.id === "fill") {
    fill(Number(button.dataset.fill ?? $("missed-pick").value));
  }
});

$("undo").addEventListener("click", () => {
  if (view.filling === null) {
    act({ action: "undo" });
    return;
  }
  view.filling = null;
  drawRecord();
});

$("search").addEventListener("input", () => {
  view.chosen = null;
  drawPlayers();
  $("list").scrollTop = 0;
});

$("position").addEventListener("change", () => {
  view.chosen = null;
  drawPlayers();
  $("list").scrollTop = 0;
});

$("record-form").addEventListener("keydown", (event) => {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (step && event.target.id !== "position" && players.length) {
    event.preventDefault();
    const at = players.findIndex((player) => key(player) === view.chosen);
    view.chosen = key(players[Math.max(0, Math.min(players.length - 1, at + step))]);
    const inList = event.target.closest("#players");
    drawPlayers();
    const row = $("players").querySelector(".chosen");
    row.scrollIntoView({ block: "nearest" });
    if (inList) row.querySelector("button").focus({ preventScroll: true });
  } else if (event.key === "Enter" && event.target.id === "search" && !event.repeat) {
    event.preventDefault();
    const typed = $("search").value.trim();
    if (view.chosen) record(target(), take(view.chosen));
    else if (typed && !board.log.some((pick) => pick.name && plain(pick.name) === plain(typed))) openUnlisted(typed);
  } else if (event.key === "Escape" && event.target.id === "search" && !$("search").value && view.filling !== null) {
    $("undo").click();
  }
});

$("unlisted").addEventListener("click", () => openUnlisted(matching().length ? "" : $("search").value.trim()));
$("unlisted-dialog").addEventListener("submit", () => {
  record(target(), { unlisted: { name: $("unlisted-name").value, position: $("unlisted-position").value } });
});

$("team").addEventListener("change", () => {
  view.team = Number($("team").value);
  drawRoster();
});

$("fix").addEventListener("click", openFix);
$("fix-number").addEventListener("input", drawFix);
$("fix-less").addEventListener("click", () => setFix(fixNumber() - 1));
$("fix-more").addEventListener("click", () => setFix(fixNumber() + 1));
$("fix-mine").addEventListener("click", () => setFix(board.turn.myNext));
$("fix-change").addEventListener("click", () => {
  const number = fixNumber();
  $("fix-dialog").close();
  fill(number);
});
$("fix-dialog").addEventListener("submit", () => act({ action: "move", pick: fixNumber() }));

$("restart").addEventListener("click", () => {
  const picks = board.log.filter((pick) => pick.name).length;
  $("restart-effect").textContent = picks
    ? `This erases ${count(picks, "recorded pick")}. It cannot be undone.`
    : "No picks are recorded yet, so nothing is lost.";
  fillSelect("restart-position", Array.from({ length: board.teamCount }, (_, i) => [i + 1, i + 1]));
  $("restart-position").value = String(board.position);
  openDialog("restart-dialog", "restart-position");
});
$("restart-dialog").addEventListener("submit", () => {
  view.team = null;
  act({ action: "start", position: Number($("restart-position").value) });
});

// The top bar stays put and grows with its notices, so a control reached by Tab would scroll
// to a place behind it unless the page keeps that much room free.
new ResizeObserver(() => {
  const bar = document.querySelector(".top");
  const covered = getComputedStyle(bar).position === "sticky" ? bar.offsetHeight : 0;
  document.documentElement.style.scrollPaddingTop = `${covered + 12}px`;
}).observe(document.querySelector(".top"));

document.addEventListener("visibilitychange", check);
setInterval(check, CHECK_EVERY);
check().then(() => board?.phase === "drafting" && $("search").focus({ preventScroll: true }));
