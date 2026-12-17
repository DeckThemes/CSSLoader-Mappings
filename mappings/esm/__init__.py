"""Class matching for Steam's ES-module UI build (the Steam beta from November 2026 onwards).

The module build renamed every CSS class and no longer exposes most {ReadableName: class} objects, so they can't
be read the way webpack builds are. These modules find each old class's new name by comparing the compiled CSS of
the old and new build instead.

  css.py      parse a build's stylesheets into per-class signatures that compare equal across minifiers
  js.py       read the few class-name objects that still exist in a module build's JS
  matcher.py  pair every old class with its new class, stage by stage
  report.py   check a finished table against independent evidence
"""
