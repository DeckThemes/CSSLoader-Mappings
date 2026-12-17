// Exactly what CSSLoader's "Save Mappings" writes, using the loader-provided @decky/ui.
(() => {
  if (!window.DFL?.classModuleMap) throw new Error("window.DFL.classModuleMap is missing");
  return JSON.stringify(Object.fromEntries(window.DFL.classModuleMap));
})()
