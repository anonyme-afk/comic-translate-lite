/* Catalog cache reset for Comic Translate.
 *
 * Loaded before the application bundle. The app reads its translator list from
 * the cached client-catalog (localStorage key "ct.desktop.catalog") at startup
 * and only refreshes it in the background, so a stale entry keeps the original
 * model list on screen even when the relay serves a correct one.
 *
 * Removing the key here forces the app to fetch the catalog from the relay
 * (the injected API base URL) on every start. Harmless if the key is absent,
 * and removed again by ct_injector.py --restore.
 */
(function () {
  "use strict";
  try {
    window.localStorage.removeItem("ct.desktop.catalog");
  } catch (error) {
    /* private mode or storage disabled: the app falls back to its defaults */
  }
})();
