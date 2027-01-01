/**
 * Site configuration — edit this file after deploying.
 */
window.SITE_CONFIG = {
  // Optional: show a "GitHub" link in the header and footer.
  githubUrl: "",

  // Google AdSense.
  // The loader tag is in the <head> and Ad unit 1 (slot 1458983790) is
  // placed statically on every page. The slots below are optional dynamic
  // regions rendered by app.js; leave zeros to disable them.
  adsense: {
    enabled: true,
    client: "ca-pub-8072533501244078",
    slots: {
      top: "0000000000", // below the hero
      mid: "0000000000", // between the model grid and the About section
      footer: "0000000000", // above the footer
    },
  },
};
