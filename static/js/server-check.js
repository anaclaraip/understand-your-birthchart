/* A plain (non-module) script, so it still runs when the page is opened as a
   file and the modules are blocked. If the app hasn't started within a few
   seconds, or its API doesn't answer, say why instead of failing silently. */
(function () {
  function warn() {
    var box = document.getElementById("server-warning");
    if (box) box.hidden = false;
  }
  if (location.protocol === "file:") { warn(); return; }
  setTimeout(function () { if (!window.__natal) warn(); }, 4000);
  fetch("/api/house-systems").then(function (r) { if (!r.ok) warn(); }).catch(warn);
})();
