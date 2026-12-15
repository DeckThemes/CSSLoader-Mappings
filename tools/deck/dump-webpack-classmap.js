// Same module walk and class-map filter as @decky/ui 4 (webpack.ts initModuleCache + class-mapper.ts),
// returning what CSSLoader's "Save Mappings" writes: JSON of moduleId -> { key: class }.
(() => {
  if (!window.webpackChunksteamui) throw new Error("no webpackChunksteamui (not a webpack build)");

  let webpackRequire;
  window.webpackChunksteamui.push([[Symbol("cssloader-dump")], {}, (r) => { webpackRequire = r; }]);

  const modules = new Map();
  for (const id of Object.keys(webpackRequire.m)) {
    try {
      const module = webpackRequire(id);
      if (module) modules.set(id, module);
    } catch (e) {}
  }

  const isClassModule = (m) => {
    if (typeof m == "object" && !m.__esModule) {
      const keys = Object.keys(m);
      if (keys.length == 1 && m.version) return false;
      if (keys.length > 1000 && m.AboutSettings) return false;
      return keys.length > 0 && keys.every((k) => !Object.getOwnPropertyDescriptor(m, k)?.get && typeof m[k] == "string");
    }
    return false;
  };

  const mapping = new Map();
  for (const [id, m] of modules) {
    if (m.default && isClassModule(m.default)) mapping.set(id, m.default);
    if (isClassModule(m)) mapping.set(id, m);
  }

  return JSON.stringify(Object.fromEntries(mapping));
})()
