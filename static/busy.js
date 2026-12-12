// The page of too many requests for the columns of tables (docker/busy.html, served by nginx with
// 429 at the address of the table): signing in leads back to the table with its columns.
(function () {
  "use strict";
  var link = document.querySelector("[data-sign-in]");
  if (link) {
    var here = window.location.pathname + window.location.search;
    link.href = "/accounts/login/?next=" + encodeURIComponent(here);
  }
}());
