/**
 * Site configuration — edit this file after deploying.
 */
window.SITE_CONFIG = {
  // Optional: show a "GitHub" link in the header and footer.
  githubUrl: "",

  // Google AdSense.
  // 1. Apply at https://adsense.google.com and wait for approval.
  // 2. Copy your publisher ID (looks like "ca-pub-1234567890123456").
  // 3. Create responsive display ad units and paste their slot IDs below.
  // 4. Set enabled: true, then commit and push.
  adsense: {
    enabled: false,
    client: "ca-pub-XXXXXXXXXXXXXXXX",
    slots: {
      top: "0000000000", // below the hero
      mid: "0000000000", // between the model grid and the About section
      footer: "0000000000", // above the footer
    },
  },
};
