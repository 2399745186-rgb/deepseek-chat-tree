/* Apply the saved appearance before first paint; new visitors get the dark theme. */
(() => {
  let theme = "dark";
  try {
    const raw = window.localStorage.getItem("chatTree.ui.v1.theme");
    if (raw !== null && JSON.parse(raw) === "light") theme = "light";
  } catch (_err) {
    // localStorage unavailable (private mode or blocked): use the default dark theme.
  }
  document.documentElement.dataset.theme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", theme === "dark" ? "#0f1714" : "#1f3d32");
})();
