/* Sparsamer Modus für das Lagebild: setzt die Klasse "eco" auf <html>, bevor die Seite gezeichnet wird (die Regeln stehen am Ende von lagebild.css).
   Gedacht für Wanddisplays auf Rechnern ohne Grafikbeschleunigung: Dort zeichnet der Browser jede Animation und jede Unschärfe mit dem
   Prozessor. Ein Firefox mit dem Lagebild belegte so dauerhaft drei Viertel eines Kerns und über 2 GB Speicher, bis der Speicherschutz
   des Rechners ihn beendete.
     Adresse mit ?sparsam (oder ?kiosk)  schaltet ein und merkt es sich in diesem Browser
     Adresse mit ?sparsam=aus            schaltet wieder ab
   Ohne Adresszusatz gilt, was der Browser gemerkt hat. Ist der Browserspeicher gesperrt, zählt nur die Adresse. */
(function () {
  'use strict';
  var KEY = 'lagebild_sparsam';
  var q = /[?&](?:sparsam|kiosk)(?:=([^&#]*))?/.exec(location.search);
  var off = !!q && /^(0|aus|nein|off)$/i.test(q[1] || '');
  var on = !!q && !off;
  try {
    if (q) { if (on) localStorage.setItem(KEY, '1'); else localStorage.removeItem(KEY); }
    else on = localStorage.getItem(KEY) === '1';
  } catch (e) { /* gesperrt: nur die Adresse zählt */ }
  if (on) document.documentElement.classList.add('eco');
  window.LagebildEco = {   // für den Schalter in der Fußzeile
    on: function () { return document.documentElement.classList.contains('eco'); },
    set: function (v) {
      document.documentElement.classList.toggle('eco', !!v);
      try { if (v) localStorage.setItem(KEY, '1'); else localStorage.removeItem(KEY); } catch (e) { /* gesperrt */ }
    }
  };
})();
