/* glossary.js — turns [[term]] markers in reading text into small
 * explainer buttons, so nobody has to leave the page to look a word up.
 *
 * Text is never inserted as HTML: it is split into text nodes and buttons,
 * which keeps content from any source (including place names from the
 * geocoder) from being interpreted as markup.
 */

const MARK = /\[\[([^\]]+)\]\]/g;
let glossary = {};
let tip = null;
let activeTerm = null;

export function setGlossary(entries) {
  glossary = entries || {};
}

/* Build a <p> (or other element) whose text may contain [[terms]]. */
export function richText(text, tag = "p") {
  const element = document.createElement(tag);
  let last = 0;
  for (const match of text.matchAll(MARK)) {
    element.append(text.slice(last, match.index));
    const term = match[1];
    if (glossary[term]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "term";
      button.dataset.term = term;
      button.textContent = term;
      button.setAttribute("aria-describedby", "term-tip");
      element.append(button);
    } else {
      element.append(term);
    }
    last = match.index + match[0].length;
  }
  element.append(text.slice(last));
  return element;
}

/* Plain text with the markers removed, for labels and tooltips. */
export function plain(text) {
  return text.replace(MARK, "$1");
}

function show(button) {
  activeTerm = button;
  const term = button.dataset.term;
  tip.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = term.charAt(0).toUpperCase() + term.slice(1);
  tip.append(title, glossary[term]);
  tip.hidden = false;

  const box = button.getBoundingClientRect();
  const tipBox = tip.getBoundingClientRect();
  let left = box.left + box.width / 2 - tipBox.width / 2;
  left = Math.max(8, Math.min(left, window.innerWidth - tipBox.width - 8));
  let top = box.top - tipBox.height - 10;
  if (top < 8) top = box.bottom + 10;
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}

function hide() {
  tip.hidden = true;
  activeTerm = null;
}

export function initGlossaryTips() {
  tip = document.getElementById("term-tip");
  const isTerm = target => target instanceof Element && target.closest(".term");

  document.addEventListener("mouseover", event => { const t = isTerm(event.target); if (t) show(t); });
  document.addEventListener("mouseout", event => { if (isTerm(event.target)) hide(); });
  document.addEventListener("focusin", event => { const t = isTerm(event.target); if (t) show(t); });
  document.addEventListener("focusout", event => { if (isTerm(event.target)) hide(); });
  // Touch screens have no hover: tap toggles the explanation.
  document.addEventListener("click", event => {
    const t = isTerm(event.target);
    if (t) {
      event.preventDefault();
      if (activeTerm === t && !tip.hidden) hide(); else show(t);
    } else if (!tip.hidden) {
      hide();
    }
  });
  document.addEventListener("keydown", event => { if (event.key === "Escape") hide(); });
  window.addEventListener("scroll", hide, { passive: true, capture: true });
}
