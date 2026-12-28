"use strict";
Redoc.init(
  "openapi.json",
  {
    // The pinned ReDoc search creates a blob worker. Keep worker policy strict;
    // the sidebar navigation and native browser Find remain available.
    disableSearch: true,
    theme: {
      typography: {
        fontFamily: "system-ui, sans-serif",
        headings: { fontFamily: "system-ui, sans-serif" },
      },
    },
  },
  document.getElementById("redoc"),
);
