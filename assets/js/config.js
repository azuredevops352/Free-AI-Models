/**
 * Site configuration — edit this file after deploying.
 */
window.SITE_CONFIG = {
  // Optional: show a "GitHub" link in the header and footer.
  githubUrl: "",

  // Google AdSense.
  // The AdSense loader tag is included in the <head> of every page.
  // Optional: create responsive display ad units and paste their slot IDs
  // below to render in-page ad regions.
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
