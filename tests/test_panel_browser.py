"""End-to-end tests of the injected AI panel in a real browser (Playwright).

A minimal page stands in for the Comic Translate UI: it serves the panel script
and a fake relay (implemented in JavaScript) so the panel's behaviour can be
driven exactly like a user would: typing, pressing Escape, clicking the
backdrop, saving.

Run with:  python tests/test_panel_browser.py
Requires playwright (global install) with Chromium.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PANEL = ROOT / "injector" / "provider_panel.js"

CONFIG = {
    "provider_id": "openai_compatible",
    "protocol": "openai",
    "model": "XR/gemini-3.8-flash",
    "base_url": "https://ai.xrouters.xyz/v1",
    "allow_local": False,
    "max_blocks_per_request": 30,
    "image_input": True,
    "has_key": True,
    "key_hint": "XR/g…h123",
    "provider_label": "OpenAI-compatible",
    "providers": [
        {"id": "openai", "label": "OpenAI", "protocol": "openai",
         "default_base_url": "https://api.openai.com/v1", "default_model": "gpt-4.1-mini"},
        {"id": "anthropic", "label": "Anthropic", "protocol": "anthropic",
         "default_base_url": "https://api.anthropic.com", "default_model": "claude-sonnet-4-6"},
        {"id": "openai_compatible", "label": "OpenAI-compatible", "protocol": "openai",
         "default_base_url": "", "default_model": ""},
    ],
    "storage": "System credential store (test)",
}

# Fake relay + helpers, installed in the page before the panel script.
FAKE_RELAY = """
window.__calls = [];
window.confirmAnswer = true;
window.confirmCalls = 0;
window.confirm = function (msg) { window.confirmCalls++; return window.confirmAnswer; };
window.fetch = function (url, options) {
  var path = String(url).replace(/^https?:\\/\\/127\\.0\\.0\\.1:\\d+/, "");
  var body = options && options.body ? JSON.parse(options.body) : null;
  window.__calls.push({ path: path, body: body });
  var data;
  if (path.indexOf("/ct-proxy/config") === 0) {
    data = window.__config;
    if (options && options.method === "POST") {
      window.__config = Object.assign({}, window.__config, body, { has_key: true });
      data = window.__config;
    }
  } else if (path.indexOf("/ct-proxy/test") === 0) {
    data = { ok: true, kind: null, message: "Connection successful.", details: "Model answered: OK", model_available: true };
  } else {
    data = {};
  }
  return Promise.resolve({
    ok: true,
    status: 200,
    text: function () { return Promise.resolve(JSON.stringify(data)); }
  });
};
"""


def check(name: str, condition: bool, detail: str = "") -> bool:
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not condition else ""))
    return condition


def main() -> int:
    from playwright.sync_api import sync_playwright

    script = PANEL.read_text(encoding="utf-8").replace("__CT_PROXY_BASE__", "http://127.0.0.1:8765")
    html = (
        "<!doctype html><html><head><meta charset='utf-8'></head><body>"
        "<div id='app'>Comic Translate (test page)</div></body></html>"
    )

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.set_content(html)
        page.add_script_tag(content=FAKE_RELAY)
        page.evaluate(f"window.__config = {json.dumps(CONFIG)}")
        page.add_script_tag(content=script)

        # 1. The AI button is installed.
        results.append(check("bouton AI présent", page.locator("#ctp-button").count() == 1))

        # 2. Opening loads the stored configuration.
        page.click("#ctp-button")
        page.wait_for_selector("#ctp-overlay")
        page.wait_for_function("document.getElementById('ctp-model') && document.getElementById('ctp-model').value !== ''")
        results.append(check("modèle chargé", page.input_value("#ctp-model") == "XR/gemini-3.8-flash",
                              page.input_value("#ctp-model")))
        results.append(check("URL chargée", page.input_value("#ctp-url") == "https://ai.xrouters.xyz/v1"))
        results.append(check("clé masquée", "Stored key" in page.get_attribute("#ctp-key", "placeholder")))

        # 3. REGRESSION: Escape after typing must not silently discard the text.
        page.fill("#ctp-model", "modele-tape")
        page.evaluate("window.confirmAnswer = false")
        page.keyboard.press("Escape")  # the confirmation answers "no"
        still_open = page.locator("#ctp-overlay").count() == 1
        kept = page.input_value("#ctp-model") == "modele-tape"
        results.append(check("Échap ne perd pas le texte saisi", still_open and kept))
        results.append(check("confirmation demandée", page.evaluate("window.confirmCalls") >= 1))

        # 4. REGRESSION: a backdrop click is protected the same way.
        page.evaluate("window.confirmAnswer = false")
        page.mouse.click(5, 5)  # outside the dialog
        results.append(check("clic à côté protégé", page.locator("#ctp-overlay").count() == 1))

        # 5. Escape closes when nothing was typed.
        page.evaluate("window.confirmAnswer = true")
        page.keyboard.press("Escape")
        page.wait_for_function("!document.getElementById('ctp-overlay')")
        results.append(check("Échap ferme sans saisie", page.locator("#ctp-overlay").count() == 0))

        # 6. Reopening does not stack keydown listeners (one Escape closes).
        page.click("#ctp-button")
        page.wait_for_selector("#ctp-overlay")
        page.keyboard.press("Escape")
        results.append(check("pas d'écouteur qui fuit", page.locator("#ctp-overlay").count() == 0))

        # 7. REGRESSION: Test connection must not save the configuration.
        page.click("#ctp-button")
        page.wait_for_selector("#ctp-overlay")
        page.wait_for_function("document.getElementById('ctp-model') && document.getElementById('ctp-model').value !== ''")
        page.evaluate("window.__calls = []")
        page.fill("#ctp-model", "modele-non-sauve")
        page.click("#ctp-test")
        page.wait_for_function("document.getElementById('ctp-status').textContent.indexOf('Connection') >= 0")
        calls = page.evaluate("window.__calls")
        paths = [c["path"] for c in calls]
        results.append(check("test = appel /ct-proxy/test", any("/ct-proxy/test" in q for q in paths)))
        results.append(check("test n'enregistre rien", not any(c.get("body") and "modele-non-sauve" in json.dumps(c["body"]) and "/ct-proxy/config" in c["path"] for c in calls)))

        # 8. Save persists the typed values.
        page.evaluate("window.__calls = []")
        page.click("text=Save")
        page.wait_for_function("document.getElementById('ctp-status').textContent.indexOf('Saved') >= 0")
        saved = [c for c in page.evaluate("window.__calls") if c["path"] == "/ct-proxy/config"]
        results.append(check("Save envoie le modèle", bool(saved) and saved[0]["body"]["model"] == "modele-non-sauve"))

        # 9. Ctrl+Enter saves from a text field.
        page.evaluate("window.__calls = []")
        page.fill("#ctp-model", "modele-ctrl-enter")
        page.focus("#ctp-model")
        page.keyboard.press("Control+Enter")
        page.wait_for_function("window.__calls.some(c => c.path === '/ct-proxy/config')")
        saved = [c for c in page.evaluate("window.__calls") if c["path"] == "/ct-proxy/config"]
        results.append(check("Ctrl+Entrée sauvegarde", bool(saved) and saved[0]["body"]["model"] == "modele-ctrl-enter"))

        # 10. Provider change pre-fills the default URL.
        page.select_option("#ctp-provider", "anthropic")
        results.append(check("changement de fournisseur préremplit l'URL",
                             page.input_value("#ctp-url") == "https://api.anthropic.com",
                             page.input_value("#ctp-url")))

        browser.close()

    passed = sum(1 for r in results if r)
    print(f"\n{passed}/{len(results)} vérifications réussies")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
