// JS harness for the inline script of app/resources/bridge.html.
// Mocks location/document/window/fetch/timers so the real bridge page script can be
// exercised from tests/test_bridge_js.py with a fake in-game HTML panel.
"use strict";

var __B = (function () {
  var B = { env: null };

  B.reset = function (title, hash) {
    var env = {
      posts: [],
      timers: [],
      intervals: [],
      listeners: {},
      titleLog: [],
      title: title || "WHO bridge",
      hash: hash || "",
      responses: {},
      fail: {}
    };
    B.env = env;

    Object.defineProperty(globalThis, "location", {
      configurable: true,
      get: function () { return { hash: env.hash }; }
    });
    Object.defineProperty(globalThis, "document", {
      configurable: true,
      value: {}
    });
    Object.defineProperty(document, "title", {
      configurable: true,
      get: function () { return env.title; },
      set: function (v) { env.title = String(v); env.titleLog.push(String(v)); }
    });
    globalThis.window = {
      addEventListener: function (name, cb) { env.listeners[name] = cb; }
    };
    globalThis.setTimeout = function (fn, ms) { env.timers.push({ fn: fn, ms: ms }); return env.timers.length; };
    globalThis.setInterval = function (fn, ms) { env.intervals.push({ fn: fn, ms: ms }); return env.intervals.length; };
    globalThis.fetch = function (url, opts) {
      var item = { url: String(url), body: null, method: opts && opts.method };
      try { item.body = JSON.parse((opts && opts.body) || "null"); } catch (e) { item.body = null; }
      env.posts.push(item);
      if (env.fail[item.url] || env.fail["*"]) return Promise.reject(new Error("offline"));
      var q = env.responses[item.url];
      var resp;
      if (!q) resp = { ok: true };
      else if (Object.prototype.toString.call(q) === "[object Array]") resp = q.length > 1 ? q.shift() : q[0];
      else resp = q;
      return Promise.resolve({
        ok: resp.ok !== false,
        json: function () { return Promise.resolve(resp); }
      });
    };
  };

  B.setHash = function (payload) {
    B.env.hash = "#" + encodeURIComponent(JSON.stringify(payload));
  };
  B.setRawHash = function (raw) { B.env.hash = raw; };
  B.changeHash = function (payload) {
    B.setHash(payload);
    if (B.env.listeners.hashchange) B.env.listeners.hashchange();
  };
  B.respond = function (url, resp) { B.env.responses[url] = resp; };
  B.fail = function (url, on) {
    if (on) B.env.fail[url] = true;
    else delete B.env.fail[url];
  };
  B.runTimer = function (i) { B.env.timers[i || 0].fn(); };
  B.runInterval = function (i) { B.env.intervals[i || 0].fn(); };
  B.state = function () {
    return {
      posts: B.env.posts,
      title: B.env.title,
      titleLog: B.env.titleLog,
      timers: B.env.timers.map(function (t) { return t.ms; }),
      intervals: B.env.intervals.map(function (t) { return t.ms; })
    };
  };
  return B;
})();
