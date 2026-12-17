// Adds an "[archived]" link after every external link in a post that has a
// Wayback Machine snapshot, and marks links found dead. The data comes from
// data/linkarchive.json, which scripts/linkarchive.py keeps up to date.
// Include on a post with: <script src="../linkarchive.js" defer></script>
(function () {
  var here = document.currentScript && document.currentScript.src;
  var dataUrl = here ? new URL('data/linkarchive.json', here).href : '/data/linkarchive.json';
  fetch(dataUrl).then(function (r) { return r.ok ? r.json() : {}; }).then(function (db) {
    document.querySelectorAll('a[href^="http"]').forEach(function (a) {
      if (a.closest('footer')) return;
      var key = a.href.split('#')[0];
      var e = db[key];
      if (!e || !e.snapshot) return;
      var d = String(e.snapshot_date || '');
      var when = d.length >= 8 ? d.slice(0, 4) + '-' + d.slice(4, 6) + '-' + d.slice(6, 8) : '';
      var sup = document.createElement('sup');
      sup.className = 'linkarchive';
      var arc = document.createElement('a');
      arc.href = e.snapshot;
      var what = e.title ? '“' + e.title + '”' + (e.channel ? ' by ' + e.channel : '') : '';
      arc.textContent = e.dead ? (what ? '[dead video: ' + what + '; archived page]' : '[dead link; archived copy]') : '[archived]';
      arc.title = (what ? what + '. ' : '') + 'Wayback Machine copy' + (when ? ' from ' + when : '') + (e.title ? ' (the page, usually not the video)' : '');
      if (what && !a.title) a.title = what;
      sup.appendChild(document.createTextNode(' '));
      sup.appendChild(arc);
      a.insertAdjacentElement('afterend', sup);
      if (e.dead) a.style.textDecoration = 'line-through';
    });
  }).catch(function () { /* no data yet: leave the post as it is */ });
})();
