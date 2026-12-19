/**
 * it's still love after all -- the small bits of motion and wayfinding.
 *
 * All additive: without JS every page here still reads. The remote session is
 * already printed in its <pre>, random/ lists every letter in a <noscript>,
 * and doesnt-exist-yet/ is a plain page.
 */

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

/**
 * SCP-5789's "connect via remote session": opening the fold re-types the
 * letter into the screen, a few characters a frame. Redaction bars arrive as
 * whole runs, so a word is never half-redacted mid-type. Closing and opening
 * again replays it; reduced motion just shows it.
 */
function initSession() {
  document.querySelectorAll("details.session").forEach((fold) => {
    const screen = fold.querySelector("[data-session]");
    if (!screen) return;

    // Split the printed text into pieces: plain characters, and each
    // redaction <span> as a single piece.
    const pieces = [];
    screen.childNodes.forEach((node) => {
      if (node.nodeType === Node.TEXT_NODE) {
        for (const ch of node.textContent) pieces.push(ch);
      } else {
        pieces.push(node.cloneNode(true));
      }
    });

    let timer = null;

    const play = () => {
      if (timer) cancelAnimationFrame(timer);
      if (reducedMotion.matches) return;
      screen.replaceChildren();
      screen.classList.add("is-typing");
      let i = 0;
      let text = null;
      const step = () => {
        // Faster through long letters, so a long one still arrives in seconds.
        const burst = Math.max(2, Math.round(pieces.length / 240));
        for (let n = 0; n < burst && i < pieces.length; n++, i++) {
          const piece = pieces[i];
          if (typeof piece === "string") {
            if (!text) {
              text = document.createTextNode("");
              screen.appendChild(text);
            }
            text.data += piece;
          } else {
            screen.appendChild(piece.cloneNode(true));
            text = null;
          }
        }
        screen.scrollTop = screen.scrollHeight;
        if (i < pieces.length) {
          timer = requestAnimationFrame(step);
        } else {
          timer = null;
          screen.classList.remove("is-typing");
        }
      };
      step();
    };

    fold.addEventListener("toggle", () => {
      if (fold.open) play();
    });
  });
}

/** random/: drop into one letter at random. The list is letters.json, which
 *  build-letters.py writes without hidden letters. */
function initRandom() {
  const status = document.querySelector("[data-random]");
  if (!status) return;
  fetch("/itsstillloveafterall/letters.json")
    .then((r) => r.json())
    .then((letters) => {
      if (!letters.length) {
        status.textContent = "the chasm is empty, for now.";
        return;
      }
      const pick = letters[Math.floor(Math.random() * letters.length)];
      location.replace(pick.href);
    })
    .catch(() => {
      status.textContent = "the chasm didn't answer. try again.";
    });
}

/**
 * doesnt-exist-yet/: a link to an unwritten letter lands here with ?no= (and
 * one day ?to=). Name what's missing, and carry the addressee into the form.
 */
function initMissing() {
  const title = document.querySelector("[data-missing-title]");
  if (!title) return;
  const params = new URLSearchParams(location.search);
  const no = (params.get("no") || "").replace(/[^0-9a-z-]/gi, "").slice(0, 12);
  const to = (params.get("to") || "").slice(0, 200);
  // The sidebar's and page-tools' dead links (edit, history, the forum…) all
  // land here too, as ?page=<name>: the wiki's furniture, long since gone.
  const pageName = (params.get("page") || "").replace(/[^a-z0-9 '-]/gi, "").slice(0, 40);
  const hub = (params.get("hub") || "").replace(/[^a-z0-9-]/g, "").slice(0, 40);
  if (no) title.textContent = `letter № ${no} doesn't exist yet.`;
  else if (pageName) title.textContent = `"${pageName}" doesn't exist yet.`;
  if (to) {
    const field = document.querySelector('.compose-form [name="addressee"]');
    if (field) field.value = to;
  }
  if (hub) {
    const select = document.querySelector('.compose-form [name="hub"]');
    if (select && select.querySelector(`option[value="${hub}"]`)) select.value = hub;
  }
}

/**
 * The lights: this section's own light/dark switch, dark first. The inline
 * script in the head has already applied the saved choice before paint;
 * this only shows the button and flips it. Kept apart from the rest of the
 * site's theme (localStorage "atimetowait:theme") on purpose.
 */
function initLights() {
  const button = document.querySelector("[data-lights]");
  if (!button) return;
  const root = document.documentElement;
  const label = () => {
    const light = root.getAttribute("data-letters-theme") === "light";
    button.textContent = light ? "lights off" : "lights on";
    button.setAttribute("aria-pressed", String(light));
  };
  button.hidden = false;
  label();
  button.addEventListener("click", () => {
    const next = root.getAttribute("data-letters-theme") === "light" ? "dark" : "light";
    root.setAttribute("data-letters-theme", next);
    try {
      localStorage.setItem("atimetowait:letters-theme", next);
    } catch (e) {}
    label();
  });
}

initLights();
initSession();
initRandom();
initMissing();
