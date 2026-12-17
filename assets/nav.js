// Keeps the active navigation link in step with the section in view.
// Optional: without JavaScript, "Schedule" stays marked active and every
// link still jumps to its section.
(function () {
  "use strict";

  var links = Array.prototype.slice.call(
    document.querySelectorAll('.site-nav a[href^="#"]')
  );
  var sections = links.map(function (link) {
    return document.getElementById(link.getAttribute("href").slice(1));
  });
  if (!links.length || sections.some(function (s) { return !s; })) return;

  var pinned = -1; // section chosen by a nav click, kept until the user scrolls

  function setActive(index) {
    links.forEach(function (link, i) {
      if (i === index) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    });
  }

  function inView(section) {
    var r = section.getBoundingClientRect();
    return r.top < window.innerHeight && r.bottom > 0;
  }

  // Three rect reads per scroll event: cheap enough to run directly.
  function update() {
    if (pinned >= 0 && inView(sections[pinned])) {
      setActive(pinned);
      return;
    }
    pinned = -1;

    var line = window.innerHeight * 0.3;
    var active = 0;
    sections.forEach(function (section, i) {
      if (section.getBoundingClientRect().top <= line) active = i;
    });

    // At the bottom of the page the last section may never reach the line.
    var doc = document.documentElement;
    if (window.innerHeight + window.scrollY >= doc.scrollHeight - 2) {
      active = sections.length - 1;
    }
    setActive(active);
  }

  function releasePin() { pinned = -1; }

  links.forEach(function (link, i) {
    link.addEventListener("click", function () {
      pinned = i;
      setActive(i);
    });
  });

  window.addEventListener("scroll", update, { passive: true });
  window.addEventListener("resize", update);
  window.addEventListener("wheel", releasePin, { passive: true });
  window.addEventListener("touchstart", releasePin, { passive: true });
  window.addEventListener("keydown", releasePin);

  if (location.hash) {
    var fromHash = sections.findIndex(function (s) {
      return "#" + s.id === location.hash;
    });
    if (fromHash >= 0) pinned = fromHash;
  }
  update();
})();
