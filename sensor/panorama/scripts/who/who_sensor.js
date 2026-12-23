(function () {
  "use strict";

  // Minimal in-game sensor: reads the current match roster from the HUD
  // (same logic as the original "Who Did I Play With" mod) and pushes it to
  // the local Deadlock Teammates app. It draws no UI of its own.
  //
  // Replaced by scripts/build-sensor.ps1 with the local bridge URL.
  var BRIDGE = "__WHO_BRIDGE_URL__";
  var PROTOCOL = 1;

  var root = $.GetContextPanel();
  if (!root) return;
  if (root.__whoSensorStarted) return;
  root.__whoSensorStarted = true;

  var TICK = 0.5;          // poll interval while the scoreboard is open
  var CLOSED_SCAN = 2.0;   // slower scan interval while it is closed
  var SETTLE_SCANS = 2;    // identical scans required before a roster is pushed
  var SCAN_LIMIT = 12000;  // ...or push anyway after this long (bots / short lobbies)
  var MAX_MISSES = 3;      // scans without a roster before the match is treated as ended
  var RESYNC_EVERY = 8000; // periodic re-push keeps the bridge page alive
  var RETRY_EVERY = 3000;  // blind retry interval until the bridge page first answers

  function safe(fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
  }
  function prop(o, name) {
    return safe(function () {
      var v = o[name];
      return v === undefined || v === null ? "" : String(v);
    }, "");
  }
  function attr(o, name) {
    return safe(function () { return o.GetAttributeString(name, ""); }, "");
  }
  function valid(p) {
    return !!p && safe(function () { return p.IsValid(); }, false);
  }
  function docRoot(p) {
    var current = p, depth = 0;
    while (depth < 64) {
      var parent = safe(function () { return current.GetParent(); }, null);
      if (!parent) break;
      current = parent;
      depth += 1;
    }
    return current;
  }
  function walk(panel, visit, depth) {
    if (!panel || depth > 48) return;
    var kids = safe(function () { return panel.Children(); }, null);
    if (!kids) return;
    for (var i = 0; i < kids.length; i++) {
      var c = kids[i];
      if (!c) continue;
      visit(c);
      walk(c, visit, depth + 1);
    }
  }
  function typeOf(p) {
    return safe(function () { return String(p.paneltype || ""); }, "");
  }
  function norm(s) {
    return String(s === undefined || s === null ? "" : s).trim().toLowerCase();
  }
  function isNum(s) {
    return /^[0-9]{3,12}$/.test(String(s || ""));
  }
  function accOf(o) {
    return prop(o, "accountid") || attr(o, "accountid") || prop(o, "account_id") || attr(o, "account_id");
  }
  function readText(p) {
    return safe(function () {
      if (!p) return "";
      var t = p.text;
      return t === undefined || t === null ? "" : String(t).trim();
    }, "");
  }
  function textOfPanel(p, max) {
    var t = readText(p);
    if (t) return t;
    var found = "";
    walk(p, function (c) {
      if (found) return;
      if (typeOf(c) !== "Label") return;
      var s = readText(c);
      if (s && s.length <= (max || 40)) found = s;
    });
    return found;
  }
  function firstLabelByClass(panel, cls) {
    var list = safe(function () { return panel.FindChildrenWithClassTraverse(cls); }, null) || [];
    for (var i = 0; i < list.length; i++) {
      if (typeOf(list[i]) === "Label") return list[i];
    }
    return list.length ? list[0] : null;
  }
  function teamOf(p) {
    var cur = p, depth = 0;
    while (cur && depth < 10) {
      if (typeOf(cur) === "CitadelHudTopBarTeam") {
        var id = prop(cur, "id");
        if (id === "TeamFriendly" || id === "TeamEnemy") return id;
      }
      cur = safe(function () { return cur.GetParent(); }, null);
      depth += 1;
    }
    return "";
  }
  function isOpen() {
    var cur = root;
    var depth = 0;
    while (cur && depth < 64) {
      if (safe(function () { return cur.BHasClass("gScoreboardOpen"); }, false)) return true;
      cur = safe(function () { return cur.GetParent(); }, null);
      depth += 1;
    }
    return false;
  }
  // The party class can sit on the top bar player panel or a close wrapper.
  function nearClass(p, cls) {
    var cur = p, depth = 0;
    while (cur && depth < 3) {
      if (safe(function () { return cur.BHasClass(cls); }, false)) return true;
      if (typeOf(cur) === "CitadelHudTopBarTeam") return false;
      cur = safe(function () { return cur.GetParent(); }, null);
      depth += 1;
    }
    return false;
  }

  // ---- Top bar (current match hero / team / party / local) ----

  function makeTopInfo(p) {
    var nameBox = safe(function () { return p.FindChildTraverse("PlayerNameNWContainer"); }, null) || p;
    return {
      panel: p,
      refs: {
        name: firstLabelByClass(nameBox, "PlayerName")
      },
      name: "",
      side: "",
      isParty: false,
      isLocal: false,
      acc: ""
    };
  }

  function readTopInfo(info) {
    if (!info || !valid(info.panel)) return false;
    info.name = readText(info.refs.name);
    if (!info.side) info.side = teamOf(info.panel);
    info.isParty = nearClass(info.panel, "InParty");
    info.isLocal = safe(function () { return info.panel.BHasClass("LocalPlayer"); }, false);
    return true;
  }

  // ---- Roster (account IDs from CitadelUserName panels, names from the top bar) ----

  var panels = { tops: [], users: [] };
  var lastFullAt = 0;

  function panelsValid(list) {
    for (var i = 0; i < list.length; i++) {
      if (!valid(list[i])) return false;
    }
    return true;
  }

  function collectFrom(tops, users) {
    var byId = {};
    var topInfo = [];
    var localInfo = null;
    var i, j;

    for (i = 0; i < tops.length; i++) {
      var p = tops[i];
      if (!valid(p)) return null;
      var info = makeTopInfo(p);
      if (!readTopInfo(info)) continue;
      if (!info.name) continue;
      if (info.side !== "TeamFriendly" && info.side !== "TeamEnemy") continue;
      topInfo.push(info);
      if (info.isLocal) localInfo = info;
    }

    for (j = 0; j < users.length; j++) {
      var u = users[j];
      if (!valid(u)) return null;
      var acc = accOf(u);
      if (!isNum(acc)) continue;
      if (byId[acc]) continue;
      var uname = textOfPanel(u, 40);
      if (uname) byId[acc] = uname;
    }

    var nameToAcc = {};
    for (var id in byId) {
      var key = norm(byId[id]);
      if (key && !nameToAcc[key]) nameToAcc[key] = id;
    }
    var list = [];
    var seen = {};
    for (i = 0; i < topInfo.length; i++) {
      var t = topInfo[i];
      t.acc = nameToAcc[norm(t.name)] || "";
      if (!t.acc || seen[t.acc]) continue;
      seen[t.acc] = true;
      list.push({ id: t.acc, n: t.name });
    }

    var localName = localInfo ? localInfo.name : "";
    var direct = localInfo ? (localInfo.acc || nameToAcc[norm(localInfo.name)] || "") : "";

    if (!direct) {
      for (i = 0; i < tops.length; i++) {
        if (!safe(function () { return tops[i].BHasClass("LocalPlayer"); }, false)) continue;
        walk(tops[i], function (c) {
          if (direct) return;
          if (typeOf(c) !== "CitadelUserName") return;
          var a = accOf(c);
          if (isNum(a)) direct = a;
        });
        if (direct) break;
      }
    }
    if (localInfo && !localInfo.acc && direct) localInfo.acc = direct;

    if (direct && localInfo && !seen[direct]) {
      seen[direct] = true;
      list.push({ id: direct, n: localInfo.name });
    }

    return {
      list: list,
      localName: localName,
      direct: direct,
      topbars: topInfo.length,
      topInfo: topInfo,
      localSide: localInfo && localInfo.side ? localInfo.side : "TeamFriendly"
    };
  }

  function collect() {
    if (panels.tops.length && panelsValid(panels.tops) && panelsValid(panels.users)) {
      var cached = collectFrom(panels.tops, panels.users);
      if (cached) {
        var need = Math.max(2, cached.topbars - 1);
        if (cached.list.length >= need) return cached;
        if (Date.now() - lastFullAt < 2000) return cached;
      }
    }

    var page = doc || root;
    var tops = [];
    var users = [];
    walk(page, function (p) {
      var t = typeOf(p);
      if (t === "CitadelHudTopBarPlayer") tops.push(p);
      else if (t === "CitadelUserName") users.push(p);
    });
    lastFullAt = Date.now();
    panels.tops = tops;
    panels.users = users;
    return collectFrom(tops, users) || {
      list: [],
      localName: "",
      direct: "",
      topbars: 0,
      topInfo: [],
      localSide: "TeamFriendly"
    };
  }

  function findMe(list, localName, direct) {
    if (direct) return direct;
    if (!localName) return "";
    var lc = localName.toLowerCase();
    for (var i = 0; i < list.length; i++) {
      if (list[i].n && list[i].n.toLowerCase() === lc) return list[i].id;
    }
    return "";
  }

  function isSubsetIds(ids, master) {
    if (!master || !master.length) return false;
    for (var i = 0; i < ids.length; i++) {
      if (master.indexOf(ids[i]) < 0) return false;
    }
    return true;
  }

  // ---- Payload ----

  function buildPayload(c, me) {
    var byAcc = {};
    var i;
    for (i = 0; i < c.topInfo.length; i++) {
      var t = c.topInfo[i];
      if (t && t.acc && !byAcc[t.acc]) byAcc[t.acc] = t;
    }
    var players = [];
    var seen = {};
    for (i = 0; i < c.list.length; i++) {
      var item = c.list[i];
      if (!item || !isNum(item.id) || seen[item.id]) continue;
      seen[item.id] = true;
      var info = byAcc[item.id] || null;
      players.push({
        id: item.id,
        n: item.n || (info && info.name) || "",
        side: info && info.side ? info.side : "",
        party: !!(info && info.isParty),
        local: item.id === me || !!(info && info.isLocal)
      });
    }
    players.sort(function (a, b) { return a.id < b.id ? -1 : a.id > b.id ? 1 : 0; });
    return {
      v: PROTOCOL,
      active: true,
      me: me,
      localName: c.localName || "",
      localSide: c.localSide || "TeamFriendly",
      players: players
    };
  }

  function payloadSig(o) {
    var parts = [o.me, o.localName, o.localSide, "1"];
    for (var i = 0; i < o.players.length; i++) {
      var p = o.players[i];
      parts.push(p.id + ":" + p.n + ":" + p.side + ":" + (p.party ? 1 : 0) + ":" + (p.local ? 1 : 0));
    }
    return parts.join("|");
  }

  function has(map, key) {
    return Object.prototype.hasOwnProperty.call(map, key);
  }

  function indexPlayers(players) {
    var map = {};
    for (var i = 0; i < players.length; i++) map[players[i].id] = players[i];
    return map;
  }

  function payloadFromMap(base, map) {
    var players = [];
    for (var id in map) {
      if (has(map, id)) players.push(map[id]);
    }
    players.sort(function (a, b) { return a.id < b.id ? -1 : a.id > b.id ? 1 : 0; });
    return {
      v: PROTOCOL,
      active: true,
      me: base.me,
      localName: base.localName,
      localSide: base.localSide,
      players: players
    };
  }

  // ---- Local bridge (hidden HTML panel -> localhost app) ----

  var bridge = {
    panel: null,
    seq: 0,
    seen: false,
    need: false,
    lastSendAt: 0,
    lastPayload: null
  };

  function makeBridge() {
    if (bridge.panel) return true;
    if (!BRIDGE || BRIDGE.indexOf("http") !== 0) return false;
    try {
      var panel = $.CreatePanel("CitadelHTMLPanel", root, "WhoBridge");
      panel.style.width = "2px";
      panel.style.height = "2px";
      panel.style.opacity = "0.01";
      panel.hittest = false;
      panel.hittestchildren = false;
      panel.acceptsfocus = false;
      $.RegisterEventHandler("HTMLTitle", panel, function (p, title) {
        onTitle(String(title || ""));
      });
      bridge.panel = panel;
      return true;
    } catch (e) {
      bridge.panel = null;
      return false;
    }
  }

  function sendPayload(obj) {
    if (!makeBridge()) return false;
    bridge.seq += 1;
    // The changing query string forces the HTML panel to load the bridge page
    // even if the hash is the same, so the page always re-posts the payload.
    var url = BRIDGE + "?s=" + bridge.seq + "#" + encodeURIComponent(JSON.stringify(obj));
    try {
      bridge.panel.SetURL(url);
    } catch (e) {
      return false;
    }
    bridge.lastSendAt = Date.now();
    return true;
  }

  function pushPayload(obj) {
    bridge.lastPayload = obj;
    sendPayload(obj);
  }

  function onTitle(title) {
    if (!title || title.indexOf("WHO|") !== 0) return;
    bridge.seen = true;
    if (title.slice(4) === "need") bridge.need = true;
  }

  // ---- Scan state machine ----

  var state = {
    phase: "idle",     // idle | match
    me: "",
    pushedIds: [],
    pushedPlayers: null,
    pushedSig: "",
    candSig: "",
    candCount: 0,
    candAt: 0,
    misses: 0,
    lastScanAt: 0,
    eventAt: 0,
    eventOpen: false
  };

  function resetMatch() {
    state.phase = "idle";
    state.me = "";
    state.pushedIds = [];
    state.pushedPlayers = null;
    state.pushedSig = "";
    state.candSig = "";
    state.candCount = 0;
    state.candAt = 0;
    state.misses = 0;
  }

  function scan(now) {
    var c = collect();
    var list = (c && c.list) || [];
    var me = list.length >= 2 ? findMe(list, c.localName, c.direct) : "";

    if (!me) {
      state.candSig = "";
      state.candCount = 0;
      state.candAt = 0;
      state.misses += 1;
      if (state.phase === "match" && state.misses >= MAX_MISSES) {
        resetMatch();
        pushPayload({ v: PROTOCOL, active: false });
      }
      return;
    }
    state.misses = 0;

    var payload = buildPayload(c, me);
    var ids = [];
    var i;
    for (i = 0; i < payload.players.length; i++) ids.push(payload.players[i].id);
    ids.sort();
    var sig = payloadSig(payload);

    if (sig !== state.candSig) {
      state.candSig = sig;
      state.candCount = 1;
      state.candAt = now;
    } else {
      state.candCount += 1;
    }

    // Same match, already pushed, nothing changed.
    if (state.phase === "match" && state.me === me && sig === state.pushedSig) return;

    // Roster is still filling in: wait until two scans agree, or the timeout hits.
    var timedOut = now - state.candAt >= SCAN_LIMIT;
    var settled = state.candCount >= SETTLE_SCANS || timedOut;
    if (!settled) return;

    // Bots / short lobbies: do not push a roster with too few resolved accounts
    // unless we have been waiting for the timeout.
    var need = Math.max(2, c.topbars - 1);
    if (payload.players.length < need && !timedOut) return;

    if (state.phase === "match" && state.me === me && state.pushedPlayers && isSubsetIds(ids, state.pushedIds)) {
      // Same match: a scan may be a subset (scoreboard still filling in, a panel
      // flickered) or the same set with changed flags. Merge live flags into the
      // known roster and keep the union, so the pushed roster never shrinks.
      var map = {};
      for (var known in state.pushedPlayers) {
        if (has(state.pushedPlayers, known)) map[known] = state.pushedPlayers[known];
      }
      for (i = 0; i < payload.players.length; i++) {
        var cur = payload.players[i];
        var old = map[cur.id] || null;
        map[cur.id] = {
          id: cur.id,
          n: cur.n || (old && old.n) || "",
          side: cur.side || (old && old.side) || "",
          party: cur.party,
          local: cur.local || !!(old && old.local)
        };
      }
      var merged = payloadFromMap(payload, map);
      var msig = payloadSig(merged);
      if (msig === state.pushedSig) return; // nothing changed for the known roster
      state.pushedPlayers = map;
      state.pushedSig = msig;
      pushPayload(merged);
      return;
    }

    // New match (or the first settled roster of this match).
    state.phase = "match";
    state.me = me;
    state.pushedIds = ids.slice();
    state.pushedPlayers = indexPlayers(payload.players);
    state.pushedSig = sig;
    pushPayload(payload);
  }

  function tick() {
    var now = Date.now();
    var open = (now - state.eventAt < 400) ? state.eventOpen : isOpen();

    if (open || now - state.lastScanAt >= CLOSED_SCAN * 1000) {
      state.lastScanAt = now;
      safe(function () { scan(now); });
    }

    if (bridge.need) {
      bridge.need = false;
      sendPayload(bridge.lastPayload || { v: PROTOCOL, active: false });
    }

    var every = bridge.seen ? RESYNC_EVERY : RETRY_EVERY;
    if (now - bridge.lastSendAt >= every) {
      sendPayload(bridge.lastPayload || { v: PROTOCOL, active: false });
    }

    $.Schedule(open ? TICK : CLOSED_SCAN, tick);
  }

  var doc = docRoot(root);

  safe(function () {
    if (typeof $.RegisterForUnhandledEvent !== "function") return;
    $.RegisterForUnhandledEvent("CitadelScoreboardToggle", function (data) {
      var visible;
      if (data && typeof data === "object") {
        if (data.visible === undefined) return;
        visible = !!data.visible;
      } else if (typeof data === "boolean") {
        visible = data;
      } else {
        return;
      }
      state.eventAt = Date.now();
      state.eventOpen = visible;
    });
  });

  $.Msg("[who-sensor] started, bridge=" + BRIDGE);
  $.Schedule(0.8, tick);
})();
