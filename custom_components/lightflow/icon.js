// The sidebar loads before the panel. Keep the logo independent of the editor.
// Sun and waves from logo.svg, drawn as filled shapes in HA's 24-unit viewBox.
const icons = (window.customIcons ??= {});
icons.lightflow = {
  async getIcon(name) {
    if (name !== "logo") return;
    return {
      path: "M4.5 11a7.5 7.5 0 0 1 15 0q-3.75-2.25-7.5 0t-7.5 0Z " +
        "M2.6 13.2q4.4 3.2 8.8 0q5.6-4 11.2 0a1 1 0 0 1-1.2 1.6q-4.4-3.2-8.8 0q-5.6 4-11.2 0a1 1 0 0 1 1.2-1.6Z " +
        "M2.6 18.2q4.4 3.2 8.8 0q5.6-4 11.2 0a1 1 0 0 1-1.2 1.6q-4.4-3.2-8.8 0q-5.6 4-11.2 0a1 1 0 0 1 1.2-1.6Z",
    };
  },
};
