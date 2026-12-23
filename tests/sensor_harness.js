// JS harness for sensor/panorama/scripts/who/who_sensor.js.
// Runs the real sensor script against a mocked Panorama HUD (top bar, CitadelUserName
// panels, hidden CitadelHTMLPanel bridge) with a fake clock and a controllable schedule.
// Driven from tests/test_sensor_js.py through the global __H object.
"use strict";

var __H = (function () {
  function MockPanel(type, id, classes, kidsOrText) {
    this.paneltype = type;
    this.id = id || "";
    this._classes = new Set(classes || []);
    this._kids = [];
    this._parent = null;
    this._attr = {};
    this._valid = true;
    this.style = {};
    this.visible = true;
    this.BHasClass = function (c) { return this._classes.has(c); };
    this.AddClass = function (c) { this._classes.add(c); };
    this.RemoveClass = function (c) { this._classes.delete(c); };
    this.SetHasClass = function (c, on) { if (on) this._classes.add(c); else this._classes.delete(c); };
    if (Array.isArray(kidsOrText)) {
      this.text = "";
      var self = this;
      kidsOrText.forEach(function (k) { self.add(k); });
    } else {
      this.text = kidsOrText === undefined ? "" : kidsOrText;
    }
  }
  MockPanel.prototype.add = function (kid) { kid._parent = this; this._kids.push(kid); return kid; };
  MockPanel.prototype.IsValid = function () { return this._valid; };
  MockPanel.prototype.GetParent = function () { return this._parent; };
  MockPanel.prototype.Children = function () { return this._kids; };
  MockPanel.prototype.GetAttributeString = function (k, d) {
    return Object.prototype.hasOwnProperty.call(this._attr, k) ? this._attr[k] : d;
  };
  MockPanel.prototype.SetAttributeString = function (k, v) { this._attr[k] = v; };
  MockPanel.prototype.FindChildTraverse = function (id) {
    var stack = this._kids.slice();
    while (stack.length) {
      var k = stack.shift();
      if (k.id === id) return k;
      for (var i = 0; i < k._kids.length; i++) stack.push(k._kids[i]);
    }
    return null;
  };
  MockPanel.prototype.FindChildrenWithClassTraverse = function (cls) {
    var out = [];
    var walk = function (n) {
      for (var i = 0; i < n._kids.length; i++) {
        var k = n._kids[i];
        if (k.BHasClass(cls)) out.push(k);
        walk(k);
      }
    };
    walk(this);
    return out;
  };
  MockPanel.prototype._invalidate = function () {
    this._valid = false;
    for (var i = 0; i < this._kids.length; i++) this._kids[i]._invalidate();
  };

  function label(cls, text) {
    return new MockPanel("Label", "", cls.split(" "), text);
  }

  function topPlayer(spec) {
    var p = new MockPanel("CitadelHudTopBarPlayer", "", []);
    if (spec.local) p.AddClass("LocalPlayer");
    if (spec.party) p.AddClass("InParty");
    p.add(new MockPanel("Panel", "HeroContents", [], []));
    var nameBox = new MockPanel("Panel", "PlayerNameNWContainer", [], [
      label("PlayerName", spec.name),
      label("HeroName", spec.hero || "")
    ]);
    p.add(nameBox);
    return p;
  }

  var S = {
    now: 0,
    seq: 0,
    queue: [],
    urls: [],
    payloads: [],
    panels: [],
    titleCb: null,
    titlePanel: null,
    events: {},
    logs: [],
    root: null,
    roster: []
  };

  function buildHud(roster) {
    // The HUD root lives for the whole session; a new match only replaces its
    // children (the old panels become invalid). If S.root exists, reuse it.
    if (S.root) {
      S.root._kids.forEach(function (k) { k._invalidate(); });
      S.root._kids = [];
    } else {
      S.root = new MockPanel("CitadelHudTopBar", "", []);
    }
    var root = S.root;
    var teams = new MockPanel("Panel", "TeamsContainer", [], []);
    var friendly = new MockPanel("CitadelHudTopBarTeam", "TeamFriendly", [], []);
    var enemy = new MockPanel("CitadelHudTopBarTeam", "TeamEnemy", [], []);
    roster.forEach(function (p) {
      (p.side === "TeamEnemy" ? enemy : friendly).add(topPlayer(p));
    });
    teams.add(friendly);
    teams.add(enemy);
    root.add(teams);
    var users = new MockPanel("Panel", "WhoUserPanels", [], []);
    roster.forEach(function (p) {
      var u = new MockPanel("CitadelUserName", "", [], p.name);
      if (p.accAttr) u.SetAttributeString("accountid", p.acc); else u.accountid = p.acc;
      users.add(u);
    });
    root.add(users);
    S.roster = roster;
    return root;
  }

  function install() {
    var RealDate = Date;
    function FakeDate() {
      if (!(this instanceof FakeDate)) return new RealDate(S.now).toString();
      if (arguments.length) return new RealDate(arguments[0]);
      return new RealDate(S.now);
    }
    FakeDate.now = function () { return S.now; };
    FakeDate.UTC = RealDate.UTC;
    FakeDate.parse = RealDate.parse;
    FakeDate.prototype = RealDate.prototype;

    globalThis.Date = FakeDate;
    globalThis.$ = {
      GetContextPanel: function () { return S.root; },
      Msg: function (m) { S.logs.push(String(m)); },
      Schedule: function (sec, fn) { S.queue.push({ due: S.now + sec * 1000, seq: S.seq++, fn: fn }); },
      CreatePanel: function (type, parent, id) {
        var p = new MockPanel(type, id, [], "");
        if (type === "CitadelHTMLPanel") {
          p.SetURL = function (url) {
            p.url = url;
            var hash = url.indexOf("#") >= 0 ? url.slice(url.indexOf("#") + 1) : "";
            var payload = null;
            try { payload = JSON.parse(decodeURIComponent(hash)); } catch (e) { payload = null; }
            S.urls.push(url);
            S.payloads.push(payload);
          };
          S.panels.push(p);
        }
        parent.add(p);
        return p;
      },
      RegisterEventHandler: function (name, panel, cb) {
        if (name === "HTMLTitle") { S.titleCb = cb; S.titlePanel = panel; }
      },
      RegisterForUnhandledEvent: function (name, cb) { S.events[name] = cb; }
    };
  }

  function advance(ms) {
    var target = S.now + ms;
    for (;;) {
      S.queue.sort(function (a, b) { return a.due - b.due || a.seq - b.seq; });
      if (!S.queue.length || S.queue[0].due > target) break;
      var item = S.queue.shift();
      S.now = item.due;
      item.fn();
    }
    S.now = target;
  }

  return {
    reset: function (roster) {
      S.now = 0;
      S.seq = 0;
      S.queue = [];
      S.urls = [];
      S.payloads = [];
      S.panels = [];
      S.titleCb = null;
      S.titlePanel = null;
      S.events = {};
      S.logs = [];
      S.root = null;
      S.roster = [];
      buildHud(roster || []);
      install();
    },
    setRoster: function (roster) {
      var open = S.root.BHasClass("gScoreboardOpen");
      buildHud(roster);
      if (open) S.root.AddClass("gScoreboardOpen");
    },
    open: function () {
      S.root.AddClass("gScoreboardOpen");
      if (S.events.CitadelScoreboardToggle) S.events.CitadelScoreboardToggle({ visible: true });
    },
    close: function () {
      S.root.RemoveClass("gScoreboardOpen");
      if (S.events.CitadelScoreboardToggle) S.events.CitadelScoreboardToggle({ visible: false });
    },
    title: function (text) {
      if (S.titleCb) S.titleCb(S.titlePanel, text);
    },
    advance: advance,
    now: function () { return S.now; },
    urls: function () { return S.urls.slice(); },
    payloads: function () { return S.payloads.slice(); },
    activePayloads: function () {
      return S.payloads.filter(function (p) { return p && p.active === true; });
    },
    logs: function () { return S.logs.slice(); }
  };
})();
