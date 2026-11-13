"use strict";
/* Event stream of the service (SSE, /api/events, see events.py): a single EventSource per tab, shared by the page and
   its modules. Events.subscribe(topic, receive, fallback): receive(data) on connection then on each change;
   fallback: address read every 60 s while the stream does not get through (old service, outage).
   Hidden tab: the stream is closed (a browser only opens 6 connections per server: with more than 6 open tabs,
   permanent streams would block the pages). Back on the tab: reopened, complete state received. */
const Events = (() => {
  const subscribers = new Map();   // sujet -> { recevoirs: Set, repli }
  let source = null, opened = false, timerFallback = null, timerOpening = null;

  const broadcast = (topic, data) => { for (const f of subscribers.get(topic)?.receivers || []) { try { f(data); } catch (e) { console.error(e); } } };

  function collapse() {                           // flux injoignable : lecture lente, sujet par sujet
    if (timerFallback || document.visibilityState !== "visible") return;
    // 401: session expired ([auth] section); reloading leads to the sign-in page, which brings back here.
    const read = () => { for (const [topic, a] of subscribers) if (a.fallback) fetch(a.fallback).then(r => { if (r.status === 401) location.reload(); return r.ok ? r.json() : Promise.reject(r.status); }).then(d => broadcast(topic, d)).catch(() => broadcast(topic, null)); };
    read();
    timerFallback = setInterval(read, 60000);
  }
  function stopFallback() { clearInterval(timerFallback); timerFallback = null; }

  function close() {
    source?.close(); source = null; opened = false;
    clearTimeout(timerOpening); stopFallback();
  }

  function open() {
    if (source || document.visibilityState !== "visible" || !subscribers.size) return;
    source = new EventSource("/api/events?topics=" + [...subscribers.keys()].map(encodeURIComponent).join(","));
    for (const topic of subscribers.keys()) source.addEventListener(topic, ev => broadcast(topic, JSON.parse(ev.data)));
    source.onopen = () => { opened = true; clearTimeout(timerOpening); stopFallback(); };
    // EventSource reconnects by itself (retry: 5 s); when it gives up (CLOSED) or is late, fallback.
    source.onerror = () => {
      opened = false;
      if (source.readyState === EventSource.CLOSED) { source = null; collapse(); setTimeout(open, 30000); }
      else if (!timerOpening) timerOpening = setTimeout(() => { timerOpening = null; if (!opened) collapse(); }, 10000);
    };
  }

  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" ? open() : close());
  addEventListener("pagehide", close);

  return {
    subscribe(topic, receive, fallback) {
      const fresh = !subscribers.has(topic);
      if (fresh) subscribers.set(topic, { receivers: new Set(), fallback });
      subscribers.get(topic).receivers.add(receive);
      if (fresh && source) close();           // new topic: reopen with the complete list
      queueMicrotask(open);                    // several subscriptions in a row: a single connection
    },
    get opened() { return opened; },
  };
})();
