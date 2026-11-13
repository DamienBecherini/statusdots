"use strict";
/* Flux d'événements du service (SSE, /api/flux, voir flux.py) : un seul EventSource par onglet, partagé par la page et
   ses modules. Flux.abonner(sujet, recevoir, repli) : recevoir(donnees) à la connexion puis à chaque changement ;
   repli : adresse lue toutes les 60 s tant que le flux ne passe pas (service ancien, coupure).
   Onglet masqué : le flux est fermé (un navigateur n'ouvre que 6 connexions par serveur : avec plus de 6 onglets
   ouverts, des flux permanents bloqueraient les pages). Retour sur l'onglet : réouverture, état complet reçu. */
const Events = (() => {
  const subscribers = new Map();   // sujet -> { recevoirs: Set, repli }
  let source = null, opened = false, timerFallback = null, timerOpening = null;

  const broadcast = (topic, data) => { for (const f of subscribers.get(topic)?.receivers || []) { try { f(data); } catch (e) { console.error(e); } } };

  function collapse() {                           // flux injoignable : lecture lente, sujet par sujet
    if (timerFallback || document.visibilityState !== "visible") return;
    // 401 : session expirée (section [auth]) ; recharger mène à la page de connexion, qui ramène ici.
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
    // EventSource se reconnecte seul (retry: 5 s) ; s'il abandonne (CLOSED) ou tarde, repli.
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
      if (fresh && source) close();           // nouveau sujet : rouvrir avec la liste complète
      queueMicrotask(open);                    // plusieurs abonnements d'affilée : une seule connexion
    },
    get opened() { return opened; },
  };
})();
