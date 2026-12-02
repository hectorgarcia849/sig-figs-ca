/**
 * Light or dark mode.
 *
 * Loaded in the <head> of every page (see app.html), before anything is drawn,
 * so the page never flashes in the wrong colours. It:
 *   1. applies the reader's saved choice, or dark if there is none;
 *   2. makes every mode switch on the page work, including on the "page not
 *      found" page, which has no other script.
 *
 * The choice is kept in the browser's local storage, on this device only. If
 * storage is blocked, the switch still works for the current page.
 */
(function () {
	var STORAGE_KEY = 'sigfigs-mode';
	var DEFAULT_MODE = 'dark';
	var root = document.documentElement;

	function savedMode() {
		try {
			return localStorage.getItem(STORAGE_KEY);
		} catch {
			return null;
		}
	}

	function saveMode(mode) {
		try {
			localStorage.setItem(STORAGE_KEY, mode);
		} catch {
			// Storage is blocked: the choice lasts until the next page.
		}
	}

	root.dataset.theme = savedMode() === 'light' ? 'light' : DEFAULT_MODE;

	document.addEventListener('click', function (event) {
		var target = event.target;
		if (!(target instanceof Element) || !target.closest('[data-mode-switch]')) return;
		var next = root.dataset.theme === 'light' ? 'dark' : 'light';
		root.dataset.theme = next;
		saveMode(next);
	});
})();
